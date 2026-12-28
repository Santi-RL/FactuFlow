# Portafolio activo de desarrollo

Última revisión: 28/12/2026

Estado: VIGENTE.

Este documento conserva el inventario completo del trabajo aceptado y sus
dependencias. `ROADMAP.md` selecciona y ordena sólo las próximas iniciativas.
La severidad de una herramienta no sustituye la validación ni la prioridad de
producto.

## Estados

- **Ahora:** próximo trabajo ordenado en el roadmap.
- **Después:** aceptado y dependiente de «Ahora».
- **Más adelante:** válido, sin compromiso inmediato.
- **Cerrado:** se consulta en changelog, diseño o archivo; no se desarrolla de
  nuevo sin evidencia.

## Líneas activas

Un PF puede contener cortes distintos: la prioridad corresponde al resultado
concreto, y el horizonte no convierte toda la línea en una dependencia previa.
La secuencia de ejecución se toma del roadmap, no del orden de estas filas.

La [puerta de release y despliegue](../../ROADMAP.md#puerta-de-release-y-despliegue)
rige cada corte destinado a producción. Reutiliza los controles PF-16 y los
contratos operativos PF-11/PF-15 aplicables al rango aceptado, sin convertir sus
evoluciones futuras en requisitos del corte ni alterar las prioridades de
esta tabla. El dossier conserva la evidencia; el plano de control acredita
la operación productiva.

| Línea | Estado | Prioridad | Resultado buscado | Dependencias / detalle |
|---|---|---|---|---|
| PF-13, fidelidad del receptor | Cerrado | P1 fiscal | Conservar identificación y condición explícitas; admitir CF identificado con CUIT/CUIL | [Contrato acotado](pf-13-receptores-importacion-design.md); preserva RG 5616, duplicados, historia e idempotencia |
| PF-03/PF-13, admisibilidad y revisión | Cerrado | P1 fiscal | Tasas efectivamente soportadas y revisión igual al cálculo decimal | [Importes/previsualización](pf-03-04-importes-previsualizacion-design.md); preserva PF-03B; categorías P2 pendientes |
| PF-02/PF-04, recuperación legacy | Cerrado | P1 fiscal | Comparación fiscal suficiente antes de reconstruir/vincular; CAE y reserva conservados ante diferencias o evidencia insuficiente | [Reconciliación](pf-02-04-reconciliacion-integral-design.md); guardas modernas intactas |
| PF-11/PF-15, recuperación del candidato | Cerrado | P1 | Cierre del corte aceptado; conservar el respaldo y las escrituras posteriores según cada operación | [Contrato implementado](pf-11-15-recuperacion-trazabilidad-design.md); dossier y evidencia por operación en el plano de control; no garantiza cobertura actual |
| PF-04, representación PDF | Cerrado | P1 fiscal | IVA guardado visible en A/B y detalle sin superposición | [Contrato y límites](pf-04-pdf-representacion-fiscal-design.md); ensayo y QA aprobados, puertas de publicación en el dossier |
| PF-04/PF-17/PF-13, notas individuales | Cerrado | P1 por bloqueo operativo | NC/ND desde factura autorizada y desde «Nuevo comprobante», con asociado y revisión comunes | [Notas](pf-04-17-notas-guiadas-design.md); evidencia mínima y preparación compartida; originales externos verificables por WSFE |
| PF-18/PF-17, descargas PDF y ZIP | Cerrado | P3 administrativa | Descargar desde cada fila o reunir la selección individual/todos los resultados filtrados en un ZIP completo | [Contrato implementado](pf-18-17-descargas-pdf-design.md); permisos e historia vigentes, sin archivo permanente; operación en el plano de control |
| PF-17/PF-13, formato argentino y claridad visible | Cerrado | P3 administrativa | Fechas y números argentinos en formularios, reportes, PDF y ejemplos de plantillas | [Diseño de ambos cortes](pf-17-13-formato-argentino-design.md); precio unitario de facturas y notas implementado |
| PF-04/PF-17, atribución del ranking | Más adelante | P2 administrativa | Separar ventas sin receptor identificable y evitar atribuirlas al primer nombre | Identidad fiscal por tipo y número, vínculo opcional y lecturas A-03; sin adelantar Ahora/Después |
| PF-05 | Más adelante | P2 fiscal | Reconstrucción histórica externa opcional, reanudable y con procedencia desde ARCA | PF-04; no bloquea emisión, padrón, notas ni reconciliación local |
| PF-02/PF-13/PF-17, recuperación de lotes | Ahora 1 | P1 | Recuperar desde el lote original y seguir la verificación en segundo plano, con un próximo paso comprensible para administración | [Aceptación del corte](#recuperación-de-lotes-de-emisión-masiva) |
| PF-13/PF-17, vencimiento desde Excel | Ahora, independiente | P2 operativa | Guardar la política y calcular el vencimiento de cada comprobante | [Perfil, validación y revisión de fechas](pf-13-plantillas-contables-design.md#vencimiento-desde-excel) |
| PF-17, ancho útil de emisión masiva | Ahora, independiente | P2 de usabilidad | Aprovechar el ancho desde «Validar archivo» sin desplazar controles ni recortar importes | [Matriz de pantallas y revisión local](pf-17-lotes-ui-design.md#ancho-completo-desde-validar-archivo) |
| PF-13/PF-17/PF-15, diagnóstico y corrección de fallidos | Ahora 3, alcance por delimitar | P2 operativa | Explicar el motivo por fila, seleccionar fallidos y corregir datos con trazabilidad interna | [Diseño y aceptación](pf-13-17-diagnostico-recuperacion-lotes-design.md) sobre la recuperación del lote original |
| PF-13/PF-17, plazo y remanente | Después 1 | P1 | Mostrar el plazo y preparar las filas nunca enviadas con otra fecha expresa cuando venza | Recuperación del lote original y validación fiscal común |
| PF-13/PF-15/PF-17, cierre y rendimiento | Más adelante | P2 | Cubrir todas las filas resueltas, identificar borradores sustituidos y medir cada etapa | [Seguimiento del lote](#recuperación-de-lotes-de-emisión-masiva) y vínculo interno de corrección |
| PF-09 | Ahora 2 | P2 elevable | WSAA coordinado y tickets cifrados; propiedad/rotación de certificados y ambientes | [Contrato WSAA](pf-09-wsaa-coordinacion-cache-design.md); seguridad y migraciones |
| PF-12 | Ahora 2 | P2 elevable | Constraints y migraciones reversibles para invariantes críticas | Acompaña cortes de dominio; no es migración masiva aislada |
| PF-14 | Ahora 2 | P2 | Contratos HTTP, errores y concurrencia CRUD coherentes | Consumido por UI, soporte y procesos largos |
| PF-18/PF-09, padrón | Después 2 | P2 fiscal/administrativa | Situación registral desde ARCA, actualización de clientes, alta de emisores y opción para completar receptores de Excel por CUIT | [Padrón](pf-18-09-padron-clientes-emisores-design.md); WSAA necesario y receptor/preparación comunes |
| PF-03/PF-04/PF-13, categorías de importes | Más adelante | P2 fiscal | Tasa cero, exento, no gravado, tributos y alícuotas con soporte completo | [Importes/previsualización](pf-03-04-importes-previsualizacion-design.md); PF-04/PF-12 |
| PF-10 | Más adelante | P2 | Exportaciones interrumpidas, protección de evidencia y espacio recuperado | PF-04, PF-11 y propiedad de artefactos |
| PF-11/PF-15, automatización posterior | Más adelante | P2 | Backups cifrados automatizados, retención, alertas y recuperación hacia un VPS nuevo | Recuperación operativa; diseño específico al abrir el corte e instalación en el plano de control |
| PF-13, plantillas y procesos largos | Más adelante | P2 fiscal/operativa | Interpretación contable verificable y lotes eficientes | PF-01/PF-03, garantías PF-12/PF-14 y UX PF-17; [plantillas](pf-13-plantillas-contables-design.md) |
| PF-13, alícuotas por fila | Más adelante, análisis | Sin prioridad de implementación | Evaluar columna «IVA %» frente a valor fijo con las tasas ya soportadas | Constructor existente, importes comunes y validación de neto/IVA/total |
| PF-16 | Más adelante | P2/P3 | Calidad dirigida por riesgo y puerta para distribución a terceros | CI actual y documentación viva |
| PF-17 | Más adelante | P2/P3 | UX administrativa, accesibilidad y recuperación de errores | PF-03, PF-07, PF-14 y PF-15 |
| PF-17/PF-13, consumidor final en emisión manual | Más adelante | Sin prioridad asignada | Permitir B/C con nombre sin exigir un número ficticio | [Identificación y aceptación](#consumidor-final-en-emisión-manual) |
| PF-18 | Más adelante | P2/P3 | P2: resumen mensual y cronología; P3: ícono de certificado, distribución e integraciones | PF-04/PF-15 para moneda e historia y PF-17 para UX; [dashboard](pf-18-dashboard-mensual-design.md); PF-10/PF-16 para distribución |

## Trabajo agrupado por línea

### Mantenimiento de dependencias

**Ahora, seguridad de Pillow.** Los dos avisos corresponden a
[CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9).
Al 22/12/2026, las versiones hasta la 13.0.0 inclusive están afectadas.
La división y el módulo enteros de `PIL.ImageMath` pueden interrumpir el
proceso al operar sobre imágenes no confiables. La revisión del código y de
las dependencias instaladas no identificó llamadas a esas operaciones.
WeasyPrint y `qrcode[pil]` requieren Pillow. El proyecto ya integró la
[corrección en el código fuente](https://github.com/python-pillow/Pillow/pull/10641).
Usarla antes de la publicación exigiría compilar y mantener un paquete
propio para cada plataforma y verificar su procedencia.

Aplicar la [excepción temporal](security.md#excepción-temporal-de-pillow)
solo mientras se cumplan sus condiciones. Para cerrar, verificar la versión corregida en
[PyPI](https://pypi.org/project/Pillow/), actualizar el pin, comprobar
PDF y lectura de QR, repetir las auditorías y confirmar ambos avisos.

**Revisión trimestral, migraciones ordinarias.** Confirmar que cada cambio
aporta soporte o compatibilidad y validar por separado los siguientes usos.

| Dependencia y propuesta | Validación requerida |
| --- | --- |
| qrcode 7.4.2 a 8.2 ([#126](https://github.com/Santi-RL/FactuFlow/pull/126)) | Decodificar QR de facturas y notas de una y varias hojas, en descarga y ZIP. Cotejar los datos fiscales. |
| Pinia 2.3.1 a 4.1.0 ([#127](https://github.com/Santi-RL/FactuFlow/pull/127)) | Verificar sesión, cambio de emisor y aislamiento del estado de lotes. |
| Vue Router 4.6.4 a 5.5.1 ([#129](https://github.com/Santi-RL/FactuFlow/pull/129)) | Probar permisos, redirecciones, acceso directo y navegación al cambiar de emisor. |

Las actualizaciones de pytest y pytest-asyncio forman parte del mantenimiento
mensual. Revalidar la colección, los grupos de pruebas y la cobertura sobre
la base actualizada. Para cada unidad aplicar
la [política de Dependabot](security.md#propuestas-de-dependabot) y las
[auditorías de CI](change-quality-gates.md#alcance-de-la-auditoría-de-dependencias).

### Recuperación de lotes de emisión masiva

- **Ahora 1, P1.** Conservar juntos la reanudación desde el lote
  original y el seguimiento de su verificación. Reutilizar el
  [contrato de recuperación fiscal](pf-02-04-reconciliacion-integral-design.md#recuperación-moderna-de-lotes)
  y el [parche de reintentos seguros](pf-13-17-reintentos-seguros-parche.md).
  Conservar la reserva, la comprobación de duplicados y la confirmación fiscal
  del tramo. Preparar el resto en paralelo y habilitar su envío solo cuando
  la evidencia permita continuar.
- **Aceptación para administración.** Tras una interrupción, la persona puede
  retomar desde la lista o el detalle del mismo lote. Allí ve qué ocurrió,
  cuántos comprobantes se autorizaron, cuántos están por verificar, cuántos
  se rechazaron y cuántos faltan enviar. Según el estado, puede consultar el
  avance, revisar lo pendiente o confirmar el siguiente tramo habilitado.
  Conservar el motivo técnico en el historial de soporte y expresar el
  mensaje visible en lenguaje administrativo.
- **[Reservas, P1](pf-02-reanudacion-reservas.md).** PF-02 preserva la identidad original y la prueba de
  autorización. Distinguir una actualización equivalente del punto de un cambio
  efectivo, incluso si hubo cambios intermedios. Separar el corte acreditado
  antes de transmitir de la respuesta perdida. Una ausencia de respuesta o
  el tiempo transcurrido jamás justifican reenvío ni liberación.
- **Aceptación operativa.** Con ARCA simulada, probar una reserva mayor que
  el límite, dos operadores, pérdida de respuesta tras autorizar, cierre del
  navegador y reinicio. PF-13 continúa las consultas, registra cada CAE una
  vez y conserva la partición y el motivo. PF-17 muestra avance y revisión
  exacta del tramo, incluidos concepto, descripción, importes, fecha y punto.
  Verificar que otro emisor o un acceso revocado no permitan confirmar.
  Probar el cambio de día entre preparación y solicitud antes de ampliar el
  flujo de fechas. El nuevo envío de un tramo exige confirmación expresa.
- **Ahora 3, P2.** El [diseño de diagnóstico y corrección](pf-13-17-diagnostico-recuperacion-lotes-design.md)
  amplía el detalle de los rechazos y las acciones por fila. Reutiliza la
  verificación P1 y la selección de grupos del servidor. Preparar una
  corrección no permite cambiar un tramo reservado ni reenviar un resultado
  incierto.
- **P1, control junto al envío.** En el procesamiento ordinario de un lote
  de productos, una prueba sintética al límite de la ventana avanzó el reloj
  un día después de reservar. La solicitud llegó al simulador fuera del plazo.
  Delimitar la revalidación junto a la llamada antes de avanzar con los P2,
  sin liberar reservas inciertas ni modificar la fecha.
- **Después, P1.** Mostrar el plazo de la cola y preparar el remanente.
  El nuevo envío requiere confirmación de la fecha para la selección de filas
  nunca enviadas. Preservar período de servicio y vincular el nuevo intento
  con el origen.
- **Más adelante, P2.** Reutilizar el vínculo de las correcciones para que
  el historial interno muestre el motivo original y la factura autorizada que
  resolvió cada fila. Marcar los borradores sustituidos. Medir por separado
  los tiempos de cola, preparación, respuesta de ARCA y persistencia.

### Consumidor final en emisión manual

En «Nuevo comprobante», el formulario exige un número incluso cuando el
[contrato del receptor](pf-13-receptores-importacion-design.md) admite un
consumidor final sin identificar. Ajustar el formulario y la validación previa
de facturas B/C para aceptar un nombre sin DNI ni otro documento cuando
corresponda. Conservar el nombre en la solicitud y el PDF. Este cambio se
limita a la emisión manual y es independiente de las etiquetas en listados
y de la atribución de ventas en el ranking.

- Probar que se pueda continuar en los casos admitidos y que se exija la
  identificación al alcanzar el umbral vigente o por otro requisito fiscal.
  Mantener CUIT válido obligatorio en A y condición IVA explícita y compatible.
- Conservar los documentos informados, rechazar los inválidos y no deducir
  consumidor final por falta de número ni sustituir otra condición.
- Verificar con datos sintéticos, sin solicitar CAE reales. Preservar fecha
  explícita, confirmación irreversible, aislamiento por emisor, idempotencia y
  reconciliación. Aplicar el [checklist fiscal](fiscal-change-checklist.md).

### PF-11/PF-15

- **Implementado:** contrato de proyección privada y señal administrativa de
  respaldo, integridad, ensayo, copia externa y cotejos, sin garantía de cobertura
  actual; procedencia existente reutilizada, sin otro journal.
- **Cerrado para el candidato:** ensayo y cierre operativo aceptados;
  antecedentes en el [dossier](../project/releases/v0.3.8-candidate.md).
  Cada nueva operación conserva las exigencias de respaldo aplicable, ensayo
  y tratamiento de escrituras posteriores del
  [diseño operativo](pf-11-15-recuperacion-trazabilidad-design.md). La evidencia
  concreta vive en el plano de control; ni este cierre ni la señal de Sistema
  garantizan cobertura actual.
- **Más adelante:** automatización cifrada, retención, alertas y recuperación
  hacia un VPS nuevo. No es un requisito de automatización completo para cerrar
  el corte actual; sí conserva las exigencias de respaldo de cada operación.
- La QA de almacenamiento/compactación se coordina con PF-10 y los controles
  vigentes; no crea una tercera política de limpieza.

### PF-04/PF-05

- Instantáneas del emisor, moneda, IVA y datos históricos necesarios.
- Exactitud de PDFs, reportes, paginado y aislamiento.
- PF-04/PF-17, P2 administrativa, Más adelante: corregir la atribución del
  ranking. La clave actual usa el número sin tipo para receptores sin cliente
  vinculado; el número técnico «0» agrupa personas diferentes bajo el primer
  nombre. Propuesta: agregado explícito «Receptores sin identificar» separado
  del ranking individual, sin ocupar sus posiciones, y clave de identidad con
  tipo y número cuando ambos estén acreditados. No deducir identidad común
  desde el nombre ni convertir falta de evidencia histórica en un cliente
  conocido. Revisar el vínculo administrativo opcional sin alterar el snapshot
  fiscal; cerrar su contrato en una unidad propia antes de implementar.
  Aceptación: nombres diferentes con documento 99/0 no se atribuyen al primero;
  tipos diferentes con igual número permanecen separados; invertir el orden de
  comprobantes no cambia la atribución. Conservar totales decimales, notas de
  crédito, emisor/ambiente, separación y límite por moneda. Probar CF identificado,
  datos legacy incompletos y clientes vinculados; no migrar comprobantes ni
  recalcular importes. Se coordina con [A-03](a03-lecturas-fiscales-design.md) y
  [asociación opcional](pf-03-04-14-asociacion-cliente.md), sin reabrir sus cortes
  cerrados ni desplazar evidencia/reconciliación integral o WSAA/padrón.
- PF-02/PF-04: comparación legacy P1 implementada y recuperación integral P2 en cortes
  separados; usar solicitud congelada, conservar incertidumbre y coordinar
  grafo RECE. [Contrato de reconciliación](pf-02-04-reconciliacion-integral-design.md).
  Primer corte implementado: evidencia previa compartida por emisión individual,
  lotes y reintentos, verificación durable, lector/comparador puros y traslado v6;
  [contrato y aceptación](pf-02-04-reconciliacion-integral-design.md#primer-corte-p2-evidencia-previa-compartida).
  Segundo corte implementado: [lecturas históricas de emisor
  y punto de venta](pf-04-lecturas-historicas-design.md), reutilizando el vínculo
  del intento, con cobertura explícita y contención de PDF/QR ante evidencia
  no verificable. Conserva compactación y traslado vigentes. El
  [cierre moderno individual](pf-02-04-reconciliacion-integral-design.md#cierre-moderno-individual)
  verifica y recupera facturas y notas. La recuperación de lotes actualiza los grupos, las filas y el progreso de la selección en el cierre por comprobante.
- Importación histórica externa PF-05 opcional, Más adelante, con alcance,
  límites, journal y cobertura; no retrasa la recuperación local ni nuevos consumidores.

### PF-09/PF-12/PF-14

- Rotación y propiedad durable de certificados, TRA y caché WSAA.
- Corte prioritario: [coordinación y cifrado WSAA](pf-09-wsaa-coordinacion-cache-design.md),
  incluyendo API/worker, reinicio, corrupción y material de recuperación.
- Diferencias de homologación y producción sin asumir equivalencias.
- Constraints, carreras, errores posteriores al commit y unicidad.
- Mensajes HTTP previsibles y sanitizados.

### PF-10/PF-13/PF-16/PF-17/PF-18

- PF-10, P2. El resguardo con ZIP, confirmación de descarga y liberación
  ya existe en [Sistema](../api/README.md). Probar interrupción, abandono,
  reinicio y liberación repetida. Medir espacio efectivo y proteger la
  evidencia histórica, los archivos ajenos y las copias aún necesarias.
  Mantener la política vigente de conservación.
- PF-13, P2. Medir memoria, duración y almacenamiento por etapa. Reutilizar
  la cola existente y separar la eficiencia general de la verificación P1.
- PF-17, P3. Desde el editor del punto, consultar por serie y mostrar el
  momento de la consulta, indicando si no se obtuvo respuesta. El próximo número puede
  cambiar. La consulta no reserva, sincroniza ni solicita CAE.
- PF-18, P3. Delimitar cada integración por tarea de facturación, permiso,
  emisor y datos mínimos. Simplificar la instalación y verificar una demo
  reproducible con datos sintéticos.
- PF-03/PF-13: [importes y previsualización común](pf-03-04-importes-previsualizacion-design.md).
  El corte P1 cerrado corrige tasas convertidas a cero y diferencias de revisión sin
  cambiar redondeos; la ampliación P2 cubre categorías hasta PDF e informes.
  Preparación individual y muestra Excel comparten autoridad decimal.
- PF-18/PF-09, P2, Después 2: [padrón para clientes y emisores](pf-18-09-padron-clientes-emisores-design.md).
  ARCA acredita situación registral en una consulta fechada; deduplicar/agrupar,
  renovar anticipadamente y emitir con snapshot. En Excel, completar razón
  social/nombre y condición registral sólo al elegir la opción por archivo,
  desactivada por defecto; usar los datos aceptados en reportes y PDFs.
  Mantener bootstrap manual/PDF, permisos, evidencia histórica y CF identificado
  válido; no fallback fiscal a CF.
- PF-04/PF-17/PF-13, P1 por bloqueo operativo, corte individual cerrado:
  [notas individuales](pf-04-17-notas-guiadas-design.md), desde factura autorizada
  o «Nuevo comprobante», con asociado y alcance explícitos. Reutiliza validación
  de notas y revisión común; no implementa cuentas corrientes. Incluye originales
  externos verificables por WSFE en pesos y dentro de los importes soportados,
  sin importar historia ni prometer un saldo global disponible.
- PF-13, **P1 fiscal cerrado**: conserva documento/nombre y condición fiscal
  explícitos, admitiendo consumidor final identificado con CUIT/CUIL. Corrige
  la pérdida del documento y el rechazo general de CUIT con CF como una unidad;
  señala diferencias reales entre archivo y configuración. El
  [diseño de fidelidad del receptor](pf-13-receptores-importacion-design.md)
  concentra motivo, fuentes, transición legacy y aceptación; no modifica el
  contrato cerrado de duplicados ni reinterpreta el parche RG 5616.
- PF-13, con PF-17: constructor de plantillas e importación contable con
  `FC`/`NC`/`ND`, letra, CUIT y condición IVA por fila; guía de adaptación de formatos anteriores solo para nuevas cargas, requisitos condicionales,
  vista de interpretación y mensajes que identifiquen fila y columna. **P2,
  Más adelante**. Distinguir tipo y número de documento y mostrar la procedencia
  del receptor y de las fechas. Aceptar equivalencias inequívocas como
  «Monotributista» y «Monotributo» o «IVA Exento» y «Exento». Reutilizar la
  regla de receptor P1 y el vencimiento por comprobante. El
  [diseño de plantillas contables](pf-13-plantillas-contables-design.md)
  adjudica los hallazgos de la auditoría y conserva versiones, perfiles,
  importes, confirmación fiscal e idempotencia. No reabre el rediseño cerrado de
  lotes ni incorpora una segunda línea de constructor.
  Consume preparación común y consultas registrales anticipadas cuando estén
  disponibles; no exige terminar el rediseño UI ni consultar ARCA por cada fila.
- PF-13, **análisis sin prioridad de implementación**:
  evaluar la declaración de «IVA %» por fila para archivos con alícuotas
  distintas y el valor fijo para archivos homogéneos. El constructor ya admite
  ambos orígenes; analizar su uso y claridad antes de decidir cambios de
  configuración o UX. Limitar el análisis a 0 %, 10,5 %, 21 % y 27 %, con casos
  sintéticos y revisión de «Importe neto», IVA calculado y total de control.
  Conservar precisión, confirmación fiscal, snapshots y versiones históricas;
  no confundir tasa cero con las categorías fiscales pendientes. Este análisis
  no autoriza implementación ni modifica plantillas actuales.
- PF-18/PF-17, P2. Distinguir un error de lectura de cero ventas o de la
  ausencia confirmada de certificado, sin esperar los nuevos indicadores.
  Para el resumen mensual, cantidad y total en pesos del mes actual y anterior por fecha
  del comprobante, períodos explícitos y último comprobante con sus dos fechas.
  Las notas de crédito restan del importe, no de la cantidad. El
  [diseño del dashboard mensual](pf-18-dashboard-mensual-design.md) define
  cálculo, moneda, cronología, estados de consulta y pruebas; complementa
  PF-13 sin sustituir su control previo a emitir ni abrir otro motor de duplicados.
  El ajuste P3 del certificado es independiente: tilde de éxito para «Válido» e
  ícono/color coherentes para los demás estados; no espera nuevos agregados.
- PF-18/PF-17, P3 administrativa, corte de descargas cerrado:
  [descarga directa y ZIP desde Comprobantes](pf-18-17-descargas-pdf-design.md).
  Reúne ZIP y selección múltiple, incluyendo desde
  el listado los comprobantes provenientes de lotes. Agrega descarga junto al
  ojo, selección entre páginas y de todos los resultados filtrados; ZIP completo
  o ninguno, según la decisión funcional aceptada. Generación bajo demanda,
  permisos e historia comunes, temporales propios sin resguardo ni limpieza
  administrativa PF-10. Sin controlar el diálogo de guardado del sistema.
  Un botón específico de ZIP en Lotes permanece fuera de este corte y sólo
  reutilizaría la misma capacidad; no es otro motor o pendiente ZIP duplicado.
- PF-13, P2: tareas reanudables, trazabilidad masiva y límites de recursos.
- PF-16: cobertura de reportes/PDF y pruebas por riesgo (P2), verificación local
  y portabilidad de herramientas (P3 salvo bloqueo comprobado).
- PF-16/PF-17, P3, Más adelante: diagnosticar previsualización PDF en navegadores
  locales con un PDF sintético y API simulada. El servicio abre la ventana tras
  esperar la descarga y resuelve sin error cuando `window.open` retorna `null`;
  esto confirma la falta de aviso, no la causa de una ventana ausente en un
  navegador concreto. Evaluar apertura segura durante la interacción y una
  alternativa visible de descarga si no se puede abrir; conservar permisos,
  errores sanitizados y liberación del blob. Aceptación: apertura normal,
  bloqueo de ventana y error de descarga no dejan un botón sin resultado ni
  revelan datos privados. No cambia la representación fiscal del PDF ya cerrada;
  elevar prioridad sólo ante bloqueo operativo reproducido.
- PF-17: conectividad visible y recuperación/accesibilidad que afecten operación
  (P2); ayuda contextual y ajustes de texto/presentación opcionales (P3).
  [Observabilidad](operational-observability.md) conserva la señal de conexión.
- PF-17, P3, Más adelante: evitar avisos falsos de error en Clientes al limpiar
  una búsqueda y cambiar rápidamente de emisor. La carga puede terminar
  correctamente mientras aparece «No se pudieron cargar los clientes»; la
  causa debe diagnosticarse antes de corregir. Aceptación: con respuestas en
  distinto orden y cambios rápidos de búsqueda/emisor, mostrar sólo los datos
  del contexto vigente, sin avisos de fallo por cargas descartadas o exitosas,
  conservando los mensajes de errores reales y el aislamiento multiemisor.
- PF-17, P3, Más adelante: distinguir listas sin registros de filtros sin
  coincidencias en Clientes y Comprobantes. Aceptación: una búsqueda o filtro
  sin resultados comunica esa situación y permite limpiar los filtros; no
  afirma que faltan todos los registros ni invita a emitir el primer
  comprobante cuando existen otros fuera del filtro. Conservar el mensaje
  inicial de una lista realmente vacía y la consulta limitada al emisor activo.
- PF-16/PF-17, P3. Para el diálogo de duplicados, completar las
  comprobaciones adicionales de zoom real al 200 % y lector de pantalla del
  diálogo, y corregir detalles visuales menores sin impacto operativo o fiscal.
  Incluye el favicon que aún apunta a un recurso inexistente y la separación
  ajustada de etiquetas de condición IVA/domicilio del receptor en PDF,
  observados en el ensayo sintético de la próxima release.
  Incluye aclarar el resumen y la atribución de emisiones coincidentes todavía
  en curso, preservando su bloqueo.
  También unificar el estado del DTO cuando coexisten una coincidencia
  autorizada y una reserva ajena, sin alterar el bloqueo efectivo de API y UI;
  corregir las advertencias de filas de la proyección anterior para que sólo
  señalen grupos afectados, conservando el conteo y la evidencia v2 correctos.
  La falta de esas comprobaciones no se presenta como una aprobación de
  accesibilidad. Se conservan como puertas de salida la evidencia comprensible,
  el retorno seguro, el checkbox específico y los controles fiscales del
  [diseño de duplicados](pf-13-duplicados-lotes-design.md). Un defecto comprobado
  que impida utilizar esos controles se atiende antes de publicar.
- PF-17/PF-13, P3, cerrado en dos cortes. El
  [diseño de presentación](pf-17-13-formato-argentino-design.md) conserva la
  regla del precio unitario y los contratos de fechas, números y ejemplos.
- PF-17, P3, Más adelante: claridad del documento del receptor. La lista muestra
  directamente `cliente_documento`; su contrato no incluye tipo documental.
  Propuesta: usar «Sin identificar» cuando se acredite tipo 99, manteniendo el
  nombre existente y la condición IVA por separado. Si el antecedente carece de
  evidencia suficiente, mostrar «Sin documento informado», sin inferir CF ni
  corregir su identidad. Revisar lista/detalle y consumidores visibles con
  un criterio compartido; conservar «0» donde lo exija el intercambio técnico,
  los identificadores reales y sus ceros significativos. Aceptación: 99/0 sin
  documento numérico confuso, CF con DNI/CUIT/CUIL visible, nombre preservado y
  legacy ambiguo explícito. No reescribir base, hashes, solicitudes ni PDFs
  históricos. Incluir en el mismo horizonte P3 las tildes de Comprobantes y la
  coma decimal de etiquetas «10,5 %» y tamaños de almacenamiento. Esta mejora
  visual es independiente de la corrección P2 de atribución del ranking.
- PF-17, P3: períodos rápidos en Reporte de ventas, con «Mes actual», «Mes anterior»
  y rango personalizado. Conservar fechas visibles, generación explícita y
  aislamiento por emisor; [contrato y aceptación](pf-17-reportes-periodos-design.md).
- PF-17, P2, con trazabilidad PF-15: usuario de la última emisión confirmada visible
  en la tarjeta y cabecera del lote; actividad histórica desplegada únicamente
  al consultar ese lote. El [diseño de actividad](pf-17-actividad-lotes-design.md)
  distingue carga, emisión y acciones posteriores, comparte procedencia con
  PF-13 y conserva el historial compacto. No reabre el corte cerrado de PF-15.
- PF-17: preparación compacta de lotes, resumen de requisitos persistente y
  separación entre archivo en preparación, resultado e historial. Hacer explícito
  el tipo de comprobante del perfil y la procedencia efectiva de documento,
  condición IVA y fechas evita preparar FC con una configuración de NC o aceptar
  valores fijos sin advertirlos. **P2 de
  usabilidad operativa, Más adelante**; coordina con PF-13, PF-15 y PF-10 sin
  desplazar el orden vigente. El [diseño de UI de lotes](pf-17-lotes-ui-design.md)
  define una evolución nueva, conserva los cortes anteriores cerrados y exige
  revisión del diseño con el usuario en la aplicación local antes de publicar
  la implementación en el repositorio remoto.
- PF-17, P3: consulta opcional de último comprobante y próximo número dentro del
  editor de punto de venta. Preservar PF-02/PF-19; definir tipos consultables,
  estado de carga/error y alcance de `FECompUltimoAutorizado` antes de codificar.
  Una consulta no reserva número ni garantiza el próximo frente a otra emisión;
  no será una columna permanente ni un requisito previo a emitir.
- PF-18, P3: instalación simplificada, demo, compatibilidad, correo e
  integraciones, después de estabilidad operativa y la puerta para terceros
  de PF-16. No ampliar funcionalidades del producto por la vía de packaging.

## Hallazgos candidatos a delimitar

Estos hallazgos no modifican el orden aceptado ni autorizan por sí solos una
implementación. La corrección necesita una unidad y un alcance explícitos.

| Candidato | Evidencia y alcance propuesto |
|---|---|
| Mensajes de validación al iniciar sesión | Una respuesta estructurada `422` puede mostrarse como `Error: [object Object]`. Delimitar un mensaje comprensible y pruebas con entradas inválidas, preservando la validación del servidor. |
| Frontera de errores técnicos, PF-09/PF-12 | PDF está sanitizado; revisar respuestas ARCA/certificados y diagnóstico SQL sin parámetros sensibles. Conservar errores fiscales públicos controlados. [Auditoría](../project/analysis/auditoria-integral-2026-10.md). |
| Updates con `null`, PF-12/PF-14 | Validar campos obligatorios de clientes/emisores antes de persistir, conservando restricciones y rollback; no confundir ausencia con `null`. |
| Guía del wizard por ambiente, PF-09/PF-17 | Homologación necesita WSASS también en el paso de portal; propagar ambiente y comprobar ambas experiencias. |
| Autenticación, PF-12/PF-14 | SC-08 incorpora presupuesto previo a bcrypt y recuperación asistida que conserva cuentas, datos y permisos; [contrato y límites](sc-08-login-recuperacion-design.md). SC-11 vincula los tokens nuevos a la credencial verificada ante reset concurrente; conserva sesiones legacy válidas y sus límites en el [contrato SC-11](sc-11-login-reset-design.md). La publicación se acredita en el dossier v0.3.8. La política de contraseñas requiere una decisión separada. «Olvidé mi contraseña» queda como indicación futura sin prioridad en el [roadmap](../../ROADMAP.md). |
| Entorno de desarrollo, PF-16 | SC-10, P1 condicionado a acceso desde una red no confiable. Delimitar exposición y configuración local antes del próximo uso compartido; no inferir el estado productivo desde Compose de desarrollo. |
| Archivos externos, PF-13/PF-09 | SC-02 y SC-07, P2 preferentes: presupuestos de expansión/lectura XLSX y lectura/procesamiento de constancias PDF en cortes propios. Mantener el tamaño máximo de carga y el corte temprano de filas ya existentes. |
| Paquetes de traslado, PF-11/PF-12 | SC-01/SC-12, P2: procedencia comprobable fuera del paquete y presupuesto de importación. Requisito de la próxima importación autorizada; coordinar compatibilidad del driver, sin repetir un traslado existente. |
| Wrapper Windows de auditoría, PF-16 | SC-05, P2: ejecutar argumentos sin reconstrucción shell antes del próximo Clawpatch con contenido no confiable. Separado del mantenimiento de Actions. |
| Almacenamiento y certificados, PF-10/PF-09 | SC-06/SC-18, P2: proteger operaciones ante enlaces/cambios de raíz y delimitar concurrencia/ciclo de CSR en unidades separadas. Conservar certificados activos y la política de resguardo; no imponer borrado o vencimiento nuevos. |
| Transporte y registros, PF-09/PF-14/PF-15 | SC-13/SC-15/SC-16, P2: presupuesto SOAP sin reenvío ante incertidumbre, sanitización residual de reportes y minimización de logs. Coordinar SC-15 con la frontera de errores ya registrada; PDF está corregido. Cada contrato tiene su unidad, sin un refactor global. |
| Recursos de reportes, PF-04/PF-17 | SC-17, P2: reducir materialización y delimitar presupuesto/paginación donde corresponda. Preservar precisión A-01 y autoridad A-03; no limitar arbitrariamente períodos válidos. |

La [evaluación de Security Cloud y PR](../project/analysis/security-cloud-pr-2026-10.md)
conserva la evidencia fechada, los 18 casos, su adjudicación, condiciones y
aceptación propuesta. SC-09 tiene su reparación delimitada en las líneas
cerradas, independiente de la ampliación P2 de reconciliación. SC-03 y SC-14
ya tienen cobertura integrada; la receta
de SHA de SC-04 se corrige en setup y no crea otro parche futuro. SC-02 y
SC-15 conservan sólo su alcance residual. El hallazgo de calidad del control de
cobertura, separado del escaneo, salió del inventario activo y figura en las
líneas cerradas.

Estos candidatos entran al inventario para delimitar sus unidades. Los P1 son
prioridades propuestas; su posición respecto de «Ahora» requiere una
decisión explícita. La severidad del escaneo no cambia el orden vigente. El
dossier no sustituye al portafolio para el estado activo ni al plano de control
para producción. Refrescar los PR y su CI al abrir cada unidad.

La limpieza de guías, marcado PostgreSQL y código sin consumidores salió del
inventario activo; su evidencia está en el
[dossier de auditoría](../project/analysis/auditoria-integral-2026-10.md). Las
dependencias reales se consultan en manifests y lockfiles; nuevos usos del lector
PDF requieren reevaluar los avisos aplicables, sin mantener aquí una versión de
release como estado de instalación.

## Horizonte de operación asistida

PF-18 contempla un MCP futuro para consultar y preparar comprobantes o lotes
desde agentes. Reutilizar el caso de uso completo, incluidos controles que hoy
viven en routers, con autorización humana verificable del contenido exacto.
La [dirección de arquitectura](architecture-direction.md) conecta este horizonte
con los cortes de datos, preparación, persistencia y recuperación. No implica
implementación autorizada, calendario ni un plan detallado nuevo.

## Preparación para abrir cada corte

Los diseños específicos contienen decisiones de producto e invariantes, con
matrices de aceptación. Sus apartados pendientes son trabajo previo a codificar,
no capacidades ya implementadas. Las líneas generales necesitan delimitar una
unidad antes de convertirse en una tarea ejecutable.

| Corte | Fuente y preparación restante |
|---|---|
| Lecturas fiscales actuales | [Contrato A-03](a03-lecturas-fiscales-design.md): corrección implementada con bases contrastadas, cobertura explícita y totales/ranking por moneda. Categorías nuevas e importación externa conservan sus unidades futuras. |
| Fidelidad del receptor | [Contrato P1 cerrado](pf-13-receptores-importacion-design.md): identificación y condición explícitas, transición autorizada para nuevas importaciones; conserva lotes, snapshots y hashes históricos. Constructor y padrón siguen siendo capacidades futuras. |
| Admisibilidad, revisión y categorías | [Importes](pf-03-04-importes-previsualizacion-design.md): separar P1 de ampliación P2, contrato de preparación, tasas efectivas, lectura legacy y precisión inmutable. |
| Reconciliación | [Diseño](pf-02-04-reconciliacion-integral-design.md): comparación legacy P1, cobertura del snapshot y recuperación moderna P2; conservar ownership y guardas RECE. |
| Descargas PDF y ZIP | [Contrato implementado](pf-18-17-descargas-pdf-design.md): selección completa entre páginas, ZIP atómico, errores y recursos; cierres operativos en el plano de control. |
| WSAA coordinado/cifrado | [Diseño](pf-09-wsaa-coordinacion-cache-design.md): mecanismo multiproceso, claves, renovación, transición y recuperación; no requiere otro servicio. |
| Padrón de clientes/emisores | [Diseño](pf-18-09-padron-clientes-emisores-design.md): mapeo oficial, permisos del servicio, datos actuales frente a operación, caché/renovación y bootstrap del primer emisor. |
| Notas guiadas | [Contrato implementado](pf-04-17-notas-guiadas-design.md): original local/externo verificable, asociados y alcance total/parcial/ajuste; preparación y controles comunes. |
| Recuperación/trazabilidad | [Diseño operativo](pf-11-15-recuperacion-trazabilidad-design.md): productor y cobertura de evidencia, escrituras posteriores y permisos; evidencia de instalación en el plano de control. |
| Plantillas contables | [Diseño](pf-13-plantillas-contables-design.md): consumir la regla P1 de receptor; alias inequívocos, requisitos legacy, controles de importes y casos sintéticos. Sus reglas fiscales se verifican con fuentes oficiales antes de codificar. |
| Actividad de lotes | [Diseño](pf-17-actividad-lotes-design.md): fuente/orden de actor, cobertura histórica y consulta paginada. Reutiliza la procedencia mínima de duplicados, sin dependencia circular. |
| Dashboard mensual | [Diseño](pf-18-dashboard-mensual-design.md): fuente temporal, moneda histórica, agregados y cobertura; el ícono tiene aceptación independiente. |
| Reportes con períodos rápidos | [Diseño](pf-17-reportes-periodos-design.md): calendario e interacción definidos; verificar helper y consumidores al implementar. |
| UI de lotes | [Diseño](pf-17-lotes-ui-design.md): distribución final y totales disponibles; revisión del usuario en la aplicación local antes del primer push de implementación. |
| PF-04/PF-05 | Delimitar instantáneas, cobertura histórica y contratos de informes; después, diseño de importación externa opcional con procedencia, reanudación y aceptación. |
| PF-09/PF-12/PF-14 | Delimitar por dominio certificados/ambiente, garantía de persistencia o contrato HTTP; migración, consumidores, error, concurrencia y rollback según el corte. No exigir completar una plataforma entera. |
| Otras líneas generales | Automatización, distribución, eficiencia y consulta opcional: conservar alcance del inventario y cerrar diseño acotado, dependencias y aceptación antes de codificar. |

## Orden aceptado

La puerta previa de estabilización precede a capacidades nuevas; sus reparaciones
se delimitan por contrato, sin mezclar un refactor global. La fidelidad del
receptor P1, la admisibilidad/revisión y la comparación legacy están implementadas.
Recuperación/trazabilidad conserva su siguiente corte propio.
Tooling habilita la integración de runtime con CI verde; cada reparación fiscal
se integra por su propio contrato y checks. No se exige cerrar todos los P1 en
una única unidad ni se bloquea una reparación esperando su propio resultado.
Los cortes de notas individuales y descarga directa/ZIP tienen contratos
implementados; su publicación se consulta en sus dossiers y su operación en el
plano de control. La recuperación y la verificación de lotes forman una entrega.
Los [ajustes de carga masiva](../../ROADMAP.md#ajustes-independientes-de-carga-masiva)
son independientes de ese P1. Probar el cambio de día dentro de recuperación
para evaluar cualquier brecha antes de continuar con plataforma y diagnóstico.
La nueva preparación por vencimiento y el padrón mantienen sus dependencias.
La historia externa PF-05 permanece en «Más adelante» sin bloquear estos
consumidores. El constructor y las categorías completas son P2. El orden autoritativo está en el roadmap.
El parche RG 5616 cerrado se
consulta en su [contrato](rg-5616-condicion-iva-receptor-parche.md) y
[dossier fiscal](../project/releases/rg5616-condicion-iva.md).
La [validación de planificación](../project/analysis/confiabilidad-arca-roadmap.md)
conserva evidencia, fuentes y límites. Esta decisión de planificación
no implementa capacidades ni autoriza publicación, despliegue o emisiones.
Se conservan los requisitos de respaldo y recuperación de cada operación.
La publicación de duplicados se consulta en su dossier y no autoriza
a iniciar otra unidad ni incorpora el rediseño visual completo o la ampliación
del constructor.

## Dependencias que no deben romperse

1. PF-04 precede a PF-05.
2. PF-06/PF-07/PF-08 se implementan como una unidad end-to-end.
3. PF-12 acompaña los cortes que necesitan persistencia; no absorbe dominios.
4. PF-13 no optimiza volumen sacrificando PF-01 o PF-03.
5. PF-17 consume errores y señales de PF-14/PF-15; no crea colas fiscales
   offline ni reintentos automáticos.
6. PF-19D no reabre numeración PF-02 ni debilita las guardas PF-19 existentes.
7. Un hallazgo nuevo P0/P1 puede alterar el orden sólo después de validación y
   decisión explícita.
8. Duplicados, actividad y dashboard comparten autoría/cronología cuando aplique;
   implementar la evidencia mínima con el primer consumidor, sin exigir que las
   tres interfaces estén terminadas. El ícono y los atajos de fechas son cortes
   independientes de los nuevos agregados.
9. Preparación, categorías y reconciliación comparten representación fiscal
   mínima versionada; no crean tres cálculos ni cambian hashes históricos.
10. Padrón consulta anticipadamente con identidad autorizada; su estado actual
    no modifica solicitudes congeladas, CAEs ni evidencia histórica. Bootstrap
    del primer emisor no depende circularmente de certificados todavía inexistentes.
11. Notas consumen snapshot mínimo, cálculo y asociados comunes; no exigen
    reconstrucción histórica externa completa ni introducen cuentas corrientes.

## Líneas cerradas

En su momento, el mantenimiento de dependencias incorporó psycopg2-binary 2.9.13,
Vitest/coverage-v8 5.0.3, FastAPI 0.143.0 y SQLAlchemy 2.1.4, junto con la
migración conjunta de ESLint y sus reglas. Conserva los pools SQLite de
archivo/memoria, la protección de solo lectura PF-19 y los contratos fiscales.
El [dossier de mantenimiento](../project/analysis/dependencias-2026-10.md)
conserva alcance, pruebas y trazabilidad de PR. No cierra los hallazgos de
Security Cloud ni las otras líneas PF-12/PF-16, y no implica despliegue.

La migración de CI adoptó `actions/setup-python` 7 en sus consumidores,
conservando Python 3.11, caché y puertas completas. No cambia el runtime de
FactuFlow, no despliega ni cierra las actualizaciones restantes de dependencias.

La migración de lint del frontend incorporó ESLint 10.12.0 y @eslint/js 10.0.1, con
eslint-plugin-vue 10.11.1 y typescript-eslint 8.71.1. La migración conjunta
conserva cero warnings y mensajes públicos; los errores preservan su causa.

SC-09, adelantado con autorización antes de A-03, correlaciona cabecera y detalle
de WSFE y trata toda respuesta contradictoria como incierta. Conserva evidencia
atribuible, intentos, guardas y reservas; admite respuestas A/R legítimas y fecha
opcional ausente. El [contrato](sc-09-respuestas-wsfe-design.md) delimita el corte.
Este cierre de código no acredita cierre remoto de Security Cloud ni despliegue.

La puerta de cobertura del frontend aplica los mínimos globales originales y
comprueba con la CLI real el rechazo de cobertura insuficiente y la aceptación
de cobertura suficiente. Su contrato vive en [testing](testing.md#frontend) y
la evidencia de cierre en el changelog. Las versiones vigentes se consultan en el
[manifiesto](../../frontend/package.json) y su archivo de bloqueo. Las demás
líneas PF-16 siguen pendientes.

La capacidad A-01 está implementada mediante el [contrato de persistencia fiel](pf-03-04-14-persistencia-fiel-design.md):
representación exacta, migración en ambos motores y consumidores integrados, con
historia e incertidumbre intactas. A-03 cierra bases IVA y moneda en lecturas
actuales conforme a su [contrato](a03-lecturas-fiscales-design.md). El [dossier](../project/analysis/a01-persistencia-fiscal-fiel.md) conserva la evidencia.

La cadena vulnerable de construcción frontend se retiró con Tailwind 4.3.3.
El [contrato de navegadores](../../frontend/README.md#navegadores-compatibles)
conserva estilos y foco y acepta Firefox 128+. Las herramientas del backend
resuelven sus alertas con pytest 9.2.0, pytest-asyncio 1.5.0 y Black 26.10.1;
la auditoría Python abarca ejecución y desarrollo. Estos cortes no cierran la
evolución de calidad PF-16 ni acreditan una instalación productiva.

La asociación administrativa A-02 tiene un
[contrato compartido](pf-03-04-14-asociacion-cliente.md): ambigüedad conserva
snapshot y autorización sin una ficha arbitraria. No cierra todas las fallas
posibles de creación administrativa.

El contrato de [instantes operativos](pf-12-15-17-tiempo-operativo.md) comunica
UTC explícito y muestra hora argentina con compatibilidad para sus campos
históricos de procedencia UTC. No cierra la evolución de actores y eventos de
PF-15/PF-17 ni atribuye zona a antecedentes desconocidos.

El parche de emisión parcial y reintentos está implementado; su
[contrato](pf-13-17-reintentos-seguros-parche.md) y
[dossier](../project/releases/pf13-17-reintentos-seguros.md) conservan el alcance
y la evidencia. No cierra plantillas, eficiencia general ni el rediseño visual.

El corte de prevención de duplicados PF-13/PF-17 está implementado; su contrato
vive en [duplicados](pf-13-duplicados-lotes-design.md) y su publicación en el
[dossier](../project/releases/pf13-duplicados-candidate.md). Esto no cierra las
otras unidades de PF-13/PF-17 ni acredita el estado de una instalación.

PF-01, PF-02, PF-03A/PF-03B, PF-06/PF-07/PF-08 y
PF-19A/PF-19B/PF-19C/PF-19D están cerrados. El contrato
de PF-03B vive en [`pf-03b-items-importes-design.md`](pf-03b-items-importes-design.md).
El cierre multiemisor vive en
[`pf-06-08-permisos-multiemisor-design.md`](pf-06-08-permisos-multiemisor-design.md).
El cierre de PF-19D vive en
[`pf-19d-puntos-venta-authority-design.md`](pf-19d-puntos-venta-authority-design.md).
Su evidencia vive
en sus diseños, `CHANGELOG.md`, dossiers y auditorías. No se incluyen aquí sus
conteos de pruebas, SHAs ni cronología.

## Trazabilidad de la migración

Los 61 ítems pendientes y 30 en curso del roadmap anterior fueron adjudicados a
estas líneas o identificados como duplicados/históricos en
[`docs/project/history/documentation-audit-2026-08-29.md`](../project/history/documentation-audit-2026-08-29.md).
El snapshot completo permanece en
[`roadmap-through-2026-08-29.md`](../project/history/roadmap-through-2026-08-29.md).
