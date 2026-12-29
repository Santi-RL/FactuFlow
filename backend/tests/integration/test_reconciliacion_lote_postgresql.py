"""Recuperación simultánea de A/B/C/D con conexiones PostgreSQL independientes."""

import asyncio
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.arca.exceptions import ArcaConnectionError, ArcaServiceError
from app.arca.models import CAEResponse, ComprobanteResponse
from app.core.config import settings
from app.models.certificado import Certificado
from app.models.comprobante import Comprobante
from app.models.elegibilidad_rece import PuntoVentaGuardaEmisionRece as Guarda
from app.models.empresa import Empresa
from app.models.idempotencia_fiscal import (
    IntentoEmisionFiscal as Intento,
    OperacionIdempotente as Operacion,
)
from app.models.lote_comprobante import (
    LoteComprobante as Lote,
    LoteComprobanteEvento as Evento,
    LoteComprobanteGrupo as Grupo,
    LoteComprobanteFila as Fila,
)
from app.models.punto_venta import PuntoVenta
from app.models.usuario import Usuario
from app.schemas.lote_comprobante import ConfirmacionReanudacionLote
from app.services.facturacion_service import (
    FacturacionService,
    ValidationError as ValidacionFiscalError,
)
from app.services.lote_comprobantes_service import (
    LoteComprobantesService,
    LoteComprobanteConflictoError,
    OpcionesConceptoLote,
    OpcionesDescripcionItemLote,
    OpcionesFechasLote,
)
from app.services.reconciliacion_lote_service import ReconciliacionLoteService
from app.services.puntos_venta_arca_service import PuntosVentaArcaService
from tests.integration.test_integridad_fiscal_postgresql import (
    _reset_schema,
    _run_alembic,
)
from tests.postgresql_harness import require_disposable_postgres_url
from tests.test_evidencia_fiscal import _request
from tests.test_facturacion_service import (
    _fijar_reloj_facturacion,
    _crear_operacion_rece_sintetica,
)


class ArcaLote:
    def __init__(self, cuit):
        self.cuit = cuit
        self.config = SimpleNamespace(ambiente="produccion")
        self.enviados = {}
        self.habilitado_c = False
        self.consultas = []
        self.cruce = asyncio.Event()
        self.barrera = set()
        self.limite_por_solicitud = 2

    async def fe_param_get_ptos_venta(self):
        return [
            SimpleNamespace(
                numero=5, bloqueado="N", fecha_baja=None, emision_tipo="CAE - RECE"
            )
        ]

    async def fe_comp_ultimo_autorizado(self, *_):
        return len(self.enviados)

    async def fe_comp_tot_x_request(self):
        return self.limite_por_solicitud

    @staticmethod
    def _vencimiento(solicitud):
        fecha = date.fromisoformat(solicitud.fecha_cbte)
        return (fecha + timedelta(days=9)).strftime("%Y%m%d")

    async def fe_cae_solicitar_lote(self, solicitudes):
        assert len(self.enviados) < 3, "La recuperación volvió a solicitar CAE"
        self.enviados.update({s.cbte_desde: s for s in solicitudes})
        if len(solicitudes) > 1:
            raise ArcaConnectionError("Interrupción sintética tras recibir el bloque")
        s = solicitudes[0]
        return [
            CAEResponse(
                cae=f"{s.cbte_desde:014d}",
                cae_vencimiento=self._vencimiento(s),
                numero_comprobante=s.cbte_desde,
                tipo_cbte=s.tipo_cbte,
                punto_venta=s.punto_venta,
                resultado="A",
            )
        ]

    async def fe_comp_consultar(self, *, punto_venta, tipo_cbte, numero):
        self.consultas.append(numero)
        if numero in self.barrera:
            if len(self.consultas) >= 2:
                self.cruce.set()
            await asyncio.wait_for(self.cruce.wait(), 10)
        if numero not in self.enviados or (numero == 3 and not self.habilitado_c):
            raise ArcaServiceError("Resultado inconcluso", codigo="602")
        original = self.enviados[numero]
        assert (punto_venta, tipo_cbte) == (original.punto_venta, original.tipo_cbte)
        return ComprobanteResponse(
            **original.model_dump(),
            numero=numero,
            cuit_emisor=self.cuit,
            resultado="A",
            emision_tipo="CAE",
            cae=f"{numero:014d}",
            cae_vencimiento=self._vencimiento(original),
        )


