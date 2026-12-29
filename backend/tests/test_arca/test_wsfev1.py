"""Tests del cliente WSFEv1."""

from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.arca.exceptions import (
    ArcaErrorGlobalEstructurado,
    ArcaServiceError,
    ArcaValidationError,
    clasificar_error_global_fecae,
)
from app.arca.models import ComprobanteRequest, IvaItem, TicketAcceso, TributoItem
from app.arca.wsfev1 import WSFEv1Client


@pytest.fixture(autouse=True)
def _dia_solicitud_wsfe(monkeypatch):
    monkeypatch.setattr(
        "app.arca.plazo_emision.hoy_argentino", lambda: date(2026, 6, 1)
    )


def _crear_cliente_wsfe(service) -> WSFEv1Client:
    """Crea un cliente WSFE sin instanciar transporte SOAP real."""
    client = object.__new__(WSFEv1Client)
    client.ticket = TicketAcceso(
        token="token",
        sign="sign",
        expiracion=datetime(2026, 6, 1, tzinfo=timezone.utc),
    )
    client.cuit = "20123456789"
    client.client = SimpleNamespace(service=service)
    return client


def _comprobante(
    numero: int = 1,
    punto_venta: int = 1,
    tipo: int = 6,
    concepto: int = 1,
    fecha_cbte: str = "20260601",
    **extra,
):
    """Construye un request ARCA mínimo para pruebas."""
    extra.setdefault("condicion_iva_receptor_id", 5)
    return ComprobanteRequest(
        punto_venta=punto_venta,
        tipo_cbte=tipo,
        concepto=concepto,
        tipo_doc=99,
        nro_doc=0,
        cbte_desde=numero,
        cbte_hasta=numero,
        fecha_cbte=fecha_cbte,
        imp_total=1000,
        imp_tot_conc=0,
        imp_neto=1000,
        imp_op_ex=0,
        imp_iva=0,
        imp_trib=0,
        moneda_id="PES",
        moneda_cotiz=1,
        **extra,
    )


def _respuesta_fecae(auth, request, **campos):
    """Completa dobles históricos con los campos obligatorios del contrato SOAP."""
    response = SimpleNamespace(**campos)
    detalles_raw = getattr(
        getattr(response, "FeDetResp", None), "FECAEDetResponse", None
    )
    detalles = WSFEv1Client._normalizar_lista(detalles_raw)
    solicitudes = request["FeDetReq"]["FECAEDetRequest"]
    resultados = {getattr(detalle, "Resultado", None) for detalle in detalles}
    if "FeCabResp" not in campos:
        response.FeCabResp = SimpleNamespace(
            Cuit=int(auth["Cuit"]),
            **request["FeCabReq"],
            Resultado=next(iter(resultados)) if len(resultados) == 1 else "P",
        )
    por_rango = {(r["CbteDesde"], r["CbteHasta"]): r for r in solicitudes}
    for detalle in detalles:
        rango = (
            getattr(detalle, "CbteDesde", None),
            getattr(detalle, "CbteHasta", None),
        )
        solicitud = por_rango.get(rango, solicitudes[0])
        for campo in ("Concepto", "DocTipo", "DocNro", "CbteFch"):
            if not hasattr(detalle, campo):
                setattr(detalle, campo, solicitud[campo])
    return response


@pytest.mark.parametrize("tipo,ids", [(1, [1, 6]), (6, [4, 5]), (11, [1, 4, 5, 6])])
def test_detalle_wsfe_incluye_condicion_iva_compatible(tipo, ids):
    client = _crear_cliente_wsfe(SimpleNamespace())
    for codigo in ids:
        request = _comprobante(tipo=tipo, condicion_iva_receptor_id=codigo)
        assert client._build_fe_det_request(request)["CondicionIVAReceptorId"] == codigo


