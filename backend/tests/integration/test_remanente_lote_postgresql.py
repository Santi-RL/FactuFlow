"""La selección confirmada tiene un único dueño incluso entre dos sesiones."""

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import lotes_comprobantes as api
from app.arca.exceptions import ArcaConnectionError
from app.arca.models import CAEResponse
from app.models.comprobante import Comprobante
from app.models.elegibilidad_rece import PuntoVentaElegibilidadReceRevision as Revision
from app.models.idempotencia_fiscal import OperacionIdempotente as Operacion
from app.models.idempotencia_fiscal import IntentoEmisionFiscal as Intento
from app.models.lote_comprobante import LoteComprobante as Lote
from app.models.lote_comprobante import LoteComprobanteEvento as Evento
from app.models.lote_comprobante import LoteComprobanteGrupo as Grupo
from app.models.punto_venta import PuntoVenta
from app.models.usuario import Usuario
from app.schemas.lote_comprobante import ConfirmacionReanudacionLote
from app.services import lote_worker, verificacion_lotes_worker as cola
from app.services.elegibilidad_rece_service import CLASIFICADOR_WSFE_VERSION
from app.services.lote_comprobantes_service import LoteComprobantesService
from app.services.puntos_venta_arca_service import PuntosVentaArcaService
from app.services.reconciliacion_lote_service import ReconciliacionLoteService
from tests.integration.test_integridad_fiscal_postgresql import (
    _reset_schema,
    _run_alembic,
)
from tests.integration.test_reconciliacion_lote_postgresql import preparar
from tests.postgresql_harness import require_disposable_postgres_url
from tests.test_remanente_lote import cerrar, encolar


@pytest.mark.integration
async def test_dos_confirmaciones_distintas_encolan_una_sola_vez(monkeypatch):
    url = require_disposable_postgres_url(purpose="confirmación del remanente")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    try:
        async with factory() as db:
            wsfe, params, ids, servicio = await cerrar(db, monkeypatch)
            plan = await servicio.preparar_remanente(*params)

        async def confirmar(clave):
            async with factory() as db:
                try:
                    respuesta = await encolar(
                        db, params, [ids[3]], plan.confirmacion_fecha_fiscal, clave
                    )
                except HTTPException as exc:
                    assert exc.status_code == 409, exc.detail
                    return "conflicto"
                return respuesta.lote.estado

        resultados = await asyncio.wait_for(
            asyncio.gather(confirmar("remanente-uno"), confirmar("remanente-dos")),
            timeout=30,
        )
        assert sorted(resultados) == ["conflicto", "en_cola"]
        async with factory() as db:
            evento = (
                await db.scalars(
                    select(Evento).where(Evento.accion == "remanente_encolado")
                )
            ).one()
            assert evento.metadata_json["grupo_ids"] == [ids[3]]
            assert list(await db.scalars(select(Grupo.estado).order_by(Grupo.id))) == [
                "autorizado",
                "autorizado",
                "autorizado",
                "validado",
            ]
        assert wsfe.consultas == [2, 3]
    finally:
        await engine.dispose()


async def _preparar_reapertura(db, monkeypatch):
    """La primera página termina antes del último grupo sin enviar."""

    def agregar_grupos(solicitudes):
        for n in range(5, 102):
            solicitud = solicitudes[0].model_copy(
                update={
                    "razon_social": f"Receptor sintético {n}",
                    "numero_documento": str(14000000 + n),
                }
            )
            solicitudes.append(solicitud)

    wsfe, params, ids = await preparar(
        db, monkeypatch, configurar_solicitudes=agregar_grupos
    )
    lote = await db.get(Lote, params[0])
    lote.metadata_json = {
        **lote.metadata_json,
        "opciones_concepto": {"concepto_modo": "productos"},
        "opciones_descripcion_item": {"descripcion_item_modo": "archivo"},
    }
    # El generador de operaciones no importa un Excel. Reproducir su orden
    # explícito antes de abrir el lote, sin depender del orden físico de SQL.
    for orden, grupo in enumerate(
        await db.scalars(select(Grupo).order_by(Grupo.id)), 1
    ):
        grupo.orden = orden
    punto = await db.scalar(select(PuntoVenta))
    punto.sistema = "Factura Electrónica - RECE - Web Services"
    punto.fuente = "arca_wsfe"
    punto.bloqueado = False
    # Misma fuente WSFE en ambos caminos. No convertir una constancia al reabrir.
    revision = await db.scalar(select(Revision))
    revision.fuente = "sincronizacion_wsfe"
    revision.evidencia_tipo = "wsfe_param_get_ptos_venta_v1"
    revision.evidencia_sha256 = None
    revision.documento_emitido_en = None
    revision.vigente_hasta = None
    revision.clasificador_version = CLASIFICADOR_WSFE_VERSION
    await db.commit()

    original_c = wsfe.enviados.pop(3)
    wsfe.limite_por_solicitud = 25
    solicitudes_nuevas = []

    async def emitir(solicitud):
        n = solicitud.cbte_desde
        solicitudes_nuevas.append(n)
        assert n not in wsfe.enviados
        wsfe.enviados[n] = solicitud
        if n == 3:
            assert solicitud == original_c
            wsfe.habilitado_c = True
            raise ArcaConnectionError("Respuesta perdida tras autorizar el tramo")
        return CAEResponse(
            cae=f"{n:014d}",
            cae_vencimiento=wsfe._vencimiento(solicitud),
            numero_comprobante=n,
            tipo_cbte=solicitud.tipo_cbte,
            punto_venta=solicitud.punto_venta,
            resultado="A",
        )

    async def bloque(solicitudes):
        return [await emitir(s) for s in solicitudes]

    monkeypatch.setattr(wsfe, "fe_cae_solicitar", emitir, raising=False)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", bloque)
    monkeypatch.setattr(api, "ensure_lote_worker_running", lambda app: True)
    monkeypatch.setattr(
        PuntosVentaArcaService,
        "asegurar_comprobacion_reciente",
        AsyncMock(return_value=False),
    )
    return wsfe, params, ids, solicitudes_nuevas


