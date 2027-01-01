"""Tests para el servicio de PDF."""

import base64
import json
import re
import pytest
from unittest.mock import Mock
from datetime import date
from types import SimpleNamespace
from io import BytesIO
from decimal import Decimal, localcontext

from pypdf import PdfReader
from weasyprint import HTML
from weasyprint.urls import URLFetcher, URLFetchingError

from app.services.pdf_service import PDFService
from app.models.comprobante import Comprobante
from app.models.empresa import Empresa
from app.models.cliente import Cliente
from app.models.punto_venta import PuntoVenta
from app.services.lecturas_historicas_service import lectura_actual
from app.schemas.lectura_historica import AsociadoLectura


@pytest.fixture
def pdf_service():
    """Fixture para el servicio de PDF."""
    return PDFService()


@pytest.fixture
def empresa_mock():
    """Fixture para una empresa mock."""
    empresa = Mock(spec=Empresa)
    empresa.id = 1
    empresa.razon_social = "Mi Empresa SRL"
    empresa.cuit = "30-12345678-9"
    empresa.condicion_iva = "Responsable Inscripto"
    empresa.ingresos_brutos = "CM 12345678"
    empresa.domicilio = "Av. Corrientes 1234"
    empresa.localidad = "CABA"
    empresa.provincia = "Buenos Aires"
    empresa.inicio_actividades = date(2020, 1, 1)
    empresa.logo = None
    return empresa


@pytest.fixture
def cliente_mock():
    """Fixture para un cliente mock."""
    cliente = Mock(spec=Cliente)
    cliente.id = 1
    cliente.razon_social = "Cliente Ejemplo S.A."
    cliente.tipo_documento = "CUIT"
    cliente.numero_documento = "20-98765432-1"
    cliente.condicion_iva = "Responsable Inscripto"
    cliente.domicilio = "Av. Santa Fe 5678"
    cliente.localidad = "CABA"
    return cliente


@pytest.fixture
def punto_venta_mock():
    """Fixture para un punto de venta mock."""
    punto_venta = Mock(spec=PuntoVenta)
    punto_venta.id = 1
    punto_venta.numero = 1
    punto_venta.empresa_id = 1
    return punto_venta


@pytest.fixture
def comprobante_mock(empresa_mock, cliente_mock, punto_venta_mock):
    """Fixture para un comprobante mock."""
    comprobante = Mock(spec=Comprobante)
    comprobante.id = 1
    comprobante.tipo_comprobante = 6  # Factura B
    comprobante.numero = 127
    comprobante.fecha_emision = date(2026, 2, 3)
    comprobante.fecha_servicio_desde = date(2026, 2, 1)
    comprobante.fecha_servicio_hasta = date(2026, 2, 28)
    comprobante.fecha_vto_pago = date(2026, 2, 28)
    comprobante.subtotal = 75000.00
    comprobante.descuento = 0
    comprobante.iva_21 = Decimal("15750.00")
    comprobante.iva_10_5 = 0
    comprobante.iva_27 = 0
    comprobante.otros_impuestos = 0
    comprobante.total = 90750.00
    comprobante.cae = "74123456789012"
    comprobante.cae_vencimiento = date(2026, 2, 13)
    comprobante.moneda = "PES"
    comprobante.cotizacion = 1
    comprobante.observaciones = None
    comprobante.empresa = empresa_mock
    comprobante.cliente = cliente_mock
    comprobante.punto_venta = punto_venta_mock
    comprobante.items = []
    return comprobante


def verificar_numeracion(paginas):
    for numero, pagina in enumerate(paginas, start=1):
        texto = pagina.extract_text()
        assert re.findall(r"Pág\.\s*(\d+/\d+)", texto) == [f"{numero}/{len(paginas)}"]


