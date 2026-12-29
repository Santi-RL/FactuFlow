"""Cortes de fecha junto al envío. Sin conexión ni autorizaciones reales."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select

from app.arca import plazo_emision
from app.arca.plazo_emision import FechaFueraDePlazo, validar_plazos
from app.core.config import settings
from app.models.comprobante import Comprobante
from app.models.elegibilidad_rece import PuntoVentaGuardaEmisionRece as Guarda
from app.models.idempotencia_fiscal import IntentoEmisionFiscal as Intento
from app.models.punto_venta import PuntoVenta
from app.services.facturacion_service import FacturacionService, FaseSolicitudArca
from tests.integration.test_reconciliacion_lote_postgresql import ArcaLote
from tests.test_arca.test_wsfev1 import _comprobante, _crear_cliente_wsfe
from tests.test_evidencia_fiscal import _request
from tests.test_facturacion_service import _crear_operacion_rece_sintetica


@pytest.mark.parametrize("concepto,dias", [(1, 5), (2, 10), (3, 10)])
def test_extremos_inclusivos_segun_dia_argentino(monkeypatch, concepto, dias):
    ahora = datetime(2027, 1, 1, 2, 59, 59, tzinfo=timezone.utc)

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return ahora.astimezone(tz)

    monkeypatch.setattr(plazo_emision, "datetime", Reloj)
    dia = date(2026, 12, 31)
    assert plazo_emision.hoy_argentino() == dia
    desde, hasta = dia - timedelta(days=dias), dia + timedelta(days=dias)
    validar_plazos([(desde, concepto), (hasta, concepto)])
    with pytest.raises(FechaFueraDePlazo):
        validar_plazos([(hasta + timedelta(days=1), concepto)])
    ahora += timedelta(seconds=1)
    assert plazo_emision.hoy_argentino() == date(2027, 1, 1)
    with pytest.raises(FechaFueraDePlazo):
        validar_plazos([(hasta, concepto), (desde, concepto)])
    validar_plazos([(hasta + timedelta(days=1), concepto)])


@pytest.mark.parametrize("batch", [False, True])
async def test_vence_mientras_espera_el_hilo_soap(monkeypatch, batch):
    dia = date(2026, 6, 6)
    monkeypatch.setattr(plazo_emision, "hoy_argentino", lambda: dia)
    enviar = Mock()
    wsfe = _crear_cliente_wsfe(SimpleNamespace(FECAESolicitar=enviar))

    async def ejecutar_despues_de_medianoche(func, *args, **kwargs):
        nonlocal dia
        dia += timedelta(days=1)
        return func(*args, **kwargs)

    monkeypatch.setattr("app.arca.wsfev1.run_soap_call", ejecutar_despues_de_medianoche)
    with pytest.raises(FechaFueraDePlazo, match="01/06/2026"):
        if batch:
            await wsfe.fe_cae_solicitar_lote(
                [
                    _comprobante(1, fecha_cbte="20260603"),
                    _comprobante(2, fecha_cbte="20260601"),
                ]
            )
        else:
            await wsfe.fe_cae_solicitar(_comprobante())
    enviar.assert_not_called()


@pytest.mark.parametrize("via", ["individual", "grupo", "bloque"])
@pytest.mark.parametrize("momento", ["reserva", "inicio", "respuesta", "vigente"])
async def test_cambio_de_dia_en_emision(
    db_session, test_empresa, monkeypatch, via, momento
):
    db = db_session
    dia = date(2026, 8, 14)
    monkeypatch.setattr(settings, "arca_env", "produccion")
    monkeypatch.setattr(plazo_emision, "hoy_argentino", lambda: dia)
    punto = PuntoVenta(
        numero=5,
        activo=True,
        es_webservice=True,
        empresa_id=test_empresa.id,
        revision_fiscal=1,
    )
    db.add(punto)
    await db.commit()
    solicitudes = [_request(test_empresa.id, punto.id)]
    if via == "bloque":
        primero = _request(test_empresa.id, punto.id, "Otro receptor")
        primero.numero_documento = "12345678"
        primero.fecha_emision = date(2026, 8, 12)
        solicitudes.insert(0, primero)
    if momento == "vigente":
        solicitudes[-1].fecha_emision = date(2026, 8, 10)
    fechas = [s.fecha_emision for s in solicitudes]
    operacion, contexto, metadata = await _crear_operacion_rece_sintetica(
        db,
        empresa=test_empresa,
        punto_venta=punto,
        requests=solicitudes,
        batch=via != "individual",
    )
    servicio = FacturacionService(db)
    wsfe = ArcaLote(test_empresa.cuit)
    monkeypatch.setattr(servicio, "_obtener_cliente_wsfe", AsyncMock(return_value=wsfe))
    monkeypatch.setattr(
        servicio,
        "_obtener_certificado_activo",
        AsyncMock(return_value=SimpleNamespace()),
    )
    fase = FaseSolicitudArca()
    if momento != "respuesta":
        frontera = (
            "_verificar_evidencia_durable"
            if momento == "reserva"
            else "_marcar_solicitud_arca_iniciada"
        )
        original = getattr(servicio, frontera)

        async def cruzar_medianoche(*args, **kwargs):
            nonlocal dia
            await original(*args, **kwargs)
            dia += timedelta(days=1)

        monkeypatch.setattr(servicio, frontera, cruzar_medianoche)

    autorizar = wsfe.fe_cae_solicitar_lote

    async def enviar(bloque):
        nonlocal dia
        if momento == "respuesta":
            dia += timedelta(days=1)
        return [(await autorizar([s]))[0] for s in bloque]

    async def enviar_uno(solicitud):
        return (await enviar([solicitud]))[0]

    wsfe.fe_cae_solicitar_lote = AsyncMock(side_effect=enviar)
    wsfe.fe_cae_solicitar = AsyncMock(side_effect=enviar_uno)
    if via == "bloque":
        respuestas = await servicio.emitir_comprobantes_lote(
            solicitudes, contextos=metadata, fase_solicitud_arca=fase
        )
    else:
        argumentos = (
            metadata[0]
            if metadata
            else {"operacion_id": operacion.id, "contexto_rece": contexto}
        )
        respuestas = [
            await servicio.emitir_comprobante(
                solicitudes[0], fase_solicitud_arca=fase, **argumentos
            )
        ]
    assert dia == date(2026, 8, 15)
    db.expire_all()
    guardas = list(await db.scalars(select(Guarda)))
    assert len(guardas) == 1
    guarda = guardas[0]
    intentos = list(
        await db.scalars(select(Intento).order_by(Intento.numero_planificado))
    )
    assert [i.fecha_emision for i in intentos] == fechas
    assert [i.numero_planificado for i in intentos] == list(range(1, len(fechas) + 1))
    assert [r.fecha for r in respuestas] == fechas
    assert all(i.evidencia_hash for i in intentos)
    if momento in {"respuesta", "vigente"}:
        assert all(r.exito for r in respuestas), respuestas
        assert guarda.fase == "cerrada_terminal"
        assert [s.fecha_cbte for s in wsfe.enviados.values()] == [
            f.strftime("%Y%m%d") for f in fechas
        ]
        assert len(list(await db.scalars(select(Comprobante)))) == len(fechas)
        return

    wsfe.fe_cae_solicitar.assert_not_awaited()
    wsfe.fe_cae_solicitar_lote.assert_not_awaited()
    assert await db.scalar(select(Comprobante.id)) is None
    iniciado = momento == "inicio"
    assert fase.iniciada is iniciado
    assert (guarda.arca_iniciada_en is not None) is iniciado
    assert guarda.fase == (
        "requiere_reconciliacion" if iniciado else "cerrada_pre_arca"
    )
    for intento, respuesta in zip(intentos, respuestas, strict=True):
        assert (intento.solicitud_arca_at is not None) is iniciado
        assert intento.estado == (
            "requiere_reconciliacion" if iniciado else "fallido_verificado"
        )
        assert intento.resultado_fiscal_at is None and intento.cae is None
        assert not respuesta.exito and respuesta.requiere_reconciliacion is iniciado
        assert respuesta.categoria_error == "fecha_emision_fuera_de_plazo"
        assert "09/08/2026" in respuesta.mensaje
