"""Casos donde una consulta de lote tiene que conservar la incertidumbre."""

import re
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from io import BytesIO
from zipfile import ZipFile

import pytest
from pypdf import PdfReader
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError

from app.core.leyendas_consumidor import LEYENDA_CABA, LEYENDA_PBA
from app.models.comprobante import Comprobante
from app.models.empresa import Empresa
from app.models.elegibilidad_rece import PuntoVentaGuardaEmisionRece as Guarda
from app.models.idempotencia_fiscal import IntentoEmisionFiscal as Intento
from app.models.lote_comprobante import (
    LoteComprobante as Lote,
    LoteComprobanteEvento as Evento,
    LoteComprobanteGrupo as Grupo,
)
from app.models.usuario import Usuario
from app.models.punto_venta import PuntoVenta
from app.models.elegibilidad_rece import PuntoVentaElegibilidadReceRevision as Revision
from app.services.elegibilidad_rece_service import (
    CLASIFICADOR_WSFE_VERSION,
    ElegibilidadReceService,
)
from app.services.reconciliacion_lote_service import REANUDACION_CONFIRMADA
from app.arca.exceptions import ArcaConnectionError
from app.schemas.lote_comprobante import ConfirmacionReanudacionLote
from app.services.idempotencia_fiscal_service import IdempotenciaFiscalError
from app.services.lote_comprobantes_service import LoteComprobanteConflictoError
from app.services.puntos_venta_arca_service import PuntosVentaArcaService
from app.services.reconciliacion_lote_service import ReconciliacionLoteService
from tests.integration.test_reconciliacion_lote_postgresql import preparar
from tests.test_facturacion_service import FECHA_FISCAL_PRUEBA


@pytest.mark.parametrize(
    "caso",
    [
        "equivalente",
        "cambio_fuente",
        "clasificador",
        "salto",
        "cuit",
        "fiscal",
        "intermedia",
        "modalidad",
    ],
)
async def test_continuidad_de_la_reserva(db_session, monkeypatch, caso):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    originales = [wsfe.enviados.pop(n) for n in (2, 3)]
    punto = await db_session.scalar(select(PuntoVenta))
    punto.sistema = "Factura Electrónica - RECE - Web Services"
    original = await db_session.scalar(select(Revision))
    primera = original.id
    if caso != "cambio_fuente":
        # Representar una reserva nacida con evidencia WSFE, sin cambiar su ID.
        original.fuente = "sincronizacion_wsfe"
        original.evidencia_tipo = "wsfe_param_get_ptos_venta_v1"
        original.evidencia_sha256 = None
        original.documento_emitido_en = None
        original.vigente_hasta = None
        original.clasificador_version = CLASIFICADOR_WSFE_VERSION
    await db_session.commit()
    servicio = ReconciliacionLoteService(db_session)
    plan = await servicio.preparar_reanudacion(*params)

    for paso in (1, 2):
        punto = await db_session.scalar(select(PuntoVenta))
        await ElegibilidadReceService(db_session).aplicar_snapshot_wsfe_atomico(
            [(punto, {}, not (paso == 1 and caso == "intermedia"), True)],
            empresa_id=params[1],
            empresa_cuit=wsfe.cuit,
            ambiente="produccion",
            actor_usuario_id=params[2],
        )
    intermedia = await db_session.scalar(select(Revision).where(Revision.revision == 2))
    if caso == "salto":
        await db_session.delete(intermedia)
    if caso == "clasificador":
        intermedia.clasificador_version = "anterior"
    if caso == "cuit":
        intermedia.empresa_cuit_snapshot = "0" * 11
    if caso == "fiscal":
        intermedia.punto_revision_fiscal = 2
    if caso == "modalidad":
        punto.sistema = "Otra modalidad"
    await db_session.commit()
    ultima = await db_session.scalar(select(Revision.id).where(Revision.revision == 3))
    assert primera != ultima

    async def renovar(*_, **__):
        return False

    async def enviar(solicitudes):
        assert solicitudes == originales
        wsfe.enviados.update({s.cbte_desde: s for s in solicitudes})
        wsfe.habilitado_c = True

    envio = AsyncMock(side_effect=enviar)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", envio)
    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", renovar
    )

    def confirmar():
        return servicio.reanudar_numeracion_reservada(
            *params, _confirmar_plan(plan), "nueva"
        )

    if caso == "equivalente":
        assert (await confirmar()).autorizados == 3
        assert (await confirmar()).autorizados == 3
        assert envio.await_count == 1
        datos = await db_session.scalar(
            select(Evento.metadata_json).where(Evento.accion == REANUDACION_CONFIRMADA)
        )
        assert (datos["revision_original"], datos["revision_comprobada"]) == (
            primera,
            ultima,
        )
        assert "comprobantes" not in datos["plan"]
    else:
        with pytest.raises(LoteComprobanteConflictoError, match="continuidad"):
            await servicio.preparar_reanudacion(*params)
        with pytest.raises(LoteComprobanteConflictoError, match="continuidad"):
            await confirmar()
        await db_session.rollback()
        assert envio.await_count == 0
        assert "requiere_reconciliacion" in set(
            await db_session.scalars(select(Guarda.fase))
        )
        # La diferencia de revisión no impide recuperar un CAE ya otorgado.
        wsfe.enviados[2] = originales[0]
        assert (await servicio.verificar(*params)).autorizados == 2
    assert set(await db_session.scalars(select(Guarda.elegibilidad_revision_id))) == {
        primera
    }


