"""Schemas de Comprobante - Facturas, Notas de Crédito y Débito."""

from datetime import date
from decimal import Decimal
from typing import Any, List, Literal, Optional
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    computed_field,
    field_validator,
    model_validator,
)

from app.core.date_parsing import parse_fecha_input
from app.core.comprobante_totales import calcular_totales
from app.core.fiscal_storage import validate_storage_request
from app.core.leyendas_consumidor import JurisdiccionesPDF, jurisdiccion_provincia
from app.core.precio_visible import precio_unitario_visible as formatear_precio_unitario
from app.schemas.lectura_historica import LecturaHistorica

# ==================== Items ====================


class ItemComprobanteBase(BaseModel):
    """Schema base de Item de Comprobante."""

    codigo: Optional[str] = None
    descripcion: str = Field(..., min_length=1, max_length=500)
    cantidad: Decimal = Field(..., gt=0)
    unidad: str = Field(default="unidades", max_length=50)
    precio_unitario: Decimal = Field(..., ge=0)
    descuento_porcentaje: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    iva_porcentaje: Decimal = Field(..., ge=0)  # 21, 10.5, 27, 0
    orden: int = Field(default=0, ge=0)


class ItemComprobanteCreate(ItemComprobanteBase):
    """Schema para crear Item de Comprobante."""

    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )


class ComprobanteAsociadoCreate(BaseModel):
    """Comprobante asociado a una nota de crédito o débito."""

    tipo_comprobante: int = Field(..., ge=1, le=999)
    punto_venta: int = Field(..., ge=1, le=99999)
    numero: int = Field(..., ge=1)
    fecha: Optional[date] = None
    cuit: Optional[str] = Field(None, max_length=11)

    @field_validator("fecha", mode="before")
    @classmethod
    def validate_fecha(cls, v: Any) -> date | None:
        """Acepta fecha argentina o técnica para comprobantes asociados."""
        return parse_fecha_input(v, field_name="fecha", allow_empty=True)


class ItemComprobanteResponse(ItemComprobanteBase):
    """Schema de respuesta de Item de Comprobante."""

    id: int
    subtotal: Decimal
    comprobante_id: int

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def precio_unitario_visible(self) -> str:
        return formatear_precio_unitario(
            self.cantidad,
            self.precio_unitario,
            self.descuento_porcentaje,
            self.subtotal,
        )


# ==================== Comprobante ====================


class ComprobanteBase(BaseModel):
    """Schema base de Comprobante."""

    tipo_comprobante: int = Field(..., ge=1, le=999)
    observaciones: Optional[str] = Field(None, max_length=500)
    moneda: str = Field(default="PES", max_length=3)
    cotizacion: Decimal = Field(default=Decimal("1"), gt=0)