async def preparar(db, monkeypatch, *, configurar_solicitudes=None):
    _fijar_reloj_facturacion(monkeypatch)
    monkeypatch.setattr(settings, "arca_env", "produccion")
    empresa = Empresa(
        razon_social="Emisor sintético",
        cuit="20123456789",
        condicion_iva="RI",
        domicilio="Sintético",
        localidad="Sintética",
        provincia="Buenos Aires",
        codigo_postal="1000",
        inicio_actividades=date(2020, 1, 1),
    )
    operador = Usuario(
        email="operador@example.test",
        nombre="Operador sintético",
        hashed_password="sintetico",
        es_admin=True,
    )
    db.add_all([empresa, operador])
    await db.flush()
    p = PuntoVenta(
        numero=5,
        activo=True,
        es_webservice=True,
        empresa_id=empresa.id,
        revision_fiscal=1,
    )
    db.add(p)
    await db.commit()
    wsfe = ArcaLote(empresa.cuit)

    async def cliente(*_):
        return wsfe

    async def certificado(*_):
        return SimpleNamespace()

    monkeypatch.setattr(FacturacionService, "_obtener_cliente_wsfe", cliente)
    monkeypatch.setattr(FacturacionService, "_obtener_certificado_activo", certificado)
    requests = [_request(empresa.id, p.id, f"Receptor {k}") for k in "ABCD"]
    for n, request in enumerate(requests):
        request.numero_documento = f"1234567{n}"
    if configurar_solicitudes:
        configurar_solicitudes(requests)
    op, _, metadata = await _crear_operacion_rece_sintetica(
        db, empresa=empresa, punto_venta=p, requests=requests, batch=True
    )
    ids = [m["grupo_id"] for m in metadata]
    params = (op.lote_id, empresa.id, operador.id, op.id)
    lotes = LoteComprobantesService(db)
    fiscal = FacturacionService(db)
    for inicio, fin in [(0, 1), (1, 3)]:
        resultados = await fiscal.emitir_comprobantes_lote(
            requests[inicio:fin], contextos=metadata[inicio:fin]
        )
        for gid, respuesta in zip(ids[inicio:fin], resultados):
            assert (
                respuesta.exito if inicio == 0 else respuesta.requiere_reconciliacion
            ), respuesta
            await lotes._aplicar_resultado_emision_grupo(
                await db.get(Grupo, gid), respuesta
            )
        await db.commit()
    await lotes._cerrar_lote_por_incertidumbre_post_arca(
        lote_id=params[0],
        empresa_id=params[1],
        operacion_id=params[3],
        grupos_seleccionados_ids=set(ids),
        grupos_inmovilizados_ids=set(ids[1:]),
        grupos_sublote_ids=set(ids[1:3]),
    )
    await db.commit()
    return wsfe, params, ids