@pytest.mark.parametrize(
    "caso", ["bloqueado", "baja", "ausente", "incompatible", "consulta", "duplicado"]
)
async def test_control_en_vivo_antes_de_confirmar(db_session, monkeypatch, caso):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    for n in (2, 3):
        wsfe.enviados.pop(n)
    servicio = ReconciliacionLoteService(db_session)
    plan = await servicio.preparar_reanudacion(*params)

    async def lista():
        if caso == "consulta":
            raise ArcaConnectionError("Consulta interrumpida")
        puntos = [
            SimpleNamespace(
                numero=9 if caso == "ausente" else 5,
                emision_tipo="CAE" if caso == "incompatible" else "CAE - RECE",
                bloqueado="S" if caso == "bloqueado" else "N",
                fecha_baja="20260808" if caso == "baja" else None,
            )
        ]
        return puntos * (2 if caso == "duplicado" else 1)

    async def reciente(*_, **__):
        return False

    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", reciente
    )
    monkeypatch.setattr(wsfe, "fe_param_get_ptos_venta", lista)
    envio = AsyncMock()
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", envio)
    with pytest.raises(LoteComprobanteConflictoError, match="siga habilitado"):
        await servicio.preparar_reanudacion(*params)
    with pytest.raises(LoteComprobanteConflictoError, match="siga habilitado"):
        await servicio.reanudar_numeracion_reservada(
            *params, _confirmar_plan(plan), "nueva"
        )
    envio.assert_not_awaited()
    assert not await servicio._reanudaciones(params[0], params[1], params[3])
    assert "requiere_reconciliacion" in set(
        await db_session.scalars(select(Guarda.fase))
    )