class TestPDFService:
    """Tests para PDFService."""

    @pytest.mark.parametrize(
        "empresa_cliente, nombre_guardado, condicion_guardada, esperado",
        [
            (1, None, None, True),
            (2, None, None, False),
            (1, "Original", None, False),
            (1, None, "Exento", True),
        ],
    )
    def test_ficha_legacy_solo_si_el_pdf_ya_la_usa_y_es_propia(
        self,
        pdf_service,
        comprobante_mock,
        empresa_mock,
        cliente_mock,
        empresa_cliente,
        nombre_guardado,
        condicion_guardada,
        esperado,
    ):
        comp = comprobante_mock
        comp.empresa_id = empresa_mock.id
        empresa_mock.provincia = "Córdoba"
        comp.receptor_condicion_iva = condicion_guardada
        comp.receptor_razon_social = nombre_guardado
        cliente_mock.empresa_id = empresa_cliente
        cliente_mock.condicion_iva = "CF"
        cliente_mock.provincia = "CABA"
        leyendas = pdf_service._leyendas_consumidor(
            comp,
            pdf_service._get_receptor_pdf(comp),
            lectura_actual(comp, empresa_mock),
        )
        assert bool(leyendas) is esperado

    def test_punto_de_otro_emisor_no_aporta_domicilio(
        self, comprobante_mock, empresa_mock, punto_venta_mock
    ):
        punto_venta_mock.domicilio = "Calle 123, CABA"
        assert (
            lectura_actual(comprobante_mock, empresa_mock).jurisdicciones_pdf.emision
            == "CABA"
        )
        punto_venta_mock.empresa_id = 2
        assert (
            lectura_actual(comprobante_mock, empresa_mock).jurisdicciones_pdf.emision
            == "PBA"
        )

    @pytest.mark.parametrize(
        "tipo,documento,condicion,cantidad",
        [
            (1, 80, "RI", 1),
            (2, 80, "Monotributo", 30),
            (3, 80, "RI", 1),
            (6, 99, "CF", 1),
            (13, 96, "Consumidor Final", 1),
            (7, 80, "CF", 30),
            (6, 96, "Exento", 1),
            (8, 80, "Exento", 1),
            (11, 80, "RI", 1),
            (12, 80, "Monotributo", 1),
            (11, 96, None, 1),
        ],
    )
    def test_leyendas_despues_del_total_y_antes_del_qr(
        self,
        pdf_service,
        comprobante_mock,
        empresa_mock,
        tipo,
        documento,
        condicion,
        cantidad,
    ):
        from app.core.leyendas_consumidor import LEYENDA_CABA, LEYENDA_PBA

        comp = comprobante_mock
        comp.tipo_comprobante = tipo
        comp.fecha_emision = date(2026, 11, 21)
        comp.receptor_tipo_documento = documento
        comp.receptor_numero_documento = {99: "0", 96: "12345678", 80: "20123456789"}[
            documento
        ]
        comp.receptor_razon_social = "Receptor sintético"
        comp.receptor_condicion_iva = condicion
        comp.receptor_domicilio = "Calle 2, CABA"
        comp.items = [
            SimpleNamespace(
                descripcion="Servicio de mantenimiento",
                cantidad=1,
                precio_unitario=75000 // cantidad,
                subtotal=75000 // cantidad,
            )
        ] * cantidad
        lectura = lectura_actual(comp, empresa_mock)
        qr = pdf_service._generar_qr_payload_arca(comp, lectura)
        pdf = pdf_service._generar_pdf_sync(comp, empresa_mock, lectura)
        assert pdf_service._generar_qr_payload_arca(comp, lectura) == qr
        paginas = PdfReader(BytesIO(pdf)).pages
        assert len(paginas) == (2 if cantidad == 30 else 1)
        verificar_numeracion(paginas)
        texto = " ".join(paginas[-1].extract_text().split())
        for pagina in paginas[:-1]:
            assert "Teléfono Gratuito" not in pagina.extract_text()
            assert "Línea 148" not in pagina.extract_text()
        assert texto.count(LEYENDA_CABA) == texto.count(LEYENDA_PBA) == 1
        assert (
            texto.index("Importe Total")
            < texto.index(LEYENDA_CABA)
            < texto.index(LEYENDA_PBA)
            < texto.index("CAE N")
        )
        assert paginas[-1].images

    @pytest.mark.parametrize("tipo,cantidad", [(6, 13), (1, 75)])
    def test_paginacion_de_factura_extensa_sin_leyendas(
        self, pdf_service, comprobante_mock, empresa_mock, tipo, cantidad
    ):
        comp = comprobante_mock
        comp.tipo_comprobante = tipo
        comp.items = [
            SimpleNamespace(
                codigo=f"A{i:03d}",
                descripcion=(
                    f"Revisión sintética de equipo D{i:03d}"
                    if cantidad == 75
                    else "Servicio de mantenimiento"
                ),
                cantidad=1,
                precio_unitario=1000 + i,
                subtotal=1000 + i,
            )
            for i in range(cantidad)
        ]
        comp.subtotal = Decimal(sum(item.subtotal for item in comp.items))
        comp.iva_21 = comp.subtotal * Decimal("0.21")
        comp.total = comp.subtotal + comp.iva_21
        pdf = pdf_service._generar_pdf_sync(comp, empresa_mock, None)
        paginas = PdfReader(BytesIO(pdf)).pages
        por_hoja = [pagina.extract_text() for pagina in paginas]
        if cantidad == 75:
            assert len(paginas) >= 3
            for hoja in por_hoja:
                codigos = re.findall(r"A(\d{3})\b", hoja)
                assert re.findall(r"D(\d{3})\b", hoja) == codigos
                for codigo in codigos:
                    assert f"1.{codigo},00" in hoja
        verificar_numeracion(paginas)
        texto = " ".join(por_hoja)
        assert re.findall(r"A\d{3}\b", texto) == [item.codigo for item in comp.items]
        assert texto.count("CAE N°") == 1
        cierre = paginas[-1].extract_text()
        assert "Importe Total" in cierre and "CAE N°" in cierre
        assert paginas[-1].images

    @pytest.mark.parametrize("tipo,factura,letra", [(8, 6, "B"), (3, 1, "A")])
    async def test_nota_muestra_asociado_conservado_en_el_pdf(
        self, pdf_service, comprobante_mock, empresa_mock, tipo, factura, letra
    ):
        comprobante_mock.tipo_comprobante = tipo
        if letra == "A":
            comprobante_mock.iva_10_5 = Decimal("0.01")
            comprobante_mock.iva_27 = Decimal("0.27")
            comprobante_mock.total = Decimal("90750.28")
        else:
            comprobante_mock.fecha_emision = date(2026, 11, 21)
            comprobante_mock.receptor_condicion_iva = "CF"
            comprobante_mock.receptor_domicilio = "Calle 2, CABA"
        lectura = lectura_actual(comprobante_mock, empresa_mock).model_copy(
            update={
                "comprobantes_asociados": [
                    AsociadoLectura(
                        tipo_comprobante=factura,
                        punto_venta=4,
                        numero=12,
                        fecha=date(2026, 2, 1),
                        cuit="20123456789",
                    )
                ]
            }
        )
        pdf = await pdf_service.generar_pdf_comprobante(
            comprobante_mock, empresa_mock, lectura
        )
        documento = PdfReader(BytesIO(pdf))
        assert len(documento.pages) == 1
        verificar_numeracion(documento.pages)
        texto = " ".join(documento.pages[0].extract_text().split())
        assert "NOTA DE CRÉDITO" in texto
        assert "Comprobante asociado" in texto
        assert f"FACTURA {letra}" in texto and "00004-00000012" in texto
        assert "01/02/2026" in texto
        if letra == "B":
            assert "147" in texto and "Línea 148" in texto

    @pytest.mark.parametrize("tipo", [1, 2, 3])
    async def test_pdf_a_discrimina_iva_guardado_sin_reconstruir_bases(
        self, pdf_service, comprobante_mock, empresa_mock, tipo
    ):
        comprobante_mock.tipo_comprobante = tipo
        comprobante_mock.subtotal = Decimal("46.06")
        comprobante_mock.iva_10_5 = Decimal("0.01")
        comprobante_mock.iva_21 = Decimal("9.45")
        comprobante_mock.iva_27 = Decimal("0.27")
        comprobante_mock.total = Decimal("55.78")
        pdf = await pdf_service.generar_pdf_comprobante(comprobante_mock, empresa_mock)
        documento = PdfReader(BytesIO(pdf))
        assert len(documento.pages) == 1
        texto = documento.pages[0].extract_text()
        for esperado in [
            "IVA 10,5 %: 0,01",
            "IVA 21 %: 9,45",
            "IVA 27 %: 0,27",
            "IVA total: 9,73",
            "Importe Total: 55,78",
            comprobante_mock.cae,
        ]:
            assert esperado in texto
        assert "IVA Contenido" not in texto
        assert comprobante_mock.total == Decimal("55.78")

    @pytest.mark.parametrize("tipo", [6, 7, 8])
    @pytest.mark.parametrize("otros", [Decimal("0"), Decimal("12.34")])
    async def test_pdf_b_iva_contenido_y_tributos_sin_clasificacion_inventada(
        self, pdf_service, comprobante_mock, empresa_mock, tipo, otros
    ):
        comprobante_mock.tipo_comprobante = tipo
        comprobante_mock.otros_impuestos = otros
        comprobante_mock.iva_21 = Decimal("9007199254740992.01")
        comprobante_mock.iva_10_5 = Decimal("0.02")
        comprobante_mock.iva_27 = Decimal("0.04")
        with localcontext() as contexto:
            contexto.prec = 8
            pdf = await pdf_service.generar_pdf_comprobante(
                comprobante_mock, empresa_mock
            )
        texto = " ".join(
            " ".join(p.extract_text().split()) for p in PdfReader(BytesIO(pdf)).pages
        )
        assert "Ley 27.743" in texto
        assert "IVA Contenido: 9.007.199.254.740.992,07" in texto
        assert "Otros Impuestos Nacionales Indirectos:" in texto
        if otros:
            assert "No discriminados en los datos guardados" in texto
            assert "Importe Otros Tributos: 12,34" in texto
        else:
            assert "Otros Impuestos Nacionales Indirectos: 0,00" in texto
        assert "IVA 21 %:" not in texto

    @pytest.mark.parametrize("tipo", [11, 12, 13])
    async def test_pdf_c_no_inventa_iva_ni_exencion(
        self, pdf_service, comprobante_mock, empresa_mock, tipo
    ):
        comprobante_mock.tipo_comprobante = tipo
        comprobante_mock.iva_21 = Decimal("0")
        pdf = await pdf_service.generar_pdf_comprobante(comprobante_mock, empresa_mock)
        texto = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)
        assert "IVA Contenido" not in texto and "IVA total" not in texto
        assert "Exento" not in texto
        assert "90.750,00" in texto

    @pytest.mark.parametrize("codigo", ["SINTETICO-2", "S" * 101])
    async def test_pdf_detalle_no_desborda_celdas_ni_recorta_decimales(
        self, pdf_service, comprobante_mock, empresa_mock, monkeypatch, codigo
    ):
        comprobante_mock.items = [
            SimpleNamespace(
                codigo=codigo,
                descripcion="Descripción sintética con descuento",
                cantidad=Decimal("1.00005"),
                unidad="unidades",
                precio_unitario=Decimal("0.1234567890123456789012345678"),
                descuento_porcentaje=Decimal("0.00123"),
                subtotal=Decimal(
                    "0.19"
                ),  # Diferencia histórica: conservar el precio completo.
            )
        ]
        documentos = []

        def escribir_pdf(html, *, stylesheets):
            documento = html.render(stylesheets=stylesheets)
            documentos.append(documento)
            return documento.write_pdf()

        monkeypatch.setattr(HTML, "write_pdf", escribir_pdf)
        pdf = await pdf_service.generar_pdf_comprobante(comprobante_mock, empresa_mock)
        assert len(PdfReader(BytesIO(pdf)).pages) == 1
        filas = [
            caja
            for pagina in documentos[0].pages
            for caja in pagina._page_box.descendants()
            if caja.__class__.__name__ == "GridBox"
            and caja.element.get("class") == "item-row"
        ]
        assert len(filas) == 1
        contenidos = []
        for celda in filas[0].children:
            textos = [
                c for c in celda.descendants() if c.__class__.__name__ == "TextBox"
            ]
            contenidos.append("".join(t.text for t in textos))
            for texto in textos:
                assert texto.position_x >= celda.content_box_x() - 0.1
                assert texto.position_x + texto.width <= (
                    celda.content_box_x() + celda.width + 0.1
                )
        assert contenidos[0] == codigo
        assert contenidos[4] == "0,1234567890123456789012345678"

    @pytest.mark.parametrize(
        "tipo,numero,etiqueta",
        [
            (80, "20409378472", "CUIT"),
            (86, "20409378472", "CUIL"),
            (96, "12345678", "DNI"),
        ],
    )
    async def test_pf13_pdf_y_qr_conservan_cf_identificado(
        self, pdf_service, comprobante_mock, empresa_mock, tipo, numero, etiqueta
    ):
        comprobante_mock.receptor_razon_social = "Receptor sintético"
        comprobante_mock.receptor_tipo_documento = tipo
        comprobante_mock.receptor_numero_documento = numero
        comprobante_mock.receptor_condicion_iva = "CF"
        comprobante_mock.receptor_domicilio = ""
        url = pdf_service._generar_qr_url_arca(comprobante_mock)
        qr = json.loads(base64.b64decode(url.split("?p=")[1]))
        assert qr["tipoDocRec"] == tipo
        assert qr["nroDocRec"] == int(numero)
        pdf = await pdf_service.generar_pdf_comprobante(comprobante_mock, empresa_mock)
        texto = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
        assert "Receptor sintético" in texto
        assert "Consumidor Final" in texto
        assert (etiqueta if tipo == 80 else "Doc.:") in texto
        assert numero in texto
        assert "Cliente Ejemplo S.A." not in texto

    @pytest.mark.parametrize("value", ["1.2300E200000", "1.2300E-200000"])
    def test_exponente_pdf_conserva_ceros_del_exponente(self, pdf_service, value):
        number = Decimal(value)
        assert pdf_service._format_cantidad_ar(number) == str(number).replace(".", ",")

    async def test_pdf_y_qr_preservan_decimales_ampliados(
        self, pdf_service, comprobante_mock, empresa_mock
    ):
        comprobante_mock.total = Decimal("9007199254740992.01")
        comprobante_mock.cotizacion = Decimal("1.1234567890123456789012345678")
        comprobante_mock.items = [
            SimpleNamespace(
                codigo="S" * 101,
                descripcion="Detalle sintético ampliado",
                cantidad=Decimal("1.00005"),
                unidad="unidades",
                precio_unitario=Decimal("0.1234567890123456789012345678"),
                descuento_porcentaje=Decimal("0.00123"),
                subtotal=Decimal("0.12"),
            )
        ]
        url = pdf_service._generar_qr_url_arca(comprobante_mock)
        payload = json.loads(base64.b64decode(url.split("?p=")[1]), parse_float=Decimal)
        assert payload["importe"] == comprobante_mock.total
        assert payload["ctz"] == comprobante_mock.cotizacion
        with localcontext() as context:
            context.prec = 8
            assert (
                pdf_service._format_cantidad_ar(
                    comprobante_mock.items[0].precio_unitario
                )
                == "0,1234567890123456789012345678"
            )
        pdf = await pdf_service.generar_pdf_comprobante(comprobante_mock, empresa_mock)
        rendered = "\n".join(
            page.extract_text() for page in PdfReader(BytesIO(pdf)).pages
        )
        assert "1,00005" in rendered
        assert "0,12" in rendered
        assert "0,1234567890123456789012345678" not in rendered.replace("\n", "")
        assert "0,00123" in rendered
        assert "9.007.199.254.740.992,01" in rendered

    def test_get_letra_comprobante_a(self, pdf_service):
        """Debe retornar 'A' para facturas tipo A."""
        assert pdf_service._get_letra_comprobante(1) == "A"
        assert pdf_service._get_letra_comprobante(2) == "A"
        assert pdf_service._get_letra_comprobante(3) == "A"

    def test_get_letra_comprobante_b(self, pdf_service):
        """Debe retornar 'B' para facturas tipo B."""
        assert pdf_service._get_letra_comprobante(6) == "B"
        assert pdf_service._get_letra_comprobante(7) == "B"
        assert pdf_service._get_letra_comprobante(8) == "B"

    def test_get_letra_comprobante_c(self, pdf_service):
        """Debe retornar 'C' para facturas tipo C."""
        assert pdf_service._get_letra_comprobante(11) == "C"
        assert pdf_service._get_letra_comprobante(12) == "C"
        assert pdf_service._get_letra_comprobante(13) == "C"

    def test_get_nombre_comprobante(self, pdf_service):
        """Debe retornar el nombre del tipo de comprobante."""
        assert pdf_service._get_nombre_comprobante(1) == "FACTURA"
        assert pdf_service._get_nombre_comprobante(2) == "NOTA DE DÉBITO"
        assert pdf_service._get_nombre_comprobante(3) == "NOTA DE CRÉDITO"
        assert pdf_service._get_nombre_comprobante(6) == "FACTURA"

    def test_get_tipo_documento_codigo(self, pdf_service):
        """Debe retornar el código correcto para cada tipo de documento."""
        assert pdf_service._get_tipo_documento_codigo("CUIT") == 80
        assert pdf_service._get_tipo_documento_codigo("CUIL") == 86
        assert pdf_service._get_tipo_documento_codigo("DNI") == 96
        assert pdf_service._get_tipo_documento_codigo("Otro") == 99

    def test_template_escapa_html_por_defecto(self, pdf_service):
        """Debe escapar datos libres antes de renderizarlos como HTML."""
        template = pdf_service.env.from_string("{{ valor }}")

        assert template.render(valor="<script>alert(1)</script>") == (
            "&lt;script&gt;alert(1)&lt;/script&gt;"
        )

    @pytest.mark.asyncio
    async def test_factura_html_escapa_datos_fiscales_controlados(
        self, monkeypatch, pdf_service, comprobante_mock, empresa_mock, cliente_mock
    ):
        """Debe impedir que datos libres inyecten HTML/CSS activo en el PDF."""
        rendered = {}

        class CapturingHTML:
            def __init__(self, **kwargs):
                rendered.update(kwargs)

            def write_pdf(self, stylesheets=None):
                rendered["stylesheets"] = stylesheets
                return b"%PDF-test"

        monkeypatch.setattr("app.services.pdf_service.HTML", CapturingHTML)
        empresa_mock.razon_social = "<b>Empresa falsa</b>"
        cliente_mock.razon_social = "<b>Cliente falso</b>"
        comprobante_mock.items = [
            SimpleNamespace(
                codigo="<b>SKU</b>",
                descripcion="<style>.cae{display:none}</style><h1>Texto falso</h1>",
                cantidad=1,
                unidad='<img src="https://attacker.test/recurso.png">',
                precio_unitario=100,
                descuento_porcentaje=0,
                subtotal=100,
            )
        ]

        pdf_bytes = await pdf_service.generar_pdf_comprobante(
            comprobante_mock, empresa_mock
        )

        html = rendered["string"]
        assert pdf_bytes == b"%PDF-test"
        assert "&lt;b&gt;Empresa falsa&lt;/b&gt;" in html
        assert "&lt;b&gt;Cliente falso&lt;/b&gt;" in html
        assert "&lt;style&gt;.cae{display:none}&lt;/style&gt;" in html
        assert "&lt;h1&gt;Texto falso&lt;/h1&gt;" in html
        assert "&lt;img src=&#34;https://attacker.test/recurso.png&#34;&gt;" in html
        assert "<b>Empresa falsa</b>" not in html
        assert "<b>Cliente falso</b>" not in html
        assert "<style>.cae{display:none}</style>" not in html
        assert "<h1>Texto falso</h1>" not in html
        assert '<img src="https://attacker.test/recurso.png">' not in html

    def test_fetch_recurso_pdf_rechaza_urls_externas(self, pdf_service):
        """Debe bloquear fetches externos durante el render de PDFs fiscales."""
        with pytest.raises(ValueError, match="Recurso externo no permitido"):
            pdf_service._fetch_recurso_pdf("https://attacker.test/recurso.png")

    @pytest.mark.parametrize("resource", ["../privado.txt", "file:///etc/passwd"])
    def test_fetch_recurso_pdf_rechaza_archivos_fuera_de_templates(
        self, pdf_service, resource
    ):
        """Las rutas relativas y absolutas conservan el aislamiento de archivos."""
        with pytest.raises(ValueError, match="fuera del directorio permitido"):
            pdf_service._fetch_recurso_pdf(resource)

    def test_stylesheet_parametro_respeta_fetcher_original(
        self, pdf_service, monkeypatch
    ):
        """La regresión de WeasyPrint no permite red mediante stylesheets externos."""
        from unittest.mock import Mock

        acceso = Mock(side_effect=AssertionError("No debe llegar al fetch de red"))
        monkeypatch.setattr(URLFetcher, "fetch", acceso)
        with pytest.raises(URLFetchingError, match="Recurso externo no permitido"):
            HTML(
                string="<p>Documento sintético</p>",
                url_fetcher=pdf_service._url_fetcher,
            ).write_pdf(stylesheets=["https://attacker.test/estilos.css"])
        acceso.assert_not_called()

    def test_generar_qr_arca(self, pdf_service, comprobante_mock):
        """Debe generar un código QR válido."""
        qr_base64 = pdf_service._generar_qr_arca(comprobante_mock)

        assert qr_base64.startswith("data:image/png;base64,")
        assert len(qr_base64) > 100  # El QR debe tener contenido

    def test_generar_qr_payload_arca(self, pdf_service, comprobante_mock):
        """Debe armar el payload requerido por la especificación QR de ARCA."""
        payload = pdf_service._generar_qr_payload_arca(comprobante_mock)

        assert payload == {
            "ver": 1,
            "fecha": "2026-02-03",
            "cuit": 30123456789,
            "ptoVta": 1,
            "tipoCmp": 6,
            "nroCmp": 127,
            "importe": 90750.0,
            "moneda": "PES",
            "ctz": 1.0,
            "tipoDocRec": 80,
            "nroDocRec": 20987654321,
            "tipoCodAut": "E",
            "codAut": 74123456789012,
        }

    def test_generar_qr_url_arca_codifica_payload_base64(
        self, pdf_service, comprobante_mock
    ):
        """Debe codificar el JSON del comprobante en Base64 dentro de la URL."""
        url = pdf_service._generar_qr_url_arca(comprobante_mock)
        encoded = url.split("?p=", maxsplit=1)[1]
        decoded = json.loads(base64.b64decode(encoded).decode("utf-8"))

        assert url.startswith("https://www.afip.gob.ar/fe/qr/?p=")
        assert decoded["ver"] == 1
        assert decoded["fecha"] == "2026-02-03"
        assert decoded["tipoCodAut"] == "E"
        assert decoded["codAut"] == 74123456789012

    def test_receptor_consumidor_final_con_nombre_muestra_razon_social(
        self, pdf_service
    ):
        """Debe ocultar el documento tecnico 0 sin borrar una razon social real."""
        receptor = SimpleNamespace(
            tipo_documento=99,
            numero_documento="0",
            razon_social="CLIENTE DE PRUEBA -",
            condicion_iva="CF",
            domicilio="",
            localidad="",
        )

        display = pdf_service._get_receptor_display(receptor)

        assert display == {
            "documento": "-",
            "nombre": "CLIENTE DE PRUEBA -",
            "condicion_iva": "Consumidor Final",
            "domicilio": "",
        }

    def test_receptor_consumidor_final_generico_no_muestra_nombre_tecnico(
        self, pdf_service
    ):
        """Debe evitar datos repetidos cuando el receptor es generico."""
        receptor = SimpleNamespace(
            tipo_documento=99,
            numero_documento="0",
            razon_social="A CONSUMIDOR FINAL",
            condicion_iva="CF",
            domicilio="",
            localidad="",
        )

        display = pdf_service._get_receptor_display(receptor)

        assert display == {
            "documento": "-",
            "nombre": "",
            "condicion_iva": "Consumidor Final",
            "domicilio": "",
        }

    @pytest.mark.asyncio
    async def test_generar_pdf_comprobante(
        self, pdf_service, comprobante_mock, empresa_mock
    ):
        """Debe generar un PDF válido."""
        # Este test requiere que weasyprint esté instalado y configurado
        payload_qr = pdf_service._generar_qr_payload_arca(comprobante_mock)
        pdf_bytes = await pdf_service.generar_pdf_comprobante(
            comprobante_mock, empresa_mock
        )

        assert isinstance(pdf_bytes, bytes)
        assert len(pdf_bytes) > 0
        # Verificar que sea un PDF válido (comienza con %PDF)
        assert pdf_bytes[:4] == b"%PDF"
        document = PdfReader(BytesIO(pdf_bytes))
        assert len(document.pages) == 1
        texto = document.pages[0].extract_text()
        assert "03/02/2026" in texto
        assert "90.750,00" in texto
        assert comprobante_mock.cae in texto
        assert "Moneda:" not in texto
        assert "Cotización conservada:" not in texto
        assert comprobante_mock.moneda == "PES"
        assert comprobante_mock.cotizacion == 1
        assert payload_qr["moneda"] == "PES" and payload_qr["ctz"] == 1
        assert pdf_service._generar_qr_payload_arca(comprobante_mock) == payload_qr

    @pytest.mark.parametrize("moneda", ["DOL", "XXX"])
    async def test_pdf_divisa_conserva_moneda_y_cotizacion(
        self, pdf_service, comprobante_mock, empresa_mock, moneda
    ):
        comprobante_mock.moneda = moneda
        comprobante_mock.cotizacion = Decimal("1500.123456")
        payload_qr = pdf_service._generar_qr_payload_arca(comprobante_mock)
        contenido = await pdf_service.generar_pdf_comprobante(
            comprobante_mock, empresa_mock
        )
        documento = PdfReader(BytesIO(contenido))
        assert len(documento.pages) == 1
        texto = documento.pages[0].extract_text()
        assert f"Moneda: {moneda}" in texto
        assert "Cotización conservada: 1.500,123456" in texto
        assert "90.750,00" in texto
        assert comprobante_mock.moneda == moneda
        assert comprobante_mock.cotizacion == Decimal("1500.123456")
        assert pdf_service._generar_qr_payload_arca(comprobante_mock) == payload_qr
