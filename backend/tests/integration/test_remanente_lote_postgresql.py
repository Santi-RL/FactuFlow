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
from app.models.idempotencia_fiscal import IntentoEmisionFiscal as Intento
from app.models.lote_comprobante import LoteComprobante as Lote
from app.models.lote_comprobante import LoteComprobanteEvento as Evento
from app.models.lote_comprobante import LoteComprobanteGrupo as Grupo
from app.models.punto_venta import PuntoVenta
from app.schemas.lote_comprobante import ConfirmacionReanudacionLote
from app.services import lote_worker, verificacion_lotes_worker as cola
from app.services.elegibilidad_rece_service import CLASIFICADOR_WSFE_VERSION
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
            if actualizar_punto:
                # Limitación actual, no una regla de aceptación de nuevas revisiones.
                with pytest.raises(HTTPException) as error:
                    await encolar(db, params, ids[3:], token)
                assert error.value.status_code == 409
                assert (
                    error.value.detail["categoria_error"]
                    == "elegibilidad_rece_no_verificada"
                )
            else:
                assert (
                    await encolar(db, params, ids[3:], token)
                ).lote.estado == "en_cola"

        await lote_worker.LoteWorker().procesar_pendientes()
        async with factory() as db:
            lote = await db.get(Lote, params[0])
            evento = await db.scalar(
                select(Evento).where(Evento.accion == "remanente_encolado")
            )
            if actualizar_punto:
                assert lote.estado == "autorizado_parcial" and evento is None
                assert await db.scalar(select(func.count(Intento.id))) == 3
            else:
                assert lote.estado == "completado"
                assert evento.metadata_json["grupo_ids"] == ids[3:]
                assert evento.metadata_json["operacion_origen_id"] == params[3]
                replay = await encolar(db, params, ids[3:], token)
                assert replay.lote.estado == "completado"

            cantidad = 3 if actualizar_punto else 101
            assert envios == list(range(3, cantidad + 1))
            locales = {c.id: c for c in await db.scalars(select(Comprobante))}
            assert len(locales) == cantidad
            grupos = list(await db.scalars(select(Grupo).order_by(Grupo.orden)))
            for n, g in enumerate(grupos, 1):
                if n > cantidad:
                    assert (
                        g.estado == "fallido"
                        and g.cae is None
                        and g.comprobante_id is None
                        and g.numero_asignado is None
                    )
                    continue
                c = locales[g.comprobante_id]
                assert g.estado == "autorizado" and c.numero == g.numero_asignado == n
                assert c.cae == g.cae == f"{n:014d}"
                assert c.receptor_razon_social == g.payload_json["razon_social"]
                assert c.total == Decimal("1210.21")
                assert c.fecha_emision.isoformat() == g.payload_json["fecha_emision"]
    finally:
        await engine.dispose()