@pytest.mark.parametrize("revocar", [False, True])
async def test_consulta_durable_del_lote_no_reenvia(db_session, monkeypatch, revocar):
    from app.services import verificacion_lotes_worker as cola
    from app.core.config import settings

    wsfe, params, _ = await preparar(db_session, monkeypatch)
    wsfe.habilitado_c = True
    envio = AsyncMock()
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", envio)
    monkeypatch.setattr(settings, "batch_worker_enabled", True)
    servicio = ReconciliacionLoteService(db_session)
    with pytest.raises(LoteComprobanteConflictoError):
        await cola.solicitar(servicio, params[0], params[1] + 1, *params[2:])
    await db_session.rollback()
    assert (await cola.solicitar(servicio, *params)).en_curso
    assert (await cola.solicitar(servicio, *params)).en_curso
    evento = await cola.proxima(db_session)
    assert evento
    assert (await servicio.resumen(await db_session.get(Lote, params[0]))).en_curso
    original = ReconciliacionLoteService.verificar

    async def una_por_pagina(self, *args):
        return await original(self, *args, limite=1)

    monkeypatch.setattr(ReconciliacionLoteService, "verificar", una_por_pagina)
    await cola.procesar_pagina(db_session, evento)
    assert await cola.proxima(db_session) == evento
    assert await db_session.scalar(select(func.count(Comprobante.id))) == 2
    if revocar:
        usuario = await db_session.get(Usuario, params[2])
        usuario.activo = False
        await db_session.commit()
    db_session.expire_all()
    consultas = len(wsfe.consultas)
    await cola.procesar_pagina(db_session, evento)
    assert await cola.proxima(db_session) is None
    assert await db_session.scalar(select(func.count(Comprobante.id))) == (
        2 if revocar else 3
    )
    if revocar:
        assert len(wsfe.consultas) == consultas
        assert (
            await db_session.get(Lote, params[0])
        ).estado == "requiere_reconciliacion"
    else:
        assert (await servicio.verificar(*params)).sin_enviar == 1
    envio.assert_not_awaited()


def _confirmar_plan(plan):
    return ConfirmacionReanudacionLote(
        huella=plan.huella,
        fecha_emision=plan.fecha_emision,
        punto_venta=plan.punto_venta,
        acepta_emision=True,
    )


@pytest.mark.parametrize("causa", ["consulta", "correlativo", "fecha"])
async def test_corte_previo_exige_plan_y_clave_nuevos(db_session, monkeypatch, causa):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    originales = [wsfe.enviados.pop(n) for n in (2, 3)]
    envios = []
    servicio = ReconciliacionLoteService(db_session)
    anterior = _confirmar_plan(await servicio.preparar_reanudacion(*params))
    consultas = 0

    async def ultimo(*_):
        nonlocal consultas
        consultas += 1
        if consultas == 3:  # Control final, con la confirmación persistida.
            if causa == "consulta":
                raise ArcaConnectionError("Consulta interrumpida")
            if causa == "correlativo":
                return 2
            monkeypatch.setattr(
                "tests.test_facturacion_service.FECHA_FISCAL_PRUEBA",
                FECHA_FISCAL_PRUEBA + timedelta(days=11),
            )
        return len(wsfe.enviados)

    async def enviar(solicitudes):
        assert solicitudes == originales
        envios.append([s.cbte_desde for s in solicitudes])
        wsfe.enviados.update({s.cbte_desde: s for s in solicitudes})
        wsfe.habilitado_c = True

    async def reciente(*_, **__):
        return False

    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", reciente
    )
    monkeypatch.setattr(wsfe, "fe_comp_ultimo_autorizado", ultimo)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)

    with pytest.raises(LoteComprobanteConflictoError, match="No se envió el tramo"):
        await servicio.reanudar_numeracion_reservada(*params, anterior, "primera")
    monkeypatch.setattr(
        "tests.test_facturacion_service.FECHA_FISCAL_PRUEBA", FECHA_FISCAL_PRUEBA
    )
    assert not envios
    assert "requiere_reconciliacion" in set(
        await db_session.scalars(select(Guarda.fase))
    )
    await db_session.rollback()
    db_session.expire_all()
    servicio = ReconciliacionLoteService(db_session)
    estado = await servicio.reanudar_numeracion_reservada(*params, anterior, "primera")
    assert (estado.autorizados, estado.pendientes, estado.sin_enviar) == (1, 2, 1)
    assert consultas == 3
    with pytest.raises(LoteComprobanteConflictoError, match="Volvé a confirmar"):
        await servicio.reanudar_numeracion_reservada(*params, anterior, "demorada")
    nuevo = _confirmar_plan(await servicio.preparar_reanudacion(*params))
    assert nuevo.huella != anterior.huella
    with pytest.raises(LoteComprobanteConflictoError, match="esa clave"):
        await servicio.reanudar_numeracion_reservada(*params, nuevo, "primera")
    assert not envios
    final = await servicio.reanudar_numeracion_reservada(*params, nuevo, "segunda")
    assert (final.autorizados, final.pendientes, final.sin_enviar) == (3, 0, 1)
    assert envios == [[2, 3]]
    assert (
        await servicio.reanudar_numeracion_reservada(*params, anterior, "primera")
        == final
    )
    assert envios == [[2, 3]]


