# PF-04 — representación del IVA guardado en PDF

## Orientación al consumidor en CABA y PBA

01/01/2027. Nivel 2. La [Ley 2.696, arts. 2 y 5](https://juristeca.jusbaires.gob.ar/compilacion-normativa-juristeca/ley-2696/)
y la [Ley 13.987](https://www.argentina.gob.ar/normativa/provincial/ley-13987-123456789-0abc-defg-789-3100bvorpyel/actualizacion)
exigen legibilidad y destaque en facturas y tickets a consumidor final.
Se adopta el 31/07/2012 como referencia operativa para el 147, ante los
distintos cómputos históricos de los 180 días, y el
[21/11/2026 para el 148](https://www.gba.gob.ar/produccion/noticias/la_provincia_lanza_la_l%C3%ADnea_148_para_orientar_las_y_los_consumidores).
Como criterio preventivo, FactuFlow extiende las leyendas a todas las condiciones
de IVA, a las notas y a las jurisdicciones del receptor o destino. La condición
tributaria por sí sola no determina el uso final del bien o servicio. Informar
estos teléfonos no clasifica la operación como una relación de consumo.

- Usar la fecha de emisión y las jurisdicciones de cada factura, NC o ND A,
  B o C, incluso en históricos sin condición de IVA. Un renglón por jurisdicción
  alcanzada, primero CABA y después PBA, debajo de totales y antes del QR.
- Resolver la provincia del punto por su domicilio y en su defecto por el
  emisor. Usar el domicilio original del receptor o la provincia de una ficha
  seleccionada y coincidente, y el destino de entrega o prestación si se informa.
  No deducir por código postal, calle, CUIT o localidad ni exigir datos nuevos.
- En emisión individual y por lote, guardar datos de presentación adicionales
  en la misma evidencia protegida antes del envío. Sin consultas fiscales nuevas,
  reservas adicionales, mutación de filas históricas ni cambios a WSFE, QR,
  CAE, importes, asociaciones o confirmaciones. La nota guiada puede recuperar
  datos territoriales del original local verificado. Mantener el aislamiento
  por emisor y la atomicidad de la reserva. Un error de captura revierte antes
  del envío. Después del envío se conserva el tratamiento de incertidumbre,
  sin nuevos reintentos y con las mismas guardas y recuperación.
- Lectura única e independiente por comprobante en vista previa, descarga y
  ZIP. Con evidencia anterior usar sólo emisor y domicilio congelados. Sin
  evidencia conservar la lectura de respaldo vigente. Ante evidencia inválida
  mantener el bloqueo existente. El render no escribe ni solicita CAE.
- Verificar ambas fechas límite, documentos y notas, cruces, omisiones,
  direcciones ambiguas, cambios de ficha, identificación, aislamiento, QR,
  PDF real simple y extenso, integridad de evidencia, traslado, recuperación,
  replay y concurrencia con dobles fiscales. No se agregan estados ni locks.

### Persistencia y compatibilidad

`presentacion.jurisdicciones_pdf_v1` conserva emisión, receptor y destino
como CABA, PBA, otra provincia o dato ausente. Sólo se agrega en A, B y C cuando
aporta información adicional a la provincia del emisor y el domicilio del
receptor. Tiene el mismo hash y las mismas comprobaciones de pertenencia del
documento que lo contiene. El destino opcional de la API individual participa
en la idempotencia de esa petición si se incluye. La nota guiada con original
local hereda receptor y destino si faltan, y resuelve su propio punto de venta.
La API de notas sin alcance y las notas sobre facturas externas utilizan los
datos de la nota. No se agregan campos a Excel ni al formulario.

En una continuación individual previa a ARCA o una confirmación de duplicado,
recuperar el contexto de toda nota guiada únicamente desde un original local
verificable antes de reclamar la operación. No repetir la consulta de una
factura externa ni intervenir en la devolución de resultados definitivos.

Si el PDF histórico sin evidencia ni nombre original ya muestra la ficha
vinculada del mismo emisor, usar su domicilio o provincia cuando falte la
jurisdicción del receptor. Esa ficha puede cambiar. Con evidencia anterior
sin el campo opcional, no completar un destino desconocido con datos actuales.

No se migran columnas ni se reescriben documentos previos. La versión anterior
del lector estricto rechaza el campo nuevo. Para volver atrás una vez que haya
emisiones con ese campo, conservar el lector compatible en todos los procesos
que lean evidencia, incluidos recuperación y traslado. No borrar ni modificar
evidencia para hacerla compatible con versiones anteriores.

## Numeración de las hojas

El margen inferior de cada hoja A4 muestra una única marca «Pág. actual/total»
centrada. WeasyPrint resuelve ambos valores al paginar cada PDF de factura,
NC o ND, incluida cada entrada del ZIP. El número de página es independiente
del punto de venta y del número fiscal. Los totales, las leyendas aplicables,
el QR y el CAE siguen en el cuerpo del documento, sin repetirse en el margen.
Si un ítem cabe en una hoja pero no en el espacio restante, la fila completa
pasa a la hoja siguiente con su código, descripción e importe.

Es un cambio de presentación de nivel 1 compartido entre vista previa, descarga
y ZIP. No hay cambios en datos, solicitudes a ARCA, validaciones ni emisiones.
Verificar con PDF real de una, dos y más hojas, detalle completo, cierre legible
con y sin leyendas y reinicio del contador en cada archivo. Para revertir basta
restablecer la plantilla y sus estilos conservando el lector de evidencia.

## IVA y legibilidad

Fecha: 10/10/2026. Riesgo: Nivel 2. Reparación autorizada por Santi durante
el QA de v0.3.8, ante IVA omitido en A/B y códigos superpuestos al detalle.

## Contrato e invariantes

El PDF A, incluidas notas, discrimina los componentes de IVA conservados por
alícuota y su suma exacta. El PDF B, incluidas notas, muestra el bloque inferior
izquierdo de transparencia fiscal e «IVA Contenido», sumando únicamente los
componentes guardados. No se deriva IVA del total ni se reconstruyen bases desde
ítems. Subtotal, otros tributos, total, moneda, cotización, fecha, receptor y
CAE conservan sus valores; una diferencia histórica de redondeo no se corrige.
Las notas conservan el signo guardado del documento; el signo negativo de los
reportes no se aplica al PDF. C no se declara exento ni recibe IVA inventado.

Autoridad: [RG 5614/2024, artículos 2 y 5](https://biblioteca.arca.gob.ar/search/query/norma.aspx?p=t:RAG%7Cn:5614%7Co:9%7Ca:2024%7Cf:12/12/2024),
consultada el 10/10/2026. Define discriminación y representación gráfica.
Este corte corrige esas omisiones; no acredita cumplimiento integral de todas
las leyendas o categorías fiscales posibles.

El modelo sólo conserva un agregado de otros tributos. Si es cero se muestra
0,00; si es distinto de cero, el bloque de impuestos nacionales indirectos
indica «No discriminados en los datos guardados». El agregado permanece visible
como «Importe Otros Tributos»: no se reclasifica como un impuesto nacional.
La clasificación completa pertenece al P2 de importes, sin bloquear nuevas
consultas ni imponer una reparación de datos históricos.

Códigos, descripciones y números extensos se ajustan al ancho de su celda,
sin truncar ni convertir a float. Los comprobantes corrientes conservan una
página A4 y QR/CAE legibles. Un detalle extenso puede ocupar más páginas,
numeradas de acuerdo con el total de hojas del documento.

Esta regla y su matriz describen el corte implementado. Para el precio
unitario, el [corte de formato argentino](pf-17-13-formato-argentino-design.md#precio-unitario-en-comprobantes)
define la presentación vigente con decimales según el renglón. Conserva las
reglas de este contrato sobre importes fiscales, ajuste de celdas y fidelidad
histórica.

## Checklist fiscal y consumidores

Orden: API autentica y comprueba permiso del emisor, autorización y CAE;
servicio lee el comprobante; prepara importes de presentación; genera QR con
su contrato vigente; renderiza con escape HTML y fetcher restringido.
Consumidores: descarga y preview PDF desde API/UI. Emisión, importación,
worker, lotes, reintentos, reconciliación y scripts fiscales no consumen este
servicio para calcular ni persistir importes. No hay solicitudes a ARCA,
escrituras, transiciones, locks, nuevas reservas ni migraciones.

Fecha explícita, confirmación irreversible, idempotencia, numeración, estados
inciertos y aislamiento vigentes no cambian. Un fallo sigue produciendo el
error sanitizado de la API; no cambia un autorizado ni habilita reemisión.
Lecturas concurrentes son independientes: no requieren nuevas pruebas de
reservas o carreras pre/post-CAE en un camino que no las ejecuta.
Recuperación: volver al runtime anterior, sin restaurar ni degradar datos.

## Matriz de aceptación

- A/NC/ND: IVA 10,5 %, 21 % y 27 % guardado; varias tasas; sin ítems;
  diferencia de centavo conservada y sin bases inferidas.
- B/NC/ND: IVA Contenido exacto incluso con precisión decimal ambiental baja;
  otros tributos cero y no cero sin reclasificación falsa.
- C/NC/ND: sin IVA inventado ni exención supuesta.
- Render real: códigos ordinarios y de 101 caracteres, decimal ampliado dentro
  de sus celdas y completo; una página corriente, CAE y fechas conservados.
- API existente: autorización, aislamiento por emisor y error sanitizado;
  QR, snapshots del receptor, moneda/cotización y escape HTML preservados.
- Cierre: suite backend, formato/lint, documentación, revisión fiscal final
  canónica, CI completa y QA visual del candidato exacto. El ensayo previo
  no certifica el SHA que incorpore esta reparación.
