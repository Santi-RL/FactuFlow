"""Ventana vigente de emisión, sin sustituir la fecha fiscal confirmada."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone

from app.arca.exceptions import ArcaValidationError

_ZONA_ARGENTINA = timezone(timedelta(hours=-3), name="America/Argentina/Buenos_Aires")


def hoy_argentino() -> date:
    """Día de referencia de la solicitud, independiente de la zona del servidor."""
    return datetime.now(_ZONA_ARGENTINA).date()


class FechaFueraDePlazo(ArcaValidationError):
    """Control local que detiene el pedido antes del despacho."""

    def __init__(self, detalle: str):
        self.detalle = detalle
        super().__init__(detalle)


def validar_plazos(fechas: Iterable[tuple[date, int]]) -> None:
    """Una única referencia de día para todos los registros del pedido."""
    hoy = hoy_argentino()
    for fecha, concepto in fechas:
        dias = 10 if concepto in {2, 3} else 5
        desde = hoy - timedelta(days=dias)
        hasta = hoy + timedelta(days=dias)
        if not desde <= fecha <= hasta:
            tipo = "servicios" if concepto in {2, 3} else "productos"
            raise FechaFueraDePlazo(
                f"La fecha de emisión {fecha:%d/%m/%Y} queda fuera de la ventana "
                f"ARCA para {tipo}: debe estar entre "
                f"{desde:%d/%m/%Y} y {hasta:%d/%m/%Y}."
            )