@pytest.mark.parametrize("momento", ["sin_prueba", "tras_invocar"])
async def test_corte_sin_evidencia_sigue_bloqueado(db_session, monkeypatch, momento):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    for numero in (2, 3):
        wsfe.enviados.pop(numero)
    servicio = ReconciliacionLoteService(db_session)
    confirmacion = _confirmar_plan(await servicio.preparar_reanudacion(*params))

    async def reciente(*_, **__):
        return False

    async def corte(*_):
        raise ArcaConnectionError("Corte de red")

    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", reciente
    )
    enviar = AsyncMock(side_effect=corte)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
    if momento == "sin_prueba":
        monkeypatch.setattr(
            wsfe,
            "fe_comp_ultimo_autorizado",
            AsyncMock(side_effect=[1, 1, ArcaConnectionError("Corte")]),
        )
        commit = db_session.commit

        async def interrumpir_registro():
            await commit()
            raise RuntimeError("Interrupción después del primer commit")

        with monkeypatch.context() as mp:
            mp.setattr(db_session, "commit", interrumpir_registro)
            with pytest.raises(RuntimeError, match="Interrupción"):
                await servicio.reanudar_numeracion_reservada(
                    *params, confirmacion, "clave"
                )
    else:
        await servicio.reanudar_numeracion_reservada(*params, confirmacion, "clave")
    assert (
        await servicio.reanudar_numeracion_reservada(*params, confirmacion, "clave")
    ).pendientes == 2
    with pytest.raises(LoteComprobanteConflictoError, match="Verificá su resultado"):
        await servicio.reanudar_numeracion_reservada(*params, confirmacion, "otra")
    assert enviar.await_count == int(momento == "tras_invocar")


async def test_plan_reanudacion_conserva_rango_y_no_envia(db_session, monkeypatch):
    wsfe, params, ids = await preparar(db_session, monkeypatch)
    # ARCA conservó el primer envío, pero no llegó a autorizar el bloque reservado.
    wsfe.enviados.pop(2)
    wsfe.enviados.pop(3)
    servicio = ReconciliacionLoteService(db_session)
    plan = await servicio.preparar_reanudacion(*params)
    assert (plan.primer_numero_reservado, plan.ultimo_numero_reservado) == (2, 3)
    assert plan.ultimo_autorizado_arca == 1
    assert plan.autorizados_coincidentes == 0
    assert plan.cantidad_por_encima_del_correlativo == 2
    assert not plan.requiere_verificacion
    assert [c.numero for c in plan.comprobantes] == [2, 3]
    assert all(c.descripciones and c.receptor for c in plan.comprobantes)
    assert plan.totales_por_moneda == {"PES": sum(c.total for c in plan.comprobantes)}
    assert (plan.primer_numero_a_enviar, plan.ultimo_numero_a_enviar) == (2, 3)
    assert plan.sin_enviar == 1
    assert plan.huella == (await servicio.preparar_reanudacion(*params)).huella
    assert list(wsfe.enviados) == [1]
    assert wsfe.consultas == []
    assert (await db_session.get(Lote, params[0])).estado == "requiere_reconciliacion"
    assert (await db_session.get(Grupo, ids[-1])).estado == "requiere_reconciliacion"


async def test_plan_reanudacion_distingue_prefijo_arca_y_sufijo(
    db_session, monkeypatch
):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    wsfe.enviados.pop(3)
    plan = await ReconciliacionLoteService(db_session).preparar_reanudacion(*params)
    assert plan.autorizados_coincidentes == 1
    assert plan.cantidad_por_encima_del_correlativo == 1
    assert wsfe.consultas == [2]
    assert list(wsfe.enviados) == [1, 2]
    assert await db_session.scalar(select(func.count(Comprobante.id))) == 1


