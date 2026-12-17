"""Reglas de presentación de orientación al consumidor, sin consultas fiscales."""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.condicion_iva_receptor import normalizar_condicion_iva_receptor
from app.core.provincias import normalizar_provincia_argentina

Jurisdiccion = Literal["CABA", "PBA", "otra"]
LEYENDA_CABA = (
    "147 – Teléfono Gratuito CABA, Área de Defensa y Protección al Consumidor"
)
LEYENDA_PBA = "Orientación al Consumidor Provincia de Buenos Aires – Línea 148"


class JurisdiccionesPDF(BaseModel):
    """Datos mínimos para conservar la decisión sin guardar domicilios adicionales."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    emision: Jurisdiccion | None
    receptor: Jurisdiccion | None
    destino: Jurisdiccion | None


def jurisdiccion_provincia(valor: str | None) -> Jurisdiccion | None:
    if not isinstance(valor, str):
        return None
    clave = " ".join(valor.upper().replace(".", "").split())
    if clave in {
        "CIUDAD AUTÓNOMA BUENOS AIRES",
        "CIUDAD AUTONOMA BUENOS AIRES",
        "CIUDAD DE BUENOS AIRES",
        "C A B A",
    }:
        return "CABA"
    if clave in {
        "PBA",
        "P B A",
        "BS AS",
        "BSAS",
        "PROVINCIA DE BUENOS AIRES",
        "PROV DE BUENOS AIRES",
        "PROV DE BS AS",
        "PROVINCIA DE BS AS",
    }:
        return "PBA"
    provincia = normalizar_provincia_argentina(clave)
    if provincia == "Buenos Aires":
        return "PBA"
    if provincia == "CABA":
        return "CABA"
    return "otra" if provincia else None


def jurisdiccion_domicilio(domicilio: str | None) -> Jurisdiccion | None:
    """Sólo una provincia explícita al final, nunca una coincidencia de calle."""
    if not isinstance(domicilio, str):
        return None
    partes = re.split(r"[,;\n]|\s+[-–—]\s+", domicilio.strip(" ,;\r\n"))
    if len(partes) > 1 and partes[-1].strip().upper() == "ARGENTINA":
        partes.pop()
    final = partes[-1].strip()
    parentesis = re.search(r"\(([^()]*)\)$", final)
    provincia = jurisdiccion_provincia(parentesis[1] if parentesis else final)
    if provincia:
        return provincia
    # Las siglas identifican la jurisdicción incluso sin coma o guion.
    sigla = re.search(r"(?:^|\s)((?:C\.?A\.?B\.?A|P\.?B\.?A)\.?)$", final, re.I)
    return jurisdiccion_provincia(sigla[1]) if sigla else None


def resolver_jurisdicciones(
    provincia_emisor: str | None,
    domicilio_receptor: str | None,
    *,
    domicilio_punto: str | None = None,
    provincia_cliente: str | None = None,
    provincia_destino: str | None = None,
    original: JurisdiccionesPDF | None = None,
) -> JurisdiccionesPDF:
    return JurisdiccionesPDF(
        emision=jurisdiccion_domicilio(domicilio_punto)
        or jurisdiccion_provincia(provincia_emisor),
        receptor=jurisdiccion_domicilio(domicilio_receptor)
        or (original.receptor if original else None)
        or jurisdiccion_provincia(provincia_cliente),
        destino=jurisdiccion_provincia(provincia_destino)
        or (original.destino if original else None),
    )


def leyendas_consumidor(
    tipo: int, condicion: str | None, fecha: date, zonas: JurisdiccionesPDF
) -> tuple[str, ...]:
    """Una sola vez por jurisdicción, en orden estable, también en NC y ND."""
    if tipo not in {6, 7, 8, 11, 12, 13} or not isinstance(condicion, str):
        return ()
    if normalizar_condicion_iva_receptor(condicion) != "CF":
        return ()
    presentes = {zonas.emision, zonas.receptor, zonas.destino}
    leyendas = []
    if "CABA" in presentes and fecha >= date(2012, 7, 31):
        leyendas.append(LEYENDA_CABA)
    if "PBA" in presentes and fecha >= date(2026, 11, 21):
        leyendas.append(LEYENDA_PBA)
    return tuple(leyendas)
