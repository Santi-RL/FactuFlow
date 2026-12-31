# PF-02/PF-13/PF-17 · Comprobantes nunca enviados

Diseño de nivel 2 según el [checklist fiscal](fiscal-change-checklist.md).
El [contrato de recuperación](pf-02-04-reconciliacion-integral-design.md#evidencia-para-distinguir-un-grupo-sin-enviar)
sigue determinando qué grupos quedaron sin enviar en una operación.

## Selección y límites

La vista previa desde el lote original es de lectura. Recalcular la selección
al abrirla y al terminar la verificación permite retomar desde otro navegador.
Mientras haya incertidumbre, la revisión es local. No crear borradores
desconectados, modificar el Excel, consultar ARCA, reservar números ni
aceptar confirmaciones en esa etapa.

Comprobar el acceso al emisor, la operación propietaria, la selección, los
grupos y filas, los intentos y guardas, la generación de duplicados y la
partición durable. La falta de número o de CAE por sí sola nunca alcanza.
Excluir rechazados, comprobantes vinculados, el tramo reservado y cualquier
intento anterior sin cierre acreditado previo al envío, incluso un rechazo
anterior de otra operación. Ante evidencia insuficiente, impedir el envío.
Un antecedente histórico sin prueba no se completa por migración.

Mostrar destinatario, referencia y filas del Excel, fecha, concepto, período,
vencimiento, punto de venta, tipo, descripciones e importes por moneda. Usar
el contenido confirmado y la preparación decimal de emisión. Conservar
fecha y demás datos originales. Una fecha fuera de plazo impide confirmar
el conjunto. El cambio de fecha y la edición de filas quedan separados.

## Transiciones y concurrencia

1. Con la verificación abierta sólo se puede revisar. Para ofrecer la
   confirmación, acreditar el cierre del lote y de su operación, las guardas
   cerradas y el resultado persistido sin pendientes. No modificar la
   elegibilidad de una reserva ni la reconciliación individual o por lote.
2. La confirmación irreversible usa el reintento en segundo plano con
   selección explícita no vacía, origen, fechas, puntos y huella del contenido.
   Conservar clave idempotente y control de duplicados. La misma clave con
   otro contenido es conflicto. El resultado existente se lee antes de
   controles mutables para impedir que un replay inicie otro envío.
3. Verificar nuevamente la selección completa al tomar el lote bajo los
   bloqueos de operación, grupo y lote del reintento. Preservar la comprobación
   de titularidad y el cambio condicional de grupos tanto en PostgreSQL como
   en SQLite. Registrar origen y destino en la misma transacción. Una carrera,
   revocación previa, cambio de selección o error de escritura no autoriza
   otro envío. La cola aceptada conserva su política de permisos.
4. Sólo el worker existente puede ejecutar esta selección y alcanzar
   `FECAESolicitar` por la vía unitaria o por bloque. Sin cambios de contrato
   en el reintento general, confirmaciones, numeración, control de plazo,
   certificados, tareas interrumpidas, scripts ni recuperación. Conservar las
   guardas y la conciliación ante solicitud incierta o CAE sin persistir.

### Confirmación simultánea del remanente

El riesgo es dejar grupos con reserva de duplicados sin que el worker
reciba el lote. La API de reintento en segundo plano con origen explícito
conserva el replay, la clave, el actor y la confirmación de fecha y punto.
Las consultas remotas terminan antes de tomar los bloqueos. Para publicar
la selección se toman los bloqueos locales por punto, la coordinación de
duplicados por emisor y ambiente y los bloqueos fiscales del reintento en
su orden habitual. En la misma transacción se vuelve a acreditar el
propietario, se evalúan las coincidencias y se persisten la reserva,
el vínculo, los grupos y la respuesta de la cola. Una advertencia que
requiere aceptación conserva su evidencia sin encolar ni reservar.

Un conflicto previo a la cola revierte la selección y permite revisar el
lote. Si el commit de la cola ya ocurrió, prevalecen el propietario y la
respuesta persistidos. No liberar reservas de otra operación, intentos ni
numeración ante errores ambiguos. El worker mantiene el segundo control
de duplicados y las protecciones de fecha, numeración y autorización.
El reintento general, la recuperación de un tramo reservado y los caminos
individuales no usan esta transición. No se modifican datos históricos.

Probar con dos sesiones PostgreSQL, dos usuarios y claves distintas que
lleguen juntos tras la confirmación fiscal. Debe ganar una sola operación.
Forzar también un error antes del commit, verificar que no persista una
reserva suelta y volver a confirmar. Cubrir replay, otra selección, pérdida
de acceso, vencimiento, cambio de evidencia y conciliación tras un corte.

## Pruebas

Con dobles sin red, cubrir A autorizado, B recuperado, C incierto y D nunca
enviado, con y sin cierre. Verificar totales, pérdida de evidencia, selección
alterada, otra empresa, permiso revocado, fecha vencida, doble confirmación,
clave y confirmación ausentes, relectura y conflicto. Mantener las pruebas
de reintento, concurrencia, rechazo, interrupción y reserva. En pantalla,
probar consulta durante la verificación, cancelación, cambio de contexto y
selección exacta, incluso fuera de la página visible. Revisar el cambio
completo con `autoreview`.

## Reapertura y comprobación del punto de venta

El ensayo integral usa PostgreSQL descartable, un servicio fiscal simulado y
sesiones independientes. Parte del lote interrumpido con la fecha, el punto
y el orden explícito de los grupos. Verificar en segundo plano, recuperar
la reserva después de perder la respuesta y confirmar el remanente desde
otra sesión. Cotejar número, destinatario, importe y CAE por grupo, además
de la cantidad de autorizaciones y del vínculo entre ambas operaciones.

Decisión de alcance. Aplicar a los nunca enviados del lote cerrado el
[criterio de continuidad de las reservas](pf-02-reanudacion-reservas.md#comprobaciones-equivalentes-del-punto-de-venta).
Preservar la referencia fiscal original de los grupos, la operación, los
intentos y las guardas. Solo la confirmación separada del conjunto probado
puede usar la equivalencia. Las rutas individuales, el reintento general,
la carga inicial y los scripts conservan la identidad estricta.

- Antes de ofrecer la confirmación y antes de aceptarla, comprobar localmente
  la serie y la historia completa y consultar los puntos habilitados de ARCA
  sin sincronizar. La consulta no solicita CAE. Si falta evidencia, cambió
  la fuente, hay un salto o falla la consulta, mantener la revisión sin botón
  de emisión. El control de duplicados conserva su aceptación independiente.
- Antes de encolar, volver a comprobar bajo bloqueo el acceso, el cierre,
  el material y la equivalencia. Registrar las referencias original y vigente,
  los puntos comprobados y las dos operaciones en la misma transacción.
  Una consulta remota nunca debe mantener estos bloqueos.
- Al reanudar el worker, exigir la operación y selección acreditadas.
  Revalidar la continuidad local, la consulta de ARCA previa a cada despacho
  unitario o por bloque y el control final antes de marcar el inicio.
  Mantener la protección de numeración e incertidumbre y la clave idempotente.
  No migrar evidencia histórica ni aceptar una revisión por antigüedad.
- Probar los dos recorridos del ensayo integral, cambio de fuente, salto,
  revisión negativa intermedia, cambio posterior a la vista, punto no
  disponible, caída de la consulta, controles al despachar, relectura y
  concurrencia. En pantalla, probar las dos páginas, casos mixtos, bloqueo y
  una nueva revisión tras un cambio de contexto.
