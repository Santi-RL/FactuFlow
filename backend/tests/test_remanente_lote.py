"""Prueba el circuito real de cierre y cola con un WSFE sintético."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from app.api import lotes_comprobantes as api
from app.arca import plazo_emision
from app.arca.models import CAEResponse
from app.models.comprobante import Comprobante
from app.models.comprobante_item import ComprobanteItem
from app.models.empresa import Empresa
from app.models.lote_comprobante import LoteComprobanteEvento as Evento
from app.models.lote_comprobante import LoteComprobanteGrupo as Grupo
from app.models.idempotencia_fiscal import OperacionIdempotente as Operacion
from app.models.usuario import Usuario
from app.models.elegibilidad_rece import PuntoVentaElegibilidadReceRevision as Revision
from app.models.punto_venta import PuntoVenta
from app.services.elegibilidad_rece_service import (
    CLASIFICADOR_WSFE_VERSION,
    ElegibilidadReceService,
    ElegibilidadReceError,
)
from app.schemas.comprobante import EmitirComprobanteRequest
from app.schemas.lote_comprobante import LoteGrupoIdsRequest
from app.services.lote_comprobantes_service import LoteComprobanteConflictoError
from app.services.puntos_venta_arca_service import PuntosVentaArcaService
from app.services.reconciliacion_lote_service import ReconciliacionLoteService
from tests.integration.test_reconciliacion_lote_postgresql import preparar
from tests.test_lotes_comprobantes import _persistir_comprobante_autorizado


def encolar(
    db,
    params,
    ids,
    token,
    clave="remanente-prueba-0001",
    *,
    origen=None,
    background=True,
    aceptacion=None,
):
    lote, empresa, usuario, op = params
    return api.reintentar_fallidos_lote(
        lote_id=lote,
        request=SimpleNamespace(app=None),
        background=background,
        request_body=LoteGrupoIdsRequest(
            grupo_ids=ids, operacion_remanente_id=origen or op
        ),
        x_confirmacion_fecha_fiscal=token,
        x_idempotency_key=clave,
        x_confirmacion_duplicado_logico=aceptacion,
        db=db,
        current_user=SimpleNamespace(id=usuario, nombre="Operador"),
        empresa_activa_id=empresa,
    )


async def cerrar(db, monkeypatch):
    wsfe, params, ids = await preparar(db, monkeypatch)
    servicio = ReconciliacionLoteService(db)
    lote = await servicio.lotes.obtener_lote_resumen(*params[:2])
    lote.metadata_json = {
        **lote.metadata_json,
        "opciones_concepto": {"concepto_modo": "productos"},
        "opciones_descripcion_item": {"descripcion_item_modo": "archivo"},
    }
    await db.commit()
    wsfe.habilitado_c = True
    assert (await servicio.verificar(*params)).autorizados == 3
    monkeypatch.setattr(api, "ensure_lote_worker_running", lambda app: True)
    monkeypatch.setattr(
        PuntosVentaArcaService,
        "asegurar_comprobacion_reciente",
        AsyncMock(return_value=False),
    )
    return wsfe, params, ids, servicio


async def test_revisar_mientras_se_verifica_no_autoriza(db_session, monkeypatch):
    wsfe, params, ids = await preparar(db_session, monkeypatch)
    servicio = ReconciliacionLoteService(db_session)
    plan = await servicio.preparar_remanente(*params)
    assert [c.grupo_id for c in plan.comprobantes] == [ids[3]]
    d = plan.comprobantes[0]
    assert d.receptor == "Receptor D" and d.filas and d.referencia
    assert plan.totales_por_moneda == {d.moneda: Decimal("1210.21")}
    assert d.total == plan.totales_por_moneda[d.moneda]
    assert plan.bloqueo and not plan.confirmacion_fecha_fiscal
    assert not plan.mensaje_confirmacion_fecha_fiscal
    assert wsfe.consultas == []
    assert (await servicio.verificar(*params)).pendientes == 1
    assert await servicio.preparar_remanente(*params) == plan
    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, [ids[3]], "invalida")
    assert error.value.status_code == 409
    assert wsfe.consultas == [2, 3]


async def test_confirmar_solo_el_remanente_y_releer(db_session, monkeypatch):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    plan = await servicio.preparar_remanente(*params)
    token = plan.confirmacion_fecha_fiscal
    assert token and plan.mensaje_confirmacion_fecha_fiscal and not plan.bloqueo
    pagina = await api.listar_grupos_lote(
        params[0],
        page=1,
        per_page=100,
        estado=None,
        db=db_session,
        current_user=SimpleNamespace(id=params[2]),
        empresa_activa_id=params[1],
    )
    solo_d = [ids[3]]
    assert [g.id for g in pagina.items if g.sin_enviar_en_operacion] == solo_d
    respuesta = await encolar(db_session, params, solo_d, token)
    assert respuesta.lote.estado == "en_cola"
    replay = await encolar(db_session, params, solo_d, token)
    assert replay.lote.estado == "en_cola"
    evento = (
        await db_session.scalars(
            select(Evento).where(Evento.accion == "remanente_encolado")
        )
    ).one()
    assert evento.metadata_json["grupo_ids"] == solo_d
    assert evento.metadata_json["operacion_origen_id"] == params[3]
    assert evento.metadata_json["operacion_id"] != params[3]
    enviados = []

    async def enviar(solicitud):
        enviados.append(solicitud.cbte_desde)
        return CAEResponse(
            cae=f"{solicitud.cbte_desde:014d}",
            cae_vencimiento=wsfe._vencimiento(solicitud),
            numero_comprobante=solicitud.cbte_desde,
            tipo_cbte=solicitud.tipo_cbte,
            punto_venta=solicitud.punto_venta,
            resultado="A",
        )

    async def bloque(solicitudes):
        return [await enviar(s) for s in solicitudes]

    monkeypatch.setattr(wsfe, "fe_cae_solicitar", enviar, raising=False)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", bloque)
    final = await servicio.lotes.procesar_lote(params[0], params[1], reanudar=True)
    assert final.estado == "completado", final.mensaje_resumen
    assert final.grupos_emitidos == 4
    assert (
        await encolar(db_session, params, solo_d, token)
    ).lote.estado == "completado"
    assert enviados == [4]
    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, solo_d, token, origen=params[3] + 1)
    assert error.value.status_code == 409
    assert wsfe.consultas == [2, 3]


@pytest.mark.parametrize(
    "caso",
    [
        "fuente",
        "salto",
        "intermedia",
        "clasificador",
        "fiscal",
        "cuit",
        "sistema",
        "numero",
        "sin_punto",
        "consulta",
        "bloqueado",
        "ambigua",
    ],
)
async def test_sin_continuidad_no_se_ofrece_ni_se_acepta_confirmacion(
    db_session, monkeypatch, caso
):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    punto = await db_session.scalar(select(PuntoVenta))
    punto.sistema = "Factura Electrónica - RECE - Web Services"
    if caso != "fuente":
        original = await db_session.scalar(select(Revision))
        original.fuente = "sincronizacion_wsfe"
        original.evidencia_tipo = "wsfe_param_get_ptos_venta_v1"
        original.evidencia_sha256 = None
        original.documento_emitido_en = None
        original.vigente_hasta = None
        original.clasificador_version = CLASIFICADOR_WSFE_VERSION
    await db_session.commit()
    previo = await servicio.preparar_remanente(*params)
    assert previo.confirmacion_fecha_fiscal
    for paso in (1, 2):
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
    if caso == "numero":
        intermedia.punto_venta_numero_snapshot = 6
    if caso == "sistema":
        punto.sistema = "Otra modalidad"
    await db_session.commit()
    puntos = await wsfe.fe_param_get_ptos_venta()
    if caso in {"sin_punto", "consulta", "bloqueado", "ambigua"}:
        if caso == "bloqueado":
            puntos[0].bloqueado = "S"
        lista = AsyncMock(
            return_value=(
                [] if caso == "sin_punto" else puntos * (2 if caso == "ambigua" else 1)
            )
        )
        if caso == "consulta":
            lista.side_effect = TimeoutError()
        monkeypatch.setattr(wsfe, "fe_param_get_ptos_venta", lista)
    plan = await servicio.preparar_remanente(*params)
    assert plan.bloqueo and not plan.confirmacion_fecha_fiscal
    assert not plan.mensaje_confirmacion_fecha_fiscal
    assert plan.comprobantes == previo.comprobantes
    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, ids[3:], previo.confirmacion_fecha_fiscal)
    assert error.value.status_code == 409
    assert (await db_session.get(Grupo, ids[3])).estado == "fallido"
    assert len(wsfe.enviados) == 3


async def test_worker_vuelve_a_consultar_el_punto_antes_de_numerar(
    db_session, monkeypatch
):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    plan = await servicio.preparar_remanente(*params)
    await encolar(db_session, params, ids[3:], plan.confirmacion_fecha_fiscal)
    puntos = await wsfe.fe_param_get_ptos_venta()
    puntos[0].emision_tipo = "Otro sistema"
    consulta = AsyncMock(return_value=puntos)
    monkeypatch.setattr(wsfe, "fe_param_get_ptos_venta", consulta)
    enviar = AsyncMock(side_effect=AssertionError("No debe enviarse"))
    monkeypatch.setattr(wsfe, "fe_cae_solicitar", enviar, raising=False)
    monkeypatch.setattr(wsfe, "fe_cae_solicitar_lote", enviar)
    await servicio.lotes.procesar_lote(*params[:2], reanudar=True)
    consulta.assert_awaited()
    enviar.assert_not_awaited()
    grupo = await db_session.get(Grupo, ids[3])
    assert grupo.numero_asignado is None and grupo.cae is None
    assert len(wsfe.enviados) == 3


async def test_sin_evento_no_se_admite_la_excepcion(db_session, monkeypatch):
    _, params, ids, servicio = await cerrar(db_session, monkeypatch)
    plan = await servicio.preparar_remanente(*params)
    await encolar(db_session, params, ids[3:], plan.confirmacion_fecha_fiscal)
    evento = await db_session.scalar(
        select(Evento).where(Evento.accion == "remanente_encolado")
    )
    op = evento.metadata_json["operacion_id"]
    await db_session.delete(evento)
    await db_session.commit()
    with pytest.raises(ElegibilidadReceError):
        await ElegibilidadReceService(db_session).sistemas_remanente_encolado(
            op, *params[:2]
        )


async def test_excluye_rechazo_anterior_aunque_ahora_figure_sin_enviar(
    db_session, monkeypatch
):
    _, params, ids, servicio = await cerrar(db_session, monkeypatch)
    grafo = await servicio._grafo(params[0], params[1], params[3], para_remanente=True)
    assert grafo.sin_enviar == {ids[3]}
    grafo.con_envio_anterior.add(ids[3])
    monkeypatch.setattr(servicio, "_grafo", AsyncMock(return_value=grafo))
    with pytest.raises(LoteComprobanteConflictoError, match="No quedan comprobantes"):
        await servicio.preparar_remanente(*params)


async def test_sin_opciones_confirmadas_no_pasa_al_worker(db_session, monkeypatch):
    wsfe, params, _ = await preparar(db_session, monkeypatch)
    servicio = ReconciliacionLoteService(db_session)
    wsfe.habilitado_c = True
    await servicio.verificar(*params)
    plan = await servicio.preparar_remanente(*params)
    assert "concepto" in plan.bloqueo
    assert not plan.confirmacion_fecha_fiscal


async def test_remanente_con_coincidencia_reserva_solo_tras_aceptar(
    db_session, monkeypatch
):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    token = (await servicio.preparar_remanente(*params)).confirmacion_fecha_fiscal
    grupo = await db_session.get(Grupo, ids[3])
    request = EmitirComprobanteRequest.model_validate(grupo.payload_json)
    anterior = await _persistir_comprobante_autorizado(
        db_session,
        await db_session.get(Empresa, params[1]),
        await db_session.get(PuntoVenta, request.punto_venta_id),
        tipo_comprobante=grupo.tipo_comprobante,
        numero=701,
        fecha_emision=request.fecha_emision,
        cae="00000000000701",
        cae_vencimiento=request.fecha_emision + timedelta(days=9),
        total=grupo.total_estimado,
    )
    comprobante = await db_session.get(Comprobante, anterior)
    comprobante.receptor_numero_documento = request.numero_documento
    comprobante.receptor_tipo_documento = request.tipo_documento
    db_session.add(
        ComprobanteItem(
            comprobante_id=anterior,
            **request.items[0].model_dump(),
            subtotal=Decimal("1000.00"),
        )
    )
    await db_session.commit()

    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, ids[3:], token)
    assert error.value.status_code == 409
    assert error.value.detail["categoria_error"] == "duplicado_logico_lote"
    aceptacion = error.value.detail["aceptacion_id"]
    await db_session.refresh(grupo)
    assert grupo.duplicados_reserva_operacion_id is None
    assert grupo.numero_asignado is None
    assert not await db_session.scalar(
        select(Evento.id).where(Evento.accion == "remanente_encolado")
    )
    respuesta = await encolar(db_session, params, ids[3:], token, aceptacion=aceptacion)
    assert respuesta.lote.estado == "en_cola"
    await db_session.refresh(grupo)
    assert grupo.duplicados_reserva_operacion_id is not None
    assert list(wsfe.enviados) == [1, 2, 3]


@pytest.mark.parametrize("confirmado", [False, True], ids=["antes", "despues"])
async def test_corte_al_guardar_reserva_y_cola(db_session, monkeypatch, confirmado):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    token = (await servicio.preparar_remanente(*params)).confirmacion_fecha_fiscal
    commit = db_session.commit

    async def cortar():
        if any(
            isinstance(e, Evento) and e.accion == "reintento_encolado"
            for e in db_session.new
        ):
            await db_session.flush()
            assert await db_session.scalar(
                select(Grupo.duplicados_reserva_operacion_id).where(Grupo.id == ids[3])
            )
            if confirmado:
                await commit()
            raise SQLAlchemyTimeoutError("Corte al publicar la cola")
        await commit()

    with monkeypatch.context() as corte:
        corte.setattr(db_session, "commit", cortar)
        with pytest.raises(HTTPException if confirmado else SQLAlchemyTimeoutError):
            await encolar(db_session, params, ids[3:], token)

    db_session.expire_all()
    grupo = await db_session.get(Grupo, ids[3])
    operacion = (
        await db_session.scalars(
            select(Operacion).where(
                Operacion.tipo_operacion == "reintentar_fallidos_lote"
            )
        )
    ).one()
    assert grupo.numero_asignado is None and grupo.cae is None
    if confirmado:
        assert grupo.estado == "validado"
        assert grupo.duplicados_reserva_operacion_id == operacion.id
        assert operacion.response_json["lote"]["estado"] == "en_cola"
    else:
        assert grupo.estado == "fallido"
        assert grupo.duplicados_reserva_operacion_id is None
        assert operacion.estado == "interrumpida_pre_arca"
        assert not await db_session.scalar(
            select(Evento.id).where(Evento.accion == "remanente_encolado")
        )
        plan = await servicio.preparar_remanente(*params)
        assert plan.confirmacion_fecha_fiscal == token
    assert (await encolar(db_session, params, ids[3:], token)).lote.estado == "en_cola"
    assert (
        await db_session.scalars(
            select(Evento).where(Evento.accion == "remanente_encolado")
        )
    ).one().metadata_json["grupo_ids"] == ids[3:]
    assert list(wsfe.enviados) == [1, 2, 3]


async def test_recontrol_antes_de_encolar_si_desaparece_el_cierre(
    db_session, monkeypatch
):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    plan = await servicio.preparar_remanente(*params)
    clase = type(servicio.lotes)
    original = clase.encolar_reintento

    async def quitar_cierre(self, **kwargs):
        await db_session.execute(
            delete(Evento).where(Evento.accion == "verificacion_lote_cerrada")
        )
        await db_session.commit()
        return await original(self, **kwargs)

    monkeypatch.setattr(clase, "encolar_reintento", quitar_cierre)
    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, [ids[3]], plan.confirmacion_fecha_fiscal)
    assert error.value.status_code == 409
    assert (await db_session.get(Grupo, ids[3])).estado == "fallido"
    assert (
        await db_session.scalar(
            select(Evento.id).where(Evento.accion == "remanente_encolado")
        )
        is None
    )
    assert len(wsfe.enviados) == 3


async def test_bloquea_si_cambia_la_seleccion_o_la_fecha(db_session, monkeypatch):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    plan = await servicio.preparar_remanente(*params)
    token = plan.confirmacion_fecha_fiscal
    d = ids[3]
    for seleccion, confirmacion, clave, fondo in [
        ([], token, "a", True),
        ([d, d], token, "a", True),
        ([d], None, "a", True),
        ([d], token, None, True),
        ([d], token, "a", False),
        ([d], token + "otro", "prueba-seleccion-01", True),
        ([ids[0], d], token, "prueba-seleccion-02", True),
    ]:
        with pytest.raises(HTTPException) as error:
            await encolar(
                db_session, params, seleccion, confirmacion, clave, background=fondo
            )
        assert error.value.status_code in (400, 409)
    monkeypatch.setattr(
        plazo_emision,
        "hoy_argentino",
        lambda: plan.comprobantes[0].fecha_emision + timedelta(days=12),
    )
    vencido = await servicio.preparar_remanente(*params)
    assert vencido.bloqueo and not vencido.confirmacion_fecha_fiscal
    assert vencido.comprobantes == plan.comprobantes
    with pytest.raises(HTTPException) as error:
        await encolar(db_session, params, [d], token)
    assert error.value.status_code == 409
    assert wsfe.consultas == [2, 3]


@pytest.mark.parametrize(
    "caso", ["frontera", "cierre", "contenido", "permiso", "empresa"]
)
async def test_exige_prueba_vigente_y_acceso(db_session, monkeypatch, caso):
    wsfe, params, ids, servicio = await cerrar(db_session, monkeypatch)
    if caso in {"frontera", "cierre"}:
        accion = (
            "frontera_envio_lote" if caso == "frontera" else "verificacion_lote_cerrada"
        )
        await db_session.execute(delete(Evento).where(Evento.accion == accion))
    elif caso == "contenido":
        g = await db_session.get(Grupo, ids[3])
        g.payload_json = {**g.payload_json, "razon_social": "Otro receptor"}
    elif caso == "permiso":
        (await db_session.get(Usuario, params[2])).activo = False
    else:
        params = (params[0], params[1] + 1, *params[2:])
    await db_session.commit()
    with pytest.raises(
        PermissionError if caso == "permiso" else LoteComprobanteConflictoError
    ):
        await servicio.preparar_remanente(*params)
    assert wsfe.consultas == [2, 3]