class EmitirComprobanteRequest(ComprobanteBase):
    """
    Request para emitir un comprobante.

    Incluye todos los datos necesarios para generar
    el comprobante y solicitar el CAE a ARCA.
    """

    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, hide_input_in_errors=True
    )

    empresa_id: int
    punto_venta_id: int
    concepto: int = Field(..., ge=1, le=3)  # 1=Productos, 2=Servicios, 3=Ambos
    fecha_emision: date
    confirmacion_fecha_fiscal: bool = Field(
        default=False,
        description=(
            "Debe llegar en true solo despues de que la UI muestre la "
            "confirmacion irreversible de fecha fiscal."
        ),
    )
    confirmacion_duplicado_logico: bool = Field(
        default=False,
        description=(
            "Debe llegar en true solo despues de que la UI confirme una "
            "advertencia de duplicado lógico probable."
        ),
    )

    # Cliente/Receptor
    cliente_id: Optional[int] = None  # Si es cliente guardado
    tipo_documento: int = Field(..., ge=1)  # 80=CUIT, 96=DNI, etc.
    numero_documento: str = Field(..., max_length=20)
    razon_social: str = Field(..., max_length=200)
    condicion_iva: str = Field(..., max_length=50)
    domicilio: Optional[str] = Field(None, max_length=200)
    guardar_cliente: bool = True

    # Items
    items: List[ItemComprobanteCreate] = Field(..., min_length=1)

    # Servicios (si concepto = 2 o 3)
    fecha_servicio_desde: Optional[date] = None
    fecha_servicio_hasta: Optional[date] = None
    fecha_vto_pago: Optional[date] = None
    comprobantes_asociados: List[ComprobanteAsociadoCreate] = Field(
        default_factory=list
    )
    alcance_nota: Optional[Literal["total", "parcial", "ajuste"]] = Field(
        default=None, exclude_if=lambda value: value is None
    )
    provincia_destino: str | None = Field(
        default=None,
        max_length=100,
        exclude_if=lambda value: value is None,
        description="Provincia de entrega o prestación para las leyendas del PDF.",
    )
    _jurisdicciones_original: JurisdiccionesPDF | None = PrivateAttr(default=None)

    @field_validator("provincia_destino")
    @classmethod
    def validar_provincia_destino(cls, valor: str | None) -> str | None:
        if valor is not None and jurisdiccion_provincia(valor) is None:
            raise ValueError("Indicá una provincia argentina válida para el destino.")
        return valor.strip() if valor else None

    @model_validator(mode="after")
    def validate_persistence(self):
        validate_storage_request(self)
        return self

    @field_validator("fecha_emision", mode="before")
    @classmethod
    def validate_fecha_emision(cls, v: Any) -> date:
        """Acepta fecha fiscal argentina o técnica sin normalización silenciosa."""
        parsed = parse_fecha_input(v, field_name="fecha_emision")
        if parsed is None:
            raise ValueError("fecha_emision es obligatoria")
        return parsed

    @field_validator(
        "fecha_servicio_desde",
        "fecha_servicio_hasta",
        "fecha_vto_pago",
        mode="before",
    )
    @classmethod
    def validate_fechas_servicio_input(cls, v: Any) -> date | None:
        """Acepta fechas argentinas o técnicas para períodos de servicio."""
        return parse_fecha_input(v, field_name="fecha de servicio", allow_empty=True)

    @field_validator("items")
    @classmethod
    def validate_items(cls, v):
        if not v or len(v) == 0:
            raise ValueError("Debe incluir al menos un ítem")
        calcular_totales(v)
        return v

    @field_validator("fecha_servicio_hasta")
    @classmethod
    def validate_fecha_servicio(cls, v, info):
        if v and info.data.get("fecha_servicio_desde"):
            if v < info.data["fecha_servicio_desde"]:
                raise ValueError("La fecha hasta no puede ser menor a la fecha desde")
        return v


class ReceptorPrevisualizacionResponse(BaseModel):
    tipo_documento: int
    numero_documento: str
    razon_social: str
    condicion_iva: str
    domicilio: Optional[str] = None


class PreparacionNotaResponse(BaseModel):
    origen: Literal["factuflow", "arca"]
    fecha: date
    concepto: int
    moneda: str
    cotizacion: Decimal
    total: Decimal
    receptor: ReceptorPrevisualizacionResponse
    items: list[dict[str, Any]]
    fecha_servicio_desde: Optional[date] = None
    fecha_servicio_hasta: Optional[date] = None
    fecha_vto_pago: Optional[date] = None
    importes: dict[str, Decimal]
    asociado: ComprobanteAsociadoCreate


class PrevisualizacionComprobanteResponse(BaseModel):
    """Importes fiscales de lectura, sin reserva ni autorización de emisión."""

    subtotal: Decimal
    iva_21: Decimal
    iva_10_5: Decimal
    iva_27: Decimal
    total: Decimal
    subtotales_items: List[Decimal]
    precios_unitarios_visibles: List[str]
    moneda: str
    cotizacion: Decimal
    receptor: ReceptorPrevisualizacionResponse