@pytest.mark.asyncio
@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize(
    "tipo,codigo", [(6, None), (6, 999), (6, 1), (1, 5), (11, None)]
)
async def test_solicitud_sin_condicion_iva_valida_no_llama_soap(batch, tipo, codigo):
    class Service:
        def FECAESolicitar(self, **kwargs):
            raise AssertionError("No debe enviarse un detalle inválido a ARCA")

    client = _crear_cliente_wsfe(Service())
    invalido = _comprobante(tipo=tipo, condicion_iva_receptor_id=codigo)
    with pytest.raises(ArcaValidationError, match="condición IVA"):
        if batch:
            valido = _comprobante(
                tipo=tipo, condicion_iva_receptor_id=1 if tipo == 1 else 5
            )
            await client.fe_cae_solicitar_lote([valido, invalido])
        else:
            await client.fe_cae_solicitar(invalido)


def test_comprobante_request_preserva_importes_decimal():
    """Debe conservar Decimal en los modelos internos que llegan a WSFE."""
    comprobante = ComprobanteRequest(
        punto_venta=1,
        tipo_cbte=6,
        concepto=1,
        tipo_doc=99,
        nro_doc=0,
        cbte_desde=1,
        cbte_hasta=1,
        fecha_cbte="20260601",
        imp_total=Decimal("2.675"),
        imp_tot_conc=Decimal("1.005"),
        imp_neto=Decimal("2.675"),
        imp_op_ex=Decimal("1.005"),
        imp_iva=Decimal("1.005"),
        imp_trib=Decimal("2.675"),
        moneda_id="PES",
        moneda_cotiz=Decimal("1.2345"),
        iva=[IvaItem(id=5, base_imp=Decimal("2.675"), importe=Decimal("1.005"))],
        tributos=[
            TributoItem(
                id=99,
                descripcion="Prueba",
                base_imp=Decimal("2.675"),
                alic=Decimal("1.5"),
                importe=Decimal("1.005"),
            )
        ],
    )

    assert comprobante.imp_total == Decimal("2.675")
    assert comprobante.imp_tot_conc == Decimal("1.005")
    assert comprobante.imp_neto == Decimal("2.675")
    assert comprobante.imp_op_ex == Decimal("1.005")
    assert comprobante.imp_iva == Decimal("1.005")
    assert comprobante.imp_trib == Decimal("2.675")
    assert comprobante.moneda_cotiz == Decimal("1.2345")
    assert comprobante.iva[0].base_imp == Decimal("2.675")
    assert comprobante.iva[0].importe == Decimal("1.005")
    assert comprobante.tributos[0].base_imp == Decimal("2.675")
    assert comprobante.tributos[0].alic == Decimal("1.5")
    assert comprobante.tributos[0].importe == Decimal("1.005")


def test_comprobante_request_rechaza_fecha_calendario_invalida():
    """No debe aceptar CbteFch con día o mes imposible."""
    with pytest.raises(ValueError):
        _comprobante(fecha_cbte="20260231")


def test_comprobante_request_exige_fechas_servicio_para_servicios():
    """Los conceptos de servicio requieren período y vencimiento."""
    with pytest.raises(ValueError, match="fechas de servicio"):
        _comprobante(concepto=2)


def test_comprobante_request_normaliza_fechas_servicio_argentinas():
    """Debe convertir fechas argentinas a YYYYMMDD antes de WSFE."""
    comprobante = _comprobante(
        concepto=2,
        fecha_serv_desde="01/06/2026",
        fecha_serv_hasta="30/06/2026",
        fecha_vto_pago="10/07/2026",
    )

    assert comprobante.fecha_serv_desde == "20260601"
    assert comprobante.fecha_serv_hasta == "20260630"
    assert comprobante.fecha_vto_pago == "20260710"