@pytest.mark.integration
async def test_vence_despues_del_registro_y_conserva_prefijo_y_reserva(monkeypatch):
    """Un cambio de día durante el segundo bloque no afecta al primero."""
    url = require_disposable_postgres_url(purpose="plazo fiscal al enviar un lote")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    dia = date(2026, 8, 14)
    marcar = FacturacionService._marcar_solicitud_arca_iniciada

    async def cruzar_medianoche(self, **kwargs):
        nonlocal dia
        await marcar(self, **kwargs)
        if len(kwargs["intentos"]) == 2:
            dia += timedelta(days=1)

    def preparar_fechas(solicitudes):
        monkeypatch.setattr("app.arca.plazo_emision.hoy_argentino", lambda: dia)
        for solicitud in solicitudes:
            solicitud.fecha_emision = date(2026, 8, 9)

    monkeypatch.setattr(
        FacturacionService, "_marcar_solicitud_arca_iniciada", cruzar_medianoche
    )
    try:
        async with factory() as db:
            wsfe, params, ids = await preparar(
                db, monkeypatch, configurar_solicitudes=preparar_fechas
            )
        assert list(wsfe.enviados) == [1]
        async with factory() as db:
            servicio = ReconciliacionLoteService(db)
            estado = await servicio.verificar(*params)
            assert (estado.autorizados, estado.pendientes, estado.sin_enviar) == (
                1,
                2,
                1,
            )
            assert await db.scalar(select(func.count(Comprobante.id))) == 1
            for numero, gid in enumerate(ids[1:3], 2):
                intento = await db.scalar(
                    select(Intento).where(Intento.grupo_id == gid)
                )
                assert intento.numero_planificado == numero
                assert intento.categoria_error == "fecha_emision_fuera_de_plazo"
                assert intento.solicitud_arca_at is not None and intento.cae is None
                assert (
                    await db.get(Guarda, intento.guarda_rece_id)
                ).fase == "requiere_reconciliacion"
            with pytest.raises(ValidacionFiscalError, match="09/08/2026"):
                await servicio.preparar_reanudacion(*params)
        assert list(wsfe.enviados) == [1]
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_lote_concurrente_guarda_compartida_y_worker_tardio(monkeypatch):
    url = require_disposable_postgres_url(purpose="recuperación concurrente de lotes")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, ids = await preparar(db, monkeypatch)

        async def verificar(cursor=0):
            async with factory() as db:
                return await ReconciliacionLoteService(db).verificar(
                    *params, despues=cursor
                )

        async def publicar_worker_tardio():
            await asyncio.wait_for(wsfe.cruce.wait(), 10)
            async with factory() as db:
                lote = await db.get(Lote, params[0])
                try:
                    await LoteComprobantesService(
                        db
                    )._guardar_respuesta_operacion_background(lote, params[3])
                except LoteComprobanteConflictoError:
                    pass  # Todavía no se publicó ningún resultado de verificación.

        # Dos verificadores consultan B y uno consulta C de la misma guarda.
        wsfe.barrera = {2, 3}
        await asyncio.wait_for(
            asyncio.gather(
                verificar(), verificar(), verificar(ids[1]), publicar_worker_tardio()
            ),
            30,
        )
        async with factory() as db:
            lote = await db.get(Lote, params[0])
            resumen = await ReconciliacionLoteService(db).resumen(lote)
            assert (resumen.autorizados, resumen.pendientes, resumen.sin_enviar) == (
                2,
                1,
                1,
            )
            assert lote.estado == "requiere_reconciliacion"
            assert (await db.get(Grupo, ids[3])).estado == "requiere_reconciliacion"
            assert await db.scalar(select(func.count(Comprobante.id))) == 2
            i = await db.scalar(select(Intento).where(Intento.grupo_id == ids[2]))
            assert (
                await db.get(Guarda, i.guarda_rece_id)
            ).fase == "requiere_reconciliacion"
            assert (await db.get(Operacion, params[3])).response_json["lote"][
                "grupos_emitidos"
            ] == 2
            assert await LoteComprobantesService(db).grupos_con_verificacion_propia(
                lote, ids[2:]
            ) == set(ids[2:])
        wsfe.habilitado_c = True
        primera, segunda = await asyncio.gather(verificar(), verificar())
        assert (
            primera == segunda
            and primera.autorizados == 3
            and primera.sin_enviar == 1
            and primera.pendientes == 0
        )
        consultas = len(wsfe.consultas)
        assert await verificar() == primera and len(wsfe.consultas) == consultas
        assert len(wsfe.enviados) == 3
        async with factory() as db:
            lote = await db.get(Lote, params[0])
            assert (lote.estado, lote.grupos_emitidos, lote.grupos_fallidos) == (
                "autorizado_parcial",
                3,
                1,
            )
            assert (
                (await db.get(Grupo, ids[3])).mensajes_json[0].startswith("Sin enviar.")
            )
            assert (await db.scalars(select(Fila.estado).order_by(Fila.id))).all() == [
                "autorizado"
            ] * 3 + ["fallido"]
            assert await db.scalar(select(func.count(Comprobante.id))) == 3
            assert set(await db.scalars(select(Guarda.fase))) == {"cerrada_terminal"}
            assert (
                await db.scalar(
                    select(func.count(Evento.id)).where(
                        Evento.accion == "verificacion_lote_cerrada"
                    )
                )
                == 1
            )
            op = await db.get(Operacion, params[3])
            publicada = op.response_json
            lote.grupos_emitidos = 0
            await LoteComprobantesService(db)._guardar_respuesta_operacion_background(
                lote, params[3]
            )
            assert lote.grupos_emitidos == 3
            assert (await db.get(Operacion, params[3])).response_json == publicada
            assert (
                op.estado == "finalizado" and op.response_json["en_progreso"] is False
            )
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_validar_otro_excel_no_toca_la_reserva_ni_el_plan(monkeypatch):
    """La nueva consulta comparte serie con una reserva en otra conexión."""
    from tests.test_lotes_comprobantes import _build_lote_excel

    url = require_disposable_postgres_url(purpose="validación con numeración reservada")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, _ = await preparar(db, monkeypatch)
            originales = {n: wsfe.enviados.pop(n) for n in (2, 3)}
            empresa_id, usuario_id = params[1:3]
            punto = await db.scalar(select(PuntoVenta).where(PuntoVenta.numero == 5))
            marca = datetime(2026, 8, 9, 10)
            punto.ultima_comprobacion_arca_en = marca
            monkeypatch.setattr(
                PuntosVentaArcaService,
                "_obtener_ahora",
                lambda self: marca + timedelta(days=1),
            )
            db.add(
                Certificado(
                    empresa_id=empresa_id,
                    ambiente="produccion",
                    activo=True,
                    nombre="Sintético",
                    cuit=wsfe.cuit,
                    archivo_crt="test.crt",
                    archivo_key="test.key",
                    fecha_emision=date(2026, 1, 1),
                    fecha_vencimiento=date(2026, 12, 31),
                )
            )
            await db.commit()
            servicio = ReconciliacionLoteService(db)
            plan = await servicio.preparar_reanudacion(*params)
            envios = []

            async def enviar(solicitudes):
                for solicitud in solicitudes:
                    assert solicitud == originales[solicitud.cbte_desde]
                    envios.append(solicitud.cbte_desde)
                    wsfe.enviados[solicitud.cbte_desde] = solicitud
                wsfe.habilitado_c = True
                raise ArcaConnectionError("Respuesta perdida después de autorizar")

            monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)

            async def puntos(*args):
                return [
                    SimpleNamespace(
                        numero=5,
                        bloqueado="N",
                        fecha_baja=None,
                        emision_tipo="CAE - RECE",
                    )
                ]

            monkeypatch.setattr(
                PuntosVentaArcaService, "_leer_puntos_lote", staticmethod(puntos)
            )
            async with factory() as otra:
                lotes = LoteComprobantesService(otra)
                nuevo = await lotes.validar_y_registrar_lote(
                    _build_lote_excel(wsfe.cuit, punto_venta_numero=5),
                    "otro.xlsx",
                    await otra.get(Empresa, empresa_id),
                    await otra.get(Usuario, usuario_id),
                    OpcionesFechasLote(
                        "fija", "archivo", "archivo", "archivo", plan.fecha_emision
                    ),
                    OpcionesConceptoLote("productos"),
                    OpcionesDescripcionItemLote("archivo"),
                )
                assert nuevo.estado == "validado"
                assert await lotes.bloqueo_emision_lote(nuevo)
                assert envios == [] and list(wsfe.enviados) == [1]
                assert (
                    await servicio.preparar_reanudacion(*params)
                ).huella == plan.huella
                assert (
                    await otra.scalar(select(PuntoVenta.ultima_comprobacion_arca_en))
                    == marca
                )
                confirmacion = ConfirmacionReanudacionLote(
                    huella=plan.huella,
                    fecha_emision=plan.fecha_emision,
                    punto_venta=plan.punto_venta,
                    acepta_emision=True,
                )
                for _ in range(2):
                    r = await servicio.reanudar_numeracion_reservada(
                        *params, confirmacion, "clave-original"
                    )
                    assert (r.autorizados, r.pendientes, r.sin_enviar) == (3, 0, 1)
                assert envios == [2, 3]
                assert await lotes.bloqueo_emision_lote(nuevo) is None
                assert await otra.scalar(select(func.count(Comprobante.id))) == 3
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_corte_previo_requiere_otra_confirmacion_aun_en_concurrencia(monkeypatch):
    url = require_disposable_postgres_url(purpose="corte antes del envío reservado")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, _ = await preparar(db, monkeypatch)
            originales = [wsfe.enviados.pop(n) for n in (2, 3)]
            plan = await ReconciliacionLoteService(db).preparar_reanudacion(*params)

        async def reanudar(plan, clave):
            confirmacion = ConfirmacionReanudacionLote(
                huella=plan.huella,
                fecha_emision=plan.fecha_emision,
                punto_venta=plan.punto_venta,
                acepta_emision=True,
            )
            async with factory() as db:
                return await ReconciliacionLoteService(
                    db
                ).reanudar_numeracion_reservada(*params, confirmacion, clave)

        consultas = 0
        envios = []

        async def ultimo(*_):
            nonlocal consultas
            consultas += 1
            if consultas == 3:
                raise ArcaConnectionError("La última consulta se interrumpió")
            return len(wsfe.enviados)

        async def punto(*_, **__):
            return False

        async def enviar(solicitudes):
            assert solicitudes == originales
            envios.append([s.cbte_desde for s in solicitudes])
            wsfe.enviados.update({s.cbte_desde: s for s in solicitudes})
            wsfe.habilitado_c = True

        monkeypatch.setattr(
            PuntosVentaArcaService, "asegurar_comprobacion_reciente", punto
        )
        monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
        monkeypatch.setattr(wsfe, "fe_comp_ultimo_autorizado", ultimo)
        with pytest.raises(LoteComprobanteConflictoError, match="No se envió el tramo"):
            await reanudar(plan, "primera")
        assert (await reanudar(plan, "primera")).pendientes == 2
        assert envios == []
        async with factory() as db:
            siguiente = await ReconciliacionLoteService(db).preparar_reanudacion(
                *params
            )
            assert siguiente.huella != plan.huella

        simultaneas = asyncio.Barrier(2)
        capacidad = wsfe.fe_comp_tot_x_request

        async def coincidir():
            await asyncio.wait_for(simultaneas.wait(), 10)
            return await capacidad()

        monkeypatch.setattr(wsfe, "fe_comp_tot_x_request", coincidir)
        resultados = await asyncio.gather(
            reanudar(siguiente, "segunda"),
            reanudar(siguiente, "tercera"),
            return_exceptions=True,
        )
        assert (
            sum(isinstance(x, LoteComprobanteConflictoError) for x in resultados) == 1
        )
        assert [x.autorizados for x in resultados if not isinstance(x, Exception)] == [
            3
        ]
        assert envios == [[2, 3]]
        assert (await reanudar(plan, "primera")).autorizados == 3
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_consulta_en_segundo_plano_sobrevive_otra_sesion(monkeypatch):
    from app.services import lote_worker, verificacion_lotes_worker as cola

    url = require_disposable_postgres_url(purpose="consulta durable de autorizaciones")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(lote_worker, "WorkerSessionLocal", factory)
    try:
        async with factory() as db:
            wsfe, params, _ = await preparar(db, monkeypatch)
            wsfe.habilitado_c = True

        async def iniciar():
            async with factory() as db:
                return await cola.solicitar(ReconciliacionLoteService(db), *params)

        assert all(v.en_curso for v in await asyncio.gather(iniciar(), iniciar()))
        async with factory() as db:
            evento = await cola.proxima(db)
            assert evento is not None
            assert (
                await db.scalar(
                    select(func.count(Evento.id)).where(Evento.accion == cola.PENDIENTE)
                )
                == 1
            )
        await asyncio.wait_for(
            asyncio.gather(
                lote_worker.LoteWorker().procesar_pendientes(),
                lote_worker.LoteWorker().procesar_pendientes(),
            ),
            30,
        )
        async with factory() as db:
            assert await cola.proxima(db) is None
            assert await db.scalar(select(func.count(Comprobante.id))) == 3
            assert sorted(wsfe.consultas) == [2, 3]
            assert (
                await db.get(Evento, evento)
            ).accion == "verificacion_lote_finalizada"
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_dos_operadores_no_reenvian_el_mismo_rango(monkeypatch):
    url = require_disposable_postgres_url(purpose="reanudación concurrente de lotes")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, _ = await preparar(db, monkeypatch)
            originales = {n: wsfe.enviados.pop(n) for n in (2, 3)}
            wsfe.limite_por_solicitud = 1
            plan = await ReconciliacionLoteService(db).preparar_reanudacion(*params)
        ambos = asyncio.Event()
        consultas_capacidad = 0
        envios = []

        async def capacidad():
            nonlocal consultas_capacidad
            consultas_capacidad += 1
            if consultas_capacidad == 2:
                ambos.set()
            await asyncio.wait_for(ambos.wait(), 15)
            return 1

        async def verificar_punto(_self, **_):
            return None

        async def enviar(solicitudes):
            material = {s.cbte_desde: s for s in solicitudes}
            assert len(material) == 1
            for numero, solicitud in material.items():
                assert solicitud == originales[numero]
                assert numero not in wsfe.enviados
            envios.append(list(material))
            wsfe.enviados.update(material)
            wsfe.habilitado_c = True
            raise ArcaConnectionError("Respuesta perdida después de autorizar")

        monkeypatch.setattr(wsfe, "fe_comp_tot_x_request", capacidad, raising=False)
        monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
        monkeypatch.setattr(
            PuntosVentaArcaService, "asegurar_comprobacion_reciente", verificar_punto
        )

        async def reanudar(confirmacion, clave):
            async with factory() as db:
                return await ReconciliacionLoteService(
                    db
                ).reanudar_numeracion_reservada(*params, confirmacion, clave)

        async def carrera(plan, clave):
            nonlocal consultas_capacidad
            ambos.clear()
            consultas_capacidad = 0
            confirmacion = ConfirmacionReanudacionLote(
                huella=plan.huella,
                fecha_emision=plan.fecha_emision,
                punto_venta=plan.punto_venta,
                acepta_emision=True,
            )
            await asyncio.wait_for(
                asyncio.gather(
                    reanudar(confirmacion, clave), reanudar(confirmacion, clave)
                ),
                30,
            )
            return await reanudar(confirmacion, clave)

        assert (await carrera(plan, "tramo-uno")).autorizados == 2
        assert envios == [[2]]
        async with factory() as db:
            plan = await ReconciliacionLoteService(db).preparar_reanudacion(*params)
        assert (await carrera(plan, "tramo-dos")).autorizados == 3
        assert envios == [[2], [3]]
        async with factory() as db:
            assert await db.scalar(select(func.count(Comprobante.id))) == 3
            assert set(await db.scalars(select(Guarda.fase))) == {"cerrada_terminal"}
    finally:
        await engine.dispose()
