# PF-02/PF-13/PF-17 · Comprobantes nunca enviados

Diseño de nivel 2 según el [checklist fiscal](fiscal-change-checklist.md).
El [contrato de recuperación](pf-02-04-reconciliacion-integral-design.md#evidencia-para-distinguir-un-grupo-sin-enviar)
sigue determinando qué grupos quedaron sin enviar en una operación.

## Selección y límites

La vista previa desde el lote original es de lectura. Recalcular la selección
al abrirla y al terminar la verificación permite retomar desde otro navegador.
No crear borradores desconectados, modificar el Excel, consultar ARCA,
reservar números ni aceptar confirmaciones mientras haya incertidumbre.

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

Hay dos caminos que deben distinguirse. Con la misma revisión del punto,
el reintento admite el material original. Si al abrir el lote se actualiza
la comprobación de ARCA, incluso con datos equivalentes, la reserva puede
continuar bajo su propio contrato. La vista del remanente todavía ofrece
confirmar, pero el reintento exige el identificador de revisión original y
responde con conflicto sin encolar. El ensayo documenta esta limitación.
No autoriza a omitir controles, cambiar la evidencia original o trasladar
automáticamente la decisión sobre reservas a una emisión nueva.