@pytest.mark.asyncio
async def test_fe_comp_consultar_acepta_cbte_nro_sin_cbte_desde():
    """FECompConsultar no debe evaluar un fallback ausente si existe CbteNro."""

    class FakeService:
        """Servicio SOAP simulado con el número canónico de consulta."""

        def FECompConsultar(self, Auth, FeCompConsReq):
            """Devuelve un comprobante sin el atributo alternativo CbteDesde."""
            result = SimpleNamespace(
                PtoVta=1,
                CbteTipo=6,
                CbteNro=42,
                CuitEmisor="20123456789",
                CodAutorizacion="12345678901234",
                FchVto="20260610",
                CbteFch="20260601",
                FchProceso="20260601120000",
                ImpTotal=Decimal("1000.00"),
                ImpNeto=Decimal("1000.00"),
                ImpIVA=Decimal("0.00"),
                ImpOpEx=Decimal("0.00"),
                ImpTotConc=Decimal("0.00"),
                ImpTrib=Decimal("0.00"),
                MonId="PES",
                MonCotiz=Decimal("1.00"),
                DocTipo=99,
                DocNro=0,
                Resultado="A",
            )
            return SimpleNamespace(ResultGet=result, Errors=None)

    client = _crear_cliente_wsfe(FakeService())

    resultado = await client.fe_comp_consultar(1, 6, 42)

    assert resultado.numero == 42


@pytest.mark.asyncio
async def test_fe_comp_tot_x_request_parsea_reg_x_req():
    """FECompTotXRequest devuelve el máximo RegXReq informado por ARCA."""

    class FakeService:
        """Servicio SOAP simulado."""

        def FECompTotXRequest(self, Auth):
            """Devuelve un máximo de registros simulado."""
            return SimpleNamespace(RegXReq=250)

    client = _crear_cliente_wsfe(FakeService())

    assert await client.fe_comp_tot_x_request() == 250


@pytest.mark.asyncio
async def test_fe_cae_solicitar_rechaza_resultado_parcial():
    """La variante individual nunca retorna un resultado parcial."""

    class FakeService:
        """Servicio SOAP simulado con resultado parcial sin CAE utilizable."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle parcial para el comprobante solicitado."""
            detalle = SimpleNamespace(
                CAE=None,
                CAEFchVto=None,
                CbteDesde=1,
                CbteHasta=1,
                Resultado="P",
            )
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle]),
                Errors=None,
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="resultado parcial P"):
        await client.fe_cae_solicitar(_comprobante())


@pytest.mark.asyncio
async def test_fe_cae_solicitar_conserva_rechazo_explicito():
    """La variante individual devuelve un R completo como rechazo verificable."""

    class FakeService:
        """Servicio SOAP simulado con rechazo definitivo."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle rechazado para el comprobante solicitado."""
            detalle = SimpleNamespace(
                CAE=None,
                CAEFchVto=None,
                CbteDesde=1,
                CbteHasta=1,
                Resultado="R",
            )
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle]),
                Errors=None,
            )

    client = _crear_cliente_wsfe(FakeService())

    resultado = await client.fe_cae_solicitar(_comprobante())

    assert resultado.is_rechazado is True
    assert resultado.cae is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cae", "vencimiento", "mensaje"),
    [
        (None, "20260610", "CAE válido de 14 dígitos"),
        ("1234567890123", "20260610", "CAE válido de 14 dígitos"),
        ("1234567890123X", "20260610", "CAE válido de 14 dígitos"),
        ("12345678901234", None, "vencimiento de CAE válido"),
        ("12345678901234", "20260231", "vencimiento de CAE inválido"),
    ],
)
async def test_fe_cae_solicitar_rechaza_aprobacion_sin_cae_utilizable(
    cae,
    vencimiento,
    mensaje,
):
    """Una aprobación exige CAE de 14 dígitos y vencimiento calendario válido."""

    class FakeService:
        """Servicio SOAP simulado con una aprobación incompleta."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve los campos de autorización indicados por el caso."""
            detalle = SimpleNamespace(
                CAE=cae,
                CAEFchVto=vencimiento,
                CbteDesde=1,
                CbteHasta=1,
                Resultado="A",
            )
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle]),
                Errors=None,
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match=mensaje):
        await client.fe_cae_solicitar(_comprobante())