@pytest.mark.integration
async def test_dos_operadores_confirman_los_98_tras_la_admision(monkeypatch):
    """Ambas claves ya existen cuando se intenta reservar la misma selección."""
    url = require_disposable_postgres_url(purpose="reserva y cola del remanente")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(lote_worker, "WorkerSessionLocal", factory)
    try:
        async with factory() as db:
            wsfe, params, ids, envios = await _preparar_reapertura(db, monkeypatch)
            otro = Usuario(
                nombre="Segundo operador",
                email="segundo@example.test",
                es_admin=True,
                hashed_password="sintetico",
            )
            db.add(otro)
            await db.commit()
            otro_id = otro.id
            servicio = ReconciliacionLoteService(db)
            await servicio.verificar(*params)
            plan = await servicio.preparar_reanudacion(*params)
            await servicio.reanudar_numeracion_reservada(
                *params,
                ConfirmacionReanudacionLote(
                    huella=plan.huella,
                    fecha_emision=plan.fecha_emision,
                    punto_venta=plan.punto_venta,
                    acepta_emision=True,
                ),
                "confirmar-solo-reserva",
            )
            token = (
                await servicio.preparar_remanente(*params)
            ).confirmacion_fecha_fiscal
            assert token and envios == [3]

        original = LoteComprobantesService.obtener_confirmacion_fiscal_grupos
        barrera = asyncio.Barrier(2)

        async def simultaneas(self, **kwargs):
            respuesta = await original(self, **kwargs)
            await barrera.wait()
            return respuesta

        monkeypatch.setattr(
            LoteComprobantesService, "obtener_confirmacion_fiscal_grupos", simultaneas
        )

        async def confirmar(usuario):
            async with factory() as db:
                operador = (params[0], params[1], usuario, params[3])
                try:
                    respuesta = await encolar(
                        db, operador, ids[3:], token, f"confirmacion-operador-{usuario}"
                    )
                except HTTPException as exc:
                    assert exc.status_code == 409
                    assert (
                        exc.detail["mensaje"]
                        == "El lote cambió desde que abriste la revisión."
                    )
                    assert exc.detail["errores"] == [
                        "Esta confirmación no inició otra emisión."
                    ]
                    return "conflicto"
                return respuesta.lote.estado

        resultados = await asyncio.wait_for(
            asyncio.gather(confirmar(params[2]), confirmar(otro_id)), timeout=30
        )
        assert sorted(resultados) == ["conflicto", "en_cola"]
        async with factory() as db:
            evento = (
                await db.scalars(
                    select(Evento).where(Evento.accion == "remanente_encolado")
                )
            ).one()
            assert evento.metadata_json["grupo_ids"] == ids[3:]
            activa = (
                await db.scalars(
                    select(Operacion).where(Operacion.estado == "en_proceso")
                )
            ).one()
            assert activa.id == evento.metadata_json["operacion_id"]
            assert (
                list(
                    await db.scalars(
                        select(Grupo.id)
                        .where(Grupo.duplicados_reserva_operacion_id == activa.id)
                        .order_by(Grupo.id)
                    )
                )
                == ids[3:]
            )
        await lote_worker.LoteWorker().procesar_pendientes()
        async with factory() as db:
            assert (await db.get(Lote, params[0])).estado == "completado"
            assert list(
                await db.scalars(
                    select(Comprobante.numero).order_by(Comprobante.numero)
                )
            ) == list(range(1, 102))
        assert envios == list(range(3, 102))
    finally:
        await engine.dispose()


