# PF-02 · Fecha fiscal al solicitar autorización

Diseño de nivel 2. Aplica el [checklist fiscal](fiscal-change-checklist.md).
Se mantiene la [ventana del proyecto](../arca-ws/NOTAS.md) por concepto.
El reloj argentino determina el día de comparación. La fecha del comprobante
siempre proviene de la solicitud confirmada.

## Alcance y orden

- La API de comprobantes, la emisión de grupos unitarios y el reintento de
  fallidos comparten la emisión individual. El procesamiento de lotes, en
  línea o por worker, también puede enviar varios registros en un pedido.
  Los trabajos aceptados conservan su autorización. Una nueva acción exige
  los permisos vigentes. El recuperador de tareas interrumpidas no obtiene
  permiso para emitir. No hay scripts con otra llamada de emisión.
- Conservar el control de emisor, identidad, certificado, confirmación fiscal,
  clave y contenido, y la relectura de resultados anteriores antes de
  validaciones mutables. El cambio no modifica la fecha, los conceptos,
  receptores, ítems, importes, asociados, puntos, números ni la evidencia.
  No se modifica el esquema, la migración histórica ni la interfaz.
- Conservar la validación inicial y comprobar de nuevo **cada** fecha y
  concepto después del control de numeración y del cotejo de evidencia,
  antes de registrar el inicio. Un solo detalle fuera de plazo detiene el
  pedido completo. No recortar, renumerar ni rehacer la selección.
- Repetir el control después de registrar el inicio y, en el hilo de
  transporte, justo antes de invocar `FECAESolicitar`. El último control
  cubre la espera del ejecutor y usa los datos del pedido SOAP. También
  protege el transporte de la [reanudación](pf-02-reanudacion-reservas.md).
  No modifica las consultas ni introduce otro llamado remoto.

## Estados e interrupciones

Antes de registrar el inicio, aplicar el cierre local vigente de validación
con intento `fallido_verificado` y guarda `cerrada_pre_arca`. Conservar la
fecha, los números planificados y la causa. Las filas y contadores se
actualizan por el circuito habitual. Conservar los comprobantes anteriores.

Tras el registro durable, incluso si el plazo vence durante ese commit o
en la cola de transporte, detener el pedido y mantener la reserva para
reconciliación. No borrar marcas de inicio ni presentar un rechazo de ARCA.
Una consulta sin autorización no libera la reserva. Un corte o fallo de
persistencia conserva las reglas de recuperación y reconciliación vigentes.
Las guardas, el bloqueo por serie, el control de titularidad y las
restricciones de unicidad mantienen su alcance en SQLite y PostgreSQL.

Después del despacho no volver a evaluar la fecha para interpretar el
resultado. Conservar las autorizaciones, rechazos e incertidumbres bajo los
controles actuales. Nunca repetir automáticamente una solicitud de CAE.

## Pruebas previstas

Con reloj controlado y dobles sin red, cubrir los extremos inclusivos de
productos, servicios y mixtos, medianoche argentina, cambio de año, fechas
distintas en un bloque, control antes y después del registro, espera del
transporte, autorización recibida al día siguiente y recuperación posterior.
Reutilizar la cobertura de confirmación y clave ausentes, repetición y
conflicto, exclusión concurrente, aislamiento entre emisores, errores antes
y después del envío, cierre de grupos, reintento y numeración reservada.
Ejecutar las pruebas del cliente SOAP y la revisión independiente del cambio.
