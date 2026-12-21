# PF-13/PF-17/PF-15 — diagnóstico y recuperación de lotes

Última revisión: 21/12/2026.

**Ahora 3, P2 operativa.** El alcance está pendiente de delimitación antes
de implementar. Primero se amplía el diagnóstico, después se habilita la
selección visual y por último se permite corregir los datos con seguimiento
interno.

## Resultado buscado

La persona usuaria debe entender qué ocurrió, a qué comprobantes afecta y qué
puede hacer a continuación, desde la aplicación. El diagnóstico y la resolución
no deben exigir descargar un Excel, acceder al VPS ni operar por API. Conservar
evidencia fiscal, selección exacta y confirmación irreversible.

## Relación con la recuperación del lote original

El [roadmap](../../ROADMAP.md) fija las prioridades. El
[portafolio](development-portfolio.md#recuperación-de-lotes-de-emisión-masiva)
detalla las dependencias. La pantalla comparte los estados y la evidencia del
lote durante todo el recorrido.

| Situación | Alcance |
|---|---|
| Interrupción o autorización pendiente | El P1 verifica en segundo plano y permite preparar el remanente. Cada tramo reservado conserva contenido, fecha y numeración. Solo se envía con evidencia suficiente y confirmación expresa. |
| Rechazo acreditado o grupo habilitado para reintento | Este P2 explica el motivo y permite elegir qué preparar. Una corrección genera una preparación distinta, sin modificar la reserva original. |
| Venció el plazo de emisión | El P1 de «Después» trata únicamente las filas nunca enviadas con una nueva fecha confirmada. Una corrección no habilita a cambiar la fecha de lo ya enviado. |
| Seguimiento posterior | El cierre por fila de «Más adelante» reutiliza el vínculo de corrección para cubrir todas las filas, identificar borradores sustituidos y medir tiempos. |

## Decisiones aceptadas

### 1. Diagnóstico primero

- Guardar código y texto de errores y observaciones de ARCA, resultado fiscal,
  ámbito, orden y sublote de origen. El cierre administrativo o un intento
  posterior no reemplazan la explicación del intento anterior.
- Mostrar el motivo concreto y la acción posible en lenguaje administrativo.
  El código técnico puede acompañar la explicación. Ante un problema con la
  situación de una CUIT, identificar al receptor y permitir copiar su documento
  para consulta externa, con permisos del emisor activo.
- Distinguir rechazo propio, comprobantes no procesados por un rechazo anterior
  del mismo sublote y resultado incierto. La clasificación operativa conserva
  el resultado fiscal recibido y no inventa un error propio.
- Vincular el remanente al comprobante que originó el corte solo si la respuesta
  completa y correlacionada lo acredita. Ante una respuesta incompleta o
  contradictoria, un tiempo de espera agotado o un posible CAE, conservar el
  estado incierto y reconciliar antes de reintentar.
- Separar archivo/configuración validados de autorización ARCA. Una validación
  local correcta no promete que ARCA autorizará todos los comprobantes.
- Identificar fila original del Excel y campo afectado cuando pueda determinarse.
  Conservar motivo fiscal y resolución administrativa como hechos distintos.
  No mostrar credenciales, trazas, SQL ni respuestas sin filtrar.

### 2. Recuperación selectiva desde la interfaz

- Seleccionar y excluir comprobantes por fila o conjuntos revisables, con alcance
  claro entre páginas. Mantener juntas las filas del mismo comprobante.
  Mostrar cantidad, importe, fechas, punto de venta y exclusiones de la
  selección antes de la confirmación vigente.
- Permitir preparar la selección sin emitir ni ponerla en cola. Seleccionar,
  revisar o corregir datos nunca solicita CAE.
- Ante un rechazo, ofrecer revisar o corregir los datos y preparar un reintento
  cuando corresponda. Explicar que repetir los mismos datos puede provocar el
  mismo rechazo. Ante un resultado incierto, ofrecer consultar y reconciliar.
- Reutilizar la selección de grupos admitida por la API y sus garantías vigentes.
  Conservar los controles y el motor fiscal compartido.
- Conservar motivos y resultado por operación. Distinguir el total del lote del
  alcance del último reintento. Mantener las exclusiones y las autorizaciones
  anteriores al actualizar la vista o cambiar de página.
- La selección no autoriza reintentos automáticos. Idempotencia, permisos,
  evidencia, snapshot y confirmación de fecha/PV se verifican sobre la selección
  efectiva antes de cada operación irreversible.

### 3. Corregir datos y conservar seguimiento interno

- Desde el fallo, editar los datos de una nueva preparación, comparar valores
  anteriores y propuestos y volver a validar antes de emitir. Evitar obligar a
  reconstruir un Excel pequeño o cerrar a mano por API.
- Conservar solicitud y resultado originales. Definir cómo versionar la nueva
  preparación sin editar comprobantes autorizados, snapshots, hashes ni
  intentos anteriores.
- Vincular origen, preparación corregida y comprobante que resuelve el caso,
  con actor, motivo y resultado. El cierre del original verifica una autorización
  compatible del mismo emisor y no solicita otro CAE.
- **El vínculo es exclusivamente de seguimiento interno.** Se consulta en la
  actividad del lote o una vista interna autorizada. La factura en listados,
  exportaciones ordinarias, detalle habitual y PDF no muestra el rechazo, un
  indicador de «corregida», el intento original ni referencias a esa corrección.
  No insertar el vínculo en descripción, observaciones ni campos fiscales.
- Esta corrección de un intento no autorizado no sustituye las referencias
  fiscales obligatorias de notas de crédito/débito ni convierte una factura
  emitida dentro de FactuFlow en una «reconciliación externa».
- Conservar nombre, documento y condición aportados. Cambiar CUIT por DNI o
  99/0 exige datos y una decisión explícita. Evitar inferir el tipo por longitud
  o convertir consumidores finales identificados en anónimos automáticamente.

### 4. Sin comprobación previa de APOC

No incorporar consulta anticipada de APOC, ni obligatoria ni opcional, como
parte de este flujo. No agregar una espera o paso adicional a cada carga para
prevenir ese rechazo. Conservar la respuesta de ARCA y explicar cómo corregir
los datos o verificar la situación externamente cuando corresponda.

La futura opción de completar datos con el [padrón](pf-18-09-padron-clientes-emisores-design.md)
conserva su alcance propio y tampoco incorpora APOC.

## Coordinación y límites

- Reutilizar los [reintentos seguros](pf-13-17-reintentos-seguros-parche.md)
  para la selección en el servidor, la cola durable, las reservas, la repetición
  idempotente y los estados inciertos.
- El [contrato de reconciliación](pf-02-04-reconciliacion-integral-design.md)
  rige la evidencia de respuesta y los vínculos entre intentos. Conservar la
  incertidumbre y la historia sin exigir la reconstrucción externa PF-05.
- La [UI de lotes](pf-17-lotes-ui-design.md) concentra accesibilidad y revisión
  local con el usuario. La [actividad](pf-17-actividad-lotes-design.md) distingue
  el lote completo de la selección de cada operación.
- Las [plantillas](pf-13-plantillas-contables-design.md) y la [regla del
  receptor](pf-13-receptores-importacion-design.md) determinan el origen y la
  validación de los datos. Un rechazo no permite descartarlos.
- PF-14 conserva los contratos HTTP y de errores. PF-16 aporta pruebas de regresión.
  Ninguna parte autoriza pruebas fiscales reales, publicación o despliegue.

## Aceptación mínima antes de implementar

| Escenario sintético | Resultado exigido |
|---|---|
| Aprobados, rechazo con código y sucesores no procesados | Se identifican motivo, origen y sucesores. Los aprobados se conservan intactos. |
| Rechazo al inicio, medio o final de varios sublotes | Cantidades, importes, fila y sublote correctos, sin inferencias entre respuestas |
| Error, observación y cierre posterior | Código/texto anteriores permanecen junto al hecho administrativo |
| Selección parcial y exclusiones entre páginas | Alcance exacto visible y verificado por el servidor. Preparar no emite ni encola. |
| Doble clic, repetición y selección modificada | Una sola operación. Los cambios invalidan la confirmación anterior. |
| Respuesta incompleta o contradictoria, tiempo de espera agotado o CAE posible | Se conserva la incertidumbre sin ofrecer repetición automática. |
| Corrección explícita de receptor o fecha en una nueva preparación | Comparación y nueva validación con la solicitud anterior intacta |
| Resolución mediante otro comprobante | Vínculo interno y cierre trazables. Factura y PDF sin menciones operativas. |
| CF con CUIT/CUIL/DNI o documento 99/0 | Nombre y condición preservados, sin cambios automáticos para sortear rechazos |
| Carga ordinaria o rechazo 10195 | Diagnóstico y acción concretos sin consulta previa de APOC ni paso nuevo |
| Cambio de emisor o permisos | No se aplican selecciones ni respuestas de otro contexto |

Antes del desarrollo, cerrar el esquema mínimo de respuesta durable, la
clasificación acreditable del remanente, el versionado de corrección y el vínculo
interno. Completar el [checklist fiscal](fiscal-change-checklist.md) y probar
errores, concurrencia, reinicios e incertidumbre. Aplicar las
[puertas de calidad](change-quality-gates.md) de nivel 2 al implementar.
