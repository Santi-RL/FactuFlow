"""Servicios para validación y procesamiento de comprobantes masivos."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import unicodedata
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, DecimalException, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from typing import Any, Literal
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.utils.datetime import from_excel
from openpyxl.styles import Font, PatternFill
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import (
    delete,
    exists,
    func,
    inspect as sa_inspect,
    null,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.arca.config import ArcaAmbiente
from app.arca.exceptions import ArcaServiceError, ArcaValidationError
from app.arca.utils import clean_cuit, validate_cuit
from app.core.config import settings
from app.core.comprobante_totales import ALICUOTAS_IVA_SOPORTADAS
from app.core.condicion_iva_receptor import normalizar_condicion_iva_receptor
from app.core.documento_receptor import texto_documento
from app.core.database import (
    DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS,
    DatabaseTransactionBoundaryError,
    rollback_if_transaction_is_read_only,
)
from app.models.certificado import Certificado
from app.models.comprobante import Comprobante
from app.models.empresa import Empresa
from app.models.elegibilidad_rece import (
    FASES_GUARDA_RECE_ACTIVAS,
    PuntoVentaGuardaEmisionRece,
)
from app.models.lote_comprobante import (
    LoteComprobante,
    LoteComprobanteEvento,
    LoteComprobanteFila,
    LoteComprobanteGrupo,
)
from app.models.idempotencia_fiscal import IntentoEmisionFiscal, OperacionIdempotente
from app.models.punto_venta import PuntoVenta
from app.models.usuario import Usuario
from app.schemas.comprobante import (
    ComprobanteAsociadoCreate,
    EmitirComprobanteRequest,
    EmitirComprobanteResponse,
    ErrorArcaFiscalResponse,
    ItemComprobanteCreate,
)
from app.schemas.lote_comprobante import (
    LoteComprobanteResponse,
    LoteOperacionProgreso,
    LoteComprobanteSeguimientoResponse,
    LoteProcesamientoResponse,
)
from app.services.autorizacion_emisor_service import puede_operar_empresa
from app.services.facturacion_service import (
    FacturacionService,
    FaseSolicitudArca,
    ValidationError,
)
from app.services.formatos_importacion_service import (
    FormatoImportacionError,
    FormatosImportacionService,
    ImportacionNormalizada,
)
from app.services.idempotencia_fiscal_service import IdempotenciaFiscalService
from app.services.duplicados_lotes_service import (
    DuplicadosLoteError,
    DuplicadosLotePreflightCambioError,
    DuplicadosLotesService,
    aplicar_material_grupo_v2,
    identidad_entrada_v2,
    material_grupo_v2,
)
from app.services.elegibilidad_rece_service import (
    ContextoElegibilidadRece,
    ElegibilidadReceError,
    ElegibilidadReceService,
)
from app.services.puntos_venta_arca_service import PuntosVentaArcaService

logger = logging.getLogger(__name__)

ERROR_ARCA_GLOBAL_10005_RECE = ErrorArcaFiscalResponse(
    codigo=10005,
    alcance="global",
    mensaje="El punto de venta no está dado de alta como RECE en ARCA.",
)


ReservaRemanente = Callable[[], Awaitable[tuple[bool, OperacionIdempotente]]]


class LoteComprobanteError(Exception):
    """Error funcional durante la validación o emisión del lote."""


class LoteComprobanteConflictoError(LoteComprobanteError):
    """Conflicto durable que impide mutar o eliminar un lote."""


class LoteDuplicadosEvidenciaCambioError(LoteComprobanteConflictoError):
    """Apareció un testigo nuevo en el segundo preflight anterior a ARCA."""

    def __init__(self, mensaje: str, *, control: dict[str, Any] | None = None):
        super().__init__(mensaje)
        self.control = control


@dataclass(frozen=True)
class OpcionesFechasLote:
    """Define cómo tomar fechas fiscales al validar un lote."""

    fecha_emision_modo: str
    fecha_servicio_desde_modo: str
    fecha_servicio_hasta_modo: str
    fecha_vto_pago_modo: str
    fecha_emision_fija: date | None = None
    fecha_servicio_desde_fija: date | None = None
    fecha_servicio_hasta_fija: date | None = None
    fecha_vto_pago_fija: date | None = None


@dataclass(frozen=True)
class OpcionesConceptoLote:
    """Define cómo tomar el concepto fiscal al validar un lote."""

    concepto_modo: str


@dataclass(frozen=True)
class OpcionesDescripcionItemLote:
    """Define cómo tomar la descripción facturada de los ítems del lote."""

    descripcion_item_modo: str
    descripcion_item_fija: str | None = None


@dataclass(frozen=True)
class OpcionesPuntoVentaLote:
    """Define cómo tomar el punto de venta al validar un lote."""

    punto_venta_modo: str = "archivo"
    punto_venta_numero: int | None = None


@dataclass(frozen=True)
class GrupoPendienteEmision:
    """Agrupa el registro del lote con el request listo para emitir."""

    grupo: LoteComprobanteGrupo
    request: EmitirComprobanteRequest
    contexto_rece: ContextoElegibilidadRece


@dataclass(frozen=True)
class ConfiguracionBatchArca:
    """Configuración efectiva de emisión por sublotes ARCA."""

    habilitado: bool
    reg_x_req: int | None
    chunk_size: int
    fallback_unitario: bool = False
    fallback_motivo: str | None = None


@dataclass(frozen=True)
class ClasificacionGruposStale:
    """Clasifica grupos válidos de un lote interrumpido según evidencia fiscal."""

    intactos: tuple[LoteComprobanteGrupo, ...]
    con_evidencia_fiscal: tuple[LoteComprobanteGrupo, ...]
    total_validos: int


@dataclass(frozen=True)
class ResultadoArcaExterno:
    """Datos mínimos de ARCA para guardar un comprobante reconciliado."""

    cae: str
    cae_vencimiento: str


class LoteComprobantesService:
    """Servicio de carga y emisión masiva de comprobantes."""

    ESTADOS_TERMINALES = {
        "completado",
        "cerrado_reconciliado",
        "cerrado_con_descartes",
        "fallido",
        "requiere_reconciliacion",
    }
    ESTADOS_PROCESABLES = {"validado", "en_cola"}
    ESTADOS_RESOLUBLES = {"validado", "con_error", "fallido"}
    ESTADOS_RECONCILIABLES = ESTADOS_RESOLUBLES | {
        "requiere_reconciliacion",
        "reintentando",
    }
    ALICUOTAS_IVA_PERMITIDAS = ALICUOTAS_IVA_SOPORTADAS

    TEMPLATE_COLUMNS = [
        "comprobante_ref",
        "empresa_cuit",
        "punto_venta_numero",
        "tipo_comprobante",
        "concepto",
        "fecha_emision",
        "cliente_tipo_documento",
        "cliente_numero_documento",
        "cliente_razon_social",
        "cliente_condicion_iva",
        "cliente_domicilio",
        "fecha_servicio_desde",
        "fecha_servicio_hasta",
        "fecha_vto_pago",
        "item_codigo",
        "item_descripcion",
        "item_cantidad",
        "item_unidad",
        "item_precio_unitario",
        "item_descuento_porcentaje",
        "item_iva_porcentaje",
        "observaciones",
        "asociado_tipo_comprobante",
        "asociado_punto_venta",
        "asociado_numero",
        "asociado_fecha",
        "asociado_cuit",
    ]
    HEADER_FIELDS = [
        "empresa_cuit",
        "punto_venta_numero",
        "tipo_comprobante",
        "concepto",
        "fecha_emision",
        "cliente_tipo_documento",
        "cliente_numero_documento",
        "cliente_razon_social",
        "cliente_condicion_iva",
        "cliente_domicilio",
        "fecha_servicio_desde",
        "fecha_servicio_hasta",
        "fecha_vto_pago",
        "observaciones",
        "asociado_tipo_comprobante",
        "asociado_punto_venta",
        "asociado_numero",
        "asociado_fecha",
        "asociado_cuit",
    ]
    TIPO_DOCUMENTO_MAP = {
        "CUIT": 80,
        "80": 80,
        "CUIL": 86,
        "86": 86,
        "DNI": 96,
        "96": 96,
        "LE": 89,
        "89": 89,
        "LC": 90,
        "90": 90,
        "PASAPORTE": 94,
        "94": 94,
        "CI": 99,
        "99": 99,
        "CONSUMIDOR FINAL": 99,
    }

    def __init__(self, db: AsyncSession):
        self.db = db
        self.facturacion_service = FacturacionService(db)

    async def generar_plantilla(self, empresa: Empresa) -> bytes:
        """Genera la plantilla fija de Excel para emisión masiva."""
        workbook = Workbook()
        instrucciones = workbook.active
        instrucciones.title = "Instrucciones"
        instrucciones["A1"] = "Plantilla de emisión masiva FactuFlow"
        instrucciones["A1"].font = Font(bold=True, size=14)
        instrucciones["A3"] = "1. Completá una fila por ítem."
        instrucciones["A4"] = (
            "2. Repetí los datos del comprobante en todas las filas que compartan el mismo comprobante_ref."
        )
        instrucciones["A5"] = (
            "3. Definí Productos/Servicios en pantalla o completá concepto con Producto/Servicio."
        )
        instrucciones["A6"] = (
            "4. La descripción facturada del ítem es independiente: completá item_descripcion o elegí una descripción fija en pantalla."
        )
        instrucciones["A7"] = (
            "5. El lote debe corresponder a una única empresa. Usá el CUIT activo en la columna empresa_cuit."
        )
        instrucciones["A8"] = (
            "6. Completá fecha_emision o elegí una fecha fija en la pantalla antes de validar."
        )
        instrucciones["A9"] = (
            "7. Para consumidor final de bajo importe podés dejar documento, nombre y domicilio vacíos."
        )
        instrucciones["A10"] = (
            "8. Si informás documento, tipos sugeridos: CUIT, DNI, CUIL, Pasaporte."
        )
        instrucciones["A11"] = (
            "9. Condición IVA sugerida: Responsable Inscripto, Monotributo, Exento, Consumidor Final."
        )

        hoja = workbook.create_sheet("Comprobantes")
        hoja.append(self.TEMPLATE_COLUMNS)
        for cell in hoja[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9EAF7")

        hoja.append(
            [
                "LOTE-001",
                empresa.cuit,
                "",
                6,
                "",
                "",
                "",
                "",
                "",
                "Consumidor Final",
                "",
                "",
                "",
                "",
                "SERV-001",
                "Servicio mensual",
                1,
                "unidad",
                1000,
                0,
                21,
                "Factura generada por lote",
            ]
        )
        hoja.append(
            [
                "LOTE-001",
                empresa.cuit,
                1,
                6,
                1,
                "",
                "",
                "",
                "",
                "Consumidor Final",
                "",
                "",
                "",
                "",
                "SERV-002",
                "Soporte adicional",
                2,
                "hora",
                500,
                0,
                21,
                "Factura generada por lote",
            ]
        )

        stream = BytesIO()
        workbook.save(stream)
        return stream.getvalue()

    async def validar_y_registrar_lote(
        self,
        file_bytes: bytes,
        filename: str,
        empresa: Empresa,
        usuario: Usuario,
        opciones_fechas: OpcionesFechasLote,
        opciones_concepto: OpcionesConceptoLote,
        opciones_descripcion_item: OpcionesDescripcionItemLote,
        opciones_punto_venta: OpcionesPuntoVentaLote | None = None,
        formato_version_id: int | None = None,
        perfil_carga_masiva_snapshot: dict[str, Any] | None = None,
    ) -> LoteComprobante:
        """Valida un archivo Excel y persiste el lote con su detalle."""
        if not file_bytes:
            raise LoteComprobanteError("El archivo está vacío")
        opciones_punto_venta = opciones_punto_venta or OpcionesPuntoVentaLote()
        self._validar_opciones_concepto(opciones_concepto)
        self._validar_opciones_descripcion_item(opciones_descripcion_item)
        self._validar_opciones_punto_venta(opciones_punto_venta)
        self._validar_opciones_fechas(
            opciones_fechas,
            requiere_fechas_servicio=opciones_concepto.concepto_modo != "productos",
        )

        file_hash = self._calcular_hash_lote(
            file_bytes,
            formato_version_id,
            opciones_fechas,
            opciones_concepto,
            opciones_descripcion_item,
            opciones_punto_venta,
        )
        await self._preparar_idempotencia(empresa.id, file_hash, solo_lectura=True)

        importacion = await self._leer_excel_para_lote(
            file_bytes=file_bytes,
            empresa=empresa,
            formato_version_id=formato_version_id,
        )
        filas_excel = [
            {campo: self._valor_no_finito_json(valor) for campo, valor in row.items()}
            for row in importacion["filas"]
        ]
        if len(filas_excel) > settings.batch_max_rows:
            raise LoteComprobanteError(
                f"El archivo supera el máximo permitido de {settings.batch_max_rows} filas"
            )
        self._validar_empresa_del_lote(filas_excel, empresa)
        self._validar_concepto_archivo_si_corresponde(importacion, opciones_concepto)
        self._validar_descripcion_item_archivo_si_corresponde(
            importacion, opciones_descripcion_item
        )
        filas_excel = [
            self._aplicar_opciones_concepto(row, opciones_concepto)
            for row in filas_excel
        ]
        filas_excel = [
            self._aplicar_opciones_descripcion_item(row, opciones_descripcion_item)
            for row in filas_excel
        ]
        filas_excel = [
            self._aplicar_opciones_fechas(row, opciones_fechas) for row in filas_excel
        ]

        puntos_venta = await self._obtener_puntos_venta(empresa.id)
        self._validar_punto_venta_fijo(opciones_punto_venta, puntos_venta)
        filas_excel = [
            self._aplicar_opciones_punto_venta(row, opciones_punto_venta)
            for row in filas_excel
        ]
        certificado = await self._obtener_certificado_activo(empresa.id)
        if certificado is None:
            raise LoteComprobanteError(
                "No hay un certificado activo para la empresa en el ambiente configurado"
            )
        habilitados_arca = None
        if settings.arca_env == "produccion":
            empresa_id, usuario_id = empresa.id, usuario.id
            cuit, certificado_id = empresa.cuit, certificado.id
            crt, key = certificado.archivo_crt, certificado.archivo_key
            try:
                await rollback_if_transaction_is_read_only(self.db)
            except DatabaseTransactionBoundaryError as exc:
                raise LoteComprobanteConflictoError(
                    "No se pudo iniciar la comprobación de puntos de venta."
                ) from exc
            habilitados_arca = await PuntosVentaArcaService.habilitados_para_lote(
                cuit, crt, key
            )
            empresa = await self.db.get(Empresa, empresa_id)
            usuario = await self.db.get(Usuario, usuario_id)
            if (
                not usuario
                or not usuario.activo
                or not await puede_operar_empresa(self.db, usuario, empresa_id)
            ):
                raise ElegibilidadReceError(
                    "Ya no tenés acceso al emisor seleccionado.", status_code=403
                )
            certificado = await self._obtener_certificado_activo(empresa_id)
            if (
                not empresa
                or empresa.cuit != cuit
                or not certificado
                or certificado.id != certificado_id
                or (certificado.archivo_crt, certificado.archivo_key) != (crt, key)
            ):
                raise LoteComprobanteConflictoError(
                    "Cambió el emisor o su certificado. Volvé a validar el archivo."
                )
            puntos_venta = await self._obtener_puntos_venta(empresa_id)
            self._validar_punto_venta_fijo(opciones_punto_venta, puntos_venta)
        # El reemplazo de un archivo fallido pertenece a la transacción del alta.
        await self._preparar_idempotencia(empresa.id, file_hash)
        logger.info(
            "Validando lote '%s' para empresa %s (%s) con %s filas",
            filename,
            empresa.id,
            empresa.cuit,
            len(filas_excel),
        )

        lote = LoteComprobante(
            nombre_archivo=filename,
            archivo_hash=file_hash,
            estado="cargado",
            modo_procesamiento="sincronico",
            procesamiento_async=False,
            total_filas=len(filas_excel),
            empresa_id=empresa.id,
            usuario_id=usuario.id,
            formato_importacion_id=importacion["formato_importacion_id"],
            formato_importacion_version_id=importacion[
                "formato_importacion_version_id"
            ],
            headers_detectados_json=importacion["headers_detectados"],
            mapeo_usado_json=importacion["mapeo_usado"],
            metadata_json={
                "empresa_cuit": empresa.cuit,
                "formato_importacion": importacion["formato_nombre"],
                "perfil_carga_masiva": perfil_carga_masiva_snapshot,
                "opciones_fechas": self._serializar_opciones_fechas(opciones_fechas),
                "opciones_concepto": self._serializar_opciones_concepto(
                    opciones_concepto
                ),
                "opciones_descripcion_item": (
                    self._serializar_opciones_descripcion_item(
                        opciones_descripcion_item
                    )
                ),
                "opciones_punto_venta": self._serializar_opciones_punto_venta(
                    opciones_punto_venta
                ),
            },
        )
        self.db.add(lote)
        await self.db.flush()

        grupos_por_ref: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
        for fila_excel, row in enumerate(filas_excel, start=2):
            comprobante_ref = str(row["comprobante_ref"]).strip()
            if not comprobante_ref:
                raise LoteComprobanteError(
                    "Todas las filas deben incluir comprobante_ref"
                )
            grupos_por_ref[comprobante_ref].append((fila_excel, row))

        if len(grupos_por_ref) > settings.batch_max_groups:
            raise LoteComprobanteError(
                f"El archivo supera el máximo permitido de {settings.batch_max_groups} comprobantes"
            )

        orden = 0
        elegibilidad = ElegibilidadReceService(self.db)
        observacion_punto = None
        for comprobante_ref, row_group in grupos_por_ref.items():
            group_result = self._validar_grupo(
                comprobante_ref=comprobante_ref,
                rows=row_group,
                empresa=empresa,
                puntos_venta=puntos_venta,
            )
            contexto_rece: ContextoElegibilidadRece | None = None
            if group_result["estado"] == "validado":
                punto_numero = int(group_result["punto_venta_numero"])
                punto = puntos_venta[punto_numero]
                try:
                    if (
                        habilitados_arca is not None
                        and punto_numero not in habilitados_arca
                    ):
                        observacion_punto = (
                            f"El punto de venta {punto_numero} no está habilitado "
                            "para emitir con CAE en ARCA. Revisá el punto elegido."
                        )
                        raise ElegibilidadReceError(observacion_punto)
                    contexto_rece = await elegibilidad.exigir_contexto_preautorizacion(
                        empresa_id=empresa.id,
                        punto_venta_id=punto.id,
                        ambiente=settings.arca_env,
                        tipo_comprobante=int(group_result["tipo_comprobante"]),
                    )
                except ElegibilidadReceError as exc:
                    group_result["estado"] = "con_error"
                    group_result["mensajes"] = [
                        exc.mensaje,
                        "No se creó un payload emitible para este comprobante.",
                    ]
                    group_result["payload"] = None
            orden += 1
            grupo = LoteComprobanteGrupo(
                lote_id=lote.id,
                empresa_id=empresa.id,
                comprobante_ref=comprobante_ref,
                orden=orden,
                estado=group_result["estado"],
                tipo_comprobante=group_result.get("tipo_comprobante"),
                punto_venta_numero=group_result.get("punto_venta_numero"),
                cliente_documento=group_result.get("cliente_documento"),
                cliente_razon_social=group_result.get("cliente_razon_social"),
                total_estimado=group_result.get("total_estimado", Decimal("0")),
                payload_json=group_result.get("payload"),
                mensajes_json=group_result["mensajes"],
                punto_venta_id=(
                    contexto_rece.punto_venta_id if contexto_rece else None
                ),
                ambiente=contexto_rece.ambiente if contexto_rece else None,
                punto_venta_elegibilidad_revision_id=(
                    contexto_rece.elegibilidad_revision_id if contexto_rece else None
                ),
                punto_venta_revision_fiscal=(
                    contexto_rece.punto_venta_revision_fiscal if contexto_rece else None
                ),
            )
            if group_result["estado"] == "validado" and group_result.get("payload"):
                aplicar_material_grupo_v2(
                    grupo,
                    material_grupo_v2(
                        payload=group_result["payload"],
                        punto_venta_numero=int(group_result["punto_venta_numero"]),
                        total=Decimal(str(group_result["total_estimado"])),
                        identidad=group_result["identidad_entrada"],
                    ),
                )
            self.db.add(grupo)
            await self.db.flush()

            for fila_excel, row in row_group:
                fila = LoteComprobanteFila(
                    lote_id=lote.id,
                    grupo_id=grupo.id,
                    fila_excel=fila_excel,
                    comprobante_ref=comprobante_ref,
                    estado=grupo.estado,
                    datos_json=row,
                    mensajes_json=group_result["mensajes"],
                )
                self.db.add(fila)

        await self.db.flush()
        duplicados_logicos = await self.obtener_confirmacion_duplicado_logico_grupos(
            lote_id=lote.id,
            empresa_id=empresa.id,
            estados={"validado"},
        )
        if duplicados_logicos["cantidad_duplicados_logicos"]:
            metadata = dict(lote.metadata_json or {})
            metadata["duplicados_logicos"] = {
                "cantidad": duplicados_logicos["cantidad_duplicados_logicos"],
                "confirmacion": duplicados_logicos["confirmacion_duplicado_logico"],
            }
            lote.metadata_json = metadata
            await self._agregar_advertencia_duplicado_logico(
                grupo_ids=duplicados_logicos["ids_grupos"],
                mensaje=duplicados_logicos["mensaje_confirmacion_duplicado_logico"],
            )
            await self.db.flush()
        await self._actualizar_estado_lote(lote)
        if observacion_punto and lote.estado == "con_errores":
            lote.mensaje_resumen = observacion_punto
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise LoteComprobanteError(
                "Ese archivo ya fue cargado previamente. Revisá el lote existente antes de volver a subirlo."
            ) from exc
        await self.db.refresh(lote)
        logger.info(
            "Lote %s validado: %s grupos, %s validos, %s con error",
            lote.id,
            lote.total_grupos,
            lote.grupos_validos,
            lote.grupos_con_error,
        )
        return lote

    def _calcular_hash_lote(
        self,
        file_bytes: bytes,
        formato_version_id: int | None,
        opciones_fechas: OpcionesFechasLote,
        opciones_concepto: OpcionesConceptoLote,
        opciones_descripcion_item: OpcionesDescripcionItemLote,
        opciones_punto_venta: OpcionesPuntoVentaLote,
    ) -> str:
        """Calcula idempotencia por archivo, formato y políticas operativas."""
        formato_key = str(formato_version_id or "plantilla_oficial").encode("utf-8")
        fechas_key = repr(
            sorted(self._serializar_opciones_fechas(opciones_fechas).items())
        ).encode("utf-8")
        concepto_key = repr(
            sorted(self._serializar_opciones_concepto(opciones_concepto).items())
        ).encode("utf-8")
        descripcion_key = repr(
            sorted(
                self._serializar_opciones_descripcion_item(
                    opciones_descripcion_item
                ).items()
            )
        ).encode("utf-8")
        punto_venta_key = repr(
            sorted(self._serializar_opciones_punto_venta(opciones_punto_venta).items())
        ).encode("utf-8")
        return hashlib.sha256(
            file_bytes
            + b":factuflow-format:"
            + formato_key
            + b":factuflow-dates:"
            + fechas_key
            + b":factuflow-concept:"
            + concepto_key
            + b":factuflow-item-description:"
            + descripcion_key
            + b":factuflow-point-of-sale:"
            + punto_venta_key
        ).hexdigest()

    def _validar_opciones_concepto(self, opciones: OpcionesConceptoLote) -> None:
        """Valida que el concepto fiscal haya sido elegido explícitamente."""
        if opciones.concepto_modo not in {"productos", "servicios", "archivo"}:
            raise LoteComprobanteError(
                "Debes indicar si el lote corresponde a productos, servicios o si el concepto sale del archivo."
            )

    def _validar_opciones_descripcion_item(
        self, opciones: OpcionesDescripcionItemLote
    ) -> None:
        """Valida que la descripción facturada haya sido elegida explícitamente."""
        if opciones.descripcion_item_modo not in {"archivo", "fija"}:
            raise LoteComprobanteError(
                "Debes indicar si la descripción facturada sale del archivo o se fija para todo el lote."
            )
        if (
            opciones.descripcion_item_modo == "fija"
            and not (opciones.descripcion_item_fija or "").strip()
        ):
            raise LoteComprobanteError(
                "Debes indicar la descripción facturada fija antes de validar el lote."
            )

    def _validar_opciones_punto_venta(self, opciones: OpcionesPuntoVentaLote) -> None:
        """Valida que la política de punto de venta sea explícita y consistente."""
        if opciones.punto_venta_modo not in {"archivo", "fijo"}:
            raise LoteComprobanteError(
                "Debes indicar si el punto de venta sale del archivo o se fija para todo el lote."
            )
        if opciones.punto_venta_modo == "fijo" and not opciones.punto_venta_numero:
            raise LoteComprobanteError(
                "Debes indicar el punto de venta fijo antes de validar el lote."
            )

    def _validar_punto_venta_fijo(
        self,
        opciones: OpcionesPuntoVentaLote,
        puntos_venta: dict[int, PuntoVenta],
    ) -> None:
        """Verifica que el punto de venta fijo esté habilitado para FactuFlow."""
        if opciones.punto_venta_modo != "fijo":
            return
        if opciones.punto_venta_numero not in puntos_venta:
            raise LoteComprobanteError(
                "El punto de venta elegido no está habilitado para usar en FactuFlow. "
                "Primero completá Puntos de venta para este emisor."
            )

    def _validar_opciones_fechas(
        self, opciones: OpcionesFechasLote, requiere_fechas_servicio: bool
    ) -> None:
        """Valida que la política de fechas haya sido elegida explícitamente."""
        modos_validos = {"archivo", "fija"}
        if opciones.fecha_emision_modo not in modos_validos:
            raise LoteComprobanteError(
                "Debes indicar si la fecha de emisión sale del archivo o se fija manualmente."
            )
        if opciones.fecha_emision_modo == "fija" and not opciones.fecha_emision_fija:
            raise LoteComprobanteError(
                "Debes indicar la fecha de emisión fija antes de validar el lote."
            )

        if not requiere_fechas_servicio:
            return

        for nombre, modo, valor in [
            (
                "fecha desde del servicio",
                opciones.fecha_servicio_desde_modo,
                opciones.fecha_servicio_desde_fija,
            ),
            (
                "fecha hasta del servicio",
                opciones.fecha_servicio_hasta_modo,
                opciones.fecha_servicio_hasta_fija,
            ),
            (
                "vencimiento de pago",
                opciones.fecha_vto_pago_modo,
                opciones.fecha_vto_pago_fija,
            ),
        ]:
            if modo not in modos_validos:
                raise LoteComprobanteError(
                    f"Debes indicar si la {nombre} sale del archivo o se fija manualmente."
                )
            if modo == "fija" and not valor:
                raise LoteComprobanteError(
                    f"Debes indicar la {nombre} fija antes de validar el lote."
                )

    def _serializar_opciones_concepto(
        self, opciones: OpcionesConceptoLote
    ) -> dict[str, str]:
        """Convierte la política de concepto a un JSON persistible."""
        return {"concepto_modo": opciones.concepto_modo}

    def _serializar_opciones_descripcion_item(
        self, opciones: OpcionesDescripcionItemLote
    ) -> dict[str, str | None]:
        """Convierte la política de descripción de ítem a JSON persistible."""
        return {
            "descripcion_item_modo": opciones.descripcion_item_modo,
            "descripcion_item_fija": (
                opciones.descripcion_item_fija.strip()
                if opciones.descripcion_item_fija
                else None
            ),
        }

    def _serializar_opciones_punto_venta(
        self, opciones: OpcionesPuntoVentaLote
    ) -> dict[str, str | int | None]:
        """Convierte la política de punto de venta a JSON persistible."""
        return {
            "punto_venta_modo": opciones.punto_venta_modo,
            "punto_venta_numero": opciones.punto_venta_numero,
        }

    def _serializar_opciones_fechas(
        self, opciones: OpcionesFechasLote
    ) -> dict[str, str | None]:
        """Convierte la política de fechas a un JSON persistible."""
        return {
            "fecha_emision_modo": opciones.fecha_emision_modo,
            "fecha_emision_fija": (
                opciones.fecha_emision_fija.isoformat()
                if opciones.fecha_emision_fija
                else None
            ),
            "fecha_servicio_desde_modo": opciones.fecha_servicio_desde_modo,
            "fecha_servicio_desde_fija": (
                opciones.fecha_servicio_desde_fija.isoformat()
                if opciones.fecha_servicio_desde_fija
                else None
            ),
            "fecha_servicio_hasta_modo": opciones.fecha_servicio_hasta_modo,
            "fecha_servicio_hasta_fija": (
                opciones.fecha_servicio_hasta_fija.isoformat()
                if opciones.fecha_servicio_hasta_fija
                else None
            ),
            "fecha_vto_pago_modo": opciones.fecha_vto_pago_modo,
            "fecha_vto_pago_fija": (
                opciones.fecha_vto_pago_fija.isoformat()
                if opciones.fecha_vto_pago_fija
                else None
            ),
        }

    def _validar_concepto_archivo_si_corresponde(
        self,
        importacion: dict[str, Any],
        opciones: OpcionesConceptoLote,
    ) -> None:
        """Verifica que el Excel tenga columna de concepto cuando se la elige."""
        if opciones.concepto_modo != "archivo":
            return

        concepto = importacion["mapeo_usado"].get("campos", {}).get("concepto")
        if not concepto or concepto.get("origen") not in {"header", "columna"}:
            raise LoteComprobanteError(
                "Elegiste 'Definido por el archivo', pero el Excel no tiene una columna de concepto fiscal. Agrega una columna con Producto o Servicio en todas las filas, o elegí Productos/Servicios para todo el lote."
            )
        if concepto.get("encontrado") is False:
            raise LoteComprobanteError(
                "La columna de concepto fiscal no fue encontrada en el archivo. Debe indicar Producto o Servicio en todas las filas."
            )

    def _aplicar_opciones_concepto(
        self, row: dict[str, Any], opciones: OpcionesConceptoLote
    ) -> dict[str, Any]:
        """Completa el concepto fiscal según la elección del usuario."""
        updated = dict(row)
        if opciones.concepto_modo == "productos":
            updated["concepto"] = 1
        elif opciones.concepto_modo == "servicios":
            updated["concepto"] = 2
        else:
            updated["concepto"] = self._resolver_concepto_archivo(
                updated.get("concepto")
            )
        return updated

    def _validar_descripcion_item_archivo_si_corresponde(
        self,
        importacion: dict[str, Any],
        opciones: OpcionesDescripcionItemLote,
    ) -> None:
        """Verifica que el Excel tenga descripción de ítem si se eligió archivo."""
        if opciones.descripcion_item_modo != "archivo":
            return

        descripcion = (
            importacion["mapeo_usado"].get("campos", {}).get("item_descripcion")
        )
        if not descripcion or descripcion.get("origen") not in {"header", "columna"}:
            raise LoteComprobanteError(
                "Elegiste que la descripción facturada salga del archivo, pero el Excel no tiene una columna de descripción del ítem. Agregá una columna de descripción o elegí una descripción fija para todo el lote."
            )
        if descripcion.get("encontrado") is False:
            raise LoteComprobanteError(
                "La columna de descripción facturada no fue encontrada en el archivo. Debe tener valor en todas las filas o debes elegir una descripción fija."
            )

    def _aplicar_opciones_descripcion_item(
        self,
        row: dict[str, Any],
        opciones: OpcionesDescripcionItemLote,
    ) -> dict[str, Any]:
        """Completa la descripción facturada según la elección del usuario."""
        updated = dict(row)
        if opciones.descripcion_item_modo == "fija":
            updated["item_descripcion"] = (opciones.descripcion_item_fija or "").strip()
        return updated

    def _aplicar_opciones_punto_venta(
        self,
        row: dict[str, Any],
        opciones: OpcionesPuntoVentaLote,
    ) -> dict[str, Any]:
        """Completa el punto de venta según la elección del usuario."""
        updated = dict(row)
        if opciones.punto_venta_modo == "fijo":
            updated["punto_venta_numero"] = opciones.punto_venta_numero
        return updated

    def _resolver_concepto_archivo(self, value: Any) -> int | str:
        """Convierte Producto/Servicio del archivo al código ARCA."""
        normalized = self._normalizar_texto(value)
        if normalized in {"producto", "productos"}:
            return 1
        if normalized in {"servicio", "servicios"}:
            return 2
        return value or ""

    def _normalizar_texto(self, value: Any) -> str:
        """Normaliza texto de Excel para comparar etiquetas fiscales."""
        text = str(value or "").strip().lower()
        decomposed = unicodedata.normalize("NFKD", text)
        return decomposed.encode("ascii", "ignore").decode("ascii")

    def _aplicar_opciones_fechas(
        self, row: dict[str, Any], opciones: OpcionesFechasLote
    ) -> dict[str, Any]:
        """Completa las fechas fiscales del comprobante según la elección del usuario."""
        updated = dict(row)
        fuente_archivo = updated.get("fecha_emision") or updated.get("fecha_origen")
        updated["fecha_emision"] = self._resolver_fecha_lote(
            modo=opciones.fecha_emision_modo,
            fecha_fija=opciones.fecha_emision_fija,
            valor_archivo=fuente_archivo,
        )
        updated["fecha_servicio_desde"] = self._resolver_fecha_lote(
            modo=opciones.fecha_servicio_desde_modo,
            fecha_fija=opciones.fecha_servicio_desde_fija,
            valor_archivo=updated.get("fecha_servicio_desde")
            or updated.get("fecha_origen"),
        )
        updated["fecha_servicio_hasta"] = self._resolver_fecha_lote(
            modo=opciones.fecha_servicio_hasta_modo,
            fecha_fija=opciones.fecha_servicio_hasta_fija,
            valor_archivo=updated.get("fecha_servicio_hasta")
            or updated.get("fecha_origen"),
        )
        updated["fecha_vto_pago"] = self._resolver_fecha_lote(
            modo=opciones.fecha_vto_pago_modo,
            fecha_fija=opciones.fecha_vto_pago_fija,
            valor_archivo=updated.get("fecha_vto_pago") or updated.get("fecha_origen"),
        )
        return updated

    def _resolver_fecha_lote(
        self, modo: str, fecha_fija: date | None, valor_archivo: Any
    ) -> str:
        """Resuelve una fecha de lote y la deja en formato ISO o vacía."""
        if not modo:
            return ""
        if modo == "fija":
            return fecha_fija.isoformat() if fecha_fija else ""
        fecha = self._parse_date(valor_archivo)
        return fecha.isoformat() if fecha else ""

    async def encolar_lote(
        self,
        lote_id: int,
        empresa_id: int,
        operacion_id: int | None = None,
        confirmacion_duplicado_logico: bool = False,
        material_rece: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> LoteComprobante:
        """Deja un lote validado en cola persistente para el worker."""
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        if lote.estado == "procesando":
            return lote
        if lote.estado in self.ESTADOS_TERMINALES:
            return lote
        if lote.grupos_validos == 0:
            raise LoteComprobanteError(
                "El lote no tiene comprobantes válidos para emitir"
            )

        lote.estado = "en_cola"
        lote.procesamiento_async = True
        lote.modo_procesamiento = "background"
        lote.mensaje_resumen = (
            "El lote quedó en cola para procesamiento en segundo plano."
        )
        if operacion_id is not None:
            if not material_rece or not material_rece.get("grupos"):
                raise LoteComprobanteError(
                    "El lote no tiene material RECE durable para el worker."
                )
            metadata = dict(lote.metadata_json or {})
            metadata["operacion_idempotente_id"] = operacion_id
            metadata["confirmacion_duplicado_logico"] = confirmacion_duplicado_logico
            metadata["pf19b_rece_material"] = material_rece
            lote.metadata_json = metadata
        if commit:
            await self.db.commit()
            await self.db.refresh(lote)
        else:
            await self.db.flush()
        return lote

    async def bloquear_lote_procesando_stale(
        self,
        lote_id: int,
        empresa_id: int,
        *,
        motivo: str | None = None,
        commit: bool = True,
    ) -> LoteComprobante:
        """Bloquea un lote vencido para evitar reemisión fiscal automática."""
        stale_before = datetime.utcnow() - timedelta(
            minutes=settings.batch_processing_stale_minutes
        )
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        if lote.estado != "procesando" or lote.updated_at >= stale_before:
            return lote
        ownership_inicial = await self._lote_tiene_guarda_rece_activa(lote)
        if ownership_inicial == "guarda_activa":
            await self.db.rollback()
            return await self.obtener_lote_resumen(lote_id, empresa_id)
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        clasificacion_stale = await self._clasificar_grupos_validos_stale(lote)
        ids_intactos_preflight = {
            int(grupo.id) for grupo in clasificacion_stale.intactos
        }
        preflight_ok = False
        preflight_checks: list[dict[str, Any]] = []
        preflight_error: str | None = None
        if (
            ownership_inicial == "reclamada"
            and clasificacion_stale.total_validos
            and not clasificacion_stale.con_evidencia_fiscal
            and not await self._lote_tiene_intentos_fiscales_inciertos(lote.id)
            and await self._lote_tiene_evidencia_fiscal_local_coherente(lote.id)
        ):
            (
                preflight_ok,
                preflight_checks,
                preflight_error,
            ) = await self._preflight_reanudar_grupos_intactos_stale(
                lote,
                clasificacion_stale.intactos,
            )

        ownership_final = await self._lote_tiene_guarda_rece_activa(
            lote,
            retener_locks=True,
        )
        if ownership_final == "guarda_activa":
            await self.db.rollback()
            return await self.obtener_lote_resumen(lote_id, empresa_id)
        ownership_valido = ownership_final == "reclamada"
        if not ownership_valido:
            preflight_ok = False
            preflight_error = "operacion_o_snapshot_rece_legacy"
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        grupos_reconciliados = await self._reconciliar_grupos_autorizados_existentes(
            lote_id
        )
        lote.estado = "cargado"
        await self.db.flush()
        await self._actualizar_estado_lote(lote)
        if (
            lote.estado
            in {
                "completado",
                "cerrado_reconciliado",
                "cerrado_con_descartes",
            }
            and not await self._lote_tiene_intentos_fiscales_inciertos(lote.id)
            and await self._lote_tiene_evidencia_fiscal_local_coherente(lote.id)
        ):
            if lote.finished_at is None:
                lote.finished_at = datetime.utcnow()
            motivo_cierre = (
                (
                    "El worker vinculó comprobantes locales ya autorizados "
                    "sin solicitar nuevos CAE."
                )
                if grupos_reconciliados
                else (
                    "El worker cerró un lote stale con comprobantes locales "
                    "ya autorizados sin solicitar nuevos CAE."
                )
            )
            self._registrar_evento_lote(
                lote_id=lote.id,
                accion="reconciliacion_local_stale",
                usuario_id=None,
                motivo=motivo_cierre,
                metadata_json={
                    "grupos_reconciliados": grupos_reconciliados,
                    "estado_final": lote.estado,
                },
            )
            operacion_id = (lote.metadata_json or {}).get("operacion_idempotente_id")
            if ownership_valido and operacion_id is not None:
                await self._guardar_respuesta_operacion_background(lote, operacion_id)
            if commit:
                await self.db.commit()
                await self.db.refresh(lote)
            else:
                await self.db.flush()
            return lote

        clasificacion_actual = await self._clasificar_grupos_validos_stale(lote)
        if {
            int(grupo.id) for grupo in clasificacion_actual.intactos
        } != ids_intactos_preflight:
            preflight_ok = False
            preflight_error = "membresia_stale_cambio_durante_preflight"
        clasificacion_stale = clasificacion_actual
        if preflight_ok and ownership_valido:
            await self._actualizar_contadores_lote(lote)
            lote.estado = "en_cola"
            lote.finished_at = None
            lote.procesamiento_async = True
            lote.modo_procesamiento = "background"
            lote.mensaje_resumen = (
                "El lote se recuperó de una interrupción sin evidencia fiscal "
                "en los comprobantes pendientes, verificó una numeración segura "
                "contra ARCA y quedó en cola para continuar."
            )
            metadata = dict(lote.metadata_json or {})
            metadata["recuperacion_stale_intacta"] = {
                "motivo": "pendientes_sin_intento_fiscal_y_numeracion_segura",
                "stale_minutes": settings.batch_processing_stale_minutes,
                "requeued_at": datetime.utcnow().isoformat(),
                "grupos_reconciliados_localmente": grupos_reconciliados,
                "grupos_intactos": len(clasificacion_stale.intactos),
                "preflight_arca": preflight_checks,
            }
            lote.metadata_json = metadata
            self._registrar_evento_lote(
                lote_id=lote.id,
                accion="reanudacion_segura_stale",
                usuario_id=None,
                motivo=(
                    "El worker verificó que los comprobantes pendientes no "
                    "tenían intento fiscal ni numeración asignada y reencoló "
                    "el lote tras diagnosticar una numeración segura contra "
                    "ARCA, incluso con historia externa legítima."
                ),
                metadata_json={
                    "estado_anterior": "procesando",
                    "estado_nuevo": "en_cola",
                    "stale_minutes": settings.batch_processing_stale_minutes,
                    "grupos_reconciliados_localmente": grupos_reconciliados,
                    "grupos_intactos": len(clasificacion_stale.intactos),
                    "preflight_arca": preflight_checks,
                },
            )
            operacion_id = metadata.get("operacion_idempotente_id")
            if operacion_id is not None:
                await self._guardar_respuesta_operacion_background(lote, operacion_id)
            if commit:
                await self.db.commit()
                await self.db.refresh(lote)
            else:
                await self.db.flush()
            return lote

        operacion_id_reconciliacion = (lote.metadata_json or {}).get(
            "operacion_idempotente_id"
        )
        if ownership_valido:
            if not isinstance(operacion_id_reconciliacion, int) or isinstance(
                operacion_id_reconciliacion,
                bool,
            ):
                await self.db.rollback()
                raise LoteComprobanteConflictoError(
                    "El lote perdió la operación propietaria antes de reconciliarse."
                )
            operacion_inmovilizada = await self.db.execute(
                update(OperacionIdempotente)
                .where(
                    OperacionIdempotente.id == operacion_id_reconciliacion,
                    OperacionIdempotente.empresa_id == empresa_id,
                    OperacionIdempotente.lote_id == lote_id,
                    OperacionIdempotente.tipo_operacion.in_(
                        {"procesar_lote", "reintentar_fallidos_lote"}
                    ),
                    OperacionIdempotente.estado == "en_proceso",
                )
                .values(estado="requiere_reconciliacion")
            )
            if operacion_inmovilizada.rowcount != 1:
                await self.db.rollback()
                raise LoteComprobanteConflictoError(
                    "La operación cambió antes de inmovilizar el lote stale."
                )

        grupos_a_reconciliar = list(clasificacion_stale.con_evidencia_fiscal)
        if preflight_error is not None:
            grupos_a_reconciliar.extend(clasificacion_stale.intactos)
        grupos_marcados_reconciliacion = (
            await self._marcar_grupos_validos_stale_para_reconciliacion(
                lote,
                grupos=grupos_a_reconciliar,
            )
        )
        await self._actualizar_contadores_lote(lote)
        lote.estado = "requiere_reconciliacion"
        lote.finished_at = datetime.utcnow()
        lote.mensaje_resumen = (
            "El procesamiento quedó detenido y no se pudo demostrar una "
            "reanudación automática segura. No reintentes este lote: primero "
            "hay que reconciliar contra ARCA para confirmar qué comprobantes "
            "fueron autorizados."
        )
        metadata = dict(lote.metadata_json or {})
        metadata["bloqueo_operativo"] = {
            "motivo": "procesamiento_stale_requiere_reconciliacion",
            "stale_minutes": settings.batch_processing_stale_minutes,
            "blocked_at": lote.finished_at.isoformat(),
            "grupos_intactos_preservados": len(clasificacion_stale.intactos),
            "grupos_con_evidencia_fiscal": len(
                clasificacion_stale.con_evidencia_fiscal
            ),
            "preflight_error": preflight_error,
        }
        lote.metadata_json = metadata
        self._registrar_evento_lote(
            lote_id=lote.id,
            accion="bloqueo_operativo_no_reemitir",
            usuario_id=None,
            motivo=motivo
            or (
                "El worker detectó un lote procesando vencido y lo bloqueó para "
                "reconciliación antes de cualquier nuevo CAE."
            ),
            metadata_json={
                "estado_anterior": "procesando",
                "estado_nuevo": "requiere_reconciliacion",
                "stale_minutes": settings.batch_processing_stale_minutes,
                "grupos_reconciliados_localmente": grupos_reconciliados,
                "grupos_marcados_reconciliacion": grupos_marcados_reconciliacion,
                "grupos_intactos_preservados": len(clasificacion_stale.intactos),
                "grupos_con_evidencia_fiscal": len(
                    clasificacion_stale.con_evidencia_fiscal
                ),
                "preflight_arca": preflight_checks,
                "preflight_error": preflight_error,
            },
        )
        operacion_id = metadata.get("operacion_idempotente_id")
        if ownership_valido and operacion_id is not None:
            await self._guardar_respuesta_operacion_background(lote, operacion_id)
        if commit:
            await self.db.commit()
            await self.db.refresh(lote)
        else:
            await self.db.flush()
        return lote

    async def _lote_tiene_guarda_rece_activa(
        self,
        lote: LoteComprobante,
        *,
        retener_locks: bool = False,
    ) -> Literal["reclamada", "guarda_activa", "legacy_invalida"]:
        """Reclama la operación stale y detecta cualquier guarda activa."""
        lote_id = int(lote.id)
        empresa_id = int(lote.empresa_id)
        operacion_id = (lote.metadata_json or {}).get("operacion_idempotente_id")
        await self.db.rollback()
        operacion = None
        intentos: list[IntentoEmisionFiscal] = []
        guardas: list[PuntoVentaGuardaEmisionRece] = []
        if isinstance(operacion_id, int):
            operacion = (
                await self.db.execute(
                    select(OperacionIdempotente)
                    .where(
                        OperacionIdempotente.id == operacion_id,
                        OperacionIdempotente.empresa_id == empresa_id,
                        OperacionIdempotente.lote_id == lote_id,
                        OperacionIdempotente.tipo_operacion.in_(
                            {"procesar_lote", "reintentar_fallidos_lote"}
                        ),
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            intentos = list(
                (
                    await self.db.execute(
                        select(IntentoEmisionFiscal)
                        .where(IntentoEmisionFiscal.operacion_id == operacion_id)
                        .order_by(IntentoEmisionFiscal.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                )
                .scalars()
                .all()
            )
            guardas = list(
                (
                    await self.db.execute(
                        select(PuntoVentaGuardaEmisionRece)
                        .where(PuntoVentaGuardaEmisionRece.operacion_id == operacion_id)
                        .order_by(PuntoVentaGuardaEmisionRece.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                )
                .scalars()
                .all()
            )
        lote_actual = (
            await self.db.execute(
                select(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        stale_before = datetime.utcnow() - timedelta(
            minutes=settings.batch_processing_stale_minutes
        )
        metadata_actual = lote_actual.metadata_json if lote_actual is not None else None
        material_rece = (
            metadata_actual.get("pf19b_rece_material")
            if isinstance(metadata_actual, dict)
            else None
        )
        ids_guardas_referenciadas = {
            int(intento.guarda_rece_id)
            for intento in intentos
            if intento.guarda_rece_id is not None
        }
        grafo_guardas_coherente = (
            not any(intento.guarda_rece_id is None for intento in intentos)
            and {int(guarda.id) for guarda in guardas} == ids_guardas_referenciadas
        )
        ownership_valido = (
            isinstance(operacion_id, int)
            and operacion is not None
            and isinstance(metadata_actual, dict)
            and metadata_actual.get("operacion_idempotente_id") == operacion_id
            and isinstance(material_rece, dict)
            and grafo_guardas_coherente
            and IdempotenciaFiscalService.operacion_conserva_ownership_pre_arca(
                operacion,
                respuesta_es_sql_null=False,
                lote_background=True,
                material_rece=material_rece,
            )
            and lote_actual is not None
            and lote_actual.estado == "procesando"
            and lote_actual.updated_at < stale_before
        )
        lote_no_reclamable = (
            lote_actual is None
            or lote_actual.estado != "procesando"
            or lote_actual.updated_at >= stale_before
        )
        if lote_no_reclamable:
            estado = "guarda_activa"
        elif any(guarda.fase in FASES_GUARDA_RECE_ACTIVAS for guarda in guardas):
            estado = "guarda_activa"
        elif ownership_valido:
            estado = "reclamada"
        else:
            estado = "legacy_invalida"
        if estado == "guarda_activa" or not retener_locks:
            await self.db.commit()
        return estado

    async def listar_lotes(
        self, empresa_id: int, limit: int = 20
    ) -> list[LoteComprobante]:
        """Lista lotes recientes de una empresa."""
        result = await self.db.execute(
            select(LoteComprobante)
            .where(LoteComprobante.empresa_id == empresa_id)
            .order_by(LoteComprobante.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def calcular_material_idempotente_grupos(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        estados: set[str] | None = None,
        grupo_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Calcula una huella estable de payload, membresía y snapshot RECE."""
        stmt = (
            select(
                LoteComprobanteGrupo.id,
                LoteComprobanteGrupo.empresa_id,
                LoteComprobanteGrupo.punto_venta_id,
                LoteComprobanteGrupo.punto_venta_numero,
                LoteComprobanteGrupo.ambiente,
                LoteComprobanteGrupo.punto_venta_elegibilidad_revision_id,
                LoteComprobanteGrupo.punto_venta_revision_fiscal,
                LoteComprobanteGrupo.tipo_comprobante,
                LoteComprobanteGrupo.payload_json,
            )
            .join(LoteComprobante, LoteComprobante.id == LoteComprobanteGrupo.lote_id)
            .where(
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobante.empresa_id == empresa_id,
                LoteComprobanteGrupo.empresa_id == empresa_id,
            )
            .order_by(LoteComprobanteGrupo.id)
        )
        if estados is not None:
            stmt = stmt.where(LoteComprobanteGrupo.estado.in_(estados))
        if grupo_ids:
            stmt = stmt.where(LoteComprobanteGrupo.id.in_(grupo_ids))

        rows = (await self.db.execute(stmt)).all()
        if grupo_ids and {int(row.id) for row in rows} != set(grupo_ids):
            raise LoteComprobanteError(
                "La selección de comprobantes cambió antes de confirmar la acción"
            )
        grupos = [
            {
                "grupo_id": int(row.id),
                "empresa_id": int(row.empresa_id),
                "punto_venta_id": row.punto_venta_id,
                "punto_venta_numero": row.punto_venta_numero,
                "ambiente": row.ambiente,
                "elegibilidad_revision_id": (row.punto_venta_elegibilidad_revision_id),
                "punto_venta_revision_fiscal": row.punto_venta_revision_fiscal,
                "tipo_comprobante": row.tipo_comprobante,
                "payload_hash": hashlib.sha256(
                    json.dumps(
                        row.payload_json or {},
                        sort_keys=True,
                        separators=(",", ":"),
                        default=str,
                    ).encode("utf-8")
                ).hexdigest(),
            }
            for row in rows
        ]
        return self.material_de_grupos(grupos)

    @staticmethod
    def material_de_grupos(grupos):
        encoded = json.dumps(
            grupos,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return {
            "grupo_ids": [grupo["grupo_id"] for grupo in grupos],
            "grupos_hash": hashlib.sha256(encoded).hexdigest(),
            "grupos": grupos,
        }

    async def obtener_lote(self, lote_id: int, empresa_id: int) -> LoteComprobante:
        """Obtiene un lote con grupos y filas."""
        result = await self.db.execute(
            select(LoteComprobante)
            .options(
                selectinload(LoteComprobante.grupos),
                selectinload(LoteComprobante.filas),
            )
            .where(
                LoteComprobante.id == lote_id,
                LoteComprobante.empresa_id == empresa_id,
            )
        )
        lote = result.scalar_one_or_none()
        if lote is None:
            raise LoteComprobanteError("No se encontró el lote solicitado")
        return lote

    async def obtener_seguimiento_lote(
        self,
        lote_id: int,
        empresa_id: int,
    ) -> LoteComprobanteSeguimientoResponse:
        """Proyecta el estado mínimo de un lote aislado por emisor."""
        result = await self.db.execute(
            select(
                LoteComprobante.id,
                LoteComprobante.estado,
                LoteComprobante.modo_procesamiento,
                LoteComprobante.procesamiento_async,
                LoteComprobante.total_filas,
                LoteComprobante.total_grupos,
                LoteComprobante.grupos_validos,
                LoteComprobante.grupos_con_error,
                LoteComprobante.grupos_emitidos,
                LoteComprobante.grupos_fallidos,
                LoteComprobante.grupos_reconciliados_externos,
                LoteComprobante.grupos_descartados,
                LoteComprobante.mensaje_resumen,
                LoteComprobante.started_at,
                LoteComprobante.finished_at,
                LoteComprobante.updated_at,
            ).where(
                LoteComprobante.id == lote_id,
                LoteComprobante.empresa_id == empresa_id,
            )
        )
        seguimiento = result.mappings().one_or_none()
        if seguimiento is None:
            raise LoteComprobanteError("No se encontró el lote solicitado")
        respuesta = LoteComprobanteSeguimientoResponse.model_validate(dict(seguimiento))
        respuesta.operacion_progreso = await self.obtener_progreso_operacion(
            lote_id, empresa_id
        )
        return respuesta

    async def obtener_progreso_operacion(self, lote_id: int, empresa_id: int):
        metadata = await self.db.scalar(
            select(LoteComprobante.metadata_json).where(
                LoteComprobante.id == lote_id, LoteComprobante.empresa_id == empresa_id
            )
        )
        if not isinstance(metadata, dict) or not metadata.get("reintento_background"):
            return None
        operacion_id = metadata.get("operacion_idempotente_id")
        material = metadata.get("pf19b_rece_material")
        if not isinstance(operacion_id, int) or not isinstance(material, dict):
            return None
        ids = material.get("grupo_ids", [])
        conteos = dict(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo.estado, func.count())
                    .where(
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.empresa_id == empresa_id,
                        LoteComprobanteGrupo.id.in_(ids),
                    )
                    .group_by(LoteComprobanteGrupo.estado)
                )
            ).all()
        )
        return LoteOperacionProgreso(
            operacion_id=operacion_id,
            seleccionados=len(ids),
            autorizados=conteos.get("autorizado", 0),
            fallidos=conteos.get("fallido", 0),
            pendientes=conteos.get("validado", 0),
            inciertos=conteos.get("requiere_reconciliacion", 0)
            + conteos.get("reintentando", 0),
        )

    async def encolar_reintento(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int,
        material_rece: dict,
        contextos_rece: list,
        confirmacion_duplicado_logico: bool,
        operacion_remanente_id: int | None = None,
        reservar_remanente: ReservaRemanente | None = None,
    ):
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        owner = (lote.metadata_json or {}).get("operacion_idempotente_id")
        await self._reclamar_grupo_para_reintento(
            lote_id=lote_id,
            empresa_id=empresa_id,
            grupo_id=material_rece["grupo_ids"][0],
            operacion_id=operacion_id,
            owner_metadata_esperado=operacion_remanente_id or owner,
            operacion_remanente_id=operacion_remanente_id,
            reservar_remanente=reservar_remanente,
            contextos_esperados=contextos_rece,
            material_rece_confirmado=material_rece,
            confirmacion_duplicado_logico=confirmacion_duplicado_logico,
            encolar=True,
        )
        return await self.obtener_lote_resumen(lote_id, empresa_id)

    async def obtener_lote_resumen(
        self, lote_id: int, empresa_id: int
    ) -> LoteComprobante:
        """Obtiene un lote sin cargar relaciones pesadas."""
        result = await self.db.execute(
            select(LoteComprobante).where(
                LoteComprobante.id == lote_id,
                LoteComprobante.empresa_id == empresa_id,
            )
        )
        lote = result.scalar_one_or_none()
        if lote is None:
            raise LoteComprobanteError("No se encontró el lote solicitado")
        return lote

    async def obtener_grupos_lote_paginados(
        self,
        lote_id: int,
        empresa_id: int,
        page: int,
        per_page: int,
        estado: str | None = None,
    ) -> tuple[list[LoteComprobanteGrupo], int]:
        """Obtiene una página de grupos del lote validando el emisor activo."""
        await self.obtener_lote_resumen(lote_id, empresa_id)
        filtros = [LoteComprobanteGrupo.lote_id == lote_id]
        if estado:
            filtros.append(LoteComprobanteGrupo.estado == estado)

        total_result = await self.db.execute(
            select(func.count()).select_from(LoteComprobanteGrupo).where(*filtros)
        )
        total = int(total_result.scalar_one() or 0)
        offset = max(page - 1, 0) * per_page
        grupos_result = await self.db.execute(
            select(LoteComprobanteGrupo)
            .options(selectinload(LoteComprobanteGrupo.filas))
            .where(*filtros)
            .order_by(LoteComprobanteGrupo.orden, LoteComprobanteGrupo.id)
            .offset(offset)
            .limit(per_page)
        )
        return list(grupos_result.scalars().all()), total

    async def bloqueo_emision_lote(self, lote: LoteComprobante) -> str | None:
        """Lee la serie ocupada sin resolver intentos, tomar números ni modificar el lote."""
        if lote.estado != "validado" or not lote.grupos_validos:
            return None
        grupo = LoteComprobanteGrupo
        intento = IntentoEmisionFiscal
        pendiente = await self.db.scalar(
            select(grupo.punto_venta_numero)
            .join(
                intento,
                (intento.empresa_id == grupo.empresa_id)
                & (intento.punto_venta_id == grupo.punto_venta_id)
                & (intento.tipo_comprobante == grupo.tipo_comprobante),
            )
            .where(
                grupo.empresa_id == lote.empresa_id,
                grupo.lote_id == lote.id,
                grupo.estado == "validado",
                intento.estado.in_(
                    IdempotenciaFiscalService.ESTADOS_INTENTO_BLOQUEANTES
                ),
            )
            .order_by(grupo.orden)
            .limit(1)
        )
        if pendiente is None:
            return None
        return (
            f"Hay una emisión en curso o pendiente de verificación en el punto de venta {pendiente}. "
            "Revisá la emisión anterior antes de continuar."
        )

    async def obtener_resumen_operativo_lote(
        self, lote_id: int, empresa_id: int
    ) -> dict[str, Any]:
        """Calcula metadatos completos del lote sin traer todas sus filas."""
        await self.obtener_lote_resumen(lote_id, empresa_id)
        result = await self.db.execute(
            select(
                LoteComprobanteGrupo.payload_json,
                LoteComprobanteGrupo.punto_venta_numero,
                LoteComprobanteGrupo.total_estimado,
            ).where(
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobanteGrupo.estado == "validado",
            )
        )
        filas = list(result.all())
        material_validos = await self.calcular_material_idempotente_grupos(
            lote_id=lote_id,
            empresa_id=empresa_id,
            estados={"validado"},
        )
        fechas, puntos_venta, token = self._crear_token_confirmacion_desde_payloads(
            [(payload, punto) for payload, punto, _ in filas],
            snapshot_digest=material_validos["grupos_hash"],
        )
        fallidos_result = await self.db.execute(
            select(
                LoteComprobanteGrupo.payload_json,
                LoteComprobanteGrupo.punto_venta_numero,
            ).where(
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobanteGrupo.estado == "fallido",
            )
        )
        (
            fechas_fallidos,
            puntos_fallidos,
            token_fallidos,
        ) = self._crear_token_confirmacion_desde_payloads(
            list(fallidos_result.all()),
            snapshot_digest=(
                await self.calcular_material_idempotente_grupos(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    estados={"fallido"},
                )
            )["grupos_hash"],
        )
        duplicados = await self.obtener_confirmacion_duplicado_logico_grupos(
            lote_id=lote_id,
            empresa_id=empresa_id,
            estados={"validado"},
        )
        return {
            "confirmacion_fecha_fiscal": token,
            "mensaje_confirmacion_fecha_fiscal": (
                self._crear_mensaje_confirmacion_fecha_fiscal(fechas, puntos_venta)
            ),
            "confirmacion_reintento_fallidos": token_fallidos,
            "mensaje_confirmacion_reintento_fallidos": (
                self._crear_mensaje_confirmacion_fecha_fiscal(
                    fechas_fallidos,
                    puntos_fallidos,
                )
            ),
            "confirmacion_duplicado_logico": duplicados[
                "confirmacion_duplicado_logico"
            ],
            "mensaje_confirmacion_duplicado_logico": duplicados[
                "mensaje_confirmacion_duplicado_logico"
            ],
            "cantidad_duplicados_logicos": duplicados["cantidad_duplicados_logicos"],
            "control_duplicados": duplicados["control_duplicados"],
            "fechas_emision_validas": fechas,
            "puntos_venta_validos": puntos_venta,
            "totales_listos_para_emitir": self._calcular_totales_payloads(filas),
        }

    async def obtener_confirmacion_fiscal_grupos(
        self,
        lote_id: int,
        empresa_id: int,
        estados: set[str],
        grupo_ids: list[int] | None = None,
    ) -> dict[str, str | list[int]]:
        """Calcula el token fiscal exacto para grupos seleccionados."""
        await self.obtener_lote_resumen(lote_id, empresa_id)
        filtros = [
            LoteComprobanteGrupo.lote_id == lote_id,
            LoteComprobanteGrupo.estado.in_(estados),
        ]
        if grupo_ids:
            filtros.append(LoteComprobanteGrupo.id.in_(grupo_ids))

        result = await self.db.execute(
            select(
                LoteComprobanteGrupo.id,
                LoteComprobanteGrupo.payload_json,
                LoteComprobanteGrupo.punto_venta_numero,
            ).where(*filtros)
        )
        filas = list(result.all())
        if not filas:
            raise LoteComprobanteError(
                "No hay comprobantes seleccionados para resolver"
            )

        ids_encontrados = {int(grupo_id) for grupo_id, _, _ in filas}
        if grupo_ids and ids_encontrados != set(grupo_ids):
            raise LoteComprobanteError(
                "Solo pueden resolverse comprobantes pendientes del lote activo"
            )

        fechas, puntos_venta, token = self._crear_token_confirmacion_desde_payloads(
            [(payload, punto) for _, payload, punto in filas],
            snapshot_digest=(
                await self.calcular_material_idempotente_grupos(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    estados=estados,
                    grupo_ids=grupo_ids,
                )
            )["grupos_hash"],
        )
        if not fechas or not puntos_venta:
            raise LoteComprobanteError(
                "Los comprobantes seleccionados no tienen fecha fiscal o punto de venta definido"
            )
        return {
            "confirmacion_fecha_fiscal": token,
            "mensaje_confirmacion_fecha_fiscal": (
                self._crear_mensaje_confirmacion_fecha_fiscal(fechas, puntos_venta)
            ),
            "ids_grupos": sorted(ids_encontrados),
        }

    async def obtener_confirmacion_duplicado_logico_grupos(
        self,
        lote_id: int,
        empresa_id: int,
        estados: set[str],
        grupo_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Proyecta compatibilidad v1 desde la evidencia estructurada v2."""
        await self.obtener_lote_resumen(lote_id, empresa_id)
        control = await DuplicadosLotesService(self.db).calcular_control(
            lote_id=lote_id,
            empresa_id=empresa_id,
            estados=estados,
            grupo_ids=grupo_ids,
        )
        cantidad = int(control["cantidad_afectada"])
        ids_result = await self.db.execute(
            select(LoteComprobanteGrupo.id).where(
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobanteGrupo.estado.in_(estados),
                *([LoteComprobanteGrupo.id.in_(grupo_ids)] if grupo_ids else []),
            )
        )
        ids_grupos = [int(value) for value in ids_result.scalars().all()]
        return {
            # En resumen nunca se publica una aceptación reutilizable. POST crea
            # el ID aleatorio ligado a su operación idempotente.
            "confirmacion_duplicado_logico": "",
            "mensaje_confirmacion_duplicado_logico": (
                "Se detectaron coincidencias que requieren una decisión contable."
                if control["aceptacion_requerida"]
                else ""
            ),
            "cantidad_duplicados_logicos": cantidad,
            "ids_grupos": ids_grupos if cantidad else [],
            "control_duplicados": control,
        }

    async def _agregar_advertencia_duplicado_logico(
        self,
        grupo_ids: list[int],
        mensaje: str,
    ) -> None:
        """Agrega una advertencia visible sin cambiar el estado emitible."""
        if not grupo_ids or not mensaje:
            return

        result = await self.db.execute(
            select(LoteComprobanteGrupo)
            .options(selectinload(LoteComprobanteGrupo.filas))
            .where(LoteComprobanteGrupo.id.in_(grupo_ids))
        )
        for grupo in result.scalars().all():
            mensajes_grupo = list(grupo.mensajes_json or [])
            if mensaje not in mensajes_grupo:
                mensajes_grupo.append(mensaje)
            grupo.mensajes_json = mensajes_grupo
            for fila in grupo.filas:
                mensajes_fila = list(fila.mensajes_json or [])
                if mensaje not in mensajes_fila:
                    mensajes_fila.append(mensaje)
                fila.mensajes_json = mensajes_fila

    @staticmethod
    def _crear_token_confirmacion_desde_payloads(
        filas: list[tuple[dict[str, Any] | None, int | None]],
        *,
        snapshot_digest: str,
    ) -> tuple[list[str], list[int], str]:
        """Construye token con fechas, puntos y snapshot normalizado RECE."""
        fechas = sorted(
            {
                str((payload or {}).get("fecha_emision"))[:10]
                for payload, _ in filas
                if (payload or {}).get("fecha_emision")
            }
        )
        puntos_venta = sorted({int(punto) for _, punto in filas if punto is not None})
        token = (
            f"fechas={','.join(fechas)};"
            f"puntos_venta={','.join(str(punto) for punto in puntos_venta)};"
            f"rece={snapshot_digest}"
        )
        return fechas, puntos_venta, token

    async def recuperar_lote_interrumpido_pre_arca(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int,
        estado_reanudable: str,
        estados_claim: set[str],
        mensaje_seguro: str,
        guarda_rece_id: int | None = None,
        guarda_rece_token: str | None = None,
    ) -> Literal[
        "recuperada_pre_arca",
        "requiere_reconciliacion",
        "no_recuperable",
    ]:
        """Revierte lote y operación en una transacción solo antes de ARCA."""
        try:
            await self.db.rollback()
            if (guarda_rece_id is None) != (guarda_rece_token is None):
                return "no_recuperable"
            idempotencia = IdempotenciaFiscalService(self.db)
            grupo_ids_guarda: list[int] = []
            if guarda_rece_id is not None and guarda_rece_token is not None:
                grupo_ids_guarda = await self._ids_grupos_de_guarda(guarda_rece_id)
                resultado_guarda = await ElegibilidadReceService(
                    self.db
                ).recuperar_guarda_interrumpida_pre_arca(
                    operacion_id=operacion_id,
                    guarda_id=guarda_rece_id,
                    token=guarda_rece_token,
                    commit=False,
                )
                if resultado_guarda == "requiere_reconciliacion":
                    await self._marcar_lote_y_grupos_requieren_reconciliacion(
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        grupo_ids=grupo_ids_guarda,
                    )
                    await self.db.commit()
                    return "requiere_reconciliacion"
                operacion_marcada = resultado_guarda == "recuperada_pre_arca"
            else:
                operacion_marcada = (
                    await idempotencia.marcar_operacion_interrumpida_pre_arca(
                        operacion_id,
                        commit=False,
                    )
                )
            if not operacion_marcada:
                await self.db.rollback()
                return "no_recuperable"
            if grupo_ids_guarda:
                grupos_restaurados = await self.db.execute(
                    update(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.id.in_(grupo_ids_guarda),
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.estado == "validado",
                    )
                    .values(estado="validado")
                )
                if grupos_restaurados.rowcount != len(grupo_ids_guarda):
                    await self.db.rollback()
                    return "no_recuperable"
            result = await self.db.execute(
                update(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                    LoteComprobante.estado.in_(estados_claim),
                )
                .values(
                    estado=estado_reanudable,
                    started_at=None,
                    finished_at=None,
                    mensaje_resumen=mensaje_seguro,
                )
            )
            if result.rowcount != 1:
                await self.db.rollback()
                return "no_recuperable"
            await self.db.commit()
            return "recuperada_pre_arca"
        except Exception as recovery_exc:
            logger.error(
                "event=pre_arca_lote_recovery_failed tipo_error=%s",
                type(recovery_exc).__name__,
            )
            try:
                await self.db.rollback()
            except Exception as rollback_exc:
                logger.error(
                    "event=pre_arca_lote_recovery_rollback_failed tipo_error=%s",
                    type(rollback_exc).__name__,
                )
            return "no_recuperable"

    async def recuperar_lote_worker_interrumpido_pre_arca(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        guarda_rece_id: int | None = None,
        guarda_rece_token: str | None = None,
    ) -> Literal[
        "recuperada_pre_arca",
        "requiere_reconciliacion",
        "no_recuperable",
    ]:
        """Devuelve a cola un lote del worker solo si su operación es reanudable."""
        try:
            await self.db.rollback()
            if (guarda_rece_id is None) != (guarda_rece_token is None):
                return "no_recuperable"
            tiene_guarda = guarda_rece_id is not None and guarda_rece_token is not None
            metadata = (
                await self.db.execute(
                    select(LoteComprobante.metadata_json).where(
                        LoteComprobante.id == lote_id,
                        LoteComprobante.empresa_id == empresa_id,
                    )
                )
            ).scalar_one_or_none()
            operacion_id = (metadata or {}).get("operacion_idempotente_id")
            if not isinstance(operacion_id, int):
                await self.db.rollback()
                return "no_recuperable"
        except Exception as recovery_exc:
            logger.error(
                "event=pre_arca_worker_lookup_failed tipo_error=%s",
                type(recovery_exc).__name__,
            )
            try:
                await self.db.rollback()
            except Exception as rollback_exc:
                logger.error(
                    "event=pre_arca_worker_lookup_rollback_failed tipo_error=%s",
                    type(rollback_exc).__name__,
                )
            return "no_recuperable"

        try:
            grupo_ids_guarda: list[int] = []
            respuesta_worker: dict[str, Any] | None = None
            if tiene_guarda:
                operacion_worker = (
                    await self.db.execute(
                        select(OperacionIdempotente)
                        .where(
                            OperacionIdempotente.id == operacion_id,
                            OperacionIdempotente.empresa_id == empresa_id,
                            OperacionIdempotente.lote_id == lote_id,
                            OperacionIdempotente.tipo_operacion.in_(
                                {"procesar_lote", "reintentar_fallidos_lote"}
                            ),
                            OperacionIdempotente.estado == "en_proceso",
                        )
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                if (
                    operacion_worker is None
                    or not self._respuesta_worker_en_progreso_valida(
                        operacion_worker.response_json,
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        operacion_id=operacion_id,
                        material_rece=(metadata or {}).get("pf19b_rece_material"),
                    )
                ):
                    await self.db.rollback()
                    return "no_recuperable"
                respuesta_worker = dict(operacion_worker.response_json)
                respuesta_liberada = await self.db.execute(
                    update(OperacionIdempotente)
                    .where(
                        OperacionIdempotente.id == operacion_id,
                        OperacionIdempotente.estado == "en_proceso",
                    )
                    .values(response_json=null())
                )
                if respuesta_liberada.rowcount != 1:
                    await self.db.rollback()
                    return "no_recuperable"
                grupo_ids_guarda = await self._ids_grupos_de_guarda(guarda_rece_id)
                resultado_guarda = await ElegibilidadReceService(
                    self.db
                ).recuperar_guarda_interrumpida_pre_arca(
                    operacion_id=operacion_id,
                    guarda_id=guarda_rece_id,
                    token=guarda_rece_token,
                    commit=False,
                )
                if resultado_guarda == "requiere_reconciliacion":
                    await self._marcar_lote_y_grupos_requieren_reconciliacion(
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        grupo_ids=grupo_ids_guarda,
                    )
                    await self.db.commit()
                    return "requiere_reconciliacion"
                operacion_recuperada = resultado_guarda == "recuperada_pre_arca"
            else:
                sin_intentos = ~exists(
                    select(IntentoEmisionFiscal.id).where(
                        IntentoEmisionFiscal.operacion_id == operacion_id
                    )
                )
                operacion_recuperada = True
            result = await self.db.execute(
                update(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                    LoteComprobante.estado.in_({"procesando", "en_cola"}),
                    *(() if tiene_guarda else (sin_intentos,)),
                )
                .values(
                    estado="en_cola",
                    started_at=None,
                    finished_at=None,
                    mensaje_resumen=(
                        "El lote volvió a la cola para un reintento seguro."
                    ),
                )
            )
            if not operacion_recuperada or result.rowcount != 1:
                await self.db.rollback()
                return "no_recuperable"
            if grupo_ids_guarda:
                grupos_restaurados = await self.db.execute(
                    update(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.id.in_(grupo_ids_guarda),
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.estado == "validado",
                    )
                    .values(estado="validado")
                )
                if grupos_restaurados.rowcount != len(grupo_ids_guarda):
                    await self.db.rollback()
                    return "no_recuperable"
            if tiene_guarda:
                operacion_retenida_por_worker = await self.db.execute(
                    update(OperacionIdempotente)
                    .where(
                        OperacionIdempotente.id == operacion_id,
                        OperacionIdempotente.estado == "interrumpida_pre_arca",
                        OperacionIdempotente.response_json.is_(None),
                    )
                    .values(
                        estado="en_proceso",
                        response_json=respuesta_worker,
                    )
                )
                if operacion_retenida_por_worker.rowcount != 1:
                    await self.db.rollback()
                    return "no_recuperable"
            await self.db.commit()
            return "recuperada_pre_arca"
        except Exception as recovery_exc:
            logger.error(
                "event=pre_arca_worker_recovery_failed tipo_error=%s",
                type(recovery_exc).__name__,
            )
            try:
                await self.db.rollback()
            except Exception as rollback_exc:
                logger.error(
                    "event=pre_arca_worker_recovery_rollback_failed tipo_error=%s",
                    type(rollback_exc).__name__,
                )
            return "no_recuperable"

    @staticmethod
    def _respuesta_worker_en_progreso_valida(
        response_json: Any,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int,
        material_rece: Any,
    ) -> bool:
        """Reconoce solo la respuesta durable propia del worker de ese lote."""
        return IdempotenciaFiscalService.respuesta_worker_en_progreso_valida(
            response_json,
            lote_id=lote_id,
            empresa_id=empresa_id,
            operacion_id=operacion_id,
            material_rece=material_rece,
        )

    async def recuperar_reintento_interrumpido_pre_arca(
        self,
        *,
        lote_id: int,
        grupo_id: int,
        operacion_id: int,
        mensajes_previos: list[str] | None,
        guarda_rece_id: int | None = None,
        guarda_rece_token: str | None = None,
    ) -> Literal[
        "recuperada_pre_arca",
        "requiere_reconciliacion",
        "no_recuperable",
    ]:
        """Restaura únicamente el grupo reclamado y su operación antes de ARCA."""
        try:
            await self.db.rollback()
            if (guarda_rece_id is None) != (guarda_rece_token is None):
                return "no_recuperable"
            operacion = (
                await self.db.execute(
                    select(OperacionIdempotente)
                    .where(OperacionIdempotente.id == operacion_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if (
                operacion is None
                or operacion.tipo_operacion != "reintentar_fallidos_lote"
                or operacion.lote_id != lote_id
            ):
                await self.db.rollback()
                return "no_recuperable"
            await self.db.execute(
                select(IntentoEmisionFiscal.id)
                .where(IntentoEmisionFiscal.operacion_id == operacion_id)
                .order_by(IntentoEmisionFiscal.id)
                .with_for_update()
            )
            guardas_operacion = list(
                (
                    await self.db.execute(
                        select(PuntoVentaGuardaEmisionRece)
                        .where(PuntoVentaGuardaEmisionRece.operacion_id == operacion_id)
                        .order_by(PuntoVentaGuardaEmisionRece.id)
                        .with_for_update()
                    )
                )
                .scalars()
                .all()
            )
            lote = (
                await self.db.execute(
                    select(LoteComprobante)
                    .where(
                        LoteComprobante.id == lote_id,
                        LoteComprobante.empresa_id == operacion.empresa_id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            metadata = lote.metadata_json if lote is not None else None
            material_rece = (
                metadata.get("pf19b_rece_material")
                if isinstance(metadata, dict)
                else None
            )
            owner_metadata = (
                metadata.get("operacion_idempotente_id")
                if isinstance(metadata, dict)
                else None
            )
            if (
                not isinstance(metadata, dict)
                or not isinstance(owner_metadata, int)
                or isinstance(owner_metadata, bool)
                or owner_metadata != operacion_id
                or not isinstance(material_rece, dict)
                or set(material_rece) != {"grupo_ids", "grupos_hash", "grupos"}
                or not isinstance(material_rece.get("grupo_ids"), list)
                or not isinstance(material_rece.get("grupos"), list)
                or not isinstance(material_rece.get("grupos_hash"), str)
            ):
                await self.db.rollback()
                return "no_recuperable"
            grupo_ids_raw = material_rece["grupo_ids"]
            if any(
                not isinstance(grupo_material_id, int)
                or isinstance(grupo_material_id, bool)
                for grupo_material_id in grupo_ids_raw
            ):
                await self.db.rollback()
                return "no_recuperable"
            grupo_ids_material = [
                int(grupo_material_id) for grupo_material_id in grupo_ids_raw
            ]
            grupos_bloqueados = list(
                (
                    await self.db.execute(
                        select(LoteComprobanteGrupo)
                        .where(
                            LoteComprobanteGrupo.lote_id == lote_id,
                            LoteComprobanteGrupo.empresa_id == operacion.empresa_id,
                            LoteComprobanteGrupo.id.in_(grupo_ids_material),
                        )
                        .order_by(LoteComprobanteGrupo.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                )
                .scalars()
                .all()
            )
            grupo_objetivo = next(
                (grupo for grupo in grupos_bloqueados if int(grupo.id) == grupo_id),
                None,
            )
            if (
                not grupo_ids_material
                or len(grupo_ids_material) != len(set(grupo_ids_material))
                or [int(grupo.id) for grupo in grupos_bloqueados] != grupo_ids_material
                or grupo_objetivo is None
                or grupo_objetivo.estado != "reintentando"
                or (
                    guarda_rece_id is not None
                    and not any(
                        int(guarda.id) == guarda_rece_id
                        and guarda.operacion_id == operacion_id
                        for guarda in guardas_operacion
                    )
                )
            ):
                await self.db.rollback()
                return "no_recuperable"
            material_actual = await self.calcular_material_idempotente_grupos(
                lote_id=lote_id,
                empresa_id=int(operacion.empresa_id),
                grupo_ids=grupo_ids_material,
            )
            if material_actual != material_rece:
                await self.db.rollback()
                return "no_recuperable"
            idempotencia = IdempotenciaFiscalService(self.db)
            if guarda_rece_id is not None and guarda_rece_token is not None:
                resultado_guarda = await ElegibilidadReceService(
                    self.db
                ).recuperar_guarda_interrumpida_pre_arca(
                    operacion_id=operacion_id,
                    guarda_id=guarda_rece_id,
                    token=guarda_rece_token,
                    commit=False,
                )
                if resultado_guarda == "requiere_reconciliacion":
                    await self._marcar_lote_y_grupos_requieren_reconciliacion(
                        lote_id=lote_id,
                        empresa_id=None,
                        grupo_ids=[grupo_id],
                    )
                    await self.db.commit()
                    return "requiere_reconciliacion"
                operacion_marcada = resultado_guarda == "recuperada_pre_arca"
            else:
                operacion_marcada = (
                    await idempotencia.marcar_operacion_interrumpida_pre_arca(
                        operacion_id,
                        commit=False,
                    )
                )
            if not operacion_marcada:
                await self.db.rollback()
                return "no_recuperable"
            result = await self.db.execute(
                update(LoteComprobanteGrupo)
                .where(
                    LoteComprobanteGrupo.id == grupo_id,
                    LoteComprobanteGrupo.lote_id == lote_id,
                    LoteComprobanteGrupo.estado == "reintentando",
                )
                .values(
                    estado="fallido",
                    mensajes_json=(
                        mensajes_previos
                        or ["El reintento se interrumpió antes de solicitar CAE."]
                    ),
                )
            )
            if result.rowcount != 1:
                await self.db.rollback()
                return "no_recuperable"
            await self.db.commit()
            return "recuperada_pre_arca"
        except Exception as recovery_exc:
            logger.error(
                "event=pre_arca_retry_recovery_failed tipo_error=%s",
                type(recovery_exc).__name__,
            )
            try:
                await self.db.rollback()
            except Exception as rollback_exc:
                logger.error(
                    "event=pre_arca_retry_recovery_rollback_failed tipo_error=%s",
                    type(rollback_exc).__name__,
                )
            return "no_recuperable"

    async def _ids_grupos_de_guarda(self, guarda_rece_id: int) -> list[int]:
        """Obtiene la membresía batch durable protegida por una guarda propia."""
        return sorted(
            {
                int(grupo_id)
                for grupo_id in (
                    await self.db.execute(
                        select(IntentoEmisionFiscal.grupo_id)
                        .where(
                            IntentoEmisionFiscal.guarda_rece_id == guarda_rece_id,
                            IntentoEmisionFiscal.grupo_id.is_not(None),
                        )
                        .order_by(IntentoEmisionFiscal.id)
                    )
                ).scalars()
            }
        )

    async def _marcar_lote_y_grupos_requieren_reconciliacion(
        self,
        *,
        lote_id: int,
        empresa_id: int | None,
        grupo_ids: list[int],
        mensaje_reconciliacion: str | None = None,
    ) -> None:
        """Bloquea lote y grupos cuando la guarda ya pudo iniciar ARCA."""
        mensaje_reconciliacion = mensaje_reconciliacion or (
            "La guarda fiscal pudo iniciar ARCA. No reintentes este "
            "comprobante hasta reconciliar su resultado."
        )
        ids_grupos = sorted(set(grupo_ids))
        if grupo_ids:
            lote_detalle = (
                await self.db.execute(
                    select(LoteComprobante.id, LoteComprobante.compactado_at).where(
                        LoteComprobante.id == lote_id
                    )
                )
            ).one_or_none()
            if lote_detalle is None:
                raise LoteComprobanteError(
                    "No se pudo verificar el detalle fiscal del lote."
                )
            grupos_con_filas = dict(
                (
                    await self.db.execute(
                        select(
                            LoteComprobanteFila.grupo_id,
                            func.count(LoteComprobanteFila.id),
                        )
                        .where(
                            LoteComprobanteFila.lote_id == lote_id,
                            LoteComprobanteFila.grupo_id.in_(ids_grupos),
                        )
                        .group_by(LoteComprobanteFila.grupo_id)
                    )
                ).all()
            )
            if lote_detalle.compactado_at is None:
                if set(grupos_con_filas) != set(ids_grupos):
                    raise LoteComprobanteError(
                        "El detalle fiscal del lote está incompleto y requiere "
                        "intervención manual."
                    )
            elif grupos_con_filas:
                raise LoteComprobanteError(
                    "El lote compactado conserva filas fiscales inesperadas."
                )
            grupos_actualizados = await self.db.execute(
                update(LoteComprobanteGrupo)
                .where(
                    LoteComprobanteGrupo.id.in_(ids_grupos),
                    LoteComprobanteGrupo.lote_id == lote_id,
                )
                .values(
                    estado="requiere_reconciliacion",
                    mensajes_json=[mensaje_reconciliacion],
                )
            )
            if grupos_actualizados.rowcount != len(ids_grupos):
                raise LoteComprobanteError(
                    "No se pudo inmovilizar la membresía fiscal del lote."
                )
            if grupos_con_filas:
                filas_actualizadas = await self.db.execute(
                    update(LoteComprobanteFila)
                    .where(
                        LoteComprobanteFila.lote_id == lote_id,
                        LoteComprobanteFila.grupo_id.in_(ids_grupos),
                    )
                    .values(
                        estado="requiere_reconciliacion",
                        mensajes_json=[mensaje_reconciliacion],
                    )
                )
                if filas_actualizadas.rowcount != sum(grupos_con_filas.values()):
                    raise LoteComprobanteError(
                        "No se pudo inmovilizar el detalle fiscal del lote."
                    )
        filtros_lote = [LoteComprobante.id == lote_id]
        if empresa_id is not None:
            filtros_lote.append(LoteComprobante.empresa_id == empresa_id)
        lote_actualizado = await self.db.execute(
            update(LoteComprobante)
            .where(*filtros_lote)
            .values(
                estado="requiere_reconciliacion",
                finished_at=datetime.utcnow(),
                mensaje_resumen=(
                    f"{mensaje_reconciliacion} El lote completo quedó " "inmovilizado."
                ),
            )
        )
        if lote_actualizado.rowcount != 1:
            raise LoteComprobanteError(
                "No se pudo inmovilizar el lote para reconciliación."
            )

    async def reintentar_grupos_fallidos(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        grupo_ids: list[int] | None = None,
        operacion_id: int | None = None,
        contextos_rece: list[ContextoElegibilidadRece] | None = None,
        material_rece_confirmado: dict[str, Any] | None = None,
        confirmacion_duplicado_logico: bool = False,
        fase_solicitud_arca: FaseSolicitudArca | None = None,
    ) -> LoteComprobante:
        """Reemite grupos fallidos ya seleccionados y confirmados."""
        fase_solicitud_arca = fase_solicitud_arca or FaseSolicitudArca()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        self._validar_lote_resoluble(lote)
        grupos = await self._obtener_grupos_para_resolver(
            lote_id=lote_id,
            estados={"fallido"},
            grupo_ids=grupo_ids,
        )
        if not grupos:
            raise LoteComprobanteError(
                "El lote no tiene comprobantes fallidos para reintentar"
            )
        if not material_rece_confirmado or not material_rece_confirmado.get("grupos"):
            raise LoteComprobanteError(
                "El reintento no conserva el material RECE confirmado."
            )
        metadata_inicial = lote.metadata_json or {}
        owner_metadata_esperado = metadata_inicial.get("operacion_idempotente_id")
        if owner_metadata_esperado is not None and (
            not isinstance(owner_metadata_esperado, int)
            or isinstance(owner_metadata_esperado, bool)
        ):
            raise LoteComprobanteConflictoError(
                "El lote conserva un ownership idempotente inválido."
            )

        grupos_pendientes = [
            (int(grupo.id), list(grupo.mensajes_json or [])) for grupo in grupos
        ]
        grupos_seleccionados_ids = {
            grupo_id for grupo_id, _mensajes in grupos_pendientes
        }
        grupos_procesados_ids: set[int] = set()
        for grupo_id, mensajes_previos in grupos_pendientes:
            try:
                (
                    grupo_reclamado,
                    contextos_rece,
                ) = await self._reclamar_grupo_para_reintento(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    grupo_id=grupo_id,
                    operacion_id=operacion_id,
                    owner_metadata_esperado=owner_metadata_esperado,
                    contextos_esperados=contextos_rece,
                    material_rece_confirmado=material_rece_confirmado,
                    confirmacion_duplicado_logico=confirmacion_duplicado_logico,
                )
            except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                recuperacion = "no_recuperable"
                if (
                    operacion_id is not None
                    and not fase_solicitud_arca.guarda_actual_iniciada
                ):
                    recuperacion = await self.recuperar_reintento_interrumpido_pre_arca(
                        lote_id=lote_id,
                        grupo_id=grupo_id,
                        operacion_id=operacion_id,
                        mensajes_previos=mensajes_previos,
                    )
                fase_solicitud_arca.registrar_recuperacion_pre_arca(recuperacion)
                raise
            if grupo_reclamado is None:
                continue
            grupo_reclamado_id = int(grupo_reclamado.id)
            owner_metadata_esperado = operacion_id

            try:
                request = EmitirComprobanteRequest.model_validate(
                    grupo_reclamado.payload_json or {}
                )
                request = request.model_copy(
                    update={
                        "confirmacion_duplicado_logico": (confirmacion_duplicado_logico)
                    }
                )
            except Exception as exc:  # pragma: no cover - defensa operacional
                try:
                    await self._marcar_reintento_fallido(
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        usuario_id=usuario_id,
                        grupo_id=grupo_reclamado_id,
                        exc=exc,
                    )
                except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                    recuperacion = "no_recuperable"
                    if (
                        operacion_id is not None
                        and not fase_solicitud_arca.guarda_actual_iniciada
                    ):
                        recuperacion = (
                            await self.recuperar_reintento_interrumpido_pre_arca(
                                lote_id=lote_id,
                                grupo_id=grupo_reclamado_id,
                                operacion_id=operacion_id,
                                mensajes_previos=mensajes_previos,
                            )
                        )
                    fase_solicitud_arca.registrar_recuperacion_pre_arca(recuperacion)
                    raise
                continue

            lock = await self.facturacion_service._get_number_lock(
                request.empresa_id,
                request.punto_venta_id,
                request.tipo_comprobante,
            )
            fase_grupo = FaseSolicitudArca()
            resultado: EmitirComprobanteResponse | None = None
            async with lock:
                try:
                    (
                        grupo_revalidado,
                        contextos_rece,
                    ) = await self._reclamar_grupo_para_reintento(
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        grupo_id=grupo_reclamado_id,
                        operacion_id=operacion_id,
                        owner_metadata_esperado=operacion_id,
                        contextos_esperados=contextos_rece,
                        material_rece_confirmado=material_rece_confirmado,
                        confirmacion_duplicado_logico=confirmacion_duplicado_logico,
                        solo_revalidar=True,
                    )
                    if grupo_revalidado is None:  # pragma: no cover - fail closed
                        raise LoteComprobanteConflictoError(
                            "El grupo perdió ownership antes de reservar la emisión."
                        )
                    grupo_reclamado = grupo_revalidado
                    resultado = (
                        await self.facturacion_service._emitir_comprobante_locked(
                            request,
                            commit=False,
                            operacion_id=operacion_id,
                            usuario_id=usuario_id,
                            lote_id=lote_id,
                            grupo_id=grupo_reclamado_id,
                            contexto_rece=self._contexto_rece_de_grupo(
                                grupo_reclamado,
                                contextos_rece,
                            ),
                            contextos_operacion=contextos_rece,
                            fase_solicitud_arca=fase_grupo,
                        )
                    )
                    fase_solicitud_arca.adoptar_guarda(fase_grupo)
                    if fase_grupo.iniciada:
                        fase_solicitud_arca.marcar_iniciada()
                    grupo_reclamado = await self._obtener_grupo_para_resolver(
                        lote_id=lote_id,
                        grupo_id=grupo_reclamado_id,
                        estados={"reintentando"},
                    )
                    await self._aplicar_resultado_emision_grupo(
                        grupo_reclamado,
                        resultado,
                    )
                    grupos_procesados_ids.add(grupo_reclamado_id)
                    self._registrar_evento_lote(
                        lote_id=lote_id,
                        accion="reintentar_fallido",
                        usuario_id=usuario_id,
                        grupo_id=grupo_reclamado_id,
                        metadata_json={
                            "resultado": (
                                "autorizado" if resultado.exito else "fallido"
                            ),
                            "numero": resultado.numero,
                            "cae": resultado.cae,
                        },
                    )
                    await self.db.flush()
                    if resultado.categoria_error == "arca_rechazo_global_excluyente":
                        lote = await self._cerrar_lote_por_rechazo_global(
                            lote_id=lote_id,
                            empresa_id=empresa_id,
                            operacion_id=operacion_id,
                            grupos_seleccionados_ids=grupos_seleccionados_ids,
                            grupos_procesados_ids=grupos_procesados_ids,
                            grupos_rechazo_ids={grupo_reclamado_id},
                        )
                    elif resultado.requiere_reconciliacion:
                        lote = await self._cerrar_lote_por_incertidumbre_post_arca(
                            lote_id=lote_id,
                            empresa_id=empresa_id,
                            operacion_id=operacion_id,
                            grupos_seleccionados_ids=grupos_seleccionados_ids,
                            grupos_sublote_ids={grupo_reclamado_id},
                            grupos_inmovilizados_ids=(
                                grupos_seleccionados_ids
                                - (grupos_procesados_ids - {grupo_reclamado_id})
                            ),
                        )
                    else:
                        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
                        await self._actualizar_estado_lote(lote)
                    await self.db.commit()
                except DuplicadosLotePreflightCambioError as exc:
                    await self.db.rollback()
                    restaurado = await self.db.execute(
                        update(LoteComprobanteGrupo)
                        .where(
                            LoteComprobanteGrupo.id == grupo_reclamado_id,
                            LoteComprobanteGrupo.lote_id == lote_id,
                            LoteComprobanteGrupo.duplicados_reserva_operacion_id
                            == operacion_id,
                        )
                        .values(
                            estado="fallido",
                            duplicados_reserva_operacion_id=None,
                        )
                    )
                    if restaurado.rowcount != 1:
                        await self.db.rollback()
                        raise LoteComprobanteConflictoError(
                            "El grupo perdió ownership al cerrar el preflight de duplicados."
                        ) from exc
                    await self.db.commit()
                    raise LoteDuplicadosEvidenciaCambioError(
                        exc.mensaje,
                        control=exc.control,
                    ) from exc
                except LoteComprobanteConflictoError:
                    await self.db.rollback()
                    raise
                except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                    fase_solicitud_arca.adoptar_guarda(fase_grupo)
                    if fase_grupo.iniciada:
                        fase_solicitud_arca.marcar_iniciada()
                    recuperacion = "no_recuperable"
                    if (
                        operacion_id is not None
                        and not fase_solicitud_arca.guarda_actual_iniciada
                    ):
                        recuperacion = (
                            await self.recuperar_reintento_interrumpido_pre_arca(
                                lote_id=lote_id,
                                grupo_id=grupo_reclamado_id,
                                operacion_id=operacion_id,
                                mensajes_previos=mensajes_previos,
                                guarda_rece_id=fase_solicitud_arca.guarda_rece_id,
                                guarda_rece_token=(
                                    fase_solicitud_arca.guarda_rece_token
                                ),
                            )
                        )
                    fase_solicitud_arca.registrar_recuperacion_pre_arca(recuperacion)
                    raise
                except Exception as exc:  # pragma: no cover - defensa operacional
                    fase_solicitud_arca.adoptar_guarda(fase_grupo)
                    try:
                        if fase_grupo.iniciada:
                            fase_solicitud_arca.marcar_iniciada()
                            await self._marcar_reintento_requiere_reconciliacion(
                                lote_id=lote_id,
                                empresa_id=empresa_id,
                                usuario_id=usuario_id,
                                grupo_id=grupo_reclamado_id,
                                operacion_id=operacion_id,
                                resultado=resultado,
                            )
                        else:
                            await self._marcar_reintento_fallido(
                                lote_id=lote_id,
                                empresa_id=empresa_id,
                                usuario_id=usuario_id,
                                grupo_id=grupo_reclamado_id,
                                exc=exc,
                            )
                    except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                        recuperacion = "no_recuperable"
                        if (
                            operacion_id is not None
                            and not fase_solicitud_arca.guarda_actual_iniciada
                        ):
                            recuperacion = (
                                await self.recuperar_reintento_interrumpido_pre_arca(
                                    lote_id=lote_id,
                                    grupo_id=grupo_reclamado_id,
                                    operacion_id=operacion_id,
                                    mensajes_previos=mensajes_previos,
                                    guarda_rece_id=(fase_solicitud_arca.guarda_rece_id),
                                    guarda_rece_token=(
                                        fase_solicitud_arca.guarda_rece_token
                                    ),
                                )
                            )
                        fase_solicitud_arca.registrar_recuperacion_pre_arca(
                            recuperacion
                        )
                        raise
                    if fase_grupo.iniciada:
                        break

            if resultado is not None and (
                resultado.requiere_reconciliacion
                or (
                    not resultado.exito
                    and resultado.categoria_error != "arca_no_aprobado"
                )
            ):
                break

        return await self.obtener_lote_resumen(lote_id, empresa_id)

    async def descartar_grupos(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        grupo_ids: list[int],
        motivo: str,
    ) -> LoteComprobante:
        """Marca grupos pendientes como descartados por decisión operativa."""
        motivo = motivo.strip()
        if not motivo:
            raise LoteComprobanteError(
                "Debes indicar un motivo para descartar comprobantes"
            )

        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        self._validar_lote_resoluble(lote)
        grupos = await self._obtener_grupos_para_resolver(
            lote_id=lote_id,
            estados=self.ESTADOS_RESOLUBLES,
            grupo_ids=grupo_ids,
        )
        if len(grupos) != len(set(grupo_ids)):
            raise LoteComprobanteError(
                "Solo pueden descartarse comprobantes pendientes no emitidos"
            )

        for grupo in grupos:
            estado_anterior = grupo.estado
            grupo_reclamado = await self._reclamar_grupo_para_accion_resolutiva(
                lote_id=lote_id,
                grupo_id=grupo.id,
                estados=self.ESTADOS_RESOLUBLES,
                estado_claim="descartando",
                mensaje_error=(
                    "Solo pueden descartarse comprobantes pendientes no emitidos"
                ),
            )
            grupo_reclamado.estado = "descartado"
            grupo_reclamado.mensajes_json = [f"Descartado por usuario: {motivo}"]
            await self._marcar_filas(
                grupo_reclamado,
                "descartado",
                grupo_reclamado.mensajes_json,
            )
            self._registrar_evento_lote(
                lote_id=lote_id,
                accion="descartar_grupo",
                usuario_id=usuario_id,
                grupo_id=grupo_reclamado.id,
                motivo=motivo,
                metadata_json={"estado_anterior": estado_anterior},
            )

        await self.db.flush()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        await self._actualizar_estado_lote(lote)
        await self.db.commit()
        return await self.obtener_lote_resumen(lote_id, empresa_id)

    async def reconciliar_emitidos_externos(
        self,
        lote_id: int,
        empresa: Empresa,
        usuario_id: int | None,
        comprobantes: list[dict[str, Any]],
        consultar_comprobante,
    ) -> LoteComprobante:
        """Reconcila grupos emitidos fuera de FactuFlow verificando ARCA."""
        lote = await self.obtener_lote_resumen(lote_id, empresa.id)
        self._validar_lote_resoluble(lote, permitir_reconciliacion_tecnica=True)
        if not comprobantes:
            raise LoteComprobanteError("Debes indicar comprobantes para reconciliar")
        self._validar_reconciliacion_sin_numeros_duplicados(comprobantes)

        try:
            for item in comprobantes:
                motivo = str(item.get("motivo") or "").strip()
                if not motivo:
                    raise LoteComprobanteError(
                        "Debes indicar un motivo para registrar comprobantes externos"
                    )

                grupo = await self._reclamar_grupo_para_accion_resolutiva(
                    lote_id=lote_id,
                    grupo_id=int(item["grupo_id"]),
                    estados=self.ESTADOS_RECONCILIABLES,
                    estado_claim="reconciliando",
                    mensaje_error=(
                        "Solo pueden reconciliarse comprobantes pendientes del lote activo"
                    ),
                )
                if await self.grupos_con_verificacion_propia(lote, [grupo.id]):
                    raise LoteComprobanteConflictoError(
                        "Este comprobante pertenece a una emisión de FactuFlow. Usá Verificar estado."
                    )
                try:
                    request = EmitirComprobanteRequest.model_validate(
                        grupo.payload_json or {}
                    )
                except Exception as exc:
                    raise LoteComprobanteError(
                        "El comprobante seleccionado no tiene datos fiscales completos para reconciliar"
                    ) from exc
                self._validar_datos_reconciliacion_externa(grupo, request, item)
                try:
                    consulta_arca = await consultar_comprobante(
                        punto_venta=int(item["punto_venta_numero"]),
                        tipo_cbte=int(item["tipo_comprobante"]),
                        numero=int(item["numero"]),
                    )
                except (ArcaServiceError, ArcaValidationError, ValueError) as exc:
                    raise LoteComprobanteError(
                        "No se pudo verificar el comprobante externo contra ARCA. "
                        f"Detalle: {exc}"
                    ) from exc
                self._validar_consulta_arca_externa(
                    empresa=empresa,
                    grupo=grupo,
                    request=request,
                    item=item,
                    consulta_arca=consulta_arca,
                )
                comprobante = await self._crear_o_vincular_comprobante_externo(
                    empresa=empresa,
                    request=request,
                    punto_venta_numero=int(item["punto_venta_numero"]),
                    numero=int(item["numero"]),
                    cae=str(consulta_arca.cae),
                    cae_vencimiento=str(consulta_arca.cae_vencimiento),
                )

                grupo.estado = "autorizado_externo"
                grupo.cae = comprobante.cae
                grupo.numero_asignado = comprobante.numero
                grupo.comprobante_id = comprobante.id
                grupo.mensajes_json = [
                    "Comprobante emitido fuera de FactuFlow y verificado contra ARCA.",
                    f"CAE {comprobante.cae}",
                    f"Motivo: {motivo}",
                ]
                await self._marcar_filas(
                    grupo, "autorizado_externo", grupo.mensajes_json
                )
                self._registrar_evento_lote(
                    lote_id=lote_id,
                    accion="reconciliar_externo",
                    usuario_id=usuario_id,
                    grupo_id=grupo.id,
                    motivo=motivo,
                    metadata_json={
                        "tipo_comprobante": item["tipo_comprobante"],
                        "punto_venta_numero": item["punto_venta_numero"],
                        "numero": item["numero"],
                        "cae": comprobante.cae,
                    },
                )
                await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise LoteComprobanteError(
                "El comprobante externo ya está vinculado a otro grupo del lote"
            ) from exc
        except Exception:
            await self.db.rollback()
            raise

        lote = await self.obtener_lote_resumen(lote_id, empresa.id)
        await self._actualizar_estado_lote(lote)
        await self.db.commit()
        return await self.obtener_lote_resumen(lote_id, empresa.id)

    async def grupos_con_verificacion_propia(self, lote, grupo_ids):
        """Impide registrar como externo un envío propio pendiente o ambiguo."""
        ids = set(grupo_ids)
        if not ids:
            return set()
        conflictos = set(
            await self.db.scalars(
                select(IntentoEmisionFiscal.grupo_id).where(
                    IntentoEmisionFiscal.lote_id == lote.id,
                    IntentoEmisionFiscal.empresa_id == lote.empresa_id,
                    IntentoEmisionFiscal.grupo_id.in_(ids),
                    IntentoEmisionFiscal.guarda_rece_id.is_not(None),
                    IntentoEmisionFiscal.estado.in_(
                        {"en_proceso", "requiere_reconciliacion", "autorizado"}
                    ),
                )
            )
        )
        meta = lote.metadata_json or {}
        if lote.estado == "requiere_reconciliacion":
            owner = meta.get("operacion_idempotente_id")
            material = meta.get("pf19b_rece_material")
            moderna = await self.db.scalar(
                select(IntentoEmisionFiscal.id)
                .where(
                    IntentoEmisionFiscal.operacion_id == owner,
                    IntentoEmisionFiscal.lote_id == lote.id,
                    IntentoEmisionFiscal.guarda_rece_id.is_not(None),
                )
                .limit(1)
            )
            if moderna is not None:
                if not IdempotenciaFiscalService.material_rece_valido(
                    material, empresa_id=lote.empresa_id
                ):
                    return ids
                conflictos.update(ids.intersection(material["grupo_ids"]))
        return conflictos

    async def validar_lote_para_reconciliacion_externa(
        self,
        *,
        lote_id: int,
        empresa_id: int,
    ) -> LoteComprobante:
        """Valida ownership y estado local antes de construir un cliente ARCA."""
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        self._validar_lote_resoluble(
            lote,
            permitir_reconciliacion_tecnica=True,
        )
        return lote

    async def eliminar_lote_sin_emision(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        motivo: str,
    ) -> None:
        """Elimina físicamente un lote sin evidencia fiscal emitida."""
        motivo = motivo.strip()
        if not motivo:
            raise LoteComprobanteError("Debes indicar un motivo para eliminar el lote")
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        if await self._lote_tiene_intentos(lote_id):
            raise LoteComprobanteConflictoError(
                "No se puede eliminar un lote que conserva intentos fiscales"
            )
        if lote.estado == "requiere_reconciliacion":
            raise LoteComprobanteConflictoError(
                "No se puede eliminar un lote que requiere reconciliación fiscal"
            )
        if lote.estado in {"en_cola", "procesando"}:
            raise LoteComprobanteError("No se puede eliminar un lote activo o incierto")
        if await self._lote_tiene_emision_o_incertidumbre(lote_id):
            raise LoteComprobanteError(
                "No se puede eliminar un lote con comprobantes emitidos o inciertos"
            )

        self._registrar_evento_lote(
            lote_id=lote_id,
            accion="eliminar_lote",
            usuario_id=usuario_id,
            motivo=motivo,
            metadata_json={
                "lote_id_original": lote.id,
                "nombre_archivo": lote.nombre_archivo,
                "archivo_hash": lote.archivo_hash,
                "empresa_id": lote.empresa_id,
                "estado": lote.estado,
                "total_grupos": lote.total_grupos,
            },
        )
        await self.db.flush()
        await self.db.execute(
            update(LoteComprobanteEvento)
            .where(LoteComprobanteEvento.lote_id == lote_id)
            .values(lote_id=None, grupo_id=None)
        )
        try:
            await self.db.delete(lote)
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El lote recibió evidencia fiscal concurrente y no puede eliminarse"
            ) from exc

    async def compactar_lote(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        commit: bool = True,
    ) -> LoteComprobante:
        """Elimina filas detalladas de un lote cerrado conservando grupos y resumen."""
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        if lote.estado not in {
            "completado",
            "cerrado_reconciliado",
            "cerrado_con_descartes",
        }:
            raise LoteComprobanteError("Solo se pueden compactar lotes cerrados")
        if lote.compactado_at is not None:
            return lote

        result = await self.db.execute(
            delete(LoteComprobanteFila).where(LoteComprobanteFila.lote_id == lote_id)
        )
        lote.compactado_at = datetime.utcnow()
        self._registrar_evento_lote(
            lote_id=lote_id,
            accion="compactar_lote",
            usuario_id=usuario_id,
            motivo="Compactación para ahorro de almacenamiento",
            metadata_json={"filas_eliminadas": result.rowcount or 0},
        )
        if commit:
            await self.db.commit()
            await self.db.refresh(lote)
        else:
            await self.db.flush()
        return lote

    def _validar_lote_resoluble(
        self,
        lote: LoteComprobante,
        permitir_reconciliacion_tecnica: bool = False,
    ) -> None:
        """Bloquea acciones manuales sobre lotes activos, cerrados o inciertos."""
        if lote.estado in {"en_cola", "procesando"}:
            raise LoteComprobanteError("El lote está en proceso y no puede resolverse")
        if (
            lote.estado == "requiere_reconciliacion"
            and not permitir_reconciliacion_tecnica
        ):
            raise LoteComprobanteError(
                "El lote requiere reconciliación técnica antes de resolver pendientes"
            )
        if lote.estado in {
            "completado",
            "cerrado_reconciliado",
            "cerrado_con_descartes",
        }:
            raise LoteComprobanteError("El lote ya está cerrado")

    async def _obtener_grupos_para_resolver(
        self,
        lote_id: int,
        estados: set[str],
        grupo_ids: list[int] | None,
    ) -> list[LoteComprobanteGrupo]:
        """Obtiene grupos de un lote que pueden recibir una acción resolutiva."""
        filtros = [
            LoteComprobanteGrupo.lote_id == lote_id,
            LoteComprobanteGrupo.estado.in_(estados),
        ]
        if grupo_ids:
            filtros.append(LoteComprobanteGrupo.id.in_(grupo_ids))
        result = await self.db.execute(
            select(LoteComprobanteGrupo)
            .options(selectinload(LoteComprobanteGrupo.filas))
            .where(*filtros)
            .order_by(LoteComprobanteGrupo.orden, LoteComprobanteGrupo.id)
        )
        grupos = list(result.scalars().all())
        if grupo_ids and {grupo.id for grupo in grupos} != set(grupo_ids):
            raise LoteComprobanteError(
                "La selección contiene comprobantes que no están pendientes"
            )
        return grupos

    async def _obtener_grupo_para_resolver(
        self,
        lote_id: int,
        grupo_id: int,
        estados: set[str],
    ) -> LoteComprobanteGrupo:
        """Obtiene un único grupo resoluble por id."""
        grupos = await self._obtener_grupos_para_resolver(
            lote_id=lote_id,
            estados=estados,
            grupo_ids=[grupo_id],
        )
        if not grupos:
            raise LoteComprobanteError("No se encontró el comprobante pendiente")
        return grupos[0]

    async def _reclamar_grupo_para_reintento(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        grupo_id: int,
        operacion_id: int | None,
        owner_metadata_esperado: int | None,
        contextos_esperados: list[ContextoElegibilidadRece] | None,
        material_rece_confirmado: dict[str, Any],
        confirmacion_duplicado_logico: bool,
        solo_revalidar: bool = False,
        encolar: bool = False,
        operacion_remanente_id: int | None = None,
        reservar_remanente: ReservaRemanente | None = None,
    ) -> tuple[
        LoteComprobanteGrupo | None,
        list[ContextoElegibilidadRece],
    ]:
        """Valida ownership y, si corresponde, publica el claim pre-ARCA."""
        sistemas = None
        if operacion_remanente_id is not None:
            if not encolar or reservar_remanente is None:
                raise LoteComprobanteConflictoError(
                    "El remanente requiere comprobar los duplicados al encolar."
                )
            sistemas = {
                c.punto_venta_id: c.sistema_remanente
                for c in contextos_esperados or ()
                if c.sistema_remanente
            }
            if not sistemas:
                raise LoteComprobanteConflictoError(
                    "Volvé a revisar el punto de venta antes de emitir."
                )
        grupos_material = material_rece_confirmado.get("grupos")
        grupo_ids_declarados = material_rece_confirmado.get("grupo_ids")
        grupos_hash_declarado = material_rece_confirmado.get("grupos_hash")
        if (
            not isinstance(operacion_id, int)
            or isinstance(operacion_id, bool)
            or set(material_rece_confirmado) != {"grupo_ids", "grupos_hash", "grupos"}
            or not isinstance(grupos_material, list)
            or not isinstance(grupo_ids_declarados, list)
            or any(
                not isinstance(grupo_id, int) or isinstance(grupo_id, bool)
                for grupo_id in grupo_ids_declarados
            )
            or not isinstance(grupos_hash_declarado, str)
        ):
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El reintento no conserva ownership RECE completo."
            )
        campos_material_grupo = {
            "grupo_id",
            "empresa_id",
            "punto_venta_id",
            "punto_venta_numero",
            "ambiente",
            "elegibilidad_revision_id",
            "punto_venta_revision_fiscal",
            "tipo_comprobante",
            "payload_hash",
        }
        campos_enteros_material = campos_material_grupo - {"ambiente", "payload_hash"}
        if any(
            not isinstance(item, dict)
            or set(item) != campos_material_grupo
            or any(
                not isinstance(item.get(campo), int)
                or isinstance(item.get(campo), bool)
                for campo in campos_enteros_material
            )
            or item.get("ambiente") not in {"homologacion", "produccion"}
            or not isinstance(item.get("payload_hash"), str)
            or len(item["payload_hash"]) != 64
            for item in grupos_material
        ):
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El material RECE del reintento no es canónico."
            )
        try:
            grupo_ids_material = [int(item["grupo_id"]) for item in grupos_material]
            grupo_ids_normalizados = [int(item) for item in grupo_ids_declarados]
            puntos_ids = sorted(
                {int(item["punto_venta_id"]) for item in grupos_material}
            )
            tipos_por_grupo = {
                int(item["grupo_id"]): int(item["tipo_comprobante"])
                for item in grupos_material
            }
        except (KeyError, TypeError, ValueError) as exc:
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El material RECE del reintento contiene identidades inválidas."
            ) from exc
        if (
            not grupo_ids_material
            or grupo_id not in grupo_ids_material
            or len(grupo_ids_material) != len(set(grupo_ids_material))
            or grupo_ids_normalizados != grupo_ids_material
            or not puntos_ids
            or len(grupos_hash_declarado) != 64
            or hashlib.sha256(
                json.dumps(
                    grupos_material,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            != grupos_hash_declarado
        ):
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "La membresía RECE del reintento no es canónica."
            )

        if reservar_remanente is not None:
            await rollback_if_transaction_is_read_only(self.db)
        else:
            await self.db.rollback()
        elegibilidad = ElegibilidadReceService(self.db)
        try:
            async with AsyncExitStack() as stack:
                for punto_venta_id in puntos_ids:
                    await stack.enter_async_context(
                        elegibilidad.bloqueo_local_punto(
                            empresa_id=empresa_id,
                            punto_venta_id=punto_venta_id,
                        )
                    )

                # La evaluación de duplicados también bloquea el lote y enlaza
                # la operación raíz. Serializar antes de tomar esas dos filas.
                if reservar_remanente is not None:
                    await DuplicadosLotesService(self.db).adquirir_coordinacion(
                        empresa_id=empresa_id, ambiente=settings.arca_env
                    )

                materiales_por_contexto: dict[
                    tuple[int, str, int], list[dict[str, Any]]
                ] = {}
                for item in grupos_material:
                    clave_contexto = (
                        int(item["punto_venta_id"]),
                        str(item["ambiente"]),
                        int(item["tipo_comprobante"]),
                    )
                    materiales_por_contexto.setdefault(clave_contexto, []).append(item)
                for (
                    punto_venta_id,
                    ambiente,
                    tipo_comprobante,
                ), materiales_contexto in sorted(materiales_por_contexto.items()):
                    contexto_actual = (
                        await elegibilidad.exigir_contexto_preautorizacion(
                            empresa_id=empresa_id,
                            punto_venta_id=punto_venta_id,
                            ambiente=ambiente,
                            tipo_comprobante=tipo_comprobante,
                            bloquear=True,
                        )
                    )
                    if sistemas is not None:
                        contexto_actual = (
                            await elegibilidad.comprobar_revision_remanente(
                                contexto_actual,
                                materiales_contexto[0]["elegibilidad_revision_id"],
                                sistemas.get(punto_venta_id),
                            )
                        )
                    if any(
                        contexto_actual.punto_venta_numero != item["punto_venta_numero"]
                        or contexto_actual.elegibilidad_revision_id
                        != item["elegibilidad_revision_id"]
                        or contexto_actual.punto_venta_revision_fiscal
                        != item["punto_venta_revision_fiscal"]
                        for item in materiales_contexto
                    ):
                        raise LoteComprobanteConflictoError(
                            "La cabeza RECE cambió antes de reclamar el reintento."
                        )

                ids_operaciones = sorted(
                    {
                        operacion_id,
                        *(
                            [owner_metadata_esperado]
                            if owner_metadata_esperado is not None
                            else []
                        ),
                    }
                )
                filas_operaciones = list(
                    (
                        await self.db.execute(
                            select(
                                OperacionIdempotente,
                                OperacionIdempotente.response_json.is_(None).label(
                                    "respuesta_es_sql_null"
                                ),
                            )
                            .where(
                                OperacionIdempotente.id.in_(ids_operaciones),
                                OperacionIdempotente.empresa_id == empresa_id,
                                OperacionIdempotente.lote_id == lote_id,
                            )
                            .order_by(OperacionIdempotente.id)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    ).all()
                )
                operaciones = {int(fila[0].id): fila for fila in filas_operaciones}
                fila_operacion = operaciones.get(operacion_id)

                intentos = list(
                    (
                        await self.db.execute(
                            select(IntentoEmisionFiscal)
                            .where(
                                IntentoEmisionFiscal.operacion_id.in_(ids_operaciones)
                            )
                            .order_by(IntentoEmisionFiscal.id)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    )
                    .scalars()
                    .all()
                )
                guardas = list(
                    (
                        await self.db.execute(
                            select(PuntoVentaGuardaEmisionRece)
                            .where(
                                PuntoVentaGuardaEmisionRece.operacion_id.in_(
                                    ids_operaciones
                                )
                            )
                            .order_by(PuntoVentaGuardaEmisionRece.id)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    )
                    .scalars()
                    .all()
                )
                lote = (
                    await self.db.execute(
                        select(LoteComprobante)
                        .where(
                            LoteComprobante.id == lote_id,
                            LoteComprobante.empresa_id == empresa_id,
                        )
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                ).scalar_one_or_none()
                metadata = lote.metadata_json if lote is not None else None
                owner_actual = (
                    metadata.get("operacion_idempotente_id")
                    if isinstance(metadata, dict)
                    else None
                )
                operacion = fila_operacion[0] if fila_operacion is not None else None
                respuesta_es_sql_null = bool(
                    fila_operacion[1] if fila_operacion is not None else False
                )
                if (
                    lote is None
                    or not isinstance(metadata, dict)
                    or (
                        owner_actual is not None
                        and (
                            not isinstance(owner_actual, int)
                            or isinstance(owner_actual, bool)
                        )
                    )
                    or owner_actual != owner_metadata_esperado
                    or operacion is None
                    or operacion.tipo_operacion != "reintentar_fallidos_lote"
                    or not IdempotenciaFiscalService.operacion_conserva_ownership_pre_arca(
                        operacion,
                        respuesta_es_sql_null=respuesta_es_sql_null,
                        lote_background=False,
                        material_rece=material_rece_confirmado,
                    )
                    or any(
                        intento.operacion_id == operacion_id
                        and intento.estado in {"en_proceso", "requiere_reconciliacion"}
                        for intento in intentos
                    )
                    or any(
                        guarda.operacion_id == operacion_id
                        and guarda.fase in FASES_GUARDA_RECE_ACTIVAS
                        for guarda in guardas
                    )
                ):
                    if operacion_remanente_id is not None:
                        raise LoteComprobanteConflictoError(
                            "El lote cambió desde que abriste la revisión."
                        )
                    raise LoteComprobanteConflictoError(
                        "El reintento perdió el ownership idempotente antes de ARCA."
                    )

                contextos_actuales = await elegibilidad.validar_grupos_lote(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    grupo_ids=grupo_ids_material,
                    tipo_comprobante_por_grupo=tipos_por_grupo,
                    material_confirmado=grupos_material,
                    sistemas_remanente=sistemas,
                    bloquear=True,
                )
                await elegibilidad.validar_operacion_para_continuar(
                    operacion_id=operacion_id,
                    empresa_id=empresa_id,
                    contextos_esperados=contextos_actuales,
                )
                if contextos_esperados is not None and (
                    elegibilidad.calcular_digest_contextos(contextos_actuales)
                    != elegibilidad.calcular_digest_contextos(contextos_esperados)
                ):
                    raise LoteComprobanteConflictoError(
                        "La membresía RECE cambió después de confirmar el reintento."
                    )

                if owner_metadata_esperado is None:
                    if metadata.get("pf19b_rece_material") is not None:
                        raise LoteComprobanteConflictoError(
                            "El lote conserva material RECE sin operación propietaria."
                        )
                elif owner_metadata_esperado == operacion_id:
                    if (
                        metadata.get("pf19b_rece_material") != material_rece_confirmado
                        or metadata.get("confirmacion_duplicado_logico")
                        is not confirmacion_duplicado_logico
                    ):
                        raise LoteComprobanteConflictoError(
                            "El material durable del reintento fue modificado."
                        )
                else:
                    fila_anterior = operaciones.get(owner_metadata_esperado)
                    operacion_anterior = (
                        fila_anterior[0] if fila_anterior is not None else None
                    )
                    respuesta_anterior = (
                        operacion_anterior.response_json
                        if operacion_anterior is not None
                        else None
                    )
                    lote_respuesta = (
                        respuesta_anterior.get("lote")
                        if isinstance(respuesta_anterior, dict)
                        else None
                    )
                    metadata_respuesta = (
                        lote_respuesta.get("metadata_json")
                        if isinstance(lote_respuesta, dict)
                        else None
                    )
                    if (
                        operacion_anterior is None
                        or operacion_anterior.tipo_operacion
                        not in {"procesar_lote", "reintentar_fallidos_lote"}
                        or operacion_anterior.estado
                        not in {
                            "finalizado",
                            "fallido",
                            "fallido_verificado",
                            "rechazado_arca",
                        }
                        or not isinstance(metadata_respuesta, dict)
                        or metadata_respuesta.get("operacion_idempotente_id")
                        != owner_metadata_esperado
                        or metadata_respuesta.get("pf19b_rece_material")
                        != metadata.get("pf19b_rece_material")
                        or any(
                            guarda.operacion_id == owner_metadata_esperado
                            and guarda.fase in FASES_GUARDA_RECE_ACTIVAS
                            for guarda in guardas
                        )
                        or any(
                            intento.operacion_id == owner_metadata_esperado
                            and intento.estado
                            in {"en_proceso", "requiere_reconciliacion"}
                            for intento in intentos
                        )
                    ):
                        raise LoteComprobanteConflictoError(
                            "El lote conserva un owner fiscal previo no transferible."
                        )

                if solo_revalidar:
                    grupo_revalidado = (
                        await self.db.execute(
                            select(LoteComprobanteGrupo)
                            .options(selectinload(LoteComprobanteGrupo.filas))
                            .where(
                                LoteComprobanteGrupo.id == grupo_id,
                                LoteComprobanteGrupo.lote_id == lote_id,
                                LoteComprobanteGrupo.empresa_id == empresa_id,
                                LoteComprobanteGrupo.estado == "reintentando",
                            )
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    ).scalar_one_or_none()
                    if grupo_revalidado is None:
                        raise LoteComprobanteConflictoError(
                            "El grupo perdió el claim antes de reservar la emisión."
                        )
                    return grupo_revalidado, contextos_actuales

                if encolar:
                    self._validar_lote_resoluble(lote)
                    if operacion_remanente_id is not None:
                        from app.services.reconciliacion_lote_service import (
                            ReconciliacionLoteService,
                        )

                        assert reservar_remanente is not None
                        confirmacion_duplicado_logico, _ = await reservar_remanente()
                        try:
                            await ReconciliacionLoteService(self.db).exigir_remanente(
                                lote_id,
                                empresa_id,
                                operacion.usuario_id,
                                operacion_remanente_id,
                                grupo_ids_material,
                                reserva_id=operacion_id,
                                sistemas=sistemas,
                            )
                        except PermissionError as exc:
                            raise LoteComprobanteConflictoError(str(exc)) from exc
                        puntos = []
                        for c in contextos_actuales:
                            vigente = await elegibilidad.exigir_contexto_actual(
                                empresa_id=empresa_id,
                                punto_venta_id=c.punto_venta_id,
                                ambiente=c.ambiente,
                                bloquear=True,
                            )
                            puntos.append(
                                {
                                    "punto_venta_id": c.punto_venta_id,
                                    "sistema_arca": c.sistema_remanente,
                                    "revision_original_id": c.elegibilidad_revision_id,
                                    "revision_comprobada_id": vigente.elegibilidad_revision_id,
                                }
                            )
                        self._registrar_evento_lote(
                            lote_id,
                            "remanente_encolado",
                            operacion.usuario_id,
                            metadata_json={
                                "puntos": puntos,
                                "operacion_origen_id": operacion_remanente_id,
                                "operacion_id": operacion_id,
                                "grupo_ids": sorted(grupo_ids_material),
                            },
                        )
                    # Ningún pendiente fuera de la selección puede entrar en el worker.
                    pendientes_ajenos = await self.db.scalar(
                        select(LoteComprobanteGrupo.id)
                        .where(
                            LoteComprobanteGrupo.lote_id == lote_id,
                            LoteComprobanteGrupo.estado == "validado",
                            LoteComprobanteGrupo.id.not_in(grupo_ids_material),
                        )
                        .limit(1)
                    )
                    if pendientes_ajenos is not None:
                        raise LoteComprobanteConflictoError(
                            "El lote tiene pendientes distintos de la selección confirmada."
                        )
                    reclamados = await self.db.execute(
                        update(LoteComprobanteGrupo)
                        .where(
                            LoteComprobanteGrupo.id.in_(grupo_ids_material),
                            LoteComprobanteGrupo.lote_id == lote_id,
                            LoteComprobanteGrupo.empresa_id == empresa_id,
                            LoteComprobanteGrupo.estado == "fallido",
                            LoteComprobanteGrupo.duplicados_reserva_operacion_id
                            == operacion_id,
                            LoteComprobanteGrupo.comprobante_id.is_(None),
                            LoteComprobanteGrupo.cae.is_(None),
                        )
                        .values(
                            estado="validado",
                            mensajes_json=["Pendiente del reintento confirmado."],
                        )
                    )
                    if reclamados.rowcount != len(grupo_ids_material):
                        raise LoteComprobanteConflictoError(
                            "La selección cambió antes de encolar el reintento."
                        )
                    metadata_nueva = dict(metadata)
                    metadata_nueva.update(
                        {
                            "operacion_idempotente_id": operacion_id,
                            "confirmacion_duplicado_logico": confirmacion_duplicado_logico,
                            "pf19b_rece_material": material_rece_confirmado,
                            "reintento_background": True,
                        }
                    )
                    if operacion_remanente_id is not None:
                        metadata_nueva["remanente_operacion_id"] = operacion_id
                    else:
                        metadata_nueva.pop("remanente_operacion_id", None)
                    lote.metadata_json = metadata_nueva
                    lote.estado = "en_cola"
                    lote.procesamiento_async = True
                    lote.modo_procesamiento = "background"
                    lote.started_at = None
                    lote.finished_at = None
                    lote.mensaje_resumen = "El reintento quedó en cola. Podés seguir su progreso desde este lote."
                    await self.db.flush()
                    await self._actualizar_contadores_lote(lote)
                    operacion.response_json = LoteProcesamientoResponse(
                        lote=LoteComprobanteResponse.model_validate(lote),
                        mensaje=lote.mensaje_resumen,
                        en_progreso=True,
                    ).model_dump(mode="json")
                    self._registrar_evento_lote(
                        lote_id=lote_id,
                        accion="reintento_encolado",
                        usuario_id=operacion.usuario_id,
                        metadata_json={"seleccionados": len(grupo_ids_material)},
                    )
                    await self.db.commit()
                    return None, contextos_actuales

                metadata_nueva = dict(metadata)
                metadata_nueva["operacion_idempotente_id"] = operacion_id
                metadata_nueva["confirmacion_duplicado_logico"] = (
                    confirmacion_duplicado_logico
                )
                metadata_nueva["pf19b_rece_material"] = material_rece_confirmado
                lote.metadata_json = metadata_nueva
                result = await self.db.execute(
                    update(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.id == grupo_id,
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.estado == "fallido",
                        LoteComprobanteGrupo.duplicados_reserva_operacion_id
                        == operacion_id,
                    )
                    .values(
                        estado="reintentando",
                        mensajes_json=["Reintento de emisión en curso."],
                    )
                )
                if result.rowcount != 1:
                    await self.db.rollback()
                    raise LoteComprobanteConflictoError(
                        "Otro reintento reclamó el grupo de forma concurrente."
                    )
                await self.db.flush()
                await self.db.commit()
        except (ElegibilidadReceError, DuplicadosLoteError) as exc:
            await self.db.rollback()
            raise LoteComprobanteConflictoError(exc.mensaje) from exc
        except LoteComprobanteConflictoError:
            await self.db.rollback()
            raise
        except BaseException:
            if reservar_remanente is not None and self.db.in_transaction():
                await self.db.rollback()
            raise

        return (
            await self._obtener_grupo_para_resolver(
                lote_id=lote_id,
                grupo_id=grupo_id,
                estados={"reintentando"},
            ),
            contextos_actuales,
        )

    async def _reclamar_grupo_para_accion_resolutiva(
        self,
        lote_id: int,
        grupo_id: int,
        estados: set[str],
        estado_claim: str,
        mensaje_error: str,
    ) -> LoteComprobanteGrupo:
        """Toma un grupo con transición condicional antes de resolverlo."""
        result = await self.db.execute(
            update(LoteComprobanteGrupo)
            .where(
                LoteComprobanteGrupo.id == grupo_id,
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobanteGrupo.estado.in_(estados),
            )
            .values(estado=estado_claim)
        )
        if result.rowcount != 1:
            raise LoteComprobanteError(mensaje_error)

        await self.db.flush()
        return await self._obtener_grupo_para_resolver(
            lote_id=lote_id,
            grupo_id=grupo_id,
            estados={estado_claim},
        )

    async def _marcar_reintento_fallido(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        grupo_id: int,
        exc: Exception,
    ) -> None:
        """Persiste un reintento fallido y actualiza el resumen del lote."""
        logger.exception("Error reintentando grupo fallido %s", grupo_id)
        await self.db.rollback()
        grupo = await self._obtener_grupo_para_resolver(
            lote_id=lote_id,
            grupo_id=grupo_id,
            estados={"reintentando", "fallido"},
        )
        mensaje = (
            "No se pudo completar el reintento antes de solicitar CAE. "
            "El detalle técnico quedó registrado en logs privados."
        )
        grupo.estado = "fallido"
        grupo.mensajes_json = [mensaje]
        await self._marcar_filas(grupo, "fallido", grupo.mensajes_json)
        self._registrar_evento_lote(
            lote_id=lote_id,
            accion="reintentar_fallido",
            usuario_id=usuario_id,
            grupo_id=grupo_id,
            metadata_json={
                "resultado": "fallido",
                "categoria_error": "reintento_pre_arca",
            },
        )
        await self.db.flush()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        await self._actualizar_estado_lote(lote)
        await self.db.commit()

    async def _marcar_reintento_requiere_reconciliacion(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        usuario_id: int | None,
        grupo_id: int,
        operacion_id: int | None,
        resultado: EmitirComprobanteResponse | None,
    ) -> None:
        """Reconstruye un bloqueo durable tras un fallo local post-ARCA."""
        logger.exception(
            "Fallo local post-ARCA al cerrar reintento del grupo %s",
            grupo_id,
        )
        await self.db.rollback()

        grupo = await self._obtener_grupo_para_resolver(
            lote_id=lote_id,
            grupo_id=grupo_id,
            estados={"reintentando", "requiere_reconciliacion"},
        )
        intento_query = select(IntentoEmisionFiscal).where(
            IntentoEmisionFiscal.lote_id == lote_id,
            IntentoEmisionFiscal.grupo_id == grupo_id,
        )
        if operacion_id is not None:
            intento_query = intento_query.where(
                IntentoEmisionFiscal.operacion_id == operacion_id
            )
        intento = (
            await self.db.execute(
                intento_query.order_by(IntentoEmisionFiscal.id.desc()).limit(1)
            )
        ).scalar_one_or_none()
        guarda = None
        if intento is not None and intento.guarda_rece_id is not None:
            guarda = await self.db.get(
                PuntoVentaGuardaEmisionRece,
                intento.guarda_rece_id,
            )

        mensaje = (
            "ARCA pudo haber autorizado el comprobante, pero FactuFlow no pudo "
            "completar el registro local. No lo reintentes hasta reconciliarlo."
        )
        numero_conocido = resultado.numero if resultado and resultado.numero else None
        cae_conocido = resultado.cae if resultado else None
        if intento is not None:
            numero_conocido = numero_conocido or intento.numero_planificado
            cae_conocido = cae_conocido or intento.cae

        grupo.estado = "requiere_reconciliacion"
        grupo.numero_asignado = numero_conocido
        grupo.cae = cae_conocido
        grupo.comprobante_id = None
        grupo.mensajes_json = [mensaje]
        await self._marcar_filas(
            grupo,
            "requiere_reconciliacion",
            grupo.mensajes_json,
        )

        if intento is None or guarda is None or resultado is None:
            raise SQLAlchemyTimeoutError(
                "No se pudo reconstruir el grafo fiscal post-ARCA del reintento."
            )
        respuesta_bloqueante = resultado.model_copy(
            update={
                "exito": False,
                "comprobante_id": None,
                "mensaje": mensaje,
                "errores": [mensaje],
                "requiere_reconciliacion": True,
                "categoria_error": "post_arca_persistencia",
            }
        )
        await self.facturacion_service._persistir_intento_y_guarda_rece(
            idempotencia=IdempotenciaFiscalService(self.db),
            intento=intento,
            respuesta=respuesta_bloqueante,
            guarda=guarda,
            fase="reconciliacion",
            commit=False,
            contexto="reintento_post_arca_capa_lote",
        )

        self._registrar_evento_lote(
            lote_id=lote_id,
            accion="reintentar_fallido",
            usuario_id=usuario_id,
            grupo_id=grupo_id,
            metadata_json={
                "resultado": "requiere_reconciliacion",
                "categoria_error": "post_arca_persistencia",
            },
        )
        await self.db.flush()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        await self._actualizar_estado_lote(lote)
        await self.db.commit()

    @staticmethod
    def _validar_reconciliacion_sin_numeros_duplicados(
        comprobantes: list[dict[str, Any]],
    ) -> None:
        """Evita cerrar más de un grupo contra el mismo comprobante externo."""
        claves_vistas: set[tuple[int, int, int]] = set()
        for item in comprobantes:
            try:
                clave = (
                    int(item["tipo_comprobante"]),
                    int(item["punto_venta_numero"]),
                    int(item["numero"]),
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise LoteComprobanteError(
                    "Los datos de comprobante externo no son válidos"
                ) from exc

            if clave in claves_vistas:
                raise LoteComprobanteError(
                    "No podés reconciliar dos grupos con el mismo comprobante externo"
                )
            claves_vistas.add(clave)

    def _validar_datos_reconciliacion_externa(
        self,
        grupo: LoteComprobanteGrupo,
        request: EmitirComprobanteRequest,
        item: dict[str, Any],
    ) -> None:
        """Confirma que el usuario está reconciliando el grupo correcto."""
        fecha = self._parse_date(item.get("fecha_emision"))
        total = self._parse_decimal(item.get("total"))
        if total is None:
            raise LoteComprobanteError("El total informado no es válido")
        total = self._redondear_centavos(total)
        if int(item["tipo_comprobante"]) != request.tipo_comprobante:
            raise LoteComprobanteError("El tipo informado no coincide con el lote")
        if int(item["punto_venta_numero"]) != int(grupo.punto_venta_numero or 0):
            raise LoteComprobanteError(
                "El punto de venta informado no coincide con el lote"
            )
        if fecha != request.fecha_emision:
            raise LoteComprobanteError("La fecha informada no coincide con el lote")
        if total != self._redondear_centavos(Decimal(str(grupo.total_estimado))):
            raise LoteComprobanteError("El total informado no coincide con el lote")

    def _validar_consulta_arca_externa(
        self,
        empresa: Empresa,
        grupo: LoteComprobanteGrupo,
        request: EmitirComprobanteRequest,
        item: dict[str, Any],
        consulta_arca,
    ) -> None:
        """Valida que ARCA confirme exactamente el comprobante externo."""
        if not getattr(consulta_arca, "datos_basicos_completos", True):
            raise LoteComprobanteError(
                "ARCA devolvió datos incompletos del comprobante"
            )
        fecha_esperada = self._parse_date(item.get("fecha_emision"))
        total_esperado = self._parse_decimal(item.get("total"))
        if total_esperado is None:
            raise LoteComprobanteError("El total informado no es válido")
        total_esperado = self._redondear_centavos(total_esperado)
        fecha_arca = self._parse_arca_yyyymmdd(str(consulta_arca.fecha_cbte))
        total_arca = self._redondear_centavos(Decimal(str(consulta_arca.imp_total)))
        cae_informado = str(item.get("cae") or "").strip()
        try:
            tipo_doc_arca = int(consulta_arca.tipo_doc)
            tipo_doc_esperado = int(request.tipo_documento)
        except (TypeError, ValueError) as exc:
            raise LoteComprobanteError(
                "ARCA no devolvió un tipo de documento de receptor válido"
            ) from exc
        nro_doc_arca = clean_cuit(str(consulta_arca.nro_doc or ""))
        nro_doc_esperado = clean_cuit(str(request.numero_documento or ""))

        if consulta_arca.resultado != "A":
            raise LoteComprobanteError("ARCA no informa el comprobante como autorizado")
        if not str(consulta_arca.cae or "").strip():
            raise LoteComprobanteError("ARCA no devolvió un CAE válido")
        if not str(consulta_arca.cae_vencimiento or "").strip():
            raise LoteComprobanteError("ARCA no devolvió vencimiento de CAE válido")
        if clean_cuit(str(consulta_arca.cuit_emisor)) != clean_cuit(empresa.cuit):
            raise LoteComprobanteError(
                "El comprobante consultado no pertenece al emisor activo"
            )
        if int(consulta_arca.tipo_cbte) != int(item["tipo_comprobante"]):
            raise LoteComprobanteError("ARCA devolvió otro tipo de comprobante")
        if int(consulta_arca.punto_venta) != int(item["punto_venta_numero"]):
            raise LoteComprobanteError("ARCA devolvió otro punto de venta")
        if int(consulta_arca.numero) != int(item["numero"]):
            raise LoteComprobanteError("ARCA devolvió otro número de comprobante")
        if tipo_doc_arca != tipo_doc_esperado:
            raise LoteComprobanteError(
                "El tipo de documento del receptor informado por ARCA no coincide con el lote"
            )
        if nro_doc_arca != nro_doc_esperado:
            raise LoteComprobanteError(
                "El número de documento del receptor informado por ARCA no coincide con el lote"
            )
        if fecha_arca != fecha_esperada:
            raise LoteComprobanteError(
                "La fecha fiscal de ARCA no coincide con el lote"
            )
        if total_arca != total_esperado:
            raise LoteComprobanteError(
                "El total autorizado en ARCA no coincide con el lote"
            )
        if cae_informado and cae_informado != str(consulta_arca.cae):
            raise LoteComprobanteError("El CAE informado no coincide con ARCA")
        if total_esperado != self._redondear_centavos(
            Decimal(str(grupo.total_estimado))
        ):
            raise LoteComprobanteError("El total informado no coincide con el grupo")

    async def _crear_o_vincular_comprobante_externo(
        self,
        empresa: Empresa,
        request: EmitirComprobanteRequest,
        punto_venta_numero: int,
        numero: int,
        cae: str,
        cae_vencimiento: str,
    ) -> Comprobante:
        """Crea o vincula el comprobante local emitido externamente."""
        punto_venta = await self._obtener_punto_venta_por_numero(
            empresa_id=empresa.id,
            numero=punto_venta_numero,
        )
        if punto_venta is None:
            raise LoteComprobanteError(
                "El punto de venta externo no está cargado para el emisor activo"
            )
        totales = self.facturacion_service._calcular_totales(request.items)
        total_request = self._redondear_centavos(totales["total"])

        result = await self.db.execute(
            select(Comprobante).where(
                Comprobante.empresa_id == empresa.id,
                Comprobante.punto_venta_id == punto_venta.id,
                Comprobante.tipo_comprobante == request.tipo_comprobante,
                Comprobante.numero == numero,
            )
        )
        existente = result.scalar_one_or_none()
        if existente is not None:
            grupo_vinculado_id = await self.db.scalar(
                select(LoteComprobanteGrupo.id)
                .where(LoteComprobanteGrupo.comprobante_id == existente.id)
                .limit(1)
            )
            if grupo_vinculado_id is not None:
                raise LoteComprobanteError(
                    "El comprobante externo ya está vinculado a otro grupo del lote"
                )
            if (
                existente.estado != "autorizado"
                or existente.cae != cae
                or existente.fecha_emision != request.fecha_emision
                or self._redondear_centavos(Decimal(str(existente.total)))
                != total_request
            ):
                raise LoteComprobanteError(
                    "Ya existe un comprobante local con ese número y datos distintos"
                )
            return existente

        resultado_arca = ResultadoArcaExterno(
            cae=cae,
            cae_vencimiento=cae_vencimiento,
        )
        return await self.facturacion_service._guardar_comprobante(
            request,
            numero,
            totales,
            resultado_arca,
            punto_venta,
            origen_emision="arca_web",
            commit=False,
        )

    async def _obtener_punto_venta_por_numero(
        self, empresa_id: int, numero: int
    ) -> PuntoVenta | None:
        """Busca un punto de venta del emisor por número."""
        result = await self.db.execute(
            select(PuntoVenta).where(
                PuntoVenta.empresa_id == empresa_id,
                PuntoVenta.numero == numero,
            )
        )
        return result.scalar_one_or_none()

    async def _lote_tiene_emision_o_incertidumbre(self, lote_id: int) -> bool:
        """Indica si un lote ya tiene evidencia fiscal que impide borrado físico."""
        result = await self.db.execute(
            select(func.count())
            .select_from(LoteComprobanteGrupo)
            .where(
                LoteComprobanteGrupo.lote_id == lote_id,
                (
                    LoteComprobanteGrupo.estado.in_(
                        {
                            "autorizado",
                            "autorizado_externo",
                            "requiere_reconciliacion",
                            "reintentando",
                        }
                    )
                    | LoteComprobanteGrupo.comprobante_id.is_not(None)
                    | LoteComprobanteGrupo.cae.is_not(None)
                ),
            )
        )
        return int(result.scalar_one() or 0) > 0

    async def _lote_tiene_intentos(self, lote_id: int) -> bool:
        """Protege la auditoría durable ante cualquier intento fiscal del lote."""
        result = await self.db.execute(
            select(func.count())
            .select_from(IntentoEmisionFiscal)
            .where(IntentoEmisionFiscal.lote_id == lote_id)
        )
        return int(result.scalar_one() or 0) > 0

    def _registrar_evento_lote(
        self,
        lote_id: int,
        accion: str,
        usuario_id: int | None,
        motivo: str | None = None,
        grupo_id: int | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> None:
        """Agrega un evento auditable del lote en la sesión actual."""
        self.db.add(
            LoteComprobanteEvento(
                lote_id=lote_id,
                grupo_id=grupo_id,
                usuario_id=usuario_id,
                accion=accion,
                motivo=motivo,
                metadata_json=metadata_json,
            )
        )

    @staticmethod
    def _parse_arca_yyyymmdd(value: str) -> date:
        """Convierte una fecha ARCA `YYYYMMDD` a `date`."""
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))

    def _crear_mensaje_confirmacion_fecha_fiscal(
        self, fechas: list[str], puntos_venta: list[int]
    ) -> str:
        """Construye el texto de confirmación fiscal irreversible."""
        if not fechas:
            return "No hay comprobantes pendientes con fecha fiscal para confirmar."
        fechas_label = ", ".join(
            date.fromisoformat(fecha[:10]).strftime("%d/%m/%y") for fecha in fechas
        )
        fecha_texto = (
            f"fecha {fechas_label}" if len(fechas) == 1 else f"fechas {fechas_label}"
        )
        punto_texto = ""
        if puntos_venta:
            punto_label = ", ".join(f"{punto:04d}" for punto in puntos_venta)
            punto_texto = (
                f" para el punto de venta {punto_label}"
                if len(puntos_venta) == 1
                else f" para los puntos de venta {punto_label}"
            )
        return (
            f"Está seguro que quiere emitir comprobantes con {fecha_texto}{punto_texto}? "
            "Recuerde que luego no podrá emitir comprobantes con fecha anterior para ese mismo punto de venta."
        )

    def _calcular_totales_payloads(
        self, filas: list[tuple[dict[str, Any] | None, int | None, Decimal]]
    ) -> dict[str, Decimal | int]:
        """Calcula totales fiscales desde los payloads ya validados."""
        totales: dict[str, Decimal | int] = {
            "comprobantes": 0,
            "neto": Decimal("0"),
            "iva21": Decimal("0"),
            "iva105": Decimal("0"),
            "iva27": Decimal("0"),
            "total": Decimal("0"),
            "valores_invalidos": 0,
        }
        for payload, _, total_estimado in filas:
            try:
                request = EmitirComprobanteRequest.model_validate(payload)
            except PydanticValidationError:
                totales["valores_invalidos"] = int(totales["valores_invalidos"]) + 1
                continue

            try:
                estimado = self._parse_decimal(total_estimado)
                if total_estimado is not None and (estimado is None or estimado < 0):
                    raise InvalidOperation
                preparado = self.facturacion_service.preparar_importes(request.items)
                nuevos = {
                    "neto": (Decimal(totales["neto"]) + preparado["subtotal"]).quantize(
                        Decimal("0.01")
                    ),
                    "iva21": (Decimal(totales["iva21"]) + preparado["iva_21"]).quantize(
                        Decimal("0.01")
                    ),
                    "iva105": (
                        Decimal(totales["iva105"]) + preparado["iva_10_5"]
                    ).quantize(Decimal("0.01")),
                    "iva27": (Decimal(totales["iva27"]) + preparado["iva_27"]).quantize(
                        Decimal("0.01")
                    ),
                    "total": (Decimal(totales["total"]) + preparado["total"]).quantize(
                        Decimal("0.01")
                    ),
                }
                if not all(valor.is_finite() for valor in nuevos.values()):
                    raise InvalidOperation
            except (DecimalException, ValidationError):
                totales["valores_invalidos"] = int(totales["valores_invalidos"]) + 1
                continue
            totales.update(nuevos)
            totales["comprobantes"] = int(totales["comprobantes"]) + 1
        return totales

    @staticmethod
    def _round_money(value: Decimal) -> Decimal:
        """Redondea importes a centavos."""
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    async def _exigir_contextos_rece_grupos(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        grupos: list[LoteComprobanteGrupo],
        operacion_id: int | None,
        contextos_esperados: list[ContextoElegibilidadRece] | None = None,
        material_confirmado: dict[str, Any] | None = None,
    ) -> list[ContextoElegibilidadRece]:
        """Valida membresía completa, PF-19A y operación antes de cualquier ARCA."""
        if operacion_id is None or not grupos:
            raise LoteComprobanteError(
                "El lote no tiene una operación y snapshots RECE emitibles."
            )
        puntos_ids = sorted(
            {
                int(grupo.punto_venta_id)
                for grupo in grupos
                if grupo.punto_venta_id is not None
            }
        )
        if len(puntos_ids) == 0 or any(
            grupo.punto_venta_id is None for grupo in grupos
        ):
            raise LoteComprobanteError(
                "El lote es legacy y debe revalidarse antes de emitir."
            )
        material_actual = await self.calcular_material_idempotente_grupos(
            lote_id=lote_id,
            empresa_id=empresa_id,
            grupo_ids=[int(grupo.id) for grupo in grupos],
        )
        material_confirmado = material_confirmado or material_actual
        if (
            material_confirmado.get("grupo_ids") != material_actual["grupo_ids"]
            or material_confirmado.get("grupos_hash") != material_actual["grupos_hash"]
        ):
            raise LoteComprobanteError(
                "El material fiscal del lote cambió después de confirmarse."
            )

        elegibilidad = ElegibilidadReceService(self.db)
        try:
            async with AsyncExitStack() as stack:
                for punto_venta_id in puntos_ids:
                    await stack.enter_async_context(
                        elegibilidad.bloqueo_local_punto(
                            empresa_id=empresa_id,
                            punto_venta_id=punto_venta_id,
                        )
                    )
                contextos = await elegibilidad.validar_grupos_lote(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    grupo_ids=[int(grupo.id) for grupo in grupos],
                    tipo_comprobante_por_grupo={
                        int(grupo.id): int(grupo.tipo_comprobante)
                        for grupo in grupos
                        if grupo.tipo_comprobante is not None
                    },
                    material_confirmado=list(material_confirmado.get("grupos") or []),
                    sistemas_remanente=await elegibilidad.sistemas_remanente_encolado(
                        operacion_id, lote_id, empresa_id
                    ),
                    bloquear=True,
                )
                if contextos_esperados is not None and (
                    elegibilidad.calcular_digest_contextos(contextos)
                    != elegibilidad.calcular_digest_contextos(contextos_esperados)
                ):
                    raise ElegibilidadReceError(
                        "La membresía RECE del lote cambió después de confirmarla."
                    )
                await elegibilidad.validar_operacion_para_continuar(
                    operacion_id=operacion_id,
                    empresa_id=empresa_id,
                    contextos_esperados=contextos,
                )
        except ElegibilidadReceError as exc:
            raise LoteComprobanteError(exc.mensaje) from exc
        return contextos

    @staticmethod
    def _contexto_rece_de_grupo(
        grupo: LoteComprobanteGrupo,
        contextos: list[ContextoElegibilidadRece],
    ) -> ContextoElegibilidadRece:
        """Obtiene el contexto exacto capturado por un grupo ya validado."""
        for contexto in contextos:
            if (
                contexto.punto_venta_id == grupo.punto_venta_id
                and contexto.ambiente == grupo.ambiente
                and contexto.elegibilidad_revision_id
                == grupo.punto_venta_elegibilidad_revision_id
                and contexto.punto_venta_revision_fiscal
                == grupo.punto_venta_revision_fiscal
            ):
                return contexto
        raise LoteComprobanteError(
            "El grupo no pertenece al snapshot RECE confirmado por la operación."
        )

    async def procesar_lote(
        self,
        lote_id: int,
        empresa_id: int,
        reanudar: bool = False,
        operacion_id: int | None = None,
        usuario_id: int | None = None,
        confirmacion_duplicado_logico: bool = False,
        contextos_rece: list[ContextoElegibilidadRece] | None = None,
        material_rece_confirmado: dict[str, Any] | None = None,
        fase_solicitud_arca: FaseSolicitudArca | None = None,
    ) -> LoteComprobante:
        """Procesa un lote válido, en forma sincrónica o desde background."""
        fase_solicitud_arca = fase_solicitud_arca or FaseSolicitudArca()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        if operacion_id is None:
            operacion_id = (lote.metadata_json or {}).get("operacion_idempotente_id")
        if material_rece_confirmado is None:
            material_guardado = (lote.metadata_json or {}).get("pf19b_rece_material")
            if isinstance(material_guardado, dict):
                material_rece_confirmado = material_guardado
        operacion_duplicados = None
        if isinstance(operacion_id, int) and not isinstance(operacion_id, bool):
            operacion_duplicados = (
                await self.db.execute(
                    select(OperacionIdempotente).where(
                        OperacionIdempotente.id == operacion_id,
                        OperacionIdempotente.empresa_id == empresa_id,
                        OperacionIdempotente.lote_id == lote_id,
                    )
                )
            ).scalar_one_or_none()
        if operacion_duplicados is not None:
            control_duplicados = operacion_duplicados.control_duplicados_json
            if (
                operacion_duplicados.duplicados_version != "duplicados_lotes/v2"
                or not isinstance(control_duplicados, dict)
                or control_duplicados.get("version") != "duplicados_lotes/v2"
            ):
                raise LoteComprobanteError(
                    "La operación legacy no conserva evidencia v2 comprobable. "
                    "No se solicitó CAE."
                )
            seleccion_original = control_duplicados.get("seleccion_original")
            if not isinstance(seleccion_original, list) or not seleccion_original:
                raise LoteComprobanteError(
                    "La operación no conserva su selección original de duplicados."
                )
            if control_duplicados.get("aceptacion_requerida") and (
                control_duplicados.get("estado") != "aceptada"
            ):
                raise LoteComprobanteError(
                    "La operación requiere una aceptación de duplicados vigente."
                )
            confirmacion_duplicado_logico = bool(
                control_duplicados.get("aceptacion_requerida")
            )
            if usuario_id is None:
                usuario_id = operacion_duplicados.usuario_id
            operacion_id_coordinada = int(operacion_duplicados.id)
            aceptacion_durable = control_duplicados.get("aceptacion_id")
            solicitante_durable = operacion_duplicados.solicitante_nombre_snapshot
            grupos_enviables_ids = list(
                (
                    await self.db.execute(
                        select(LoteComprobanteGrupo.id).where(
                            LoteComprobanteGrupo.lote_id == lote_id,
                            LoteComprobanteGrupo.empresa_id == empresa_id,
                            LoteComprobanteGrupo.estado == "validado",
                        )
                    )
                ).scalars()
            )
            try:
                await rollback_if_transaction_is_read_only(self.db)
            except DatabaseTransactionBoundaryError as exc:
                raise LoteComprobanteConflictoError(
                    "No se pudo acreditar la frontera previa al claim del worker."
                ) from exc
            control_actual, _aceptacion_id, aceptada = await DuplicadosLotesService(
                self.db
            ).evaluar_y_reservar(
                operacion_id=operacion_id_coordinada,
                lote_id=lote_id,
                empresa_id=empresa_id,
                estados={"validado"},
                grupo_ids=grupos_enviables_ids or None,
                aceptacion_recibida=(
                    str(aceptacion_durable)
                    if isinstance(aceptacion_durable, str)
                    else None
                ),
                solicitante_nombre=solicitante_durable,
                reservar=True,
                ambiente=settings.arca_env,
            )
            if control_actual.get("bloqueo_operacion_ajena") or (
                control_actual.get("aceptacion_requerida") and not aceptada
            ):
                raise LoteDuplicadosEvidenciaCambioError(
                    "La evidencia cambió antes de tomar el lote.",
                    control=control_actual,
                )
            lote = await self.obtener_lote_resumen(lote_id, empresa_id)
            operacion_duplicados = (
                await self.db.execute(
                    select(OperacionIdempotente).where(
                        OperacionIdempotente.id == operacion_id_coordinada,
                        OperacionIdempotente.empresa_id == empresa_id,
                        OperacionIdempotente.lote_id == lote_id,
                    )
                )
            ).scalar_one()
        if not confirmacion_duplicado_logico:
            confirmacion_duplicado_logico = bool(
                (lote.metadata_json or {}).get("confirmacion_duplicado_logico")
            )
        metadata_actual = lote.metadata_json or {}
        if operacion_id is not None and (
            metadata_actual.get("operacion_idempotente_id") != operacion_id
            or bool(metadata_actual.get("confirmacion_duplicado_logico"))
            != confirmacion_duplicado_logico
            or metadata_actual.get("pf19b_rece_material") != material_rece_confirmado
        ):
            metadata = dict(lote.metadata_json or {})
            metadata["operacion_idempotente_id"] = operacion_id
            metadata["confirmacion_duplicado_logico"] = confirmacion_duplicado_logico
            metadata["pf19b_rece_material"] = material_rece_confirmado
            lote.metadata_json = metadata
            await self.db.flush()

        if lote.estado == "procesando":
            if reanudar:
                stale_before = datetime.utcnow() - timedelta(
                    minutes=settings.batch_processing_stale_minutes
                )
                if lote.updated_at < stale_before:
                    return await self.bloquear_lote_procesando_stale(
                        lote_id,
                        empresa_id,
                        motivo=(
                            "El worker detectó que el lote seguía procesando después "
                            "de la ventana segura y lo bloqueó para reconciliación "
                            "antes de cualquier nuevo CAE."
                        ),
                    )
            return lote
        if lote.estado in self.ESTADOS_TERMINALES:
            if reanudar and operacion_id is not None:
                await self._guardar_respuesta_operacion_background(
                    lote,
                    operacion_id,
                )
                await self.db.commit()
            return lote
        if lote.estado not in self.ESTADOS_PROCESABLES:
            raise LoteComprobanteError(
                "El lote debe estar validado o en cola antes de emitir"
            )
        if not (lote.metadata_json or {}).get("opciones_concepto"):
            raise LoteComprobanteError(
                "Este lote fue validado antes de confirmar el concepto fiscal. Revalidá el archivo eligiendo Productos, Servicios o Definido por archivo antes de emitir."
            )
        if not (lote.metadata_json or {}).get("opciones_descripcion_item"):
            raise LoteComprobanteError(
                "Este lote fue validado antes de confirmar la descripción facturada. Revalidá el archivo eligiendo descripción desde archivo o una descripción fija antes de emitir."
            )
        if not material_rece_confirmado or not material_rece_confirmado.get("grupos"):
            raise LoteComprobanteError(
                "El lote no conserva el material RECE confirmado y debe revalidarse."
            )

        puntos_ids = {
            int(grupo["punto_venta_id"])
            for grupo in list(material_rece_confirmado["grupos"])
            if grupo.get("punto_venta_id") is not None
        }
        try:
            await PuntosVentaArcaService(self.db).asegurar_comprobacion_reciente(
                empresa_id=empresa_id,
                puntos_venta_ids=puntos_ids,
                actor_usuario_id=usuario_id,
            )
        except ElegibilidadReceError as exc:
            raise LoteComprobanteError(exc.mensaje) from exc

        grupos_confirmados = await self._obtener_grupos_emitibles(lote_id)
        if operacion_duplicados is not None:
            seleccion_ids = {
                int(item["grupo_id"])
                for item in operacion_duplicados.control_duplicados_json[
                    "seleccion_original"
                ]
                if isinstance(item, dict) and isinstance(item.get("grupo_id"), int)
            }
            if not {
                int(grupo.id) for grupo in grupos_confirmados
            } <= seleccion_ids or any(
                grupo.duplicados_reserva_operacion_id != operacion_id
                for grupo in grupos_confirmados
            ):
                raise LoteComprobanteError(
                    "La reserva de duplicados no coincide con la selección original."
                )
        contextos_rece = await self._exigir_contextos_rece_grupos(
            lote_id=lote_id,
            empresa_id=empresa_id,
            grupos=grupos_confirmados,
            operacion_id=operacion_id,
            contextos_esperados=contextos_rece,
            material_confirmado=material_rece_confirmado,
        )
        grupo_ids_confirmados = {int(grupo.id) for grupo in grupos_confirmados}

        procesamiento_async = (
            lote.procesamiento_async
            or lote.modo_procesamiento == "background"
            or lote.total_grupos > settings.batch_sync_limit
        )
        modo_procesamiento = "background" if procesamiento_async else "sincronico"
        lote = await self._exigir_ownership_operacion_lote_pre_arca(
            lote_id=lote_id,
            empresa_id=empresa_id,
            operacion_id=operacion_id,
            material_rece_confirmado=material_rece_confirmado,
            lote_background=procesamiento_async,
        )
        await self._tomar_lote_para_procesamiento(
            lote_id=lote_id,
            empresa_id=empresa_id,
            procesamiento_async=procesamiento_async,
            modo_procesamiento=modo_procesamiento,
            reanudar=reanudar,
        )
        await self.db.commit()
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        logger.info(
            "Procesando lote %s de empresa %s en modo %s",
            lote.id,
            empresa_id,
            lote.modo_procesamiento,
        )

        grupos = await self._obtener_grupos_emitibles(lote_id)
        if {int(grupo.id) for grupo in grupos} != grupo_ids_confirmados:
            raise LoteComprobanteError(
                "La membresía del lote cambió antes de consultar capacidad a ARCA."
            )
        contextos_rece = await self._exigir_contextos_rece_grupos(
            lote_id=lote_id,
            empresa_id=empresa_id,
            grupos=grupos,
            operacion_id=operacion_id,
            contextos_esperados=contextos_rece,
            material_confirmado=material_rece_confirmado,
        )
        lote = await self._exigir_ownership_operacion_lote_pre_arca(
            lote_id=lote_id,
            empresa_id=empresa_id,
            operacion_id=operacion_id,
            material_rece_confirmado=material_rece_confirmado,
            lote_background=procesamiento_async,
            estados_lote_esperados={"procesando"},
            inmovilizar_grupo_ids=sorted(grupo_ids_confirmados),
        )
        await self.db.commit()
        config_batch = await self._resolver_configuracion_batch_arca(lote, empresa_id)
        self._registrar_metadata_batch_arca(lote, config_batch)
        await self.db.commit()

        pendientes: list[GrupoPendienteEmision] = []
        for grupo in grupos:
            try:
                payload = grupo.payload_json or {}
                request = EmitirComprobanteRequest.model_validate(payload)
                request = request.model_copy(
                    update={
                        "confirmacion_duplicado_logico": (confirmacion_duplicado_logico)
                    }
                )
                if reanudar and await self._reconciliar_grupo_autorizado_existente(
                    grupo, request
                ):
                    await self.db.flush()
                    await self._actualizar_progreso_lote(lote_id)
                    await self.db.commit()
                    continue

                pendientes.append(
                    GrupoPendienteEmision(
                        grupo=grupo,
                        request=request,
                        contexto_rece=self._contexto_rece_de_grupo(
                            grupo,
                            contextos_rece,
                        ),
                    )
                )
            except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                raise
            except Exception as exc:  # pragma: no cover - fallback defensivo
                logger.exception("Error procesando grupo %s", grupo.comprobante_ref)
                grupo.estado = "fallido"
                mensaje = (
                    "El payload fiscal guardado no cumple el contrato vigente. "
                    "No se solicitó CAE; revisá el lote antes de reintentar."
                    if isinstance(exc, PydanticValidationError)
                    else str(exc)
                )
                grupo.mensajes_json = [mensaje]
                await self._marcar_filas(grupo, "fallido", grupo.mensajes_json)
                await self.db.flush()
                await self._actualizar_progreso_lote(lote_id)
                await self.db.commit()

        grupos_seleccionados_ids = {int(pendiente.grupo.id) for pendiente in pendientes}
        grupos_procesados_ids: set[int] = set()
        rechazo_global_detectado = False
        incertidumbre_post_arca_detectada = False
        fallo_preparacion_detectado = False
        for sublote in self._iterar_sublotes_emision(pendientes, config_batch):
            if self._sublote_requiere_emision_unitaria(sublote, config_batch):
                for pendiente in sublote:
                    resultado: EmitirComprobanteResponse | None = None
                    try:
                        resultado = await self.facturacion_service.emitir_comprobante(
                            pendiente.request,
                            commit=False,
                            operacion_id=operacion_id,
                            usuario_id=usuario_id,
                            lote_id=lote_id,
                            grupo_id=pendiente.grupo.id,
                            contexto_rece=pendiente.contexto_rece,
                            contextos_operacion=contextos_rece,
                            fase_solicitud_arca=fase_solicitud_arca,
                        )
                        await self._aplicar_resultado_emision_grupo(
                            pendiente.grupo,
                            resultado,
                        )
                        grupos_procesados_ids.add(int(pendiente.grupo.id))
                    except DuplicadosLotePreflightCambioError as exc:
                        await self.db.rollback()
                        raise LoteDuplicadosEvidenciaCambioError(
                            exc.mensaje,
                            control=exc.control,
                        ) from exc
                    except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                        raise
                    except Exception:  # pragma: no cover - fallback defensivo
                        logger.exception(
                            "Error procesando grupo %s",
                            pendiente.grupo.comprobante_ref,
                        )
                        resultado = EmitirComprobanteResponse(
                            exito=False,
                            tipo_comprobante=pendiente.request.tipo_comprobante,
                            punto_venta=pendiente.grupo.punto_venta_numero,
                            numero=pendiente.grupo.numero_asignado or 0,
                            fecha=pendiente.request.fecha_emision,
                            total=pendiente.grupo.total_estimado or Decimal("0"),
                            mensaje="FactuFlow no pudo confirmar el resultado enviado a ARCA",
                            errores=[
                                "No reintentes hasta reconciliar el lote.",
                            ],
                            requiere_reconciliacion=True,
                            categoria_error="arca_respuesta_incierta",
                        )
                        await self._aplicar_resultado_emision_grupo(
                            pendiente.grupo,
                            resultado,
                        )
                        grupos_procesados_ids.add(int(pendiente.grupo.id))

                    await self.db.flush()
                    if (
                        resultado is not None
                        and resultado.categoria_error
                        == "arca_rechazo_global_excluyente"
                    ):
                        lote = await self._cerrar_lote_por_rechazo_global(
                            lote_id=lote_id,
                            empresa_id=empresa_id,
                            operacion_id=operacion_id,
                            grupos_seleccionados_ids=grupos_seleccionados_ids,
                            grupos_procesados_ids=grupos_procesados_ids,
                            grupos_rechazo_ids={int(pendiente.grupo.id)},
                        )
                        rechazo_global_detectado = True
                        break

                    if resultado is not None and resultado.requiere_reconciliacion:
                        ids_inmovilizados = grupos_seleccionados_ids - (
                            grupos_procesados_ids - {int(pendiente.grupo.id)}
                        )
                        lote = await self._cerrar_lote_por_incertidumbre_post_arca(
                            lote_id=lote_id,
                            empresa_id=empresa_id,
                            operacion_id=operacion_id,
                            grupos_seleccionados_ids=grupos_seleccionados_ids,
                            grupos_sublote_ids={int(pendiente.grupo.id)},
                            grupos_inmovilizados_ids=ids_inmovilizados,
                        )
                        incertidumbre_post_arca_detectada = True
                        break

                    if resultado is not None and resultado.categoria_error in {
                        "preparacion_arca_no_disponible",
                        "preflight_arca_no_disponible",
                    }:
                        lote = await self.cerrar_pendientes_pre_arca(
                            lote_id=lote_id,
                            empresa_id=empresa_id,
                            operacion_id=operacion_id,
                            mensaje=resultado.mensaje,
                        )
                        fallo_preparacion_detectado = True
                        break
                    await self._actualizar_progreso_lote(lote_id)
                    await self.db.commit()
                if (
                    rechazo_global_detectado
                    or incertidumbre_post_arca_detectada
                    or fallo_preparacion_detectado
                ):
                    break
                continue

            try:
                resultados = await self.facturacion_service.emitir_comprobantes_lote(
                    [pendiente.request for pendiente in sublote],
                    max_registros=config_batch.chunk_size,
                    contextos=[
                        {
                            "operacion_id": operacion_id,
                            "usuario_id": usuario_id,
                            "lote_id": lote_id,
                            "grupo_id": pendiente.grupo.id,
                            "contexto_rece": pendiente.contexto_rece,
                            "contextos_operacion": contextos_rece,
                        }
                        for pendiente in sublote
                    ],
                    fase_solicitud_arca=fase_solicitud_arca,
                    commit_rechazo_global=False,
                )
            except DuplicadosLotePreflightCambioError as exc:
                await self.db.rollback()
                raise LoteDuplicadosEvidenciaCambioError(
                    exc.mensaje,
                    control=exc.control,
                ) from exc
            except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                raise
            except Exception:  # pragma: no cover - fallback defensivo
                logger.exception("Error procesando sublote ARCA")
                resultados = [
                    EmitirComprobanteResponse(
                        exito=False,
                        tipo_comprobante=pendiente.request.tipo_comprobante,
                        punto_venta=0,
                        numero=0,
                        fecha=pendiente.request.fecha_emision,
                        total=Decimal("0"),
                        mensaje="FactuFlow no pudo confirmar el resultado del sublote enviado a ARCA",
                        errores=[
                            "No reintentes hasta reconciliar el lote.",
                        ],
                        requiere_reconciliacion=True,
                        categoria_error="arca_respuesta_incierta",
                    )
                    for pendiente in sublote
                ]

            cardinalidad_incierta = len(resultados) != len(sublote)
            if cardinalidad_incierta:
                resultados = [
                    EmitirComprobanteResponse(
                        exito=False,
                        tipo_comprobante=pendiente.request.tipo_comprobante,
                        punto_venta=0,
                        numero=0,
                        fecha=pendiente.request.fecha_emision,
                        total=Decimal("0"),
                        mensaje="Error inesperado",
                        errores=[
                            "FactuFlow no recibió respuesta para este comprobante dentro del sublote."
                        ],
                        requiere_reconciliacion=True,
                        categoria_error="arca_batch_respuesta_incompleta",
                    )
                    for pendiente in sublote
                ]

            es_rechazo_global = bool(resultados) and all(
                resultado.categoria_error == "arca_rechazo_global_excluyente"
                for resultado in resultados
            )
            hay_incertidumbre = cardinalidad_incierta or any(
                resultado.requiere_reconciliacion for resultado in resultados
            )
            hay_global_parcial = (
                any(
                    resultado.categoria_error == "arca_rechazo_global_excluyente"
                    for resultado in resultados
                )
                and not es_rechazo_global
            )
            for pendiente, resultado in zip(sublote, resultados):
                await self._aplicar_resultado_emision_grupo(
                    pendiente.grupo,
                    resultado,
                )
                grupos_procesados_ids.add(int(pendiente.grupo.id))
                if es_rechazo_global or hay_incertidumbre or hay_global_parcial:
                    continue
                await self.db.flush()
                await self._actualizar_progreso_lote(lote_id)
                await self.db.commit()

            if es_rechazo_global or hay_incertidumbre or hay_global_parcial:
                await self.db.flush()
            if es_rechazo_global:
                lote = await self._cerrar_lote_por_rechazo_global(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    operacion_id=operacion_id,
                    grupos_seleccionados_ids=grupos_seleccionados_ids,
                    grupos_procesados_ids=grupos_procesados_ids,
                    grupos_rechazo_ids={
                        int(pendiente.grupo.id) for pendiente in sublote
                    },
                )
                rechazo_global_detectado = True
                break
            if hay_incertidumbre or hay_global_parcial:
                ids_sublote = {int(pendiente.grupo.id) for pendiente in sublote}
                lote = await self._cerrar_lote_por_incertidumbre_post_arca(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    operacion_id=operacion_id,
                    grupos_seleccionados_ids=grupos_seleccionados_ids,
                    grupos_sublote_ids=ids_sublote,
                    grupos_inmovilizados_ids=(
                        grupos_seleccionados_ids - (grupos_procesados_ids - ids_sublote)
                    ),
                )
                incertidumbre_post_arca_detectada = True
                break

            preparacion_fallida = next(
                (
                    r
                    for r in resultados
                    if r.categoria_error
                    in {
                        "preparacion_arca_no_disponible",
                        "preflight_arca_no_disponible",
                    }
                ),
                None,
            )
            if preparacion_fallida is not None:
                lote = await self.cerrar_pendientes_pre_arca(
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    operacion_id=operacion_id,
                    mensaje=preparacion_fallida.mensaje,
                )
                fallo_preparacion_detectado = True
                break

        if (
            not rechazo_global_detectado
            and not incertidumbre_post_arca_detectada
            and not fallo_preparacion_detectado
        ):
            lote = await self.obtener_lote_resumen(lote_id, empresa_id)
            lote.finished_at = datetime.utcnow()
            lote.estado = "cargado"
            await self._actualizar_estado_lote(lote)
            self._aplicar_aviso_batch_arca(lote)
        if reanudar and operacion_id is not None:
            await self._guardar_respuesta_operacion_background(
                lote,
                operacion_id,
            )
        if (
            reanudar
            or fallo_preparacion_detectado
            or (not rechazo_global_detectado and not incertidumbre_post_arca_detectada)
        ):
            await self.db.commit()
        else:
            await self.db.flush()
        await self.db.refresh(lote)
        logger.info(
            "Lote %s finalizado con estado %s: emitidos=%s fallidos=%s",
            lote.id,
            lote.estado,
            lote.grupos_emitidos,
            lote.grupos_fallidos,
        )
        return lote

    async def cerrar_pendientes_pre_arca(
        self, *, lote_id: int, empresa_id: int, operacion_id: int, mensaje: str
    ) -> LoteComprobante:
        """Cierra pendientes propios sin intentos activos ni guardas inciertas."""
        operacion = (
            await self.db.execute(
                select(OperacionIdempotente)
                .where(
                    OperacionIdempotente.id == operacion_id,
                    OperacionIdempotente.empresa_id == empresa_id,
                    OperacionIdempotente.lote_id == lote_id,
                    OperacionIdempotente.estado == "en_proceso",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if operacion is None:
            raise LoteComprobanteConflictoError("La operación perdió su propietario.")
        activos = await self.db.scalar(
            select(IntentoEmisionFiscal.id)
            .where(
                IntentoEmisionFiscal.operacion_id == operacion_id,
                IntentoEmisionFiscal.estado.in_(
                    {"en_proceso", "requiere_reconciliacion"}
                ),
            )
            .limit(1)
        )
        guarda = await self.db.scalar(
            select(PuntoVentaGuardaEmisionRece.id)
            .where(
                PuntoVentaGuardaEmisionRece.operacion_id == operacion_id,
                PuntoVentaGuardaEmisionRece.fase.in_(FASES_GUARDA_RECE_ACTIVAS),
            )
            .limit(1)
        )
        lote = await self.obtener_lote_resumen(lote_id, empresa_id)
        metadata = lote.metadata_json or {}
        ids = (metadata.get("pf19b_rece_material") or {}).get("grupo_ids", [])
        if (
            activos is not None
            or guarda is not None
            or metadata.get("operacion_idempotente_id") != operacion_id
            or not ids
        ):
            raise LoteComprobanteConflictoError(
                "El lote conserva trabajo activo o incierto; requiere revisión."
            )
        grupos = list(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.empresa_id == empresa_id,
                        LoteComprobanteGrupo.id.in_(ids),
                        LoteComprobanteGrupo.estado == "validado",
                        LoteComprobanteGrupo.duplicados_reserva_operacion_id
                        == operacion_id,
                        LoteComprobanteGrupo.cae.is_(None),
                        LoteComprobanteGrupo.comprobante_id.is_(None),
                    )
                    .with_for_update()
                )
            ).scalars()
        )
        for grupo in grupos:
            grupo.estado = "fallido"
            grupo.mensajes_json = [
                mensaje,
                "No se solicitó CAE para este pendiente. Podés reintentarlo desde este lote.",
            ]
            grupo.duplicados_reserva_operacion_id = None
            await self._marcar_filas(grupo, "fallido", grupo.mensajes_json)
        lote.estado = "cargado"
        lote.finished_at = datetime.utcnow()
        await self.db.flush()
        await self._actualizar_estado_lote(lote)
        lote.mensaje_resumen = mensaje
        return lote

    async def _cerrar_lote_por_incertidumbre_post_arca(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int | None,
        grupos_seleccionados_ids: set[int],
        grupos_inmovilizados_ids: set[int],
        grupos_sublote_ids: set[int] | None = None,
    ) -> LoteComprobante:
        """Inmoviliza el sublote incierto y todo remanente sin volver a ARCA."""
        if (
            not isinstance(operacion_id, int)
            or isinstance(operacion_id, bool)
            or not grupos_inmovilizados_ids
            or not grupos_inmovilizados_ids <= grupos_seleccionados_ids
        ):
            raise SQLAlchemyTimeoutError(
                "El lote incierto no conserva una operación y membresía exactas."
            )
        fila_operacion = (
            await self.db.execute(
                select(
                    OperacionIdempotente,
                    OperacionIdempotente.response_json.is_(None).label(
                        "respuesta_es_sql_null"
                    ),
                )
                .where(
                    OperacionIdempotente.id == operacion_id,
                    OperacionIdempotente.empresa_id == empresa_id,
                    OperacionIdempotente.lote_id == lote_id,
                    OperacionIdempotente.tipo_operacion.in_(
                        {"procesar_lote", "reintentar_fallidos_lote"}
                    ),
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if fila_operacion is None:
            raise SQLAlchemyTimeoutError("La operación incierta perdió ownership.")
        operacion = fila_operacion[0]
        respuesta_es_sql_null = fila_operacion[1] is True
        intentos = list(
            (
                await self.db.execute(
                    select(IntentoEmisionFiscal)
                    .where(IntentoEmisionFiscal.operacion_id == operacion_id)
                    .order_by(IntentoEmisionFiscal.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        guardas = list(
            (
                await self.db.execute(
                    select(PuntoVentaGuardaEmisionRece)
                    .where(PuntoVentaGuardaEmisionRece.operacion_id == operacion_id)
                    .order_by(PuntoVentaGuardaEmisionRece.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        lote = (
            await self.db.execute(
                select(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        grupos = list(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.id.in_(sorted(grupos_seleccionados_ids)),
                    )
                    .order_by(LoteComprobanteGrupo.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        await self.db.execute(
            select(LoteComprobanteFila)
            .where(LoteComprobanteFila.grupo_id.in_(sorted(grupos_inmovilizados_ids)))
            .order_by(LoteComprobanteFila.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            lote is None
            or {int(grupo.id) for grupo in grupos} != grupos_seleccionados_ids
        ):
            raise SQLAlchemyTimeoutError(
                "La membresía cambió antes de inmovilizar el lote incierto."
            )
        metadata = lote.metadata_json or {}
        material_rece = metadata.get("pf19b_rece_material")
        ownership_valido = (
            operacion.estado in {"en_proceso", "requiere_reconciliacion"}
            and metadata.get("operacion_idempotente_id") == operacion_id
            and IdempotenciaFiscalService.material_rece_coincide_grupos(
                material_rece,
                empresa_id=empresa_id,
                grupos=grupos,
            )
        )
        if respuesta_es_sql_null:
            ownership_valido = ownership_valido and operacion.tipo_operacion in {
                "procesar_lote",
                "reintentar_fallidos_lote",
            }
        else:
            ownership_valido = (
                ownership_valido
                and operacion.tipo_operacion
                in {"procesar_lote", "reintentar_fallidos_lote"}
                and IdempotenciaFiscalService.respuesta_worker_en_progreso_valida(
                    operacion.response_json,
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    operacion_id=operacion_id,
                    material_rece=material_rece,
                )
            )
        if not ownership_valido:
            raise SQLAlchemyTimeoutError(
                "La operación perdió ownership antes de inmovilizar la incertidumbre."
            )
        if grupos_sublote_ids and grupos_sublote_ids <= grupos_inmovilizados_ids:
            self._registrar_evento_lote(
                lote_id=lote_id,
                accion="frontera_envio_lote",
                usuario_id=operacion.usuario_id,
                metadata_json={
                    "operacion_id": operacion_id,
                    "seleccion_hash": material_rece["grupos_hash"],
                    "procesados": sorted(
                        grupos_seleccionados_ids - grupos_inmovilizados_ids
                    ),
                    "sublote": sorted(grupos_sublote_ids),
                    "remanente": sorted(grupos_inmovilizados_ids - grupos_sublote_ids),
                    "guardas": {
                        str(guarda.id): sorted(
                            i.grupo_id
                            for i in intentos
                            if i.guarda_rece_id == guarda.id and i.grupo_id is not None
                        )
                        for guarda in guardas
                    },
                },
            )
        terminales = {
            i.grupo_id: i
            for i in intentos
            if (i.estado == "autorizado" and i.comprobante_id and i.cae)
            or (i.estado == "rechazado_arca" and i.resultado_fiscal_at and not i.cae)
        }
        grupos_terminales = set()
        for grupo in grupos:
            intento = terminales.get(grupo.id)
            if intento is None:
                continue
            if (
                intento.estado == "autorizado"
                and grupo.estado == "autorizado"
                and grupo.comprobante_id == intento.comprobante_id
                and grupo.cae == intento.cae
                and grupo.numero_asignado == intento.numero_planificado
            ):
                grupos_terminales.add(grupo.id)
            if (
                intento.estado == "rechazado_arca"
                and grupo.estado == "fallido"
                and not grupo.cae
                and not grupo.comprobante_id
            ):
                grupos_terminales.add(grupo.id)
        for intento in intentos:
            if (
                intento.grupo_id in grupos_inmovilizados_ids
                and intento.grupo_id not in terminales
            ):
                intento.estado = "requiere_reconciliacion"
                intento.categoria_error = (
                    intento.categoria_error or "arca_respuesta_incierta"
                )
                intento.mensaje = (
                    intento.mensaje
                    or "El resultado del sublote requiere reconciliación contra ARCA."
                )
        elegibilidad = ElegibilidadReceService(self.db)
        for guarda in guardas:
            if guarda.fase in {"arca_iniciada", "requiere_reconciliacion"}:
                await elegibilidad.marcar_requiere_reconciliacion(
                    guarda,
                    commit=False,
                )
        operacion.estado = "requiere_reconciliacion"
        await self._marcar_lote_y_grupos_requieren_reconciliacion(
            lote_id=lote_id,
            empresa_id=empresa_id,
            grupo_ids=sorted(grupos_inmovilizados_ids - grupos_terminales),
            mensaje_reconciliacion=(
                "El resultado del sublote enviado a ARCA es incierto. No se "
                "enviaron grupos posteriores; reconciliá antes de reintentar."
            ),
        )
        await self.db.flush()
        return await self.obtener_lote_resumen(lote_id, empresa_id)

    async def _cerrar_lote_por_rechazo_global(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int | None,
        grupos_seleccionados_ids: set[int],
        grupos_procesados_ids: set[int],
        grupos_rechazo_ids: set[int],
    ) -> LoteComprobante:
        """Aborta remanentes no enviados y cierra el lote bajo locks deterministas."""
        if (
            not isinstance(operacion_id, int)
            or isinstance(operacion_id, bool)
            or not isinstance(lote_id, int)
            or isinstance(lote_id, bool)
            or not grupos_seleccionados_ids
            or not grupos_rechazo_ids
            or not grupos_rechazo_ids <= grupos_procesados_ids
            or not grupos_procesados_ids <= grupos_seleccionados_ids
        ):
            raise SQLAlchemyTimeoutError(
                "El lote no conserva la selección exacta del rechazo global."
            )

        fila_operacion = (
            await self.db.execute(
                select(
                    OperacionIdempotente,
                    OperacionIdempotente.response_json.is_(None).label(
                        "respuesta_es_sql_null"
                    ),
                )
                .where(
                    OperacionIdempotente.id == operacion_id,
                    OperacionIdempotente.empresa_id == empresa_id,
                    OperacionIdempotente.lote_id == lote_id,
                    OperacionIdempotente.tipo_operacion.in_(
                        {"procesar_lote", "reintentar_fallidos_lote"}
                    ),
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if fila_operacion is None:
            raise SQLAlchemyTimeoutError(
                "La operación del lote ya no pertenece al rechazo global."
            )
        operacion = fila_operacion[0]
        respuesta_es_sql_null = fila_operacion[1] is True

        intentos = list(
            (
                await self.db.execute(
                    select(IntentoEmisionFiscal)
                    .where(IntentoEmisionFiscal.operacion_id == operacion_id)
                    .order_by(IntentoEmisionFiscal.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        await self.db.execute(
            select(PuntoVentaGuardaEmisionRece)
            .where(PuntoVentaGuardaEmisionRece.operacion_id == operacion_id)
            .order_by(PuntoVentaGuardaEmisionRece.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        lote = (
            await self.db.execute(
                select(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        grupos = list(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo)
                    .where(
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.id.in_(sorted(grupos_seleccionados_ids)),
                    )
                    .order_by(LoteComprobanteGrupo.orden, LoteComprobanteGrupo.id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            )
            .scalars()
            .all()
        )
        await self.db.execute(
            select(LoteComprobanteFila)
            .where(LoteComprobanteFila.grupo_id.in_(sorted(grupos_seleccionados_ids)))
            .order_by(LoteComprobanteFila.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            lote is None
            or {int(grupo.id) for grupo in grupos} != grupos_seleccionados_ids
        ):
            raise SQLAlchemyTimeoutError(
                "La membresía del lote cambió antes de abortar los remanentes."
            )

        metadata = dict(lote.metadata_json or {})
        material_rece = metadata.get("pf19b_rece_material")
        ownership_valido = (
            operacion.estado == "en_proceso"
            and metadata.get("operacion_idempotente_id") == operacion_id
            and IdempotenciaFiscalService.material_rece_coincide_grupos(
                material_rece,
                empresa_id=empresa_id,
                grupos=sorted(grupos, key=lambda grupo: int(grupo.id)),
            )
        )
        if respuesta_es_sql_null:
            ownership_valido = (
                ownership_valido
                and lote.procesamiento_async is False
                and operacion.tipo_operacion
                in {"procesar_lote", "reintentar_fallidos_lote"}
            )
        else:
            ownership_valido = (
                ownership_valido
                and operacion.tipo_operacion
                in {"procesar_lote", "reintentar_fallidos_lote"}
                and lote.procesamiento_async is True
                and IdempotenciaFiscalService.respuesta_worker_en_progreso_valida(
                    operacion.response_json,
                    lote_id=lote_id,
                    empresa_id=empresa_id,
                    operacion_id=operacion_id,
                    material_rece=material_rece,
                )
            )
        if not ownership_valido:
            raise SQLAlchemyTimeoutError(
                "La operación perdió ownership antes de cerrar el lote."
            )

        intentos_rechazo = [
            intento for intento in intentos if intento.grupo_id in grupos_rechazo_ids
        ]
        if (
            len(intentos_rechazo) != len(grupos_rechazo_ids)
            or {int(intento.grupo_id) for intento in intentos_rechazo}
            != grupos_rechazo_ids
            or any(
                intento.estado != "rechazado_arca"
                or intento.categoria_error != "arca_rechazo_global_excluyente"
                or intento.errores_arca_json
                != [
                    {
                        "codigo": 10005,
                        "alcance": "global",
                        "mensaje": (
                            "El punto de venta no está dado de alta como RECE en ARCA."
                        ),
                    }
                ]
                for intento in intentos_rechazo
            )
        ):
            raise SQLAlchemyTimeoutError(
                "El sublote rechazado no conserva evidencia global canónica."
            )

        grupos_por_id = {int(grupo.id): grupo for grupo in grupos}
        grupos_con_intento = {
            int(intento.grupo_id)
            for intento in intentos
            if intento.grupo_id is not None
        }
        grupos_no_enviados_ids = grupos_seleccionados_ids - grupos_procesados_ids
        estado_remanente_esperado = (
            "fallido"
            if operacion.tipo_operacion == "reintentar_fallidos_lote"
            else "validado"
        )
        if any(
            grupo_id in grupos_con_intento
            or grupos_por_id[grupo_id].estado != estado_remanente_esperado
            or grupos_por_id[grupo_id].cae is not None
            or grupos_por_id[grupo_id].comprobante_id is not None
            or grupos_por_id[grupo_id].numero_asignado is not None
            for grupo_id in grupos_no_enviados_ids
        ):
            raise SQLAlchemyTimeoutError(
                "Un grupo remanente ya conserva evidencia incompatible con no enviado."
            )

        mensaje_no_enviado = [
            "El grupo no fue enviado a ARCA porque un rechazo global detuvo el lote.",
            "Categoría: no_enviado_por_rechazo_global",
        ]
        for grupo_id in sorted(grupos_no_enviados_ids):
            grupo = grupos_por_id[grupo_id]
            grupo.estado = "fallido"
            grupo.mensajes_json = mensaje_no_enviado
            await self._marcar_filas(grupo, "fallido", mensaje_no_enviado)

        await self.db.flush()
        errores_arca = [ERROR_ARCA_GLOBAL_10005_RECE.model_dump(mode="json")]
        metadata["pf19c_rechazo_global"] = {
            "operacion_id": operacion_id,
            "categoria": "arca_rechazo_global_excluyente",
            "grupos_rechazo_ids": sorted(grupos_rechazo_ids),
            "grupos_no_enviados_ids": sorted(grupos_no_enviados_ids),
            "errores_arca": errores_arca,
        }
        lote.metadata_json = metadata
        lote.finished_at = datetime.utcnow()
        lote.estado = "cargado"
        await self._actualizar_estado_lote(lote)
        lote.mensaje_resumen = (
            "ARCA rechazó un requerimiento completo y FactuFlow detuvo los "
            "grupos restantes sin enviarlos."
        )
        self.db.add(
            LoteComprobanteEvento(
                lote_id=lote.id,
                accion="rechazo_global_arca",
                motivo="ARCA rechazó el requerimiento completo antes de autorizar.",
                metadata_json={
                    "categoria": "arca_rechazo_global_excluyente",
                    "grupos_rechazo_ids": sorted(grupos_rechazo_ids),
                    "grupos_no_enviados": len(grupos_no_enviados_ids),
                },
            )
        )
        await self.db.flush()
        return lote

    async def _guardar_respuesta_operacion_background(
        self,
        lote: LoteComprobante,
        operacion_id: int,
    ) -> None:
        """Publica lote y respuesta worker dentro de la misma transacción."""
        respuesta = LoteProcesamientoResponse(
            lote=LoteComprobanteResponse.model_validate(lote),
            mensaje=lote.mensaje_resumen or "Lote procesado",
            en_progreso=lote.estado in {"en_cola", "procesando"},
            errores_arca=self.errores_arca_publicables_desde_metadata(
                lote.metadata_json,
                operacion_id=operacion_id,
            ),
        )
        estado = "finalizado"
        if lote.estado == "requiere_reconciliacion":
            estado = "requiere_reconciliacion"
        elif respuesta.errores_arca:
            estado = "rechazado_arca"
        elif respuesta.en_progreso:
            estado = "en_proceso"
        respuesta_json = respuesta.model_dump(mode="json")
        fila_operacion = (
            await self.db.execute(
                select(
                    OperacionIdempotente,
                    OperacionIdempotente.response_json.is_(None).label(
                        "respuesta_es_sql_null"
                    ),
                )
                .where(
                    OperacionIdempotente.id == operacion_id,
                    OperacionIdempotente.empresa_id == lote.empresa_id,
                    OperacionIdempotente.lote_id == lote.id,
                    OperacionIdempotente.tipo_operacion.in_(
                        {"procesar_lote", "reintentar_fallidos_lote"}
                    ),
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if fila_operacion is None:
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El worker perdió la operación idempotente del lote."
            )
        operacion = fila_operacion[0]
        publicada = operacion.response_json
        if isinstance(publicada, dict) and operacion.estado in {
            "finalizado",
            "requiere_reconciliacion",
        }:
            ganador = publicada.get("lote")
            if (
                isinstance(ganador, dict)
                and ganador.get("id") == lote.id
                and ganador.get("empresa_id") == lote.empresa_id
            ):
                metadata_ganadora = ganador.get("metadata_json") or {}
                avance = metadata_ganadora.get(
                    "verificacion_final"
                    if operacion.estado == "finalizado"
                    else "verificacion_parcial"
                )
                if (
                    isinstance(avance, dict)
                    and avance.get("operacion_id") == operacion_id
                ):
                    # Deshacer cualquier cálculo del worker anterior, incluso si fue flusheado.
                    await self.db.rollback()
                    await self.db.refresh(lote)
                    return
        material_rece = (lote.metadata_json or {}).get("pf19b_rece_material")
        publicacion_reconciliacion = (
            lote.estado == "requiere_reconciliacion"
            and estado == "requiere_reconciliacion"
            and respuesta.en_progreso is False
        )
        estado_esperado = (
            "requiere_reconciliacion" if publicacion_reconciliacion else "en_proceso"
        )
        if (
            operacion.estado != estado_esperado
            or not isinstance(material_rece, dict)
            or not IdempotenciaFiscalService.respuesta_worker_en_progreso_valida(
                operacion.response_json,
                lote_id=int(lote.id),
                empresa_id=int(lote.empresa_id),
                operacion_id=operacion_id,
                material_rece=material_rece,
            )
        ):
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El worker perdió el ownership idempotente antes de publicar."
            )
        updated_at_esperado = operacion.updated_at
        publicada = await self.db.execute(
            update(OperacionIdempotente)
            .where(
                OperacionIdempotente.id == operacion_id,
                OperacionIdempotente.empresa_id == lote.empresa_id,
                OperacionIdempotente.lote_id == lote.id,
                OperacionIdempotente.tipo_operacion.in_(
                    {"procesar_lote", "reintentar_fallidos_lote"}
                ),
                OperacionIdempotente.estado == estado_esperado,
                OperacionIdempotente.updated_at == updated_at_esperado,
            )
            .values(response_json=respuesta_json, estado=estado)
        )
        if publicada.rowcount != 1:
            await self.db.rollback()
            operacion_ganadora = await self.db.get(
                OperacionIdempotente,
                operacion_id,
                populate_existing=True,
            )
            if (
                operacion_ganadora is not None
                and operacion_ganadora.estado
                in {"finalizado", "rechazado_arca", "requiere_reconciliacion"}
                and isinstance(operacion_ganadora.response_json, dict)
            ):
                try:
                    respuesta_ganadora = LoteProcesamientoResponse.model_validate(
                        operacion_ganadora.response_json
                    )
                except PydanticValidationError:
                    pass
                else:
                    if (
                        respuesta_ganadora.en_progreso is False
                        and respuesta_ganadora.lote.id == lote.id
                        and respuesta_ganadora.lote.empresa_id == lote.empresa_id
                        and self.respuesta_lote_coincide_operacion(
                            respuesta_ganadora,
                            estado_operacion=operacion_ganadora.estado,
                            operacion_id=int(operacion_ganadora.id),
                            lote_id=int(lote.id),
                            empresa_id=int(lote.empresa_id),
                        )
                    ):
                        return
            raise LoteComprobanteConflictoError(
                "El worker perdió el ownership idempotente durante la publicación."
            )
        await self.db.flush()

    @staticmethod
    def errores_arca_publicables_desde_metadata(
        metadata: dict[str, Any] | None,
        *,
        operacion_id: int | None,
    ) -> list[ErrorArcaFiscalResponse]:
        """Extrae el 10005 canónico perteneciente a la operación exacta."""
        if (
            not isinstance(metadata, dict)
            or not isinstance(operacion_id, int)
            or isinstance(operacion_id, bool)
        ):
            return []
        evidencia = metadata.get("pf19c_rechazo_global")
        if (
            not isinstance(evidencia, dict)
            or not isinstance(evidencia.get("operacion_id"), int)
            or isinstance(evidencia.get("operacion_id"), bool)
            or evidencia.get("operacion_id") != operacion_id
            or evidencia.get("categoria") != "arca_rechazo_global_excluyente"
        ):
            return []
        errores_raw = evidencia.get("errores_arca")
        if not isinstance(errores_raw, list) or len(errores_raw) != 1:
            return []
        try:
            error = ErrorArcaFiscalResponse.model_validate(errores_raw[0])
        except PydanticValidationError:
            return []
        if error != ERROR_ARCA_GLOBAL_10005_RECE:
            return []
        return [error]

    @classmethod
    def respuesta_lote_coincide_operacion(
        cls,
        respuesta: Any,
        *,
        estado_operacion: str,
        operacion_id: int,
        lote_id: int,
        empresa_id: int,
    ) -> bool:
        """Liga una respuesta pública al owner y estado terminal de su operación."""
        lote = getattr(respuesta, "lote", None)
        errores = getattr(respuesta, "errores_arca", None)
        if (
            lote is None
            or not isinstance(errores, list)
            or getattr(lote, "id", None) != lote_id
            or getattr(lote, "empresa_id", None) != empresa_id
        ):
            return False
        esperados = cls.errores_arca_publicables_desde_metadata(
            getattr(lote, "metadata_json", None),
            operacion_id=operacion_id,
        )
        if errores != esperados:
            return False
        if estado_operacion == "rechazado_arca":
            return errores == [ERROR_ARCA_GLOBAL_10005_RECE]
        if errores:
            return False
        if estado_operacion == "requiere_reconciliacion":
            return getattr(lote, "estado", None) == "requiere_reconciliacion"
        return estado_operacion in {"finalizado", "fallido", "fallido_verificado"}

    async def _exigir_ownership_operacion_lote_pre_arca(
        self,
        *,
        lote_id: int,
        empresa_id: int,
        operacion_id: int | None,
        material_rece_confirmado: dict[str, Any] | None,
        lote_background: bool,
        estados_lote_esperados: set[str] | None = None,
        inmovilizar_grupo_ids: list[int] | None = None,
    ) -> LoteComprobante:
        """Valida ownership durable antes de publicar el lote o consultar ARCA."""
        if operacion_id is None or not isinstance(material_rece_confirmado, dict):
            await self.db.rollback()
            raise LoteComprobanteConflictoError(
                "El lote no conserva una operación RECE apta para procesarse."
            )
        fila_operacion = (
            await self.db.execute(
                select(
                    OperacionIdempotente,
                    OperacionIdempotente.response_json.is_(None).label(
                        "respuesta_es_sql_null"
                    ),
                )
                .where(
                    OperacionIdempotente.id == operacion_id,
                    OperacionIdempotente.empresa_id == empresa_id,
                    OperacionIdempotente.lote_id == lote_id,
                    OperacionIdempotente.tipo_operacion.in_(
                        {"procesar_lote", "reintentar_fallidos_lote"}
                    ),
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        lote = (
            await self.db.execute(
                select(LoteComprobante)
                .where(
                    LoteComprobante.id == lote_id,
                    LoteComprobante.empresa_id == empresa_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        metadata = lote.metadata_json if lote is not None else None
        material_durable = (
            metadata.get("pf19b_rece_material") if isinstance(metadata, dict) else None
        )
        operacion = fila_operacion[0] if fila_operacion is not None else None
        respuesta_es_sql_null = bool(
            fila_operacion[1] if fila_operacion is not None else False
        )
        estados_esperados = estados_lote_esperados or self.ESTADOS_PROCESABLES
        ownership_valido = (
            lote is not None
            and lote.estado in estados_esperados
            and isinstance(metadata, dict)
            and metadata.get("operacion_idempotente_id") == operacion_id
            and material_durable == material_rece_confirmado
            and operacion is not None
            and IdempotenciaFiscalService.operacion_conserva_ownership_pre_arca(
                operacion,
                respuesta_es_sql_null=respuesta_es_sql_null,
                lote_background=lote_background,
                material_rece=material_durable,
            )
        )
        if not ownership_valido:
            await self.db.rollback()
            if inmovilizar_grupo_ids:
                try:
                    await self._marcar_lote_y_grupos_requieren_reconciliacion(
                        lote_id=lote_id,
                        empresa_id=empresa_id,
                        grupo_ids=inmovilizar_grupo_ids,
                        mensaje_reconciliacion=(
                            "La operación idempotente cambió después de tomar el "
                            "lote. No se consultó capacidad ni se solicitó CAE; "
                            "revisá el ownership antes de continuar."
                        ),
                    )
                    await self.db.commit()
                except Exception:
                    await self.db.rollback()
                    raise
            raise LoteComprobanteConflictoError(
                "El lote perdió el ownership idempotente antes de consultar ARCA."
            )
        return lote

    async def _tomar_lote_para_procesamiento(
        self,
        lote_id: int,
        empresa_id: int,
        procesamiento_async: bool,
        modo_procesamiento: str,
        reanudar: bool = False,
    ) -> None:
        """Marca un lote como procesando con transición atómica."""
        estados_tomables = self.ESTADOS_PROCESABLES
        estado_condition = LoteComprobante.estado.in_(estados_tomables)

        result = await self.db.execute(
            update(LoteComprobante)
            .where(
                LoteComprobante.id == lote_id,
                LoteComprobante.empresa_id == empresa_id,
                estado_condition,
            )
            .values(
                estado="procesando",
                procesamiento_async=procesamiento_async,
                modo_procesamiento=modo_procesamiento,
                started_at=datetime.utcnow(),
                finished_at=None,
                mensaje_resumen="Procesando comprobantes...",
            )
        )
        if result.rowcount != 1:
            raise LoteComprobanteError(
                "El lote ya está siendo procesado o fue procesado previamente."
            )

    async def _actualizar_progreso_lote(self, lote_id: int) -> None:
        """Persiste los contadores parciales mientras un lote se procesa."""
        result = await self.db.execute(
            select(LoteComprobante).where(LoteComprobante.id == lote_id)
        )
        lote = result.scalar_one()
        await self._actualizar_estado_lote(lote)

    async def _resolver_configuracion_batch_arca(
        self,
        lote: LoteComprobante,
        empresa_id: int,
    ) -> ConfiguracionBatchArca:
        """Resuelve el tamaño de sublote ARCA que se usará en el procesamiento."""
        if not settings.arca_fecaesolicitar_batch_enabled:
            return ConfiguracionBatchArca(
                habilitado=False,
                reg_x_req=None,
                chunk_size=1,
            )

        try:
            reg_x_req = (
                await self.facturacion_service.obtener_registros_maximos_por_request(
                    empresa_id
                )
            )
            if reg_x_req < 1:
                raise LoteComprobanteError("ARCA devolvió RegXReq menor a 1")

            limite_configurado = settings.arca_fecaesolicitar_batch_max_registros
            chunk_size = reg_x_req
            if limite_configurado > 0:
                chunk_size = min(chunk_size, limite_configurado)

            return ConfiguracionBatchArca(
                habilitado=chunk_size > 1,
                reg_x_req=reg_x_req,
                chunk_size=max(1, chunk_size),
            )
        except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
            raise
        except Exception as exc:
            logger.warning(
                "No se pudo consultar RegXReq para lote %s; se degrada a modo unitario. error=%s",
                lote.id,
                str(exc),
            )
            return ConfiguracionBatchArca(
                habilitado=False,
                reg_x_req=None,
                chunk_size=1,
                fallback_unitario=True,
                fallback_motivo=str(exc),
            )

    @staticmethod
    def _registrar_metadata_batch_arca(
        lote: LoteComprobante,
        config: ConfiguracionBatchArca,
    ) -> None:
        """Guarda metadata operativa sobre el modo de emisión ARCA usado."""
        metadata = dict(lote.metadata_json or {})
        if config.fallback_unitario:
            modo = "unitario_fallback"
        elif config.habilitado:
            modo = "batch"
        else:
            modo = "unitario"

        metadata["arca_batch"] = {
            "modo": modo,
            "reg_x_req": config.reg_x_req,
            "chunk_size": config.chunk_size,
            "fallback_unitario": config.fallback_unitario,
            "fallback_motivo": config.fallback_motivo,
        }
        lote.metadata_json = metadata

    @staticmethod
    def _aplicar_aviso_batch_arca(lote: LoteComprobante) -> None:
        """Agrega al resumen un aviso si el lote debió degradar a modo unitario."""
        arca_batch = (lote.metadata_json or {}).get("arca_batch") or {}
        if not arca_batch.get("fallback_unitario"):
            return

        aviso = (
            "ARCA no informó la capacidad máxima por request; FactuFlow emitió "
            "en modo unitario para no bloquear la operación."
        )
        if not lote.mensaje_resumen:
            lote.mensaje_resumen = aviso
        elif aviso not in lote.mensaje_resumen:
            lote.mensaje_resumen = f"{lote.mensaje_resumen} {aviso}"

    @staticmethod
    def _iterar_sublotes_emision(
        pendientes: list[GrupoPendienteEmision],
        config: ConfiguracionBatchArca,
    ) -> list[list[GrupoPendienteEmision]]:
        """Divide grupos pendientes por punto, tipo y tamaño efectivo."""
        grupos_por_clave: dict[tuple[int, int], list[GrupoPendienteEmision]] = {}
        orden_claves: list[tuple[int, int]] = []
        for pendiente in pendientes:
            clave = (
                pendiente.request.punto_venta_id,
                pendiente.request.tipo_comprobante,
            )
            if clave not in grupos_por_clave:
                grupos_por_clave[clave] = []
                orden_claves.append(clave)
            grupos_por_clave[clave].append(pendiente)

        sublotes: list[list[GrupoPendienteEmision]] = []
        for clave in orden_claves:
            grupo_clave = grupos_por_clave[clave]
            primer = grupo_clave[0].request
            chunk_size = config.chunk_size
            if (
                not config.habilitado
                or config.fallback_unitario
                or primer.tipo_comprobante
                in FacturacionService.TIPOS_COMPROBANTE_FCE_MIPYME
            ):
                chunk_size = 1

            for index in range(0, len(grupo_clave), chunk_size):
                sublotes.append(grupo_clave[index : index + chunk_size])

        return sublotes

    @staticmethod
    def _sublote_requiere_emision_unitaria(
        sublote: list[GrupoPendienteEmision],
        config: ConfiguracionBatchArca,
    ) -> bool:
        """Indica si el sublote debe usar el flujo unitario existente."""
        if len(sublote) <= 1:
            return True
        if not config.habilitado or config.fallback_unitario:
            return True
        tipo_comprobante = sublote[0].request.tipo_comprobante
        return tipo_comprobante in FacturacionService.TIPOS_COMPROBANTE_FCE_MIPYME

    async def _aplicar_resultado_emision_grupo(
        self,
        grupo: LoteComprobanteGrupo,
        resultado: EmitirComprobanteResponse,
    ) -> None:
        """Actualiza grupo y filas según la respuesta de emisión."""
        if resultado.exito:
            grupo.estado = "autorizado"
            grupo.cae = resultado.cae
            grupo.numero_asignado = resultado.numero
            grupo.comprobante_id = resultado.comprobante_id
            grupo.mensajes_json = [
                resultado.mensaje,
                f"CAE {resultado.cae}",
            ]
            await self._marcar_filas(grupo, "autorizado", grupo.mensajes_json)
            grupo.duplicados_reserva_operacion_id = None
        elif resultado.requiere_reconciliacion:
            grupo.estado = "requiere_reconciliacion"
            grupo.cae = resultado.cae
            grupo.numero_asignado = resultado.numero
            grupo.mensajes_json = list(
                dict.fromkeys([resultado.mensaje, *resultado.errores])
            )
            await self._marcar_filas(
                grupo,
                "requiere_reconciliacion",
                grupo.mensajes_json,
            )
        elif resultado.categoria_error == "arca_rechazo_global_excluyente":
            grupo.estado = "fallido"
            grupo.cae = None
            grupo.comprobante_id = None
            grupo.mensajes_json = [
                resultado.mensaje,
                *resultado.errores,
                "Categoría: arca_rechazo_global_excluyente",
                "Código ARCA global: 10005",
            ]
            await self._marcar_filas(grupo, "fallido", grupo.mensajes_json)
            grupo.duplicados_reserva_operacion_id = None
        else:
            grupo.estado = "fallido"
            grupo.mensajes_json = list(
                dict.fromkeys([resultado.mensaje, *resultado.errores])
            )
            await self._marcar_filas(grupo, "fallido", grupo.mensajes_json)
            grupo.duplicados_reserva_operacion_id = None

    @staticmethod
    def _sanitizar_valor_excel_observado(value: Any) -> Any:
        """Evita que Excel interprete texto observado como formula."""
        if not isinstance(value, str) or value == "":
            return value

        if value[0] in {"=", "+", "-", "@", "\t", "\r"}:
            return f"'{value}"

        stripped = value.lstrip()
        if stripped and stripped[0] in {"=", "+", "-", "@"}:
            return f"'{value}"

        return value

    async def generar_archivo_observado(self, lote_id: int, empresa_id: int) -> bytes:
        """Genera un archivo observado con resultados por fila."""
        lote = await self.obtener_lote(lote_id, empresa_id)
        if lote.compactado_at is not None:
            raise LoteComprobanteError(
                "El lote fue compactado y ya no conserva el detalle de filas para generar el observado."
            )
        filas_por_numero = {fila.fila_excel: fila for fila in lote.filas}
        workbook = Workbook()
        hoja = workbook.active
        hoja.title = "Resultados"
        salida_headers = self.TEMPLATE_COLUMNS + [
            "resultado_estado",
            "resultado_mensajes",
        ]
        hoja.append(salida_headers)
        for cell in hoja[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9EAF7")

        for fila_numero in sorted(filas_por_numero):
            fila = filas_por_numero[fila_numero]
            row = [
                self._sanitizar_valor_excel_observado(fila.datos_json.get(col))
                for col in self.TEMPLATE_COLUMNS
            ]
            row.extend(
                [
                    self._sanitizar_valor_excel_observado(fila.estado),
                    self._sanitizar_valor_excel_observado(
                        " | ".join(fila.mensajes_json or [])
                    ),
                ]
            )
            hoja.append(row)
            if fila.estado in {"autorizado", "autorizado_externo"}:
                fill_color = "E2F0D9"
            elif fila.estado == "descartado":
                fill_color = "E7E6E6"
            elif fila.estado == "requiere_reconciliacion":
                fill_color = "FFF2CC"
            else:
                fill_color = "FDE9D9"
            for cell in hoja[hoja.max_row]:
                cell.fill = PatternFill("solid", fgColor=fill_color)

        stream = BytesIO()
        workbook.save(stream)
        return stream.getvalue()

    async def _leer_excel_para_lote(
        self,
        file_bytes: bytes,
        empresa: Empresa,
        formato_version_id: int | None,
    ) -> dict[str, Any]:
        """Lee una plantilla oficial o aplica un formato configurable."""
        formatos_service = FormatosImportacionService(self.db)

        if formato_version_id is not None:
            try:
                version = await formatos_service.obtener_version(
                    formato_version_id,
                    empresa.id,
                )
                importacion = await formatos_service.importar_con_version(
                    file_bytes,
                    empresa,
                    version,
                )
            except FormatoImportacionError as exc:
                raise LoteComprobanteError(str(exc)) from exc

            return self._serializar_importacion_configurable(importacion)

        try:
            headers = formatos_service.leer_headers(file_bytes)
        except FormatoImportacionError as exc:
            raise LoteComprobanteError(str(exc)) from exc

        if formatos_service.es_plantilla_oficial(headers, self.TEMPLATE_COLUMNS):
            return {
                "filas": self._leer_excel(file_bytes),
                "headers_detectados": headers,
                "mapeo_usado": {
                    "tipo": "plantilla_oficial",
                    "campos": {
                        column: {"origen": "header", "header": column}
                        for column in self.TEMPLATE_COLUMNS
                    },
                },
                "formato_importacion_id": None,
                "formato_importacion_version_id": None,
                "formato_nombre": "Plantilla oficial FactuFlow",
            }

        raise LoteComprobanteError(
            "El archivo no coincide con la plantilla oficial. Elegí y confirmá un formato de importación antes de validar el lote."
        )

    def _serializar_importacion_configurable(
        self, importacion: ImportacionNormalizada
    ) -> dict[str, Any]:
        """Adapta la importación configurable a metadatos persistibles."""
        return {
            "filas": importacion.filas,
            "headers_detectados": importacion.headers_detectados,
            "mapeo_usado": importacion.mapeo_usado,
            "formato_importacion_id": importacion.formato.id,
            "formato_importacion_version_id": importacion.version.id,
            "formato_nombre": importacion.formato.nombre,
        }

    def _leer_excel(self, file_bytes: bytes) -> list[dict[str, Any]]:
        """Lee y normaliza las filas del Excel."""
        try:
            workbook = load_workbook(
                BytesIO(file_bytes), data_only=True, read_only=True
            )
        except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
            raise LoteComprobanteError(
                "No se pudo leer el archivo Excel. Verificá que sea un .xlsx válido generado desde la plantilla."
            ) from exc
        sheet = (
            workbook["Comprobantes"]
            if "Comprobantes" in workbook.sheetnames
            else workbook.active
        )
        headers = [self._normalize_header(cell.value) for cell in sheet[1]]

        missing = [col for col in self.TEMPLATE_COLUMNS if col not in headers]
        if missing:
            raise LoteComprobanteError(
                f"Faltan columnas obligatorias en la plantilla: {', '.join(missing)}"
            )

        filas: list[dict[str, Any]] = []
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if all(cell in (None, "") for cell in row):
                continue
            row_dict = {
                headers[idx]: self._normalize_cell_value(value)
                for idx, value in enumerate(row)
                if idx < len(headers) and headers[idx]
            }
            filas.append(row_dict)
            if len(filas) > settings.batch_max_rows:
                raise LoteComprobanteError(
                    f"El archivo supera el máximo permitido de {settings.batch_max_rows} filas"
                )

        if not filas:
            raise LoteComprobanteError("La plantilla no contiene filas para procesar")
        return filas

    def _validar_empresa_del_lote(
        self, filas_excel: list[dict[str, Any]], empresa: Empresa
    ) -> None:
        """Verifica que todo el lote pertenezca a la empresa activa."""
        cuit_esperado = clean_cuit(empresa.cuit)
        cuit_detectados = {
            clean_cuit(row.get("empresa_cuit", ""))
            for row in filas_excel
            if clean_cuit(row.get("empresa_cuit", ""))
        }

        if cuit_detectados != {cuit_esperado}:
            raise LoteComprobanteError(
                "El archivo mezcla empresas o no coincide con la empresa activa. Revisa la columna empresa_cuit y vuelve a subir el lote."
            )

    async def _preparar_idempotencia(
        self, empresa_id: int, archivo_hash: str, *, solo_lectura: bool = False
    ) -> None:
        """Evita duplicados y libera reintentos seguros sin CAE emitido."""
        result = await self.db.execute(
            select(LoteComprobante).where(
                LoteComprobante.empresa_id == empresa_id,
                LoteComprobante.archivo_hash == archivo_hash,
            )
        )
        lote_existente = result.scalar_one_or_none()
        if lote_existente is None:
            return

        if self._lote_permite_reintento(lote_existente):
            if solo_lectura:
                return
            hash_anterior = lote_existente.archivo_hash
            lote_existente.archivo_hash = hashlib.sha256(
                (
                    f"{hash_anterior}:reintento:{lote_existente.id}:"
                    f"{datetime.utcnow().isoformat()}"
                ).encode("utf-8")
            ).hexdigest()
            metadata = dict(lote_existente.metadata_json or {})
            metadata["reemplazado_por_reintento"] = {
                "archivo_hash_original": hash_anterior,
                "fecha": datetime.utcnow().isoformat(),
                "motivo": "El lote anterior no emitió comprobantes fiscales",
            }
            lote_existente.metadata_json = metadata
            await self.db.flush()
            return

        raise LoteComprobanteError(
            "Ese archivo ya fue cargado previamente. Revisá el lote existente antes de volver a subirlo."
        )

    def _lote_permite_reintento(self, lote: LoteComprobante) -> bool:
        """Indica si un lote previo puede reemplazarse por una nueva validación."""
        if lote.grupos_emitidos and lote.grupos_emitidos > 0:
            return False
        return lote.estado in {"con_errores", "fallido"}

    async def _obtener_puntos_venta(self, empresa_id: int) -> dict[int, PuntoVenta]:
        """Obtiene los puntos de venta activos de la empresa indexados por número."""
        result = await self.db.execute(
            select(PuntoVenta).where(
                PuntoVenta.empresa_id == empresa_id,
                PuntoVenta.activo.is_(True),
                PuntoVenta.es_webservice.is_(True),
                PuntoVenta.bloqueado.is_(False),
                PuntoVenta.fecha_baja.is_(None),
            )
        )
        puntos = result.scalars().all()
        return {punto.numero: punto for punto in puntos}

    async def _obtener_certificado_activo(self, empresa_id: int) -> Certificado | None:
        """Obtiene el certificado activo para el ambiente actual."""
        ambiente = settings.arca_env.strip().lower()
        if ambiente not in {
            ArcaAmbiente.PRODUCCION.value,
            ArcaAmbiente.HOMOLOGACION.value,
        }:
            raise LoteComprobanteError("El ambiente ARCA configurado no es válido")
        result = await self.db.execute(
            select(Certificado)
            .where(
                Certificado.empresa_id == empresa_id,
                Certificado.activo.is_(True),
                Certificado.ambiente == ambiente,
            )
            .order_by(Certificado.fecha_vencimiento.desc(), Certificado.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    def _validar_grupo(
        self,
        comprobante_ref: str,
        rows: list[tuple[int, dict[str, Any]]],
        empresa: Empresa,
        puntos_venta: dict[int, PuntoVenta],
    ) -> dict[str, Any]:
        """Valida un grupo de filas que forman un comprobante."""
        mensajes: list[str] = []
        header = rows[0][1]

        for _, row in rows[1:]:
            for field in self.HEADER_FIELDS:
                if (
                    str(row.get(field, "")).strip()
                    != str(header.get(field, "")).strip()
                ):
                    mensajes.append(
                        f"El campo {field} no coincide en todas las filas del comprobante {comprobante_ref}"
                    )
                    break

        empresa_cuit = clean_cuit(header.get("empresa_cuit", ""))
        if empresa_cuit != empresa.cuit:
            mensajes.append(
                f"El comprobante {comprobante_ref} no pertenece a la empresa activa ({empresa.cuit})"
            )

        punto_venta_numero = self._parse_int(header.get("punto_venta_numero"))
        if punto_venta_numero is None or punto_venta_numero not in puntos_venta:
            mensajes.append(
                f"El punto de venta del comprobante {comprobante_ref} no existe o no está activo"
            )

        tipo_comprobante = self._parse_int(header.get("tipo_comprobante"))
        if tipo_comprobante not in {1, 2, 3, 6, 7, 8, 11, 12, 13}:
            mensajes.append(
                f"El tipo de comprobante del grupo {comprobante_ref} no está soportado"
            )
        else:
            tipo_error = self._validar_tipo_comprobante_emisor(
                empresa, tipo_comprobante
            )
            if tipo_error:
                mensajes.append(f"{comprobante_ref}: {tipo_error}")

        concepto = self._parse_int(header.get("concepto"))
        if concepto not in {1, 2, 3}:
            mensajes.append(
                f"El concepto del comprobante {comprobante_ref} debe ser 1, 2 o 3"
            )

        fecha_emision = self._parse_date(header.get("fecha_emision"))
        if not fecha_emision:
            mensajes.append(
                f"El comprobante {comprobante_ref} requiere fecha de emisión explícita"
            )
        elif concepto in {1, 2, 3}:
            try:
                self.facturacion_service._validar_fecha_emision_arca(
                    fecha_emision, concepto
                )
            except ValidationError as exc:
                mensajes.append(f"{comprobante_ref}: {exc}")

        tipo_documento = self._parse_tipo_documento(
            header.get("cliente_tipo_documento")
        )
        numero_documento = texto_documento(header.get("cliente_numero_documento", ""))
        identidad_raw = header.get("_duplicados_identidad_entrada")
        if not isinstance(identidad_raw, dict):
            identidad_raw = {
                "tipo_documento": tipo_documento,
                "numero_documento": header.get("cliente_numero_documento", ""),
                "razon_social": header.get("cliente_razon_social", ""),
            }
        identidad_entrada = identidad_entrada_v2(
            tipo_documento=identidad_raw.get("tipo_documento"),
            numero_documento=identidad_raw.get("numero_documento"),
            razon_social=identidad_raw.get("razon_social"),
        )
        condicion_iva = self._parse_condicion_iva(header.get("cliente_condicion_iva"))

        fecha_servicio_desde = self._parse_date(header.get("fecha_servicio_desde"))
        fecha_servicio_hasta = self._parse_date(header.get("fecha_servicio_hasta"))
        fecha_vto_pago = self._parse_date(header.get("fecha_vto_pago"))
        if concepto in {2, 3}:
            if (
                not fecha_servicio_desde
                or not fecha_servicio_hasta
                or not fecha_vto_pago
            ):
                mensajes.append(
                    f"El comprobante {comprobante_ref} requiere fechas de servicio y vencimiento"
                )

        comprobantes_asociados: list[ComprobanteAsociadoCreate] = []
        if tipo_comprobante in {2, 3, 7, 8, 12, 13}:
            asociado_tipo = self._parse_int(header.get("asociado_tipo_comprobante"))
            asociado_pv = self._parse_int(header.get("asociado_punto_venta"))
            asociado_numero = self._parse_int(header.get("asociado_numero"))
            asociado_fecha = self._parse_date(header.get("asociado_fecha"))
            asociado_cuit = clean_cuit(header.get("asociado_cuit", ""))
            if not asociado_tipo or not asociado_pv or not asociado_numero:
                mensajes.append(
                    f"La nota de crédito/débito {comprobante_ref} requiere comprobante asociado: tipo, punto de venta y número"
                )
            else:
                comprobantes_asociados.append(
                    ComprobanteAsociadoCreate(
                        tipo_comprobante=asociado_tipo,
                        punto_venta=asociado_pv,
                        numero=asociado_numero,
                        fecha=asociado_fecha,
                        cuit=asociado_cuit or None,
                    )
                )

        items: list[ItemComprobanteCreate] = []
        for index, (_, row) in enumerate(rows):
            descripcion = str(row.get("item_descripcion", "")).strip()
            if not descripcion:
                mensajes.append(
                    f"Todas las filas del comprobante {comprobante_ref} deben informar item_descripcion"
                )
                continue

            cantidad = self._parse_decimal(row.get("item_cantidad"))
            precio_unitario = self._parse_decimal(row.get("item_precio_unitario"))
            descuento = self._parse_decimal(
                row.get("item_descuento_porcentaje"), Decimal("0")
            )
            iva = self._parse_decimal(row.get("item_iva_porcentaje"), Decimal("0"))
            if cantidad is None or cantidad <= 0:
                mensajes.append(
                    f"La cantidad del ítem '{descripcion}' en {comprobante_ref} debe ser mayor a cero"
                )
                continue
            if precio_unitario is None or precio_unitario < 0:
                mensajes.append(
                    f"El precio unitario del ítem '{descripcion}' en {comprobante_ref} es inválido"
                )
                continue
            if descuento is None or not Decimal("0") <= descuento <= Decimal("100"):
                mensajes.append(
                    f"El descuento del ítem {index + 1} en {comprobante_ref} "
                    "debe ser un número entre 0 y 100"
                )
                continue
            if iva is None or iva not in self.ALICUOTAS_IVA_PERMITIDAS:
                tasa = "informada" if iva is None else f"{str(iva).replace('.', ',')} %"
                mensajes.append(
                    f"La alícuota de IVA {tasa} del ítem "
                    f"'{descripcion}' en {comprobante_ref} no tiene soporte. "
                    "Debe ser 0 %, 10,5 %, 21 % o 27 %."
                )
                continue
            if (
                tipo_comprobante in FacturacionService.TIPOS_COMPROBANTE_C
                and iva != Decimal("0")
            ):
                mensajes.append(
                    f"Los comprobantes tipo C no pueden incluir IVA en el ítem '{descripcion}' de {comprobante_ref}"
                )
                continue

            try:
                items.append(
                    ItemComprobanteCreate(
                        codigo=str(row.get("item_codigo", "")).strip() or None,
                        descripcion=descripcion,
                        cantidad=cantidad,
                        unidad=str(row.get("item_unidad", "")).strip() or "unidad",
                        precio_unitario=precio_unitario,
                        descuento_porcentaje=descuento,
                        iva_porcentaje=iva,
                        orden=index,
                    )
                )
            except PydanticValidationError:
                mensajes.append(
                    f"Revisá los datos del ítem {index + 1} en {comprobante_ref}"
                )

        if not items:
            mensajes.append(f"El comprobante {comprobante_ref} no tiene ítems válidos")
        elif not mensajes:
            try:
                total_calculado = self.facturacion_service._calcular_totales(items)[
                    "total"
                ]
                total_archivo = self._total_informado_por_archivo(rows)
            except (ValidationError, LoteComprobanteError) as exc:
                mensajes.append(f"{comprobante_ref}: {exc}")
                total_archivo = None
            if total_archivo is not None:
                diferencia = abs(total_calculado - total_archivo)
                if diferencia > Decimal("0.01"):
                    mensajes.append(
                        f"El total calculado para {comprobante_ref} "
                        f"({total_calculado:.2f}) no coincide con el total "
                        f"informado por el archivo ({total_archivo:.2f}). "
                        "Revisá si la columna usada como precio unitario ya "
                        "incluye IVA."
                    )

        if tipo_documento is None:
            tipo_documento_raw = str(header.get("cliente_tipo_documento", "")).strip()
            if not tipo_documento_raw and not numero_documento:
                tipo_documento = 99
            else:
                mensajes.append(
                    f"El tipo de documento del receptor en {comprobante_ref} es inválido"
                )

        if (
            tipo_documento == 80
            and numero_documento
            and not validate_cuit(numero_documento)
        ):
            mensajes.append(f"El CUIT del receptor en {comprobante_ref} no es válido")

        if tipo_comprobante in {1, 2, 3} and tipo_documento != 80:
            mensajes.append(
                f"Los comprobantes tipo A requieren que el receptor tenga CUIT en {comprobante_ref}"
            )

        if condicion_iva is None:
            mensajes.append(
                f"La condición IVA del receptor en {comprobante_ref} no es válida. "
                "Indicá Responsable Inscripto, Monotributo, Exento o Consumidor Final "
                "según su situación fiscal. Responsable No Inscripto requiere corrección explícita."
            )

        payload: EmitirComprobanteRequest | None = None
        if not mensajes:
            try:
                payload = self.facturacion_service.normalizar_receptor(
                    EmitirComprobanteRequest(
                        empresa_id=empresa.id,
                        punto_venta_id=puntos_venta[punto_venta_numero].id,
                        tipo_comprobante=tipo_comprobante,
                        concepto=concepto,
                        fecha_emision=fecha_emision,
                        confirmacion_fecha_fiscal=True,
                        tipo_documento=tipo_documento,
                        numero_documento=numero_documento,
                        razon_social=str(
                            header.get("cliente_razon_social", "")
                        ).strip(),
                        condicion_iva=condicion_iva,
                        domicilio=str(header.get("cliente_domicilio", "")).strip()
                        or None,
                        fecha_servicio_desde=fecha_servicio_desde,
                        fecha_servicio_hasta=fecha_servicio_hasta,
                        fecha_vto_pago=fecha_vto_pago,
                        comprobantes_asociados=comprobantes_asociados,
                        observaciones=str(header.get("observaciones", "")).strip()
                        or None,
                        moneda="PES",
                        cotizacion=Decimal("1"),
                        guardar_cliente=False,
                        items=items,
                    )
                )
            except PydanticValidationError:
                mensajes.append(
                    f"Revisá los datos fiscales del comprobante {comprobante_ref}"
                )
            except ValidationError as exc:
                mensajes.append(f"{comprobante_ref}: {exc}")

        if mensajes:
            fechas_payload = {
                "concepto": concepto,
                "fecha_emision": fecha_emision.isoformat() if fecha_emision else None,
                "fecha_servicio_desde": (
                    fecha_servicio_desde.isoformat() if fecha_servicio_desde else None
                ),
                "fecha_servicio_hasta": (
                    fecha_servicio_hasta.isoformat() if fecha_servicio_hasta else None
                ),
                "fecha_vto_pago": (
                    fecha_vto_pago.isoformat() if fecha_vto_pago else None
                ),
            }
            return {
                "estado": "con_error",
                "mensajes": sorted(set(mensajes)),
                "payload": fechas_payload,
                "tipo_comprobante": tipo_comprobante,
                "concepto": concepto,
                "punto_venta_numero": punto_venta_numero,
                "cliente_documento": numero_documento,
                "cliente_razon_social": header.get("cliente_razon_social", ""),
                "fecha_emision": fecha_emision,
                "total_estimado": Decimal("0"),
                "identidad_entrada": identidad_entrada,
            }

        assert payload is not None
        totales = self.facturacion_service._calcular_totales(items)
        return {
            "estado": "validado",
            "mensajes": ["Validado correctamente. Listo para emitir."],
            "payload": payload.model_dump(mode="json"),
            "tipo_comprobante": tipo_comprobante,
            "concepto": concepto,
            "punto_venta_numero": punto_venta_numero,
            "cliente_documento": payload.numero_documento,
            "cliente_razon_social": payload.razon_social,
            "fecha_emision": payload.fecha_emision,
            "total_estimado": totales["total"],
            "identidad_entrada": identidad_entrada,
        }

    def _total_informado_por_archivo(
        self, rows: list[tuple[int, dict[str, Any]]]
    ) -> Decimal | None:
        """Suma el total informado por el archivo externo, si existe."""
        total = Decimal("0")
        encontrado = False
        for _, row in rows:
            valor = row.get("importe_total")
            if valor in (None, ""):
                continue
            importe = self._parse_decimal(valor)
            if importe is None or importe < 0:
                raise LoteComprobanteError(
                    "El total informado en el archivo debe ser un número "
                    "finito mayor o igual a cero"
                )
            try:
                total += importe
                if not total.quantize(Decimal("0.01")).is_finite():
                    raise InvalidOperation
            except DecimalException as exc:
                raise LoteComprobanteError(
                    "El total informado en el archivo no es calculable"
                ) from exc
            encontrado = True
        return total if encontrado else None

    async def _clasificar_grupos_validos_stale(
        self,
        lote: LoteComprobante,
    ) -> ClasificacionGruposStale:
        """Separa grupos pendientes intactos de grupos con evidencia fiscal."""
        grupos = await self._obtener_grupos_emitibles(lote.id)
        if not grupos:
            return ClasificacionGruposStale(
                intactos=(),
                con_evidencia_fiscal=(),
                total_validos=0,
            )

        grupo_ids = [grupo.id for grupo in grupos]
        intentos_por_grupo = dict(
            (
                await self.db.execute(
                    select(IntentoEmisionFiscal.grupo_id, func.count())
                    .where(
                        IntentoEmisionFiscal.lote_id == lote.id,
                        IntentoEmisionFiscal.grupo_id.in_(grupo_ids),
                    )
                    .group_by(IntentoEmisionFiscal.grupo_id)
                )
            ).all()
        )
        claves_comprobantes_locales = (
            await self._obtener_claves_comprobantes_locales_candidatos(grupos)
        )
        intactos: list[LoteComprobanteGrupo] = []
        con_evidencia_fiscal: list[LoteComprobanteGrupo] = []
        for grupo in grupos:
            cantidad_intentos = int(intentos_por_grupo.get(grupo.id, 0) or 0)
            clave_local = self._clave_evidencia_local_grupo(grupo)
            tiene_comprobante_local = (
                clave_local is not None and clave_local in claves_comprobantes_locales
            )
            if (
                self._grupo_validado_stale_intacto(grupo, cantidad_intentos)
                and not tiene_comprobante_local
            ):
                intactos.append(grupo)
            else:
                con_evidencia_fiscal.append(grupo)

        return ClasificacionGruposStale(
            intactos=tuple(intactos),
            con_evidencia_fiscal=tuple(con_evidencia_fiscal),
            total_validos=len(grupos),
        )

    @staticmethod
    def _grupo_validado_stale_intacto(
        grupo: LoteComprobanteGrupo,
        cantidad_intentos: int,
    ) -> bool:
        """Indica si un grupo validado no tiene señales de haber pedido CAE."""
        return (
            cantidad_intentos == 0
            and not grupo.cae
            and grupo.numero_asignado is None
            and grupo.comprobante_id is None
            and grupo.empresa_id is not None
            and grupo.punto_venta_id is not None
            and grupo.ambiente is not None
            and grupo.punto_venta_elegibilidad_revision_id is not None
            and grupo.punto_venta_revision_fiscal is not None
        )

    async def _obtener_claves_comprobantes_locales_candidatos(
        self,
        grupos: list[LoteComprobanteGrupo],
    ) -> set[tuple[int, int, int, date, Decimal, int, str, str]]:
        """Busca comprobantes locales que impiden tratar un grupo como intacto."""
        claves_grupos = {
            clave
            for grupo in grupos
            if (clave := self._clave_evidencia_local_grupo(grupo)) is not None
        }
        if not claves_grupos:
            return set()

        empresa_ids = {clave[0] for clave in claves_grupos}
        punto_venta_ids = {clave[1] for clave in claves_grupos}
        tipos = {clave[2] for clave in claves_grupos}
        fechas = {clave[3] for clave in claves_grupos}
        comprobantes = list(
            (
                await self.db.execute(
                    select(Comprobante).where(
                        Comprobante.empresa_id.in_(empresa_ids),
                        Comprobante.punto_venta_id.in_(punto_venta_ids),
                        Comprobante.tipo_comprobante.in_(tipos),
                        Comprobante.fecha_emision.in_(fechas),
                        Comprobante.estado == "autorizado",
                        Comprobante.cae.is_not(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        return {
            clave
            for comprobante in comprobantes
            if (clave := self._clave_evidencia_local_comprobante(comprobante))
            in claves_grupos
        }

    def _clave_evidencia_local_grupo(
        self,
        grupo: LoteComprobanteGrupo,
    ) -> tuple[int, int, int, date, Decimal, int, str, str] | None:
        """Construye una clave fiscal del grupo para detectar evidencia local."""
        try:
            request = EmitirComprobanteRequest.model_validate(grupo.payload_json or {})
        except Exception:
            return None
        total = self.facturacion_service._calcular_totales(request.items)["total"]
        return (
            request.empresa_id,
            request.punto_venta_id,
            request.tipo_comprobante,
            request.fecha_emision,
            self._round_money(Decimal(str(total))),
            int(request.tipo_documento or 0),
            str(request.numero_documento or ""),
            self._normalizar_texto_snapshot(request.razon_social),
        )

    def _clave_evidencia_local_comprobante(
        self,
        comprobante: Comprobante,
    ) -> tuple[int, int, int, date, Decimal, int, str, str] | None:
        """Construye una clave fiscal de un comprobante local autorizado."""
        if comprobante.fecha_emision is None:
            return None
        return (
            comprobante.empresa_id,
            comprobante.punto_venta_id,
            comprobante.tipo_comprobante,
            comprobante.fecha_emision,
            self._round_money(Decimal(str(comprobante.total))),
            int(comprobante.receptor_tipo_documento or 0),
            str(comprobante.receptor_numero_documento or ""),
            self._normalizar_texto_snapshot(comprobante.receptor_razon_social),
        )

    async def _preflight_reanudar_grupos_intactos_stale(
        self,
        lote: LoteComprobante,
        grupos: tuple[LoteComprobanteGrupo, ...],
    ) -> tuple[bool, list[dict[str, Any]], str | None]:
        """Valida que los grupos intactos puedan volver a cola sin riesgo fiscal."""
        metadata = lote.metadata_json or {}
        operacion_id = metadata.get("operacion_idempotente_id")
        material_rece = metadata.get("pf19b_rece_material")
        if not isinstance(operacion_id, int) or not isinstance(material_rece, dict):
            return False, [], "snapshot_rece_u_operacion_ausente"
        try:
            await self._exigir_contextos_rece_grupos(
                lote_id=lote.id,
                empresa_id=lote.empresa_id,
                grupos=list(grupos),
                operacion_id=operacion_id,
                material_confirmado=material_rece,
            )
        except LoteComprobanteError:
            return False, [], "snapshot_rece_legacy_u_obsoleto"

        combos: dict[tuple[int, int, int], EmitirComprobanteRequest] = {}
        for grupo in grupos:
            if not grupo.payload_json:
                return False, [], "payload_fiscal_ausente"
            try:
                request = EmitirComprobanteRequest.model_validate(grupo.payload_json)
            except Exception:
                logger.warning(
                    "No se pudo validar payload fiscal del grupo stale %s",
                    grupo.comprobante_ref,
                    exc_info=True,
                )
                return False, [], "payload_fiscal_invalido"
            if request.empresa_id != lote.empresa_id:
                return False, [], "emisor_inconsistente"
            combos[
                (
                    request.empresa_id,
                    request.punto_venta_id,
                    request.tipo_comprobante,
                )
            ] = request

        checks: list[dict[str, Any]] = []
        for empresa_id, punto_venta_id, tipo_comprobante in sorted(combos):
            try:
                checks.append(
                    await self.facturacion_service.verificar_numeracion_segura_para_emision(
                        empresa_id=empresa_id,
                        punto_venta_id=punto_venta_id,
                        tipo_comprobante=tipo_comprobante,
                    )
                )
            except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                raise
            except Exception:
                logger.warning(
                    "No se pudo verificar numeración ARCA/local para lote stale %s",
                    lote.id,
                    exc_info=True,
                )
                return False, checks, "numeracion_no_verificable"

        return True, checks, None

    async def _marcar_grupos_validos_stale_para_reconciliacion(
        self,
        lote: LoteComprobante,
        grupos: (
            tuple[LoteComprobanteGrupo, ...] | list[LoteComprobanteGrupo] | None
        ) = None,
    ) -> int:
        """Marca grupos válidos de un lote stale como fiscalmente inciertos."""
        mensaje = (
            "El lote quedó en estado incierto durante el procesamiento. "
            "No reintentes este comprobante: primero hay que reconciliar "
            "contra ARCA para confirmar si fue autorizado."
        )
        if grupos is None:
            grupos = (
                (
                    await self.db.execute(
                        select(LoteComprobanteGrupo).where(
                            LoteComprobanteGrupo.lote_id == lote.id,
                            LoteComprobanteGrupo.estado == "validado",
                        )
                    )
                )
                .scalars()
                .all()
            )
        grupos = list(grupos)
        for grupo in grupos:
            grupo.estado = "requiere_reconciliacion"
            grupo.mensajes_json = [mensaje]
        if grupos:
            grupo_ids = [grupo.id for grupo in grupos]
            await self.db.execute(
                update(LoteComprobanteFila)
                .where(LoteComprobanteFila.grupo_id.in_(grupo_ids))
                .values(
                    estado="requiere_reconciliacion",
                    mensajes_json=[mensaje],
                )
            )
            await self.db.flush()
        return len(grupos)

    async def _actualizar_contadores_lote(
        self, lote: LoteComprobante
    ) -> dict[str, int]:
        """Recalcula contadores del lote desde sus grupos."""
        conteos = dict(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo.estado, func.count())
                    .where(LoteComprobanteGrupo.lote_id == lote.id)
                    .group_by(LoteComprobanteGrupo.estado)
                )
            ).all()
        )
        lote.total_grupos = sum(conteos.values())
        lote.grupos_validos = conteos.get("validado", 0)
        lote.grupos_con_error = conteos.get("con_error", 0)
        lote.grupos_emitidos = conteos.get("autorizado", 0)
        lote.grupos_fallidos = conteos.get("fallido", 0)
        lote.grupos_reconciliados_externos = conteos.get("autorizado_externo", 0)
        lote.grupos_descartados = conteos.get("descartado", 0)
        progreso = await self.obtener_progreso_operacion(
            int(lote.id), int(lote.empresa_id)
        )
        if progreso is not None:
            metadata = dict(lote.metadata_json or {})
            metadata["operacion_progreso"] = progreso.model_dump()
            lote.metadata_json = metadata
        return conteos

    async def _actualizar_estado_lote(self, lote: LoteComprobante) -> None:
        """Recalcula contadores y estado del lote."""
        conteos = await self._actualizar_contadores_lote(lote)
        grupos_reconciliacion = conteos.get("requiere_reconciliacion", 0)
        grupos_reconciliacion += conteos.get("reintentando", 0)
        grupos_resueltos = (
            lote.grupos_emitidos
            + lote.grupos_reconciliados_externos
            + lote.grupos_descartados
        )

        if lote.estado == "procesando":
            total_emitible = (
                lote.grupos_emitidos
                + lote.grupos_fallidos
                + grupos_reconciliacion
                + lote.grupos_validos
            )
            procesados = lote.grupos_emitidos + lote.grupos_fallidos
            procesados += grupos_reconciliacion
            if total_emitible:
                lote.mensaje_resumen = (
                    f"Procesando comprobante {procesados} de {total_emitible}..."
                )
            else:
                lote.mensaje_resumen = "Procesando comprobantes..."
            return
        if lote.estado == "en_cola":
            lote.mensaje_resumen = "El lote está en cola para procesamiento."
            return

        if grupos_reconciliacion:
            lote.estado = "requiere_reconciliacion"
            lote.mensaje_resumen = (
                "ARCA pudo haber autorizado comprobantes que no quedaron guardados. "
                "No reintentes este lote hasta reconciliarlo."
            )
        elif lote.total_grupos and lote.grupos_emitidos == lote.total_grupos:
            lote.estado = "completado"
            lote.mensaje_resumen = (
                "Todos los comprobantes del lote fueron emitidos por FactuFlow."
            )
        elif lote.total_grupos and grupos_resueltos == lote.total_grupos:
            if lote.grupos_descartados:
                lote.estado = "cerrado_con_descartes"
                lote.mensaje_resumen = "El lote quedó cerrado con comprobantes descartados por decisión operativa."
            else:
                lote.estado = "cerrado_reconciliado"
                lote.mensaje_resumen = "El lote quedó cerrado con comprobantes emitidos fuera de FactuFlow y verificados contra ARCA."
        elif (lote.grupos_emitidos or lote.grupos_reconciliados_externos) and (
            lote.grupos_validos or lote.grupos_fallidos or lote.grupos_con_error
        ):
            lote.estado = "autorizado_parcial"
            lote.mensaje_resumen = (
                "El lote tiene comprobantes emitidos y pendientes por resolver."
            )
        elif lote.grupos_con_error:
            lote.estado = "con_errores"
            lote.mensaje_resumen = (
                "El lote tiene comprobantes con errores de validación."
            )
        elif lote.grupos_validos:
            lote.estado = "validado"
            lote.mensaje_resumen = "El lote se validó correctamente y puede emitirse."
        elif lote.grupos_fallidos:
            lote.estado = "fallido"
            lote.mensaje_resumen = "No se pudo emitir ningún comprobante del lote."
        else:
            lote.estado = "cargado"
            lote.mensaje_resumen = "El lote fue cargado."

    def _validar_tipo_comprobante_emisor(
        self, empresa: Empresa, tipo_comprobante: int
    ) -> str | None:
        """Valida compatibilidad básica entre emisor y tipo de comprobante."""
        condicion = str(empresa.condicion_iva or "").strip().upper()
        tipos_a = {1, 2, 3}
        tipos_c = {11, 12, 13}

        if condicion == "RI" and tipo_comprobante in tipos_c:
            return (
                "El emisor Responsable Inscripto no puede emitir comprobantes "
                "tipo C. Usá un formato particular con Factura A/B según corresponda."
            )
        if condicion in {"MONOTRIBUTO", "EXENTO"} and tipo_comprobante in tipos_a:
            return "El emisor no Responsable Inscripto no puede emitir comprobantes tipo A."
        return None

    async def _obtener_grupos_emitibles(
        self, lote_id: int
    ) -> list[LoteComprobanteGrupo]:
        result = await self.db.execute(
            select(LoteComprobanteGrupo)
            .options(selectinload(LoteComprobanteGrupo.filas))
            .where(
                LoteComprobanteGrupo.lote_id == lote_id,
                LoteComprobanteGrupo.estado == "validado",
            )
            .order_by(LoteComprobanteGrupo.orden)
            .execution_options(populate_existing=True)
        )
        return list(result.scalars().all())

    async def _reconciliar_grupos_autorizados_existentes(self, lote_id: int) -> int:
        """Vincula comprobantes locales ya autorizados sin solicitar CAE."""
        reconciliados = 0
        for grupo in await self._obtener_grupos_emitibles(lote_id):
            try:
                payload = grupo.payload_json or {}
                request = EmitirComprobanteRequest.model_validate(payload)
                if await self._reconciliar_grupo_autorizado_existente(grupo, request):
                    reconciliados += 1
            except DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS:
                raise
            except Exception:  # pragma: no cover - fallback defensivo
                logger.exception(
                    "No se pudo reconciliar localmente el grupo %s",
                    grupo.comprobante_ref,
                )
        return reconciliados

    async def _lote_tiene_intentos_fiscales_inciertos(self, lote_id: int) -> bool:
        """Indica si un lote tiene intentos fiscales que requieren reconciliación."""
        intento_incierto = (
            await self.db.execute(
                select(IntentoEmisionFiscal.id)
                .where(
                    IntentoEmisionFiscal.lote_id == lote_id,
                    IntentoEmisionFiscal.estado.in_(
                        {"en_proceso", "requiere_reconciliacion"}
                    ),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        return intento_incierto is not None

    async def _lote_tiene_evidencia_fiscal_local_coherente(self, lote_id: int) -> bool:
        """Verifica grupos autorizados antes de cerrar un lote stale localmente."""
        grupos_autorizados = list(
            (
                await self.db.execute(
                    select(LoteComprobanteGrupo)
                    .options(selectinload(LoteComprobanteGrupo.filas))
                    .where(
                        LoteComprobanteGrupo.lote_id == lote_id,
                        LoteComprobanteGrupo.estado == "autorizado",
                    )
                    .order_by(LoteComprobanteGrupo.orden)
                )
            )
            .scalars()
            .all()
        )
        for grupo in grupos_autorizados:
            try:
                request = EmitirComprobanteRequest.model_validate(
                    grupo.payload_json or {}
                )
            except Exception:
                logger.exception(
                    "No se pudo validar payload local del grupo autorizado %s",
                    grupo.comprobante_ref,
                )
                return False
            if not await self._reconciliar_grupo_autorizado_existente(grupo, request):
                return False
        return True

    async def _reconciliar_grupo_autorizado_existente(
        self, grupo: LoteComprobanteGrupo, request: EmitirComprobanteRequest
    ) -> bool:
        """Vincula solo comprobantes respaldados por un intento fiscal del grupo."""
        totales = self.facturacion_service._calcular_totales(request.items)
        result_intentos = await self.db.execute(
            select(IntentoEmisionFiscal)
            .where(
                IntentoEmisionFiscal.lote_id == grupo.lote_id,
                IntentoEmisionFiscal.grupo_id == grupo.id,
            )
            .order_by(IntentoEmisionFiscal.id)
        )
        intentos_grupo = list(result_intentos.scalars().all())
        if any(
            intento.estado in {"en_proceso", "requiere_reconciliacion"}
            for intento in intentos_grupo
        ):
            return False
        intentos_autorizados = [
            intento for intento in intentos_grupo if intento.estado == "autorizado"
        ]
        if len(intentos_autorizados) != 1:
            return False

        intento = intentos_autorizados[0]
        if (
            intento.comprobante_id is None
            or intento.numero_planificado is None
            or not intento.cae
        ):
            return False

        comprobante = (
            await self.db.execute(
                select(Comprobante)
                .options(
                    selectinload(Comprobante.punto_venta),
                    selectinload(Comprobante.items),
                )
                .where(Comprobante.id == intento.comprobante_id)
            )
        ).scalar_one_or_none()
        if comprobante is None:
            return False

        comprobante_vinculado = (
            await self.db.execute(
                select(LoteComprobanteGrupo.id)
                .where(
                    LoteComprobanteGrupo.comprobante_id == comprobante.id,
                    LoteComprobanteGrupo.id != grupo.id,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if comprobante_vinculado is not None:
            return False

        if not self._intento_local_coincide_con_grupo(
            intento=intento,
            comprobante=comprobante,
            request=request,
            total=self._redondear_centavos(Decimal(str(totales["total"]))),
        ):
            return False

        grupo.estado = "autorizado"
        grupo.cae = comprobante.cae
        grupo.numero_asignado = comprobante.numero
        grupo.comprobante_id = comprobante.id
        grupo.mensajes_json = [
            "Comprobante ya guardado y respaldado por intento fiscal del lote.",
            f"CAE {comprobante.cae}",
        ]
        await self._marcar_filas(grupo, "autorizado", grupo.mensajes_json)
        return True

    def _intento_local_coincide_con_grupo(
        self,
        *,
        intento: IntentoEmisionFiscal,
        comprobante: Comprobante,
        request: EmitirComprobanteRequest,
        total: Decimal,
    ) -> bool:
        """Valida que intento, comprobante y payload del grupo sean el mismo CAE."""
        total_intento = self._redondear_centavos(Decimal(str(intento.total)))
        total_comprobante = self._redondear_centavos(Decimal(str(comprobante.total)))
        idempotencia = IdempotenciaFiscalService(self.db)
        payload = request.model_dump(mode="json")
        payload_hash = idempotencia.calcular_payload_hash(
            idempotencia.payload_sin_confirmacion_duplicado(payload)
        )
        huella_request = idempotencia.calcular_huella_logica(
            request=request,
            punto_venta_numero=intento.punto_venta_numero,
            total=total,
        )
        return all(
            [
                intento.payload_hash == payload_hash,
                intento.huella_logica == huella_request,
                self._comprobante_snapshot_coincide_con_request(comprobante, request),
                intento.empresa_id == request.empresa_id,
                intento.punto_venta_id == request.punto_venta_id,
                intento.tipo_comprobante == request.tipo_comprobante,
                intento.fecha_emision == request.fecha_emision,
                total_intento == total,
                intento.receptor_tipo_documento == request.tipo_documento,
                intento.receptor_numero_documento == request.numero_documento,
                intento.receptor_razon_social == request.razon_social,
                comprobante.empresa_id == request.empresa_id,
                comprobante.punto_venta_id == request.punto_venta_id,
                comprobante.tipo_comprobante == request.tipo_comprobante,
                comprobante.numero == intento.numero_planificado,
                comprobante.fecha_emision == request.fecha_emision,
                total_comprobante == total,
                comprobante.estado == "autorizado",
                comprobante.cae == intento.cae,
                bool(comprobante.cae),
                bool(comprobante.cae_vencimiento),
                comprobante.cae_vencimiento == intento.cae_vencimiento,
                comprobante.receptor_tipo_documento == request.tipo_documento,
                comprobante.receptor_numero_documento == request.numero_documento,
                comprobante.receptor_razon_social == request.razon_social,
            ]
        )

    def _comprobante_snapshot_coincide_con_request(
        self,
        comprobante: Comprobante,
        request: EmitirComprobanteRequest,
    ) -> bool:
        """Compara el snapshot fiscal local guardado contra el request original."""
        if comprobante.concepto != request.concepto:
            return False
        if comprobante.fecha_servicio_desde != request.fecha_servicio_desde:
            return False
        if comprobante.fecha_servicio_hasta != request.fecha_servicio_hasta:
            return False
        if comprobante.fecha_vto_pago != request.fecha_vto_pago:
            return False
        if comprobante.fecha_vencimiento != request.fecha_vto_pago:
            return False
        if self._normalizar_texto_snapshot(comprobante.moneda).upper() != (
            self._normalizar_texto_snapshot(request.moneda).upper()
        ):
            return False
        if self._decimal_snapshot(comprobante.cotizacion) != self._decimal_snapshot(
            request.cotizacion
        ):
            return False
        if self._normalizar_texto_snapshot(
            comprobante.receptor_condicion_iva
        ) != self._normalizar_texto_snapshot(request.condicion_iva):
            return False
        if self._normalizar_texto_snapshot(
            comprobante.receptor_domicilio
        ) != self._normalizar_texto_snapshot(request.domicilio):
            return False

        items_comprobante = sorted(comprobante.items, key=lambda item: item.orden)
        items_request = sorted(request.items, key=lambda item: item.orden)
        if len(items_comprobante) != len(items_request):
            return False
        for item_comprobante, item_request in zip(items_comprobante, items_request):
            if item_comprobante.orden != item_request.orden:
                return False
            if self._normalizar_texto_snapshot(
                item_comprobante.codigo
            ) != self._normalizar_texto_snapshot(item_request.codigo):
                return False
            if self._normalizar_texto_snapshot(
                item_comprobante.descripcion
            ) != self._normalizar_texto_snapshot(item_request.descripcion):
                return False
            if self._normalizar_texto_snapshot(
                item_comprobante.unidad
            ) != self._normalizar_texto_snapshot(item_request.unidad):
                return False
            if self._decimal_snapshot(item_comprobante.cantidad) != (
                self._decimal_snapshot(item_request.cantidad)
            ):
                return False
            if self._decimal_snapshot(item_comprobante.precio_unitario) != (
                self._decimal_snapshot(item_request.precio_unitario)
            ):
                return False
            if self._decimal_snapshot(item_comprobante.descuento_porcentaje) != (
                self._decimal_snapshot(item_request.descuento_porcentaje)
            ):
                return False
            if self._decimal_snapshot(item_comprobante.iva_porcentaje) != (
                self._decimal_snapshot(item_request.iva_porcentaje)
            ):
                return False
        return True

    @staticmethod
    def _normalizar_texto_snapshot(value: Any) -> str:
        """Normaliza textos persistidos para comparar snapshots locales."""
        return str(value or "").strip()

    @staticmethod
    def _decimal_snapshot(value: Any) -> Decimal:
        """Normaliza decimales persistidos para comparar snapshots locales."""
        if value is None:
            return Decimal("0")
        return Decimal(str(value))

    async def _marcar_filas(
        self, grupo: LoteComprobanteGrupo, estado: str, mensajes: list[str]
    ) -> None:
        """Actualiza filas sin disparar lazy-load luego de locks fiscales."""
        identidad = sa_inspect(grupo).identity
        if not identidad:
            raise LoteComprobanteError(
                "El grupo no conserva una identidad persistida para actualizar filas."
            )
        grupo_id = int(identidad[0])
        await self.db.execute(
            update(LoteComprobanteFila)
            .where(LoteComprobanteFila.grupo_id == grupo_id)
            .values(estado=estado, mensajes_json=mensajes)
        )

    def _normalize_header(self, value: Any) -> str:
        return str(value or "").strip().lower()

    @staticmethod
    def _valor_no_finito_json(value: Any) -> Any:
        """Conserva valores inválidos como texto diagnosticable y JSON válido."""
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        if isinstance(value, Decimal) and not value.is_finite():
            return str(value)
        return value

    def _normalize_cell_value(self, value: Any) -> Any:
        if value is None:
            return ""
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return self._valor_no_finito_json(value)

    def _parse_int(self, value: Any) -> int | None:
        try:
            if value in (None, ""):
                return None
            return int(value)
        except (TypeError, ValueError):
            return None

    def _parse_decimal(
        self, value: Any, default: Decimal | None = None
    ) -> Decimal | None:
        if value in (None, ""):
            return default
        text = str(value).strip().replace("$", "").replace(" ", "")
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        elif "," in text:
            text = text.replace(",", ".")
        try:
            parsed = Decimal(text)
            return parsed if parsed.is_finite() else None
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _redondear_centavos(value: Decimal) -> Decimal:
        """Redondea importes fiscales a centavos para comparaciones exactas."""
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def _parse_date(self, value: Any) -> date | None:
        if value in (None, ""):
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)) and 1 <= value <= 60000:
            try:
                return from_excel(value).date()
            except (TypeError, ValueError):
                return None
        text = str(value).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            return None

    def _parse_tipo_documento(self, value: Any) -> int | None:
        normalized = str(value or "").strip().upper()
        return self.TIPO_DOCUMENTO_MAP.get(normalized)

    def _parse_condicion_iva(self, value: Any) -> str | None:
        return normalizar_condicion_iva_receptor(str(value or ""))