async def test_plan_reanudacion_conserva_reserva_ante_consulta_inconclusa(
    db_session, monkeypatch
):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    with pytest.raises(LoteComprobanteConflictoError, match="ARCA no permitió"):
        await ReconciliacionLoteService(db_session).preparar_reanudacion(*params)
    assert wsfe.consultas == [2, 3]
    assert list(wsfe.enviados) == [1, 2, 3]
    assert (await db_session.get(Lote, params[0])).estado == "requiere_reconciliacion"


async def test_reanudacion_conserva_payload_y_recupera_si_se_pierde_respuesta(
    db_session, monkeypatch
):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    originales = {n: wsfe.enviados.pop(n) for n in (2, 3)}
    solicitudes_enviadas = []

    async def capacidad():
        return 2

    async def confirmar_punto(_self, *, empresa_id, puntos_venta_ids, actor_usuario_id):
        assert empresa_id == params[1] and actor_usuario_id == params[2]
        assert len(puntos_venta_ids) == 1

    async def enviar(solicitudes):
        for solicitud in solicitudes:
            numero = solicitud.cbte_desde
            assert solicitud == originales[numero]
            assert numero not in wsfe.enviados
            wsfe.enviados[numero] = solicitud
            solicitudes_enviadas.append(numero)
        wsfe.habilitado_c = True
        raise ArcaConnectionError("Respuesta sintética perdida después de autorizar")

    monkeypatch.setattr(wsfe, "fe_comp_tot_x_request", capacidad, raising=False)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", confirmar_punto
    )
    servicio = ReconciliacionLoteService(db_session)
    plan = await servicio.preparar_reanudacion(*params)
    confirmacion = ConfirmacionReanudacionLote(
        huella=plan.huella,
        fecha_emision=plan.fecha_emision,
        punto_venta=plan.punto_venta,
        acepta_emision=True,
    )
    with pytest.raises(IdempotenciaFiscalError):
        await servicio.reanudar_numeracion_reservada(*params, confirmacion, None)
    with pytest.raises(LoteComprobanteConflictoError, match="Volvé a confirmar"):
        await servicio.reanudar_numeracion_reservada(
            *params, confirmacion.model_copy(update={"punto_venta": 9}), "clave"
        )
    assert solicitudes_enviadas == []
    resultado = await servicio.reanudar_numeracion_reservada(
        *params, confirmacion, "clave"
    )
    assert (resultado.autorizados, resultado.sin_enviar, resultado.pendientes) == (
        3,
        1,
        0,
    )
    assert solicitudes_enviadas == [2, 3]
    assert await db_session.scalar(select(func.count(Comprobante.id))) == 3
    assert (
        await servicio.reanudar_numeracion_reservada(*params, confirmacion, "clave")
        == resultado
    )
    with pytest.raises(LoteComprobanteConflictoError, match="sublote reservado"):
        await servicio.reanudar_numeracion_reservada(
            *params, confirmacion, "otra-clave"
        )
    assert solicitudes_enviadas == [2, 3]