@pytest.mark.asyncio
async def test_fe_cae_solicitar_rechaza_errores_globales_aun_con_detalle_aprobado():
    """Un error global impide confiar en un detalle que aparenta aprobación."""

    class FakeService:
        """Servicio SOAP simulado con detalle y error global simultáneos."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve una combinación globalmente inconsistente."""
            detalle = SimpleNamespace(
                CAE="12345678901234",
                CAEFchVto="20260610",
                CbteDesde=1,
                CbteHasta=1,
                Resultado="A",
            )
            error = SimpleNamespace(Code=1000, Msg="Respuesta global inconsistente")
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle]),
                Errors=SimpleNamespace(Err=[error]),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="errores globales"):
        await client.fe_cae_solicitar(_comprobante())


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_envia_cant_reg_y_detalles():
    """FECAESolicitar por lote informa CantReg y un detalle por comprobante."""

    class FakeService:
        """Servicio SOAP simulado que captura el request."""

        def __init__(self) -> None:
            """Inicializa el registro de llamadas."""
            self.request = None

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Captura el request y devuelve dos CAE simulados."""
            self.request = FeCAEReq
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE="12345678901232",
                    CAEFchVto="20260610",
                    CbteDesde=2,
                    CbteHasta=2,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    service = FakeService()
    client = _crear_cliente_wsfe(service)

    resultados = await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])

    assert service.request["FeCabReq"]["CantReg"] == 2
    assert service.request["FeCabReq"]["PtoVta"] == 1
    assert service.request["FeCabReq"]["CbteTipo"] == 6
    detalles_request = service.request["FeDetReq"]["FECAEDetRequest"]
    assert [detalle["CbteDesde"] for detalle in detalles_request] == [1, 2]
    assert [resultado.cae for resultado in resultados] == [
        "12345678901231",
        "12345678901232",
    ]


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_cuantiza_importes_decimales():
    """Debe cuantizar importes fiscales con Decimal antes del request ARCA."""

    class FakeService:
        """Servicio SOAP simulado que captura importes del request."""

        def __init__(self) -> None:
            """Inicializa el registro de llamadas."""
            self.detalle = None

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Captura el detalle y devuelve un CAE simulado."""
            self.detalle = FeCAEReq["FeDetReq"]["FECAEDetRequest"][0]
            detalle = SimpleNamespace(
                CAE="12345678901231",
                CAEFchVto="20260610",
                CbteDesde=1,
                CbteHasta=1,
                Resultado="A",
            )
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle])
            )

    service = FakeService()
    client = _crear_cliente_wsfe(service)
    comprobante = _comprobante()
    comprobante.imp_total = Decimal("2.675")
    comprobante.imp_tot_conc = Decimal("1.005")
    comprobante.imp_neto = Decimal("2.675")
    comprobante.imp_op_ex = Decimal("1.005")
    comprobante.imp_iva = Decimal("1.005")
    comprobante.imp_trib = Decimal("2.675")
    comprobante.iva = [
        IvaItem(id=5, base_imp=Decimal("2.675"), importe=Decimal("1.005"))
    ]
    comprobante.tributos = [
        TributoItem(
            id=99,
            descripcion="Prueba",
            base_imp=Decimal("2.675"),
            alic=Decimal("1.5"),
            importe=Decimal("1.005"),
        )
    ]

    await client.fe_cae_solicitar_lote([comprobante])

    assert service.detalle["ImpTotal"] == Decimal("2.68")
    assert service.detalle["ImpTotConc"] == Decimal("1.01")
    assert service.detalle["ImpNeto"] == Decimal("2.68")
    assert service.detalle["ImpOpEx"] == Decimal("1.01")
    assert service.detalle["ImpIVA"] == Decimal("1.01")
    assert service.detalle["ImpTrib"] == Decimal("2.68")
    assert service.detalle["Iva"]["AlicIva"][0]["BaseImp"] == Decimal("2.68")
    assert service.detalle["Iva"]["AlicIva"][0]["Importe"] == Decimal("1.01")
    assert service.detalle["Tributos"]["Tributo"][0]["BaseImp"] == Decimal("2.68")
    assert service.detalle["Tributos"]["Tributo"][0]["Importe"] == Decimal("1.01")


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_ordena_detalles_por_numero():
    """Debe asociar respuestas batch por CbteDesde, no por posición."""

    class FakeService:
        """Servicio SOAP simulado que devuelve detalles fuera de orden."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve CAE en orden inverso al solicitado."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901232",
                    CAEFchVto="20260610",
                    CbteDesde=2,
                    CbteHasta=2,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    resultados = await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])

    assert [resultado.numero_comprobante for resultado in resultados] == [1, 2]
    assert [resultado.cae for resultado in resultados] == [
        "12345678901231",
        "12345678901232",
    ]


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_numeros_no_solicitados():
    """Debe rechazar detalles ARCA que no coinciden con los números pedidos."""

    class FakeService:
        """Servicio SOAP simulado con un CbteDesde inesperado."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle para un número no solicitado."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901232",
                    CAEFchVto="20260610",
                    CbteDesde=2,
                    CbteHasta=2,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE="12345678901233",
                    CAEFchVto="20260610",
                    CbteDesde=3,
                    CbteHasta=3,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="números distintos"):
        await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_detalle_sin_cbte_hasta():
    """Debe rechazar respuestas batch sin extremo final de rango fiscal."""

    class FakeService:
        """Servicio SOAP simulado sin CbteHasta en el detalle."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle incompleto."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="sin CbteHasta"):
        await client.fe_cae_solicitar_lote([_comprobante(1)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_cbte_hasta_distinto():
    """Debe rechazar CAE si ARCA responde un rango fiscal distinto."""

    class FakeService:
        """Servicio SOAP simulado con CbteHasta inesperado."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle con extremo final no solicitado."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=999,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="rangos distintos"):
        await client.fe_cae_solicitar_lote([_comprobante(1)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_punto_o_tipo_mixto():
    """Un request WSFE batch no puede mezclar punto de venta o tipo."""
    client = _crear_cliente_wsfe(SimpleNamespace())

    with pytest.raises(ArcaValidationError, match="mismo punto de venta y tipo"):
        await client.fe_cae_solicitar_lote(
            [_comprobante(1, punto_venta=1), _comprobante(2, punto_venta=2)]
        )


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_resultado_parcial():
    """Un detalle P vuelve no confiable la respuesta completa del lote."""

    class FakeService:
        """Servicio SOAP simulado con un detalle parcial."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve una aprobación y un resultado parcial."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE=None,
                    CAEFchVto=None,
                    CbteDesde=2,
                    CbteHasta=2,
                    Resultado="P",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="resultado parcial P"):
        await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_conserva_rechazo_explicito():
    """Un detalle R completo se conserva como rechazo verificable, no como éxito."""

    class FakeService:
        """Servicio SOAP simulado con una aprobación y un rechazo."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve resultados definitivos asociados a cada número."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE=None,
                    CAEFchVto=None,
                    CbteDesde=2,
                    CbteHasta=2,
                    Resultado="R",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    resultados = await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])

    assert resultados[0].is_aprobado is True
    assert resultados[1].is_rechazado is True
    assert resultados[1].cae is None


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_rango_duplicado():
    """Dos detalles para el mismo rango no pueden cubrir un lote de dos números."""

    class FakeService:
        """Servicio SOAP simulado con un rango repetido."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve dos veces el primer comprobante."""
            detalles = [
                SimpleNamespace(
                    CAE="12345678901231",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
                SimpleNamespace(
                    CAE="12345678901232",
                    CAEFchVto="20260610",
                    CbteDesde=1,
                    CbteHasta=1,
                    Resultado="A",
                ),
            ]
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=detalles)
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="rango.*duplicado"):
        await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_detalle_faltante():
    """La cardinalidad incompleta impide aceptar cualquier autorización del lote."""

    class FakeService:
        """Servicio SOAP simulado que omite el segundo detalle."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un solo detalle para dos comprobantes."""
            detalle = SimpleNamespace(
                CAE="12345678901231",
                CAEFchVto="20260610",
                CbteDesde=1,
                CbteHasta=1,
                Resultado="A",
            )
            return _respuesta_fecae(
                Auth, FeCAEReq, FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle])
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="cantidad de detalles distinta"):
        await client.fe_cae_solicitar_lote([_comprobante(1), _comprobante(2)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_lote_rechaza_error_global():
    """Un error global invalida todo el lote aunque los detalles parezcan válidos."""

    class FakeService:
        """Servicio SOAP simulado con un error global."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle aprobado junto con un error global."""
            detalle = SimpleNamespace(
                CAE="12345678901231",
                CAEFchVto="20260610",
                CbteDesde=1,
                CbteHasta=1,
                Resultado="A",
            )
            error = SimpleNamespace(Code=1000, Msg="Respuesta global inconsistente")
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeDetResp=SimpleNamespace(FECAEDetResponse=[detalle]),
                Errors=SimpleNamespace(Err=error),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaServiceError, match="errores globales"):
        await client.fe_cae_solicitar_lote([_comprobante(1)])


@pytest.mark.asyncio
async def test_fe_cae_solicitar_preserva_error_global_y_eventos_estructurados():
    """El adaptador conserva cabecera, error, evento y correlación sin coerción."""

    class FakeService:
        """Servicio SOAP con rechazo global excluyente coherente."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve el contrato global exacto sin detalle."""
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeCabResp=SimpleNamespace(
                    Cuit=20123456789,
                    PtoVta=1,
                    CbteTipo=6,
                    CantReg=1,
                    Resultado="R",
                ),
                Errors=SimpleNamespace(
                    Err=SimpleNamespace(Code=10005, Msg="mensaje crudo privado")
                ),
                Events=SimpleNamespace(
                    Evt=SimpleNamespace(Code=39, Msg="evento crudo privado")
                ),
            )

    client = _crear_cliente_wsfe(FakeService())
    comprobante = _comprobante(7)

    with pytest.raises(ArcaErrorGlobalEstructurado) as exc_info:
        await client.fe_cae_solicitar(comprobante)

    error = exc_info.value
    assert error.operacion == "FECAESolicitar"
    assert error.cabecera is not None
    assert error.cabecera.cuit == 20123456789
    assert error.cabecera.punto_venta == 1
    assert error.cabecera.tipo_comprobante == 6
    assert error.cabecera.cantidad == 1
    assert error.cabecera.resultado == "R"
    assert [(item.codigo, item.mensaje) for item in error.errores] == [
        (10005, "mensaje crudo privado")
    ]
    assert [(item.codigo, item.mensaje) for item in error.eventos] == [
        (39, "evento crudo privado")
    ]
    assert error.detalles_presentes is False
    assert error.senales_cae_presentes is False
    assert error.request_cuit == 20123456789
    assert error.request_punto_venta == 1
    assert error.request_tipo_comprobante == 6
    assert error.request_cantidad == 1
    assert error.request_rangos == ((7, 7),)
    assert clasificar_error_global_fecae(error) == "rechazo_global_excluyente"