class ErrorArcaFiscalResponse(BaseModel):
    """Error ARCA sanitario apto para persistencia y respuesta pública."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    codigo: int = Field(strict=True)
    alcance: Literal["global"]
    mensaje: str


class EmitirComprobanteResponse(BaseModel):
    """Respuesta al emitir un comprobante."""

    exito: bool
    comprobante_id: Optional[int] = None
    tipo_comprobante: int
    punto_venta: int
    numero: int
    fecha: date
    cae: Optional[str] = None
    cae_vencimiento: Optional[date] = None
    total: Decimal
    mensaje: str
    errores: List[str] = Field(default_factory=list)
    errores_arca: List[ErrorArcaFiscalResponse] = Field(default_factory=list)
    requiere_reconciliacion: bool = False
    categoria_error: Optional[str] = None


class EmisionIndividualPendiente(BaseModel):
    operacion_id: int
    tipo_comprobante: int
    punto_venta: int
    numero: int
    fecha: date


class ComprobanteResponse(ComprobanteBase):
    """Schema de respuesta de Comprobante."""

    id: int
    numero: int
    concepto: int
    fecha_emision: date
    fecha_vencimiento: Optional[date] = None
    fecha_servicio_desde: Optional[date] = None
    fecha_servicio_hasta: Optional[date] = None
    fecha_vto_pago: Optional[date] = None
    subtotal: Decimal
    descuento: Decimal
    iva_21: Decimal
    iva_10_5: Decimal
    iva_27: Decimal
    otros_impuestos: Decimal
    total: Decimal
    cae: Optional[str] = None
    cae_vencimiento: Optional[date] = None
    estado: str
    origen_emision: str = "factuflow"

    # Relaciones
    empresa_id: int
    punto_venta_id: int
    cliente_id: Optional[int] = None
    receptor_tipo_documento: Optional[int] = None
    receptor_numero_documento: Optional[str] = None
    receptor_razon_social: Optional[str] = None
    receptor_condicion_iva: Optional[str] = None
    receptor_domicilio: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ComprobanteDetalleResponse(ComprobanteResponse):
    """Schema de respuesta de Comprobante con detalles completos."""

    items: List[ItemComprobanteResponse] = Field(default_factory=list)

    # Datos del cliente
    cliente_nombre: Optional[str] = None
    cliente_cuit: Optional[str] = None

    # Datos del punto de venta
    punto_venta_numero: Optional[int] = None
    datos_historicos: LecturaHistorica | None = None

    model_config = ConfigDict(from_attributes=True)


class ComprobanteListResponse(BaseModel):
    """Schema para listado de comprobantes."""

    moneda: str
    cotizacion: Decimal

    id: int
    tipo_comprobante: int
    numero: int
    fecha_emision: date
    total: Decimal
    estado: str
    origen_emision: str = "factuflow"
    cae: Optional[str] = None

    # Datos básicos del cliente
    cliente_nombre: str
    cliente_documento: str

    # Datos del punto de venta
    punto_venta_numero: int
    datos_historicos: LecturaHistorica | None = None

    model_config = ConfigDict(from_attributes=True)


class PaginatedComprobantesResponse(BaseModel):
    """Respuesta paginada de comprobantes."""

    items: List[ComprobanteListResponse]
    total: int
    page: int
    per_page: int
    pages: int


class ProximoNumeroResponse(BaseModel):
    """Diagnóstico de numeración local y ARCA para una emisión individual."""

    punto_venta: int
    tipo_comprobante: int
    ultimo_local: int
    ultimo_arca: int
    proximo_local: int
    proximo_arca: int
    proximo_numero: Optional[int]
    estado: Literal["alineada", "arca_adelantada", "local_adelantada"]
    emision_habilitada: bool
    advertencia: Optional[str] = None