async def test_siguiente_tramo_exige_verificar_todo_el_envio_anterior(
    db_session, monkeypatch
):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    originales = {n: wsfe.enviados.pop(n) for n in (2, 3)}
    envios = []
    consultar = wsfe.fe_comp_consultar
    consulta_de_primer_tramo_disponible = False

    async def consultar_tramo(**campos):
        if campos["numero"] == 2 and not consulta_de_primer_tramo_disponible:
            raise ArcaConnectionError("Consulta del primer tramo demorada")
        return await consultar(**campos)

    async def enviar(solicitudes):
        assert len(solicitudes) == 1
        solicitud = solicitudes[0]
        numero = solicitud.cbte_desde
        assert numero not in wsfe.enviados
        assert solicitud == originales[numero]
        wsfe.enviados[numero] = solicitud
        envios.append(numero)
        raise ArcaConnectionError("Respuesta perdida después de autorizar")

    async def verificar_punto(_self, **_):
        return None

    def confirmar(plan):
        return ConfirmacionReanudacionLote(
            huella=plan.huella,
            fecha_emision=plan.fecha_emision,
            punto_venta=plan.punto_venta,
            acepta_emision=True,
        )

    servicio = ReconciliacionLoteService(db_session)
    anterior = confirmar(await servicio.preparar_reanudacion(*params))
    wsfe.limite_por_solicitud = 1
    wsfe.habilitado_c = True
    monkeypatch.setattr(wsfe, "fe_comp_consultar", consultar_tramo)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
    monkeypatch.setattr(
        PuntosVentaArcaService, "asegurar_comprobacion_reciente", verificar_punto
    )
    with pytest.raises(LoteComprobanteConflictoError, match="Volvé a confirmar"):
        await servicio.reanudar_numeracion_reservada(*params, anterior, "plan-viejo")
    assert envios == []

    plan = await servicio.preparar_reanudacion(*params)
    assert (plan.primer_numero_a_enviar, plan.ultimo_numero_a_enviar) == (2, 2)
    primero = confirmar(plan)
    resultado = await servicio.reanudar_numeracion_reservada(
        *params, primero, "primer-tramo"
    )
    assert resultado.autorizados == 1
    assert envios == [2]
    assert "requiere_reconciliacion" in set(
        await db_session.scalars(select(Guarda.fase))
    )
    with pytest.raises(LoteComprobanteConflictoError, match="Verificá su resultado"):
        await servicio.preparar_reanudacion(*params)
    assert (
        await servicio.reanudar_numeracion_reservada(*params, primero, "primer-tramo")
    ).pendientes == 2

    consulta_de_primer_tramo_disponible = True
    assert (await servicio.verificar(*params)).autorizados == 2
    consultas = list(wsfe.consultas)
    plan = await servicio.preparar_reanudacion(*params)
    assert (plan.primer_numero_a_enviar, plan.ultimo_numero_a_enviar) == (3, 3)
    assert wsfe.consultas == consultas
    segundo = confirmar(plan)
    with pytest.raises(LoteComprobanteConflictoError, match="esa clave"):
        await servicio.reanudar_numeracion_reservada(*params, segundo, "primer-tramo")
    resultado = await servicio.reanudar_numeracion_reservada(
        *params, segundo, "segundo-tramo"
    )
    assert envios == [2, 3]
    assert (resultado.autorizados, resultado.pendientes, resultado.sin_enviar) == (
        3,
        0,
        1,
    )
    assert await db_session.scalar(select(func.count(Comprobante.id))) == 3


@pytest.mark.parametrize(
    "fallo", ["sin_frontera", "iva", "cae_previo", "revocacion", "commit_ambiguo"]
)
async def test_conserva_evidencia_ante_fallo_de_recuperacion(
    db_session, monkeypatch, fallo
):
    db = db_session
    wsfe, params, ids = await preparar(db, monkeypatch)
    lote_id, _, usuario_id, _ = params
    consulta = wsfe.fe_comp_consultar
    if fallo == "sin_frontera":
        await db.execute(delete(Evento).where(Evento.accion == "frontera_envio_lote"))
    if fallo == "cae_previo":
        i = await db.scalar(select(Intento).where(Intento.grupo_id == ids[1]))
        i.cae = "90000000000002"
    await db.commit()

    async def simular(**kwargs):
        respuesta = await consulta(**kwargs)
        if fallo == "iva":
            respuesta.imp_iva = None
        if fallo == "revocacion":
            (await db.get(Usuario, usuario_id)).activo = False
            await db.commit()
        return respuesta

    monkeypatch.setattr(wsfe, "fe_comp_consultar", simular)
    if fallo == "commit_ambiguo":
        commit = db.commit
        pendiente = True

        async def perder_confirmacion():
            nonlocal pendiente
            await commit()
            if pendiente:
                pendiente = False
                raise OperationalError("COMMIT", {}, RuntimeError("Respuesta perdida"))

        monkeypatch.setattr(db, "commit", perder_confirmacion)
    servicio = ReconciliacionLoteService(db)
    if fallo == "revocacion":
        with pytest.raises(PermissionError):
            await servicio.verificar(*params)
    else:
        resumen = await servicio.verificar(*params)
        assert resumen.sin_enviar == (0 if fallo == "sin_frontera" else 1)
        assert resumen.autorizados == (
            2 if fallo in {"sin_frontera", "commit_ambiguo"} else 1
        )
    assert (await db.get(Lote, lote_id)).estado == "requiere_reconciliacion"
    assert (await db.get(Grupo, ids[3])).estado == "requiere_reconciliacion"
    assert await db.scalar(select(func.count(Comprobante.id))) == (
        2 if fallo in {"sin_frontera", "commit_ambiguo"} else 1
    )
    i = await db.scalar(select(Intento).where(Intento.grupo_id == ids[1]))
    assert (await db.get(Guarda, i.guarda_rece_id)).fase == "requiere_reconciliacion"
    if fallo == "cae_previo":
        assert i.cae == "90000000000002"
    assert len(wsfe.enviados) == 3