@pytest.mark.asyncio
@pytest.mark.parametrize("codigo", [1005, "10005", 10005.0, True, 10006])
async def test_fe_cae_solicitar_no_clasifica_codigos_no_enteros_exactos(codigo):
    """Solo el entero exacto 10005 puede cerrar el rechazo global."""

    class FakeService:
        """Servicio SOAP con un código global no admisible."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve una variante adversarial del código."""
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeCabResp=SimpleNamespace(
                    Cuit=20123456789,
                    PtoVta=1,
                    CbteTipo=6,
                    CantReg=1,
                    Resultado="R",
                ),
                Errors=SimpleNamespace(
                    Err=SimpleNamespace(Code=codigo, Msg="incluye 10005 en texto")
                ),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaErrorGlobalEstructurado) as exc_info:
        await client.fe_cae_solicitar(_comprobante())

    assert exc_info.value.errores[0].codigo == codigo
    assert clasificar_error_global_fecae(exc_info.value) == "respuesta_incierta"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("Cuit", 20123456780),
        ("Cuit", "20123456789"),
        ("PtoVta", 2),
        ("PtoVta", "1"),
        ("CbteTipo", 11),
        ("CbteTipo", "6"),
        ("CantReg", 2),
        ("CantReg", "1"),
        ("Resultado", "A"),
        ("Resultado", "P"),
        ("Resultado", "r"),
    ],
)
async def test_fe_cae_solicitar_exige_cabecera_global_exacta(campo, valor):
    """Una cabecera ausente, discordante o coaccionable permanece incierta."""

    class FakeService:
        """Servicio SOAP con una única discordancia de cabecera."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve cabecera adversarial con 10005 exacto."""
            cabecera = {
                "Cuit": 20123456789,
                "PtoVta": 1,
                "CbteTipo": 6,
                "CantReg": 1,
                "Resultado": "R",
            }
            cabecera[campo] = valor
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeCabResp=SimpleNamespace(**cabecera),
                Errors=SimpleNamespace(
                    Err=SimpleNamespace(Code=10005, Msg="rechazo global")
                ),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaErrorGlobalEstructurado) as exc_info:
        await client.fe_cae_solicitar(_comprobante())

    assert clasificar_error_global_fecae(exc_info.value) == "respuesta_incierta"


