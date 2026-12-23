"""Alcance, fecha y datos que identifican una jurisdicción en el PDF."""

from datetime import date
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.leyendas_consumidor import (
    LEYENDA_CABA,
    LEYENDA_PBA,
    jurisdiccion_domicilio,
    leyendas_consumidor,
    resolver_jurisdicciones,
)
from app.schemas.comprobante import EmitirComprobanteRequest
from app.services.facturacion_service import FacturacionService
from tests.test_evidencia_fiscal import _request

FECHA = date(2026, 11, 21)
AMBAS = resolver_jurisdicciones("CABA", "Calle 123, La Plata, Buenos Aires")


@pytest.mark.parametrize("tipo", [6, 7, 8, 11, 12, 13])
@pytest.mark.parametrize("condicion", ["CF", "Consumidor Final", "consumidor_final"])
def test_facturas_y_notas_a_consumidor_final(tipo, condicion):
    assert leyendas_consumidor(tipo, condicion, FECHA, AMBAS) == (
        LEYENDA_CABA,
        LEYENDA_PBA,
    )


@pytest.mark.parametrize(
    "tipo,condicion",
    [
        (1, "CF"),
        (2, "CF"),
        (3, "CF"),
        (19, "CF"),
        (6, "Exento"),
        (11, "RI"),
        (13, "Monotributo"),
        (6, None),
        (6, "sin datos"),
    ],
)
def test_no_inferir_consumo_por_letra_o_por_omision(tipo, condicion):
    assert not leyendas_consumidor(tipo, condicion, FECHA, AMBAS)


@pytest.mark.parametrize(
    "fecha,esperadas",
    [
        (date(2012, 7, 30), ()),
        (date(2012, 7, 31), (LEYENDA_CABA,)),
        (date(2026, 11, 20), (LEYENDA_CABA,)),
        (FECHA, (LEYENDA_CABA, LEYENDA_PBA)),
    ],
)
def test_vigencia_segun_fecha_del_documento(fecha, esperadas):
    assert leyendas_consumidor(6, "CF", fecha, AMBAS) == esperadas


@pytest.mark.parametrize(
    "domicilio,zona",
    [
        ("Calle 5, Ciudad Autónoma de Buenos Aires", "CABA"),
        ("LOCAL - CENTRO - CIUDAD AUTONOMA BUENOS AIRES", "CABA"),
        ("Calle 5, Capital Federal, Argentina", "CABA"),
        ("Calle 5 C.A.B.A.", "CABA"),
        ("Calle 5, La Plata, Bs. As.", "PBA"),
        ("Calle 5 - MORÓN - BUENOS AIRES", "PBA"),
        ("Calle 5 (PBA)", "PBA"),
        ("Calle 5, La Plata (Buenos Aires)", "PBA"),
        ("Calle 5 (Ciudad Autónoma de Buenos Aires)", "CABA"),
        ("Calle 5, Prov. de Buenos Aires", "PBA"),
        ("Buenos Aires 102, Córdoba", "otra"),
        ("Buenos Aires 102", None),
        ("Av. Provincia de Buenos Aires 123, La Plata", None),
        ("Cabal 123", None),
        ("1900", None),
        (None, None),
    ],
)
def test_domicilio_explicito(domicilio, zona):
    assert jurisdiccion_domicilio(domicilio) == zona


@pytest.mark.parametrize(
    "empresa,punto,receptor,cliente,destino,esperadas",
    [
        ("Santa Fe", None, "Calle 1, PBA", None, None, (LEYENDA_PBA,)),
        ("Santa Fe", None, "Calle 1", "CABA", None, (LEYENDA_CABA,)),
        ("Santa Fe", None, None, None, "Buenos Aires", (LEYENDA_PBA,)),
        ("CABA", "Calle 2", "CABA", None, "CABA", (LEYENDA_CABA,)),
        ("PBA", "Calle 2, Córdoba", None, None, None, ()),
        ("PBA", "Calle 2, CABA", "PBA", None, "PBA", (LEYENDA_CABA, LEYENDA_PBA)),
        (None, None, "Calle 1, Santa Fe", "PBA", None, ()),
        (None, None, None, None, None, ()),
    ],
)
def test_alcance_amplio_sin_duplicados(
    empresa, punto, receptor, cliente, destino, esperadas
):
    zonas = resolver_jurisdicciones(
        empresa,
        receptor,
        domicilio_punto=punto,
        provincia_cliente=cliente,
        provincia_destino=destino,
    )
    assert leyendas_consumidor(11, "CF", FECHA, zonas) == esperadas


def test_destino_opcional_respeta_payload_previo_y_no_acepta_contexto_interno():
    previo = _request().model_dump(mode="json")
    assert "provincia_destino" not in previo
    validar = EmitirComprobanteRequest.model_validate
    assert (
        validar(dict(previo, provincia_destino=None)).model_dump(mode="json") == previo
    )
    nuevo = validar(dict(previo, provincia_destino="CABA"))
    assert nuevo.model_dump(mode="json") == dict(previo, provincia_destino="CABA")
    with pytest.raises(ValidationError):
        validar(dict(previo, provincia_destino="Calle 123"))
    with pytest.raises(ValidationError):
        validar(dict(previo, _jurisdicciones_original=AMBAS.model_dump()))


@pytest.mark.parametrize(
    "tipo,numero", [("DNI", "1234"), ("DNI", "???"), ("CUIT", "00123456"), ("CI", "0")]
)
def test_no_se_hereda_provincia_de_otro_documento(tipo, numero):
    cliente = SimpleNamespace(
        tipo_documento=tipo, numero_documento=numero, provincia="CABA"
    )
    assert (
        FacturacionService._provincia_cliente_coincidente(_request(), cliente) is None
    )