@pytest.mark.parametrize("conflicto", [False, True])
async def test_verifica_pagina_bajo_un_bloqueo_y_aisla_conflicto_local(
    db_session, monkeypatch, conflicto
):
    wsfe, params, ids = await preparar(db_session, monkeypatch)
    wsfe.habilitado_c = True
    servicio = ReconciliacionLoteService(db_session)
    cargar = servicio._grafo
    recuperar = servicio._recuperar
    bloqueos = []

    async def cargar_grafo(*args, bloquear=False):
        if bloquear:
            bloqueos.append(True)
        return await cargar(*args, bloquear=bloquear)

    async def recuperar_grupo(grafo, gid, *args):
        if conflicto and gid == ids[2]:
            return False
        return await recuperar(grafo, gid, *args)

    monkeypatch.setattr(servicio, "_grafo", cargar_grafo)
    monkeypatch.setattr(servicio, "_recuperar", recuperar_grupo)
    resultado = await servicio.verificar(*params, limite=25)
    assert wsfe.consultas == [2, 3]
    assert len(wsfe.enviados) == 3
    assert resultado.sin_enviar == 1
    assert (resultado.autorizados, resultado.pendientes) == (
        (2, 1) if conflicto else (3, 0)
    )
    assert await db_session.scalar(select(func.count(Comprobante.id))) == (
        2 if conflicto else 3
    )
    assert len(bloqueos) == (4 if conflicto else 1)