@pytest.mark.asyncio
@pytest.mark.parametrize("errores", [[10005, 10005], [10005, 10006]])
async def test_fe_cae_solicitar_rechazo_global_exige_error_unico(errores):
    """Un 10005 duplicado o mezclado no constituye evidencia terminal."""

    class FakeService:
        """Servicio SOAP con múltiples errores globales."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve los códigos globales indicados."""
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeCabResp=SimpleNamespace(
                    Cuit=20123456789,
                    PtoVta=1,
                    CbteTipo=6,
                    CantReg=1,
                    Resultado="R",
                ),
                Errors=SimpleNamespace(
                    Err=[SimpleNamespace(Code=code, Msg="error") for code in errores]
                ),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaErrorGlobalEstructurado) as exc_info:
        await client.fe_cae_solicitar(_comprobante())

    assert clasificar_error_global_fecae(exc_info.value) == "respuesta_incierta"


@pytest.mark.asyncio
@pytest.mark.parametrize("cae", [None, "12345678901234"])
async def test_fe_cae_solicitar_no_clasifica_10005_con_detalle_o_cae(cae):
    """Cualquier detalle o señal de CAE vuelve contradictoria la respuesta."""

    class FakeService:
        """Servicio SOAP con respuesta global y detalle contradictorio."""

        def FECAESolicitar(self, Auth, FeCAEReq):
            """Devuelve un detalle junto con el error global."""
            detalle = SimpleNamespace(
                CbteDesde=1,
                CbteHasta=1,
                Resultado="R",
                CAE=cae,
            )
            return _respuesta_fecae(
                Auth,
                FeCAEReq,
                FeCabResp=SimpleNamespace(
                    Cuit=20123456789,
                    PtoVta=1,
                    CbteTipo=6,
                    CantReg=1,
                    Resultado="R",
                ),
                FeDetResp=SimpleNamespace(FECAEDetResponse=detalle),
                Errors=SimpleNamespace(
                    Err=SimpleNamespace(Code=10005, Msg="rechazo global")
                ),
            )

    client = _crear_cliente_wsfe(FakeService())

    with pytest.raises(ArcaErrorGlobalEstructurado) as exc_info:
        await client.fe_cae_solicitar(_comprobante())

    assert exc_info.value.detalles_presentes is True
    assert exc_info.value.senales_cae_presentes is (cae is not None)
    assert clasificar_error_global_fecae(exc_info.value) == "respuesta_incierta"