@pytest.mark.integration
@pytest.mark.parametrize(
    "actualizar_punto", [False, True], ids=["misma_revision", "consulta_equivalente"]
)
async def test_reapertura_verificacion_reserva_y_remanente(
    monkeypatch, actualizar_punto
):
    """Caracteriza también el conflicto de PF-02 al cambiar solo la revisión."""
    url = require_disposable_postgres_url(purpose="reapertura de lote con remanente")
    await _reset_schema(url)
    _run_alembic("upgrade", "head", url)
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(lote_worker, "WorkerSessionLocal", factory)
    try:
        async with factory() as db:
            wsfe, params, ids, envios = await _preparar_reapertura(db, monkeypatch)
        async with factory() as db:
            if actualizar_punto:
                await PuntosVentaArcaService(db).sincronizar(
                    empresa_id=params[1], actor_usuario_id=params[2], wsfe_client=wsfe
                )
                assert await db.scalar(select(func.max(Revision.revision))) == 2
            servicio = ReconciliacionLoteService(db)
            assert (await cola.solicitar(servicio, *params)).en_curso
            previo = await servicio.preparar_remanente(*params)
            assert previo.bloqueo and not previo.confirmacion_fecha_fiscal
            assert [c.grupo_id for c in previo.comprobantes] == ids[3:]
            assert not envios and not wsfe.consultas

        # La sesión solicitante ya no existe. Otra instancia recoge la tarea.
        await lote_worker.LoteWorker().procesar_pendientes()
        async with factory() as db:
            assert await cola.proxima(db) is None
            assert wsfe.consultas == [2, 3] and not envios
            servicio = ReconciliacionLoteService(db)
            plan = await servicio.preparar_reanudacion(*params)
            assert plan.primer_numero_a_enviar == plan.ultimo_numero_a_enviar == 3
            confirmar = ConfirmacionReanudacionLote(
                huella=plan.huella,
                fecha_emision=plan.fecha_emision,
                punto_venta=plan.punto_venta,
                acepta_emision=True,
            )
            cierre = await servicio.reanudar_numeracion_reservada(
                *params, confirmar, "solo-el-tercero"
            )
            assert (cierre.autorizados, cierre.pendientes, cierre.sin_enviar) == (
                3,
                0,
                98,
            )
            assert envios == [3]

        async with factory() as db:
            remanente = await ReconciliacionLoteService(db).preparar_remanente(*params)
            assert remanente.comprobantes == previo.comprobantes
            assert remanente.totales_por_moneda == {"PES": Decimal("118600.58")}
            token = remanente.confirmacion_fecha_fiscal
            assert token
            assert (await encolar(db, params, ids[3:], token)).lote.estado == "en_cola"

        await lote_worker.LoteWorker().procesar_pendientes()
        async with factory() as db:
            lote = await db.get(Lote, params[0])
            evento = await db.scalar(
                select(Evento).where(Evento.accion == "remanente_encolado")
            )
            assert lote.estado == "completado"
            assert evento.metadata_json["grupo_ids"] == ids[3:]
            assert evento.metadata_json["operacion_origen_id"] == params[3]
            (punto,) = evento.metadata_json["puntos"]
            assert (
                punto["revision_original_id"] != punto["revision_comprobada_id"]
            ) == actualizar_punto
            replay = await encolar(db, params, ids[3:], token)
            assert replay.lote.estado == "completado"

            cantidad = 101
            assert envios == list(range(3, cantidad + 1))
            locales = {c.id: c for c in await db.scalars(select(Comprobante))}
            assert len(locales) == cantidad
            assert await db.scalar(select(func.count(Intento.id))) == cantidad
            grupos = list(await db.scalars(select(Grupo).order_by(Grupo.orden)))
            for n, g in enumerate(grupos, 1):
                c = locales[g.comprobante_id]
                assert g.estado == "autorizado" and c.numero == g.numero_asignado == n
                assert c.cae == g.cae == f"{n:014d}"
                assert c.receptor_razon_social == g.payload_json["razon_social"]
                assert c.total == Decimal("1210.21")
                assert c.fecha_emision.isoformat() == g.payload_json["fecha_emision"]
    finally:
        await engine.dispose()