async def test_pdf_de_lote_recuperado_conserva_leyendas_y_paginas_por_comprobante(
    db_session, client, admin_auth_headers, monkeypatch
):
    fecha = date(2026, 12, 1)
    monkeypatch.setattr("tests.test_facturacion_service.FECHA_FISCAL_PRUEBA", fecha)

    def configurar(solicitudes):
        for solicitud in solicitudes:
            solicitud.fecha_emision = fecha
        extensa = solicitudes[1]
        extensa.provincia_destino = "CABA"
        extensa.items = [
            extensa.items[0].model_copy(update={"codigo": f"R{n:03d}"})
            for n in range(30)
        ]

    wsfe, params, ids = await preparar(
        db_session, monkeypatch, configurar_solicitudes=configurar
    )
    # La ficha actual ya no acredita PBA. Solo la factura 2 se entregó en CABA.
    empresa = await db_session.get(Empresa, params[1])
    empresa.provincia = "Córdoba"
    await db_session.commit()
    wsfe.habilitado_c = True
    servicio = ReconciliacionLoteService(db_session)
    resultado = await servicio.verificar(*params, limite=25)
    assert (resultado.autorizados, resultado.pendientes) == (3, 0)
    recuperados = list(
        await db_session.scalars(
            select(Comprobante)
            .join(Intento, Intento.comprobante_id == Comprobante.id)
            .where(Intento.grupo_id.in_(ids[1:3]))
            .order_by(Comprobante.numero)
        )
    )
    assert [(c.numero, c.cae) for c in recuperados] == [
        (n, f"{n:014d}") for n in (2, 3)
    ]
    headers = {**admin_auth_headers, "X-Empresa-Id": str(params[1])}
    consultas = list(wsfe.consultas)

    def verificar_pdf(contenido, numero):
        paginas = PdfReader(BytesIO(contenido)).pages
        textos = [" ".join(p.extract_text().split()) for p in paginas]
        if numero == 2:
            assert len(paginas) >= 2
        else:
            assert len(paginas) == 1
        for n, texto in enumerate(textos, start=1):
            assert re.findall(r"Pág\.\s*(\d+/\d+)", texto) == [f"{n}/{len(paginas)}"]
        todo = " ".join(textos)
        assert todo.count(LEYENDA_PBA) == 1
        assert todo.count(LEYENDA_CABA) == (1 if numero == 2 else 0)
        assert LEYENDA_PBA in textos[-1] and f"{numero:014d}" in textos[-1]
        assert paginas[-1].images
        if numero == 2:
            assert LEYENDA_CABA in textos[-1]
            assert re.findall(r"R\d{3}\b", todo) == [f"R{n:03d}" for n in range(30)]

    documentos = [c.id for c in recuperados]
    for sufijo in ("/preview", ""):
        respuesta = await client.get(
            f"/api/pdf/comprobante/{documentos[0]}{sufijo}", headers=headers
        )
        assert respuesta.status_code == 200
        verificar_pdf(respuesta.content, 2)
    respuesta = await client.post(
        "/api/pdf/zip", json={"ids": documentos}, headers=headers
    )
    assert respuesta.status_code == 200
    with ZipFile(BytesIO(respuesta.content)) as archivo:
        assert len(archivo.namelist()) == 2
        for nombre, numero in zip(sorted(archivo.namelist()), (2, 3), strict=True):
            verificar_pdf(archivo.read(nombre), numero)
    assert wsfe.consultas == consultas
    assert list(wsfe.enviados) == [1, 2, 3]


async def test_api_recupera_pdf_e_informes_con_otra_fila_pendiente(
    db_session, client, admin_auth_headers, monkeypatch
):
    wsfe, (lote_id, empresa_id, _, op_id), ids = await preparar(db_session, monkeypatch)
    headers = {**admin_auth_headers, "X-Empresa-Id": str(empresa_id)}
    ruta = f"/api/lotes-comprobantes/{lote_id}"
    fuera_de_limite = await client.post(
        ruta + "/verificar-estado",
        params={"operacion_id": op_id, "limite": 26},
        headers=headers,
    )
    assert fuera_de_limite.status_code == 422
    verificada = await client.post(
        ruta + "/verificar-estado",
        params={"operacion_id": op_id, "limite": 25},
        headers=headers,
    )
    assert verificada.status_code == 200, verificada.text
    assert verificada.json()["pendientes"] == 1
    i = await db_session.scalar(select(Intento).where(Intento.grupo_id == ids[1]))
    comprobante_id, fecha = i.comprobante_id, i.fecha_emision
    original = await client.get(f"/api/comprobantes/{comprobante_id}", headers=headers)
    assert original.status_code == 200 and original.json()["numero"] == 2
    pdf = await client.get(f"/api/pdf/comprobante/{comprobante_id}", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    for nombre, filtros in (
        ("ventas", {"desde": fecha.isoformat(), "hasta": fecha.isoformat()}),
        ("iva-ventas", {"periodo_mes": fecha.month, "periodo_anio": fecha.year}),
    ):
        reporte = await client.get(
            f"/api/reportes/{nombre}", headers=headers, params=filtros
        )
        assert reporte.status_code == 200
        assert len(reporte.json()["comprobantes"]) == 2
    externo = await client.post(
        ruta + "/reconciliar-externos",
        headers=headers,
        json={
            "comprobantes": [
                {
                    "grupo_id": ids[2],
                    "tipo_comprobante": 6,
                    "punto_venta_numero": 5,
                    "numero": 3,
                    "fecha_emision": fecha.isoformat(),
                    "total": "1210",
                    "motivo": "Caso sintético",
                }
            ]
        },
    )
    assert externo.status_code == 400 and "Verificar estado" in externo.json()["detail"]
    assert len(wsfe.enviados) == 3
