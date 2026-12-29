"""Recupera los resultados de una operación de lote que ya quedó inmovilizada."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.arca.exceptions import ArcaError
from app.arca.models import ComprobanteRequest
from app.arca.plazo_emision import FechaFueraDePlazo, validar_plazos
from app.core.config import settings
from app.core.database import DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS
from app.services import verificacion_lotes_worker
from app.core.evidencia_fiscal import EvidenciaFiscalError, solicitud_historica
from app.core.fiscal_storage import sum_decimals
from app.models.elegibilidad_rece import (
    OperacionIdempotenteElegibilidadRece,
    PuntoVentaGuardaEmisionRece as Guarda,
)
from app.models.idempotencia_fiscal import IntentoEmisionFiscal as Intento
from app.models.idempotencia_fiscal import OperacionIdempotente as Operacion
from app.models.lote_comprobante import (
    LoteComprobante as Lote,
    LoteComprobanteEvento as Evento,
    LoteComprobanteFila as Fila,
    LoteComprobanteGrupo as Grupo,
)
from app.models.usuario import Usuario
from app.models.usuario_emisor_acceso import UsuarioEmisorAcceso
from app.models.comprobante import Comprobante
from app.models.idempotencia_fiscal import LoteDuplicadoEvidencia
from sqlalchemy.orm import selectinload
from app.services.duplicados_lotes_service import (
    DuplicadosLotesService,
    DuplicadosLoteError,
)
from app.schemas.comprobante import EmitirComprobanteRequest, EmitirComprobanteResponse
from app.schemas.lote_comprobante import (
    ComprobanteRemanente,
    ComprobanteReservado,
    ConfirmacionReanudacionLote,
    LoteAccionResponse,
    LoteComprobanteResponse,
    LoteProcesamientoResponse,
    PlanReanudacionLote,
    PlanRemanenteLote,
    VerificacionLote,
)
from app.services.autorizacion_emisor_service import puede_operar_empresa
from app.services.elegibilidad_rece_service import (
    ContextoElegibilidadRece,
    ElegibilidadReceError,
    ElegibilidadReceService,
)
from app.services.idempotencia_fiscal_service import IdempotenciaFiscalService
from app.services.facturacion_service import (
    FacturacionService,
    ValidationError as ValidacionFiscalError,
)
from app.services.puntos_venta_arca_service import PuntosVentaArcaService
from app.services.lote_comprobantes_service import (
    LoteComprobanteConflictoError,
    LoteComprobantesService,
)
from app.services.recuperacion_comprobante_service import (
    _datos_comprobante,
    _datos_items,
    contenido_coincidente,
    cotejar_autorizacion,
    consultar_autorizacion_coincidente,
    evidencia_del_intento,
    recuperar_comprobante,
)

INCIERTO = "requiere_reconciliacion"
SIN_ENVIAR = (
    "Sin enviar. Revisá el alcance del reintento antes de confirmar la fecha fiscal."
)
POR_CONSULTA = 5
MAX_POR_CONSULTA = 25
REANUDACION_CONFIRMADA = "reanudacion_numeracion_reservada_confirmada"
REANUDACION_NO_ENVIADA = "reanudacion_detenida_antes_del_envio"


def _rechazado(i):
    return (
        i.estado == "rechazado_arca"
        and i.resultado_fiscal_at is not None
        and i.categoria_error in {"arca_no_aprobado", "arca_rechazo_global_excluyente"}
        and i.cae is None
        and i.comprobante_id is None
    )


def _cerrado_sin_envio(intento, guarda):
    return (
        guarda is not None
        and guarda.fase == "cerrada_pre_arca"
        and guarda.arca_iniciada_en is None
        and guarda.cerrada_en is not None
        and intento.estado == "fallido_verificado"
        and intento.solicitud_arca_at is None
        and intento.resultado_fiscal_at is None
        and intento.cae is None
        and intento.comprobante_id is None
    )


def _particion(evento, material, miembros):
    if not evento or evento.get("seleccion_hash") != material["grupos_hash"]:
        return None
    partes = [evento.get(k) for k in ("procesados", "sublote", "remanente")]
    if not all(
        isinstance(p, list)
        and all(isinstance(g, int) and not isinstance(g, bool) for g in p)
        for p in partes
    ):
        return None
    if sorted(g for parte in partes for g in parte) != sorted(material["grupo_ids"]):
        return None
    if evento.get("guardas") != miembros or not partes[1]:
        return None
    # Un bloque enviado pertenece a una sola guarda y tiene todos sus intentos.
    if sorted(partes[1]) not in miembros.values():
        return None
    if set(partes[0] + partes[1]) != {g for ids in miembros.values() for g in ids}:
        return None
    return set(partes[2])


@dataclass
class Recuperacion:
    lote: Lote
    operacion: Operacion
    grupos: dict
    intentos: dict
    guardas: dict
    sin_enviar: set
    membresia_probada: bool
    vinculados: set[int]
    con_envio_anterior: set[int]
    filas_excel: dict[int, list[int]]

    def autorizado(self, g):
        i = self.intentos.get(g.id)
        return bool(
            g.id in self.vinculados
            and i
            and i.estado == "autorizado"
            and g.estado == "autorizado"
            and i.comprobante_id
            and i.comprobante_id == g.comprobante_id
            and i.cae
            and i.cae == g.cae
            and i.numero_planificado == g.numero_asignado
        )

    def rechazado(self, g):
        i = self.intentos.get(g.id)
        return (
            i is not None
            and _rechazado(i)
            and g.estado == "fallido"
            and not g.cae
            and not g.comprobante_id
        )

    def resumen(self):
        autorizados = sum(self.autorizado(g) for g in self.grupos.values())
        rechazados = sum(self.rechazado(g) for g in self.grupos.values())
        return VerificacionLote(
            operacion_id=self.operacion.id,
            autorizados=autorizados,
            pendientes=len(self.grupos)
            - autorizados
            - rechazados
            - len(self.sin_enviar),
            sin_enviar=len(self.sin_enviar),
            rechazados=rechazados,
        )

    def candidato(self, gid):
        i = self.intentos.get(gid)
        if not i or i.estado not in {INCIERTO, "en_proceso", "autorizado"}:
            return None
        g = self.grupos[gid]
        guarda = self.guardas[i.guarda_rece_id]
        if (
            self.autorizado(g)
            or i.solicitud_arca_at is None
            or not guarda.arca_iniciada_en
            or guarda.fase not in {INCIERTO, "arca_iniciada", "cerrada_terminal"}
            or (guarda.fase == "cerrada_terminal" and i.estado != "autorizado")
            or g.estado not in {INCIERTO, "reintentando", "validado", "autorizado"}
            or g.numero_asignado not in (None, i.numero_planificado)
        ):
            return None
        try:
            evidencia = evidencia_del_intento(i)
        except EvidenciaFiscalError:
            return None
        return evidencia, (
            self.operacion.id,
            i.id,
            i.evidencia_hash,
            guarda.token,
            guarda.fase,
        )


class ReconciliacionLoteService:
    def __init__(self, db):
        self.db = db
        self.lotes = LoteComprobantesService(db)

    async def _acceso(self, usuario_id, empresa_id, *, publicar=False):
        consulta = select(Usuario).where(Usuario.id == usuario_id)
        if publicar:
            consulta = consulta.with_for_update(read=True)
        usuario = await self.db.scalar(
            consulta.execution_options(populate_existing=True)
        )
        if usuario and usuario.activo:
            if not publicar:
                permitido = await puede_operar_empresa(self.db, usuario, empresa_id)
            elif usuario.es_admin:
                permitido = True
            else:
                # La revocación y el commit de recuperación se ordenan por la
                # misma fila de acceso. Nunca mantener este bloqueo al consultar ARCA.
                permitido = (
                    await self.db.scalar(
                        select(UsuarioEmisorAcceso.usuario_id)
                        .where(
                            UsuarioEmisorAcceso.usuario_id == usuario_id,
                            UsuarioEmisorAcceso.empresa_id == empresa_id,
                        )
                        .with_for_update(read=True)
                    )
                    is not None
                )
            if permitido:
                return
        raise PermissionError("Perdiste el permiso para operar este emisor.")

    async def _grafo(
        self,
        lote_id,
        empresa_id,
        op_id,
        *,
        bloquear=False,
        para_remanente=False,
        reserva_remanente_id=None,
    ):
        async def filas(modelo, *criterios):
            stmt = select(modelo).where(*criterios).order_by(modelo.id)
            if bloquear:
                stmt = stmt.with_for_update()
            return (
                await self.db.scalars(stmt.execution_options(populate_existing=True))
            ).all()

        operaciones = await filas(
            Operacion,
            Operacion.id == op_id,
            Operacion.lote_id == lote_id,
            Operacion.empresa_id == empresa_id,
            Operacion.estado.in_(
                [INCIERTO, "finalizado"] if para_remanente else [INCIERTO]
            ),
            Operacion.tipo_operacion.in_({"procesar_lote", "reintentar_fallidos_lote"}),
        )
        if not operaciones:
            return None
        op = operaciones[0]
        intentos = await filas(Intento, Intento.operacion_id == op.id)
        guardas = {g.id: g for g in await filas(Guarda, Guarda.operacion_id == op.id)}
        lotes = await filas(Lote, Lote.id == lote_id, Lote.empresa_id == empresa_id)
        if not lotes or not intentos or not guardas:
            return None
        lote = lotes[0]
        meta = lote.metadata_json or {}
        material = meta.get("pf19b_rece_material")
        cerrado = op.estado == "finalizado"
        if (
            lote.estado
            not in ({"fallido", "autorizado_parcial"} if cerrado else {INCIERTO})
            or lote.compactado_at
            or meta.get("operacion_idempotente_id") != op.id
            or not IdempotenciaFiscalService.material_rece_valido(
                material, empresa_id=empresa_id
            )
        ):
            return None
        if op.response_json is None and not await self.db.scalar(
            select(Operacion.response_json.is_(None)).where(Operacion.id == op.id)
        ):
            return None
        if not self._respuesta_compatible(op, lote, material):
            return None
        seleccion = material["grupo_ids"]
        grupos = await filas(Grupo, Grupo.lote_id == lote.id, Grupo.id.in_(seleccion))
        if not IdempotenciaFiscalService.material_rece_coincide_grupos(
            material, empresa_id=empresa_id, grupos=grupos
        ):
            return None
        if any(
            g.duplicados_reserva_operacion_id not in (None, op.id, reserva_remanente_id)
            for g in grupos
        ):
            return None
        if not await self._snapshots_validos(op, grupos):
            return None
        por_grupo = {g.id: g for g in grupos}
        if len({i.grupo_id for i in intentos}) != len(intentos):
            return None
        miembros = defaultdict(list)
        for i in intentos:
            g = por_grupo.get(i.grupo_id)
            guarda = guardas.get(i.guarda_rece_id)
            if (
                not g
                or not guarda
                or i.lote_id != lote.id
                or i.empresa_id != empresa_id
                or i.duplicados_generacion_id != op.duplicados_generacion_id
                or i.tipo_comprobante != g.tipo_comprobante
                or i.punto_venta_numero != g.punto_venta_numero
                or g.punto_venta_id != i.punto_venta_id
                or g.ambiente != i.ambiente
                or guarda.empresa_id != empresa_id
                or guarda.punto_venta_id != i.punto_venta_id
                or guarda.ambiente != i.ambiente
                or guarda.elegibilidad_revision_id
                != i.punto_venta_elegibilidad_revision_id
                or guarda.punto_venta_revision_fiscal != i.punto_venta_revision_fiscal
                or g.punto_venta_elegibilidad_revision_id
                != guarda.elegibilidad_revision_id
                or g.punto_venta_revision_fiscal != guarda.punto_venta_revision_fiscal
            ):
                return None
            miembros[str(guarda.id)].append(g.id)
        if set(miembros) != {str(k) for k in guardas}:
            return None
        detalle = (
            select(Fila.grupo_id, Fila.lote_id, Fila.comprobante_ref, Fila.fila_excel)
            .where(Fila.grupo_id.in_(seleccion))
            .order_by(Fila.id)
        )
        if bloquear:
            detalle = detalle.with_for_update()
        detalle = (await self.db.execute(detalle)).all()
        if {f.grupo_id for f in detalle} != set(seleccion) or any(
            f.lote_id != lote.id
            or f.comprobante_ref != por_grupo[f.grupo_id].comprobante_ref
            for f in detalle
        ):
            return None
        eventos = [
            e
            for e in await self.db.scalars(
                select(Evento.metadata_json).where(
                    Evento.lote_id == lote.id, Evento.accion == "frontera_envio_lote"
                )
            )
            if isinstance(e, dict) and e.get("operacion_id") == op.id
        ]
        por_intento = {i.grupo_id: i for i in intentos}
        remanente = (
            _particion(
                eventos[0], material, {k: sorted(v) for k, v in miembros.items()}
            )
            if len(eventos) == 1
            else None
        )
        historicos = await self.db.execute(
            select(Intento, Guarda)
            .outerjoin(Guarda, Guarda.id == Intento.guarda_rece_id)
            .where(
                Intento.grupo_id.in_(seleccion),
                Intento.operacion_id.is_distinct_from(op.id),
            )
        )
        historicos = historicos.all()
        ambiguos = {
            i.grupo_id
            for i, guarda in historicos
            if not (
                op.tipo_operacion == "reintentar_fallidos_lote"
                and i.operacion_id is not None
                and i.operacion_id < op.id
                and (_rechazado(i) or _cerrado_sin_envio(i, guarda))
            )
        }
        if ambiguos:
            return None
        if not await self._generacion_coincide(op, grupos):
            return None
        vinculados = await self._autorizaciones_locales(intentos)
        sin_enviar = {
            gid
            for gid in remanente or ()
            if gid not in por_intento
            and por_grupo[gid].estado
            in ({"fallido"} if cerrado else {INCIERTO, "validado", "reintentando"})
            and all(
                v is None
                for v in (
                    por_grupo[gid].cae,
                    por_grupo[gid].numero_asignado,
                    por_grupo[gid].comprobante_id,
                )
            )
        }
        for gid, i in por_intento.items():
            if (
                _cerrado_sin_envio(i, guardas[i.guarda_rece_id])
                and not por_grupo[gid].cae
                and not por_grupo[gid].comprobante_id
                and not por_grupo[gid].numero_asignado
            ):
                sin_enviar.add(gid)
        completa = remanente is not None or (
            not eventos and set(por_intento) == set(seleccion)
        )
        filas_excel = defaultdict(list)
        for fila in detalle:
            filas_excel[fila.grupo_id].append(fila.fila_excel)
        return Recuperacion(
            lote,
            op,
            por_grupo,
            por_intento,
            guardas,
            sin_enviar,
            completa,
            vinculados,
            {i.grupo_id for i, _ in historicos if _rechazado(i)},
            filas_excel,
        )

    async def _generacion_coincide(self, op, grupos):
        generacion = (
            await self.db.get(LoteDuplicadoEvidencia, op.duplicados_generacion_id)
            if op.duplicados_generacion_id
            else None
        )
        if generacion is None or not isinstance(op.control_duplicados_json, dict):
            return False
        duplicados = DuplicadosLotesService(self.db)
        try:
            await duplicados._validar_integridad_generacion(
                generacion,
                operacion_id=op.id,
                empresa_id=op.empresa_id,
                lote_id=op.lote_id,
                ambiente=grupos[0].ambiente,
            )
        except DuplicadosLoteError:
            return False
        original = generacion.control_snapshot_json.get("seleccion_original")
        if (
            not isinstance(original, list)
            or op.control_duplicados_json.get("seleccion_original") != original
            or op.control_duplicados_json.get("duplicados_generacion_id")
            != generacion.id
        ):
            return False
        # La generación de duplicados puede cubrir el lote raíz completo. El
        # material RECE y la frontera de envío delimitan el reintento confirmado.
        seleccionados = {g.id for g in grupos}
        seleccion = duplicados._seleccion_material(
            sorted(grupos, key=lambda g: (g.orden, g.id))
        )
        return [
            x
            for x in original
            if isinstance(x, dict) and x.get("grupo_id") in seleccionados
        ] == seleccion

    async def _autorizaciones_locales(self, intentos):
        vinculados = set()
        autorizados = {
            i.comprobante_id: i
            for i in intentos
            if i.estado == "autorizado" and i.comprobante_id
        }
        if autorizados:
            locales = await self.db.scalars(
                select(Comprobante)
                .where(Comprobante.id.in_(autorizados))
                .options(selectinload(Comprobante.items))
            )
            for comprobante in locales:
                i = autorizados[comprobante.id]
                try:
                    evidencia = evidencia_del_intento(i)
                except EvidenciaFiscalError:
                    continue
                if (
                    i.cae
                    and i.cae_vencimiento
                    and contenido_coincidente(
                        comprobante,
                        _datos_comprobante(evidencia, i.cae, i.cae_vencimiento),
                        _datos_items(evidencia),
                    )
                ):
                    vinculados.add(i.grupo_id)
        return vinculados

    async def _snapshots_validos(self, op, grupos):
        contextos = {
            ContextoElegibilidadRece(
                empresa_id=g.empresa_id,
                punto_venta_id=g.punto_venta_id,
                punto_venta_numero=g.punto_venta_numero,
                ambiente=g.ambiente,
                elegibilidad_revision_id=g.punto_venta_elegibilidad_revision_id,
                punto_venta_revision_fiscal=g.punto_venta_revision_fiscal,
            )
            for g in grupos
        }
        snapshots = (
            await self.db.scalars(
                select(OperacionIdempotenteElegibilidadRece).where(
                    OperacionIdempotenteElegibilidadRece.operacion_id == op.id
                )
            )
        ).all()
        campos = (
            "empresa_id",
            "punto_venta_id",
            "ambiente",
            "elegibilidad_revision_id",
            "punto_venta_revision_fiscal",
        )

        def identidad(c):
            return tuple(getattr(c, k) for k in campos)

        return (
            {identidad(c) for c in contextos} == {identidad(s) for s in snapshots}
            and len(contextos) == len(snapshots)
            and op.rece_snapshot_hash
            == ElegibilidadReceService.calcular_digest_contextos(list(contextos))
        )

    def _respuesta_compatible(self, op, lote, material):
        raw = op.response_json
        if raw is None:
            return True
        if IdempotenciaFiscalService.respuesta_worker_en_progreso_valida(
            raw,
            lote_id=lote.id,
            empresa_id=lote.empresa_id,
            operacion_id=op.id,
            material_rece=material,
        ):
            return True
        try:
            if op.tipo_operacion == "procesar_lote" or lote.metadata_json.get(
                "reintento_background"
            ):
                respuesta = LoteProcesamientoResponse.model_validate(raw)
                if respuesta.en_progreso:
                    return False
            else:
                respuesta = LoteAccionResponse.model_validate(raw)
        except ValidationError:
            return False
        meta = respuesta.lote.metadata_json or {}
        return (
            meta.get("operacion_idempotente_id") == op.id
            and meta.get("pf19b_rece_material") == material
            and self.lotes.respuesta_lote_coincide_operacion(
                respuesta,
                estado_operacion=op.estado,
                operacion_id=op.id,
                lote_id=lote.id,
                empresa_id=lote.empresa_id,
            )
        )

    async def _exigir_cierre_remanente(self, grafo):
        lote, op = grafo.lote, grafo.operacion
        final = grafo.resumen().model_dump()
        cierres = [
            e
            for e in await self.db.scalars(
                select(Evento.metadata_json).where(
                    Evento.lote_id == lote.id,
                    Evento.accion == "verificacion_lote_cerrada",
                )
            )
            if isinstance(e, dict) and e.get("operacion_id") == op.id
        ]
        respuesta = (op.response_json or {}).get("lote") or {}
        if (
            final["pendientes"]
            or any(
                g.fase not in {"cerrada_terminal", "cerrada_pre_arca"}
                for g in grafo.guardas.values()
            )
            or any(
                grafo.grupos[gid].estado != "fallido"
                or grafo.grupos[gid].mensajes_json != [SIN_ENVIAR]
                for gid in grafo.sin_enviar
            )
            or cierres != [final]
            or lote.metadata_json.get("verificacion_final") != final
            or (respuesta.get("metadata_json") or {}).get("verificacion_final") != final
        ):
            raise LoteComprobanteConflictoError(
                "No se pudo comprobar el cierre de la verificación del lote."
            )

    async def _comprobar_puntos_remanente(
        self, empresa_id, grupos, sistemas, *, bloquear
    ):
        """Lee ARCA sólo fuera de la transacción que reclama la selección."""
        elegibilidad = ElegibilidadReceService(self.db)
        series = {}
        for g in grupos:
            serie = (g.punto_venta_id, g.tipo_comprobante)
            if serie not in series:
                series[serie] = g
            primero = series[serie]
            if (
                g.ambiente != settings.arca_env
                or g.punto_venta_numero != primero.punto_venta_numero
                or g.punto_venta_revision_fiscal != primero.punto_venta_revision_fiscal
                or g.punto_venta_elegibilidad_revision_id
                != primero.punto_venta_elegibilidad_revision_id
            ):
                raise ElegibilidadReceError()
        if not bloquear:
            fiscal = self.lotes.facturacion_service
            empresa = await fiscal._obtener_empresa(empresa_id)
            certificado = await fiscal._obtener_certificado_activo(empresa_id)
            cliente = await fiscal._obtener_cliente_wsfe(empresa, certificado)
            fiscal._validar_identidad_evidencia(
                {"cuit": empresa.cuit, "ambiente": settings.arca_env}, cliente
            )
            puntos = await cliente.fe_param_get_ptos_venta()
            try:
                sistemas = {
                    g.punto_venta_id: PuntosVentaArcaService.sistema_habilitado_para_reserva(
                        puntos, g.punto_venta_numero
                    )
                    for g in series.values()
                }
            except ElegibilidadReceError as exc:
                raise ElegibilidadReceError(
                    "ARCA no confirmó la habilitación del punto de venta. Revisá los puntos de venta antes de emitir."
                ) from exc
        for (punto_id, tipo), g in sorted(series.items()):
            if not sistemas or not sistemas.get(punto_id):
                raise ElegibilidadReceError()
            actual = await elegibilidad.exigir_contexto_preautorizacion(
                empresa_id=empresa_id,
                punto_venta_id=punto_id,
                ambiente=g.ambiente,
                tipo_comprobante=tipo,
                bloquear=bloquear,
            )
            if (
                actual.punto_venta_numero != g.punto_venta_numero
                or actual.punto_venta_revision_fiscal != g.punto_venta_revision_fiscal
            ):
                raise ElegibilidadReceError()
            await elegibilidad.comprobar_revision_remanente(
                actual, g.punto_venta_elegibilidad_revision_id, sistemas[punto_id]
            )
            if await self.db.scalar(
                select(Intento.id)
                .where(
                    Intento.empresa_id == empresa_id,
                    Intento.punto_venta_id == punto_id,
                    Intento.tipo_comprobante == tipo,
                    Intento.estado.in_(
                        IdempotenciaFiscalService.ESTADOS_INTENTO_BLOQUEANTES
                    ),
                )
                .limit(1)
            ):
                raise ElegibilidadReceError(
                    f"Hay una emisión pendiente de verificación en el punto de venta {g.punto_venta_numero}. "
                    "Resolvela antes de emitir estos comprobantes."
                )
        return sistemas

    async def preparar_remanente(self, lote_id, empresa_id, usuario_id, op_id):
        plan, _ = await self._plan_remanente(lote_id, empresa_id, usuario_id, op_id)
        return plan

    async def _plan_remanente(
        self, lote_id, empresa_id, usuario_id, op_id, *, reserva_id=None, sistemas=None
    ):
        """Reconstruye la selección y sólo ofrece confirmación tras acreditar el punto."""
        grafo = await self._grafo(
            lote_id,
            empresa_id,
            op_id,
            para_remanente=True,
            bloquear=reserva_id is not None,
            reserva_remanente_id=reserva_id,
        )
        await self._acceso(usuario_id, empresa_id, publicar=reserva_id is not None)
        if not grafo or not grafo.membresia_probada:
            raise LoteComprobanteConflictoError(
                "No se pudo comprobar qué comprobantes quedaron sin enviar. Actualizá el lote."
            )
        ids = grafo.sin_enviar - grafo.con_envio_anterior
        if not ids:
            raise LoteComprobanteConflictoError(
                "No quedan comprobantes que nunca se hayan enviado a ARCA."
            )
        grupos = sorted(
            (grafo.grupos[gid] for gid in ids), key=lambda g: (g.orden, g.id)
        )
        comprobantes = []
        importes = defaultdict(list)
        try:
            for g in grupos:
                solicitud = EmitirComprobanteRequest.model_validate(g.payload_json)
                if (
                    solicitud.empresa_id != empresa_id
                    or solicitud.punto_venta_id != g.punto_venta_id
                    or solicitud.tipo_comprobante != g.tipo_comprobante
                ):
                    raise LoteComprobanteConflictoError(
                        "El contenido no coincide con el lote."
                    )
                total = self.lotes.facturacion_service.preparar_importes(
                    solicitud.items
                )["total"]
                importes[solicitud.moneda].append(total)
                comprobantes.append(
                    ComprobanteRemanente(
                        grupo_id=g.id,
                        referencia=g.comprobante_ref,
                        filas=sorted(grafo.filas_excel[g.id]),
                        fecha_emision=solicitud.fecha_emision,
                        concepto=solicitud.concepto,
                        fecha_servicio_desde=solicitud.fecha_servicio_desde,
                        fecha_servicio_hasta=solicitud.fecha_servicio_hasta,
                        fecha_vto_pago=solicitud.fecha_vto_pago,
                        punto_venta=g.punto_venta_numero,
                        tipo_comprobante=g.tipo_comprobante,
                        receptor=solicitud.razon_social,
                        descripciones=[i.descripcion for i in solicitud.items],
                        moneda=solicitud.moneda,
                        total=total,
                    )
                )
        except (ValidationError, ValidacionFiscalError) as exc:
            raise LoteComprobanteConflictoError(
                "No se pudo reconstruir el contenido original del lote."
            ) from exc
        plan = PlanRemanenteLote(
            lote_id=lote_id,
            operacion_id=op_id,
            comprobantes=comprobantes,
            totales_por_moneda={m: sum_decimals(v) for m, v in importes.items()},
        )
        if grafo.operacion.estado == INCIERTO:
            plan.bloqueo = "Podés revisar los datos. Para emitir, primero completá la verificación del lote."
            return plan, None
        await self._exigir_cierre_remanente(grafo)
        if not all(
            grafo.lote.metadata_json.get(campo)
            for campo in ("opciones_concepto", "opciones_descripcion_item")
        ):
            plan.bloqueo = "El lote no conserva la confirmación del concepto o de la descripción. Revisá el archivo original."
            return plan, None
        try:
            validar_plazos((c.fecha_emision, c.concepto) for c in comprobantes)
        except FechaFueraDePlazo as exc:
            plan.bloqueo = exc.detalle
            return plan, None
        try:
            sistemas = await self._comprobar_puntos_remanente(
                empresa_id, grupos, sistemas, bloquear=reserva_id is not None
            )
        except ElegibilidadReceError as exc:
            plan.bloqueo = exc.mensaje
            return plan, None
        except (
            ArcaError,
            EvidenciaFiscalError,
            ValidacionFiscalError,
            AttributeError,
            TimeoutError,
        ):
            plan.bloqueo = "No se pudo comprobar el punto de venta en ARCA. Volvé a revisar los comprobantes antes de emitir."
            return plan, None
        if reserva_id is None:
            await self._acceso(usuario_id, empresa_id)
            try:
                validar_plazos((c.fecha_emision, c.concepto) for c in comprobantes)
            except FechaFueraDePlazo as exc:
                plan.bloqueo = exc.detalle
                return plan, None
        # Firmar la misma selección que se mostró, sin otra lectura mutable.
        original = grafo.lote.metadata_json["pf19b_rece_material"]["grupos"]
        material = self.lotes.material_de_grupos(
            [g for g in original if g["grupo_id"] in ids]
        )
        fechas, puntos, token = self.lotes._crear_token_confirmacion_desde_payloads(
            [(g.payload_json, g.punto_venta_numero) for g in grupos],
            snapshot_digest=material["grupos_hash"],
        )
        plan.mensaje_confirmacion_fecha_fiscal = (
            self.lotes._crear_mensaje_confirmacion_fecha_fiscal(fechas, puntos)
        )
        plan.confirmacion_fecha_fiscal = token
        return plan, sistemas

    async def exigir_remanente(
        self,
        lote_id,
        empresa_id,
        usuario_id,
        op_id,
        grupo_ids,
        *,
        confirmacion=None,
        reserva_id=None,
        sistemas=None,
    ):
        plan, sistemas = await self._plan_remanente(
            lote_id,
            empresa_id,
            usuario_id,
            op_id,
            reserva_id=reserva_id,
            sistemas=sistemas,
        )
        if plan.bloqueo:
            raise LoteComprobanteConflictoError(plan.bloqueo)
        if sorted(grupo_ids) != sorted(c.grupo_id for c in plan.comprobantes) or (
            reserva_id is None
            and (not confirmacion or confirmacion != plan.confirmacion_fecha_fiscal)
        ):
            raise LoteComprobanteConflictoError(
                "La selección o la confirmación cambió. Volvé a revisar los comprobantes sin enviar."
            )

        return sistemas

    async def resumen(self, lote):
        op_id = (lote.metadata_json or {}).get("operacion_idempotente_id")
        if (
            lote.estado != INCIERTO
            or not isinstance(op_id, int)
            or isinstance(op_id, bool)
        ):
            return None
        grafo = await self._grafo(lote.id, lote.empresa_id, op_id)
        if not grafo:
            return None
        resumen = grafo.resumen()
        resumen.en_curso = (
            settings.batch_worker_enabled
            and await verificacion_lotes_worker.en_curso(self.db, lote.id, op_id)
        )
        return resumen

    async def preparar_reanudacion(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int,
        op_id: int,
        *,
        para_envio: bool = False,
    ) -> PlanReanudacionLote:
        """Verifica el sublote reservado sin emitir ni modificar su estado."""
        await self._acceso(usuario_id, empresa_id)
        grafo = await self._grafo(lote_id, empresa_id, op_id)
        evidencias, huella_local, sin_enviar = self._sublote_reservado(grafo)
        eventos = await self._reanudaciones(lote_id, empresa_id, op_id)
        verificados = self._verificar_tramos_confirmados(grafo, evidencias, eventos)
        contexto = evidencias[0].contexto
        fiscal = FacturacionService(self.db)
        try:
            cliente = await fiscal.cliente_para_evidencia(contexto)
            await self.db.rollback()
            pv, tipo = contexto.punto_venta_numero, contexto.tipo_comprobante
            ultimo = await cliente.fe_comp_ultimo_autorizado(pv, tipo)
            primero = contexto.numero_planificado
            final = evidencias[-1].contexto.numero_planificado
            if (
                not isinstance(ultimo, int)
                or isinstance(ultimo, bool)
                or ultimo < primero - 1
            ):
                raise LoteComprobanteConflictoError(
                    "La numeración de ARCA no coincide con el comienzo del rango reservado."
                )
            if any(numero > ultimo for numero in verificados):
                raise LoteComprobanteConflictoError(
                    "El correlativo de ARCA no coincide con los CAE ya registrados."
                )
            coincidentes = 0
            for evidencia in evidencias:
                numero = evidencia.contexto.numero_planificado
                if numero > ultimo:
                    break
                if numero not in verificados:
                    comprobante = await cliente.fe_comp_consultar(
                        punto_venta=pv, tipo_cbte=tipo, numero=numero
                    )
                    if cotejar_autorizacion(evidencia, comprobante) is None:
                        raise LoteComprobanteConflictoError(
                            "Hay comprobantes en ARCA cuya identidad no coincide con la solicitud original."
                        )
                coincidentes += 1
            desde_tramo = hasta_tramo = None
            if ultimo < final:
                limite = await cliente.fe_comp_tot_x_request()
                if (
                    not isinstance(limite, int)
                    or isinstance(limite, bool)
                    or limite < 1
                ):
                    raise LoteComprobanteConflictoError(
                        "ARCA no informó una capacidad de envío válida."
                    )
                desde_tramo = ultimo + 1
                hasta_tramo = min(final, ultimo + limite)
            if await cliente.fe_comp_ultimo_autorizado(pv, tipo) != ultimo:
                raise LoteComprobanteConflictoError(
                    "La numeración cambió durante la consulta. Volvé a verificar el lote."
                )
        except (ArcaError, EvidenciaFiscalError) as exc:
            raise LoteComprobanteConflictoError(
                "ARCA no permitió verificar el rango reservado."
            ) from exc
        # No ofrecer una confirmación ya bloqueada. En el POST estos controles
        # se ejecutan otra vez, junto al registro durable y bajo bloqueo local.
        revisar = (
            not para_envio
            and desde_tramo is not None
            and coincidentes == len(verificados)
        )
        if revisar:
            sistema_arca = await self._consultar_punto_reservado(cliente, contexto)
        await self._acceso(usuario_id, empresa_id)
        _, huella_actual, _ = self._sublote_reservado(
            await self._grafo(lote_id, empresa_id, op_id)
        )
        if huella_actual != huella_local or eventos != await self._reanudaciones(
            lote_id, empresa_id, op_id
        ):
            raise LoteComprobanteConflictoError(
                "Cambió el estado del lote durante la consulta. Volvé a verificarlo."
            )
        fecha_wsfe = evidencias[0].solicitud_wsfe.fecha_cbte
        fecha = date.fromisoformat(fecha_wsfe)
        texto_tramo = (
            f" Se enviarán los números {desde_tramo} a {hasta_tramo}."
            if desde_tramo is not None
            else ""
        )
        tramo = [
            ComprobanteReservado(
                numero=e.contexto.numero_planificado,
                receptor=e.presentacion.receptor.razon_social,
                concepto=e.solicitud_wsfe.concepto,
                descripciones=[item.descripcion for item in e.presentacion.items],
                moneda=e.solicitud_wsfe.moneda_id,
                total=e.solicitud_wsfe.imp_total,
            )
            for e in evidencias
            if desde_tramo is not None
            and desde_tramo <= e.contexto.numero_planificado <= hasta_tramo
        ]
        if revisar:
            await self._exigir_continuidad(contexto, sistema_arca, bloquear=False)
            for comprobante in tramo:
                fiscal._validar_fecha_emision_arca(fecha, comprobante.concepto)
        return PlanReanudacionLote(
            requiere_verificacion=coincidentes > len(verificados),
            comprobantes=tramo,
            totales_por_moneda={
                moneda: sum_decimals(c.total for c in tramo if c.moneda == moneda)
                for moneda in sorted({c.moneda for c in tramo})
            },
            lote_id=lote_id,
            operacion_id=op_id,
            punto_venta=pv,
            tipo_comprobante=tipo,
            fecha_emision=fecha,
            primer_numero_reservado=primero,
            ultimo_numero_reservado=final,
            ultimo_autorizado_arca=ultimo,
            autorizados_coincidentes=coincidentes,
            cantidad_por_encima_del_correlativo=len(evidencias) - coincidentes,
            primer_numero_a_enviar=desde_tramo,
            ultimo_numero_a_enviar=hasta_tramo,
            sin_enviar=sin_enviar,
            huella=self._huella_reanudacion(huella_local, ultimo, hasta_tramo, eventos),
            mensaje_confirmacion=(
                f"Está seguro que quiere emitir comprobantes con fecha {fecha:%d/%m/%Y}? "
                "Recuerde que luego no podrá emitir comprobantes con fecha anterior "
                f"para ese mismo punto de venta. Punto de venta {pv:04d}.{texto_tramo}"
            ),
        )

    @staticmethod
    def _huella_reanudacion(
        huella_local: str, ultimo_arca: int, ultimo_tramo: int | None, eventos
    ) -> str:
        return IdempotenciaFiscalService.calcular_payload_hash(
            {
                "estado_local": huella_local,
                "interrupciones": [
                    e["identidad_confirmacion"] for e in eventos if e["sin_transmision"]
                ],
                "ultimo_arca": ultimo_arca,
                "ultimo_tramo": ultimo_tramo,
            }
        )

    @staticmethod
    def _sublote_reservado(grafo):
        error = (
            "No se pudo acreditar un único sublote reservado con su evidencia original."
        )
        if not grafo or not grafo.membresia_probada:
            raise LoteComprobanteConflictoError(error)
        guardas = [g for g in grafo.guardas.values() if g.fase == INCIERTO]
        if len(guardas) != 1 or not guardas[0].arca_iniciada_en:
            raise LoteComprobanteConflictoError(error)
        guarda = guardas[0]
        intentos = [i for i in grafo.intentos.values() if i.guarda_rece_id == guarda.id]
        if not intentos or any(i.numero_planificado is None for i in intentos):
            raise LoteComprobanteConflictoError(error)
        intentos.sort(key=lambda i: i.numero_planificado)
        numeros = [i.numero_planificado for i in intentos]
        if numeros[0] < 1 or numeros != list(
            range(numeros[0], numeros[0] + len(intentos))
        ):
            raise LoteComprobanteConflictoError(error)
        evidencias = []
        estados = []
        for intento in intentos:
            grupo = grafo.grupos[intento.grupo_id]
            autorizado = grafo.autorizado(grupo)
            if not autorizado and (
                intento.estado != INCIERTO
                or intento.cae is not None
                or intento.comprobante_id is not None
                or intento.resultado_fiscal_at is not None
                or grupo.cae is not None
                or grupo.comprobante_id is not None
                or grafo.candidato(grupo.id) is None
            ):
                raise LoteComprobanteConflictoError(error)
            try:
                evidencia = evidencia_del_intento(intento)
            except EvidenciaFiscalError as exc:
                raise LoteComprobanteConflictoError(error) from exc
            evidencias.append(evidencia)
            estados.append([intento.id, intento.evidencia_hash, autorizado])
        if (
            len(
                {
                    (
                        e.contexto.cuit,
                        e.contexto.ambiente,
                        e.contexto.tipo_comprobante,
                        e.contexto.punto_venta_numero,
                        e.solicitud_wsfe.fecha_cbte,
                    )
                    for e in evidencias
                }
            )
            != 1
        ):
            raise LoteComprobanteConflictoError(error)
        huella = IdempotenciaFiscalService.calcular_payload_hash(
            {
                "lote": grafo.lote.id,
                "operacion": grafo.operacion.id,
                "guarda": guarda.id,
                "token_guarda": guarda.token,
                "intentos": estados,
                "sin_enviar": sorted(grafo.sin_enviar),
            }
        )
        return evidencias, huella, len(grafo.sin_enviar)

    @staticmethod
    async def _consultar_punto_reservado(cliente, contexto):
        try:
            return PuntosVentaArcaService.sistema_habilitado_para_reserva(
                await cliente.fe_param_get_ptos_venta(), contexto.punto_venta_numero
            )
        except (ArcaError, ElegibilidadReceError, AttributeError) as exc:
            raise LoteComprobanteConflictoError(
                "No se pudo comprobar que el punto de venta siga habilitado en ARCA. "
                "No se envió el tramo y se conserva la reserva."
            ) from exc

    async def _exigir_continuidad(self, contexto, sistema_arca, *, bloquear):
        actual = await ElegibilidadReceService(self.db).exigir_contexto_preautorizacion(
            empresa_id=contexto.empresa_id,
            punto_venta_id=contexto.punto_venta_id,
            ambiente=contexto.ambiente,
            tipo_comprobante=contexto.tipo_comprobante,
            bloquear=bloquear,
        )
        if (
            actual.punto_venta_numero != contexto.punto_venta_numero
            or actual.punto_venta_revision_fiscal
            != contexto.punto_venta_revision_fiscal
            or not await ElegibilidadReceService(self.db).revisiones_compatibles(
                contexto.punto_venta_elegibilidad_revision_id,
                actual,
                sistema_arca,
                contexto.cuit,
            )
        ):
            raise LoteComprobanteConflictoError(
                "La habilitación del punto de venta cambió o no se pudo acreditar "
                "su continuidad. Se conserva la reserva. Verificá los comprobantes "
                "y consultá al responsable de la instalación."
            )
        return actual

    async def reanudar_numeracion_reservada(
        self,
        lote_id: int,
        empresa_id: int,
        usuario_id: int,
        op_id: int,
        confirmacion: ConfirmacionReanudacionLote,
        idempotency_key: str | None,
    ) -> VerificacionLote:
        """Envía un tramo confirmado de la reserva e inicia su verificación."""
        clave = IdempotenciaFiscalService.validar_idempotency_key(idempotency_key)
        huella_clave = IdempotenciaFiscalService.calcular_payload_hash({"clave": clave})
        identidad = IdempotenciaFiscalService.calcular_payload_hash(
            {"clave": clave, "confirmacion": confirmacion.model_dump(mode="json")}
        )
        await self._acceso(usuario_id, empresa_id)
        eventos = await self._reanudaciones(lote_id, empresa_id, op_id)
        if self._es_replay_reanudacion(eventos, identidad, huella_clave):
            return await self._releer(lote_id, empresa_id, usuario_id, op_id)
        try:
            plan = await self.preparar_reanudacion(
                lote_id, empresa_id, usuario_id, op_id, para_envio=True
            )
        except LoteComprobanteConflictoError:
            eventos = await self._reanudaciones(lote_id, empresa_id, op_id)
            if self._es_replay_reanudacion(eventos, identidad, huella_clave):
                return await self._releer(lote_id, empresa_id, usuario_id, op_id)
            raise
        if (
            confirmacion.huella != plan.huella
            or confirmacion.fecha_emision != plan.fecha_emision
            or confirmacion.punto_venta != plan.punto_venta
        ):
            raise LoteComprobanteConflictoError(
                "Volvé a confirmar el plan vigente, su fecha de emisión y punto de venta."
            )
        if plan.ultimo_numero_a_enviar is None:
            raise LoteComprobanteConflictoError(
                "ARCA ya alcanzó todo el rango reservado. Verificá el resultado del lote."
            )
        grafo = await self._grafo(lote_id, empresa_id, op_id)
        evidencias, huella_local, _ = self._sublote_reservado(grafo)
        if plan.huella != self._huella_reanudacion(
            huella_local,
            plan.ultimo_autorizado_arca,
            plan.ultimo_numero_a_enviar,
            eventos,
        ):
            raise LoteComprobanteConflictoError(
                "El sublote cambió. Volvé a preparar la reanudación."
            )
        solicitudes = []
        fiscal = FacturacionService(self.db)
        for evidencia in evidencias:
            contexto = evidencia.contexto
            if contexto.numero_planificado <= plan.ultimo_autorizado_arca:
                if not grafo.autorizado(grafo.grupos[contexto.grupo_id]):
                    raise LoteComprobanteConflictoError(
                        "Verificá en el lote los CAE que ARCA ya autorizó antes de reanudar."
                    )
                continue
            if contexto.numero_planificado > plan.ultimo_numero_a_enviar:
                break
            if grafo.autorizado(grafo.grupos[contexto.grupo_id]):
                raise LoteComprobanteConflictoError(
                    "El correlativo de ARCA no coincide con los CAE ya registrados."
                )
            historica = evidencia.solicitud_wsfe
            try:
                solicitud = ComprobanteRequest.model_validate(
                    historica.model_dump(mode="python")
                )
            except ValidationError as exc:
                raise LoteComprobanteConflictoError(
                    "La solicitud reservada ya no cumple el contrato de emisión."
                ) from exc
            if solicitud_historica(solicitud) != historica:
                raise LoteComprobanteConflictoError(
                    "No se pudo reconstruir exactamente la solicitud original."
                )
            fiscal._validar_fecha_emision_arca(plan.fecha_emision, solicitud.concepto)
            solicitudes.append(solicitud)
        contexto = evidencias[0].contexto
        if contexto.tipo_comprobante in fiscal.TIPOS_COMPROBANTE_FCE_MIPYME:
            raise LoteComprobanteConflictoError(
                "Los comprobantes FCE requieren su circuito de emisión individual."
            )
        await PuntosVentaArcaService(self.db).asegurar_comprobacion_reciente(
            empresa_id=empresa_id,
            puntos_venta_ids=[contexto.punto_venta_id],
            actor_usuario_id=usuario_id,
        )
        cliente = await fiscal.cliente_para_evidencia(contexto)
        await self.db.rollback()
        try:
            max_registros = await cliente.fe_comp_tot_x_request()
            if (
                not isinstance(max_registros, int)
                or isinstance(max_registros, bool)
                or max_registros < len(solicitudes)
            ):
                raise LoteComprobanteConflictoError(
                    "La capacidad informada por ARCA no alcanza para el rango reservado."
                )
        except ArcaError as exc:
            raise LoteComprobanteConflictoError(
                "No se pudo comprobar la capacidad de envío con ARCA."
            ) from exc
        sistema_arca = await self._consultar_punto_reservado(cliente, contexto)
        # SQLite ignora FOR UPDATE. Serializar antes de releer la operación.
        if self.db.get_bind().dialect.name == "sqlite":
            await self.db.execute(text("BEGIN IMMEDIATE"))
        grafo = await self._grafo(lote_id, empresa_id, op_id, bloquear=True)
        await self._acceso(usuario_id, empresa_id, publicar=True)
        eventos = await self._reanudaciones(lote_id, empresa_id, op_id)
        if self._es_replay_reanudacion(eventos, identidad, huella_clave):
            await self.db.rollback()
            return await self._releer(lote_id, empresa_id, usuario_id, op_id)
        _, huella_actual, _ = self._sublote_reservado(grafo)
        if huella_actual != huella_local or plan.huella != self._huella_reanudacion(
            huella_actual,
            plan.ultimo_autorizado_arca,
            plan.ultimo_numero_a_enviar,
            eventos,
        ):
            raise LoteComprobanteConflictoError(
                "El sublote cambió. Volvé a preparar la reanudación."
            )
        self._verificar_tramos_confirmados(grafo, evidencias, eventos)
        actual = await self._exigir_continuidad(contexto, sistema_arca, bloquear=True)
        await DuplicadosLotesService(self.db).revalidar_operacion_lote(
            operacion_id=op_id, lote_id=lote_id, empresa_id=empresa_id
        )
        datos = {
            "version": 2,
            "operacion_id": op_id,
            "empresa_id": empresa_id,
            "revision_original": contexto.punto_venta_elegibilidad_revision_id,
            "revision_comprobada": actual.elegibilidad_revision_id,
            "identidad_confirmacion": identidad,
            "huella_clave": huella_clave,
            "plan": plan.model_dump(
                mode="json", exclude={"comprobantes", "totales_por_moneda"}
            ),
            "numeros": [s.cbte_desde for s in solicitudes],
        }
        self.lotes._registrar_evento_lote(
            lote_id, REANUDACION_CONFIRMADA, usuario_id, metadata_json=datos
        )
        # Un commit ambiguo impide el envío. El replay consulta el estado existente.
        await self.db.commit()
        try:
            ultimo = await cliente.fe_comp_ultimo_autorizado(
                plan.punto_venta, plan.tipo_comprobante
            )
            if (
                not isinstance(ultimo, int)
                or isinstance(ultimo, bool)
                or ultimo != plan.ultimo_autorizado_arca
            ):
                raise LoteComprobanteConflictoError(
                    "El último número autorizado no coincide con el plan."
                )
            for solicitud in solicitudes:
                fiscal._validar_fecha_emision_arca(
                    plan.fecha_emision, solicitud.concepto
                )
        except (ArcaError, ValidacionFiscalError, LoteComprobanteConflictoError) as exc:
            # Prueba positiva acotada a ESTE intento. La reserva original nunca
            # se libera. Si se pierde este commit, la confirmación sigue bloqueando.
            motivo = (
                "No se pudo comprobar el último número autorizado."
                if isinstance(exc, ArcaError)
                else str(exc)
            )
            self.lotes._registrar_evento_lote(
                lote_id,
                REANUDACION_NO_ENVIADA,
                usuario_id,
                motivo=motivo,
                metadata_json={
                    "operacion_id": op_id,
                    "empresa_id": empresa_id,
                    "confirmacion": IdempotenciaFiscalService.calcular_payload_hash(
                        datos
                    ),
                },
            )
            await self.db.commit()
            raise LoteComprobanteConflictoError(
                f"No se envió el tramo. {motivo} Se conservan los números reservados. "
                "Verificá el lote y revisá un nuevo plan antes de confirmar."
            ) from exc

        # A partir de la invocación, ninguna excepción prueba falta de envío.
        try:
            await cliente.fe_cae_solicitar_lote(solicitudes)
        except ArcaError:
            pass
        return await self.verificar(lote_id, empresa_id, usuario_id, op_id)

    async def _reanudaciones(self, lote_id: int, empresa_id: int, op_id: int):
        eventos = await self.db.execute(
            select(Evento.accion, Evento.metadata_json)
            .where(
                Evento.lote_id == lote_id,
                Evento.accion.in_([REANUDACION_CONFIRMADA, REANUDACION_NO_ENVIADA]),
            )
            .order_by(Evento.id)
        )
        confirmaciones = []
        for accion, datos in eventos:
            if (
                not isinstance(datos, dict)
                or datos.get("operacion_id") != op_id
                or datos.get("empresa_id") != empresa_id
            ):
                continue
            if accion == REANUDACION_CONFIRMADA:
                confirmaciones.append({**datos, "sin_transmision": False})
                continue
            # Solo el último tramo puede tener un control previo en curso.
            # Un evento ajeno, incompleto o anterior al contrato no lo desbloquea.
            if confirmaciones:
                ultima = confirmaciones[-1]
                original = {k: v for k, v in ultima.items() if k != "sin_transmision"}
                if original.get("version") == 2 and datos.get(
                    "confirmacion"
                ) == IdempotenciaFiscalService.calcular_payload_hash(original):
                    ultima["sin_transmision"] = True
        return confirmaciones

    @staticmethod
    def _es_replay_reanudacion(eventos, identidad, huella_clave) -> bool:
        for evento in eventos:
            if evento.get("identidad_confirmacion") == identidad:
                return True
            if evento.get("huella_clave") == huella_clave:
                raise LoteComprobanteConflictoError(
                    "Ya hay una reanudación confirmada con esa clave. Verificá su resultado."
                )
        return False

    @staticmethod
    def _verificar_tramos_confirmados(grafo, evidencias, eventos):
        verificados = {
            e.contexto.numero_planificado
            for e in evidencias
            if grafo.autorizado(grafo.grupos[e.contexto.grupo_id])
        }
        for evento in eventos:
            if evento["sin_transmision"]:
                continue
            numeros = evento.get("numeros")
            if (
                not isinstance(numeros, list)
                or not numeros
                or any(
                    not isinstance(numero, int)
                    or isinstance(numero, bool)
                    or numero not in verificados
                    for numero in numeros
                )
            ):
                raise LoteComprobanteConflictoError(
                    "Ya hay una reanudación confirmada para esa operación. Verificá su resultado."
                )
        return verificados

    async def verificar(
        self,
        lote_id,
        empresa_id,
        usuario_id,
        op_id,
        despues=0,
        *,
        limite: int = POR_CONSULTA,
    ):
        await self._acceso(usuario_id, empresa_id)
        grafo = await self._grafo(lote_id, empresa_id, op_id)
        if grafo is None:
            return await self._releer(lote_id, empresa_id, usuario_id, op_id)
        candidatos = [
            gid
            for gid in sorted(grafo.intentos)
            if gid > despues
            and not grafo.autorizado(grafo.grupos[gid])
            and not grafo.rechazado(grafo.grupos[gid])
        ]
        pagina = candidatos[:limite]
        siguiente = pagina[-1] if len(candidatos) > len(pagina) else None
        # El rollback expira los objetos ORM. Conservar sólo los sobres inmutables.
        consultas = [(gid, grafo.candidato(gid)) for gid in pagina]
        await self.db.rollback()
        confirmaciones = []
        for gid, candidato in consultas:
            if candidato is None:
                continue
            await self._acceso(usuario_id, empresa_id)
            evidencia, huella = candidato
            confirmado = await consultar_autorizacion_coincidente(self.db, evidencia)
            await self.db.rollback()
            if confirmado:
                confirmaciones.append((gid, huella, confirmado))
        publicado = await self._publicar(
            lote_id, empresa_id, usuario_id, op_id, confirmaciones
        )
        if publicado is False:
            # Aislar el conflicto local sin repetir las consultas a ARCA.
            for confirmacion in confirmaciones:
                await self._publicar(
                    lote_id, empresa_id, usuario_id, op_id, [confirmacion]
                )
            await self._publicar(lote_id, empresa_id, usuario_id, op_id, [])
        resumen = await self._releer(lote_id, empresa_id, usuario_id, op_id)
        resumen.siguiente = siguiente if resumen.pendientes else None
        return resumen

    async def _releer(self, lote_id, empresa_id, usuario_id, op_id):
        await self._acceso(usuario_id, empresa_id)
        # La selección puede haber cambiado por un reintento posterior. El replay
        # pertenece a la operación consultada, incluso después de cambiar de lote activo.
        grafo = await self._grafo(lote_id, empresa_id, op_id)
        if grafo:
            return grafo.resumen()
        op = await self.db.scalar(
            select(Operacion)
            .where(
                Operacion.id == op_id,
                Operacion.lote_id == lote_id,
                Operacion.empresa_id == empresa_id,
                Operacion.estado == "finalizado",
            )
            .execution_options(populate_existing=True)
        )
        if op and isinstance(op.response_json, dict):
            publicado = op.response_json.get("lote", {})
            if (
                isinstance(publicado, dict)
                and publicado.get("id") == lote_id
                and publicado.get("empresa_id") == empresa_id
            ):
                ultimo = (publicado.get("metadata_json") or {}).get(
                    "verificacion_final"
                )
                if isinstance(ultimo, dict) and ultimo.get("operacion_id") == op_id:
                    return VerificacionLote.model_validate(ultimo)
        raise LoteComprobanteConflictoError(
            "La operación cambió o la evidencia requiere revisión. Actualizá el lote."
        )

    async def _publicar(
        self,
        lote_id,
        empresa_id,
        usuario_id,
        op_id,
        confirmaciones: list[tuple[int, str, tuple[str, date]]],
    ) -> bool | None:
        """Publica una página en una transacción o indica un conflicto local."""
        try:
            grafo = await self._grafo(lote_id, empresa_id, op_id, bloquear=True)
            await self._acceso(usuario_id, empresa_id, publicar=True)
            if grafo is None:
                return
            for gid, huella, confirmado in confirmaciones:
                candidato = grafo.candidato(gid)
                if not candidato or candidato[1] != huella:
                    continue
                if not await self._recuperar(
                    grafo, gid, candidato[0], confirmado, usuario_id
                ):
                    return False
            await self._cerrar(grafo, usuario_id)
            await self.db.commit()
            return True
        except (
            IntegrityError,
            ElegibilidadReceError,
            *DATABASE_TEMPORARILY_UNAVAILABLE_ERRORS,
        ):
            # Si el commit fue ambiguo, el llamador relee desde una transacción nueva.
            await self.db.rollback()
        finally:
            await self.db.rollback()

    async def _recuperar(self, grafo, gid, evidencia, confirmado, usuario_id):
        i, g = grafo.intentos[gid], grafo.grupos[gid]
        cae, vence = confirmado
        if (
            i.cae not in (None, cae)
            or g.cae not in (None, cae)
            or i.cae_vencimiento not in (None, vence)
        ):
            return False
        comprobante = await recuperar_comprobante(self.db, i, evidencia, cae, vence)
        if comprobante is None or g.comprobante_id not in (None, comprobante.id):
            return False
        ajeno = await self.db.scalar(
            select(Grupo.id).where(
                Grupo.comprobante_id == comprobante.id, Grupo.id != gid
            )
        )
        if ajeno is not None:
            return False
        respuesta = EmitirComprobanteResponse(
            exito=True,
            comprobante_id=comprobante.id,
            numero=i.numero_planificado,
            tipo_comprobante=i.tipo_comprobante,
            punto_venta=i.punto_venta_numero,
            fecha=i.fecha_emision,
            total=i.total,
            cae=cae,
            cae_vencimiento=vence,
            mensaje="Comprobante recuperado y verificado en ARCA.",
        )
        await IdempotenciaFiscalService(self.db).actualizar_intento_desde_respuesta(
            i, respuesta, commit=False, conservar_instante_fiscal=True
        )
        await self.lotes._aplicar_resultado_emision_grupo(g, respuesta)
        grafo.vinculados.add(gid)
        self.lotes._registrar_evento_lote(
            grafo.lote.id,
            "verificar_autorizacion",
            usuario_id,
            grupo_id=gid,
            metadata_json={
                "operacion_id": grafo.operacion.id,
                "intento_id": i.id,
                "comprobante_id": comprobante.id,
            },
        )
        return True

    async def _cerrar(self, grafo, usuario_id):
        resumen = grafo.resumen()
        lote, op = grafo.lote, grafo.operacion
        if grafo.membresia_probada:
            por_guarda = defaultdict(list)
            for intento in grafo.intentos.values():
                por_guarda[intento.guarda_rece_id].append(
                    grafo.grupos[intento.grupo_id]
                )
            for guarda in grafo.guardas.values():
                hermanos = por_guarda[guarda.id]
                if (
                    guarda.fase in {INCIERTO, "arca_iniciada"}
                    and hermanos
                    and all(grafo.autorizado(g) or grafo.rechazado(g) for g in hermanos)
                ):
                    await ElegibilidadReceService(
                        self.db
                    ).cerrar_reconciliacion_verificada(guarda)
        terminal = (
            resumen.pendientes == 0
            and grafo.membresia_probada
            and all(
                g.fase in {"cerrada_pre_arca", "cerrada_terminal"}
                for g in grafo.guardas.values()
            )
        )
        for gid in grafo.sin_enviar:
            g = grafo.grupos[gid]
            mensajes = [
                (
                    SIN_ENVIAR
                    if terminal
                    else "Sin enviar. Primero verificá los comprobantes pendientes del lote."
                )
            ]
            g.mensajes_json = mensajes
            g.estado = "fallido" if terminal else INCIERTO
            if terminal:
                g.duplicados_reserva_operacion_id = None
            await self.lotes._marcar_filas(g, g.estado, mensajes)
        await self.db.flush()
        if terminal:
            lote.metadata_json = {
                **lote.metadata_json,
                "verificacion_final": resumen.model_dump(),
            }
            self.lotes._registrar_evento_lote(
                lote.id,
                "verificacion_lote_cerrada",
                usuario_id,
                metadata_json=resumen.model_dump(),
            )
            await self.lotes._actualizar_estado_lote(lote)
        else:
            lote.metadata_json = {
                **lote.metadata_json,
                "verificacion_parcial": resumen.model_dump(),
            }
            await self.lotes._actualizar_contadores_lote(lote)
        await self.db.flush()
        clase = LoteProcesamientoResponse
        if (
            op.tipo_operacion == "reintentar_fallidos_lote"
            and not lote.metadata_json.get("reintento_background")
        ):
            clase = LoteAccionResponse
        respuesta = clase(
            **({"en_progreso": False} if clase is LoteProcesamientoResponse else {}),
            lote=LoteComprobanteResponse.model_validate(lote),
            mensaje=lote.mensaje_resumen or "Verificación del lote.",
        )
        op.response_json = respuesta.model_dump(mode="json")
        op.estado = "finalizado" if terminal else INCIERTO
