# PF-02 · Reanudación de numeración reservada

Diseño fiscal del 28/12/2026. Nivel 2. Aplica el [checklist fiscal](fiscal-change-checklist.md)
al [contrato de recuperación del lote](pf-02-04-reconciliacion-integral-design.md#recuperación-moderna-de-lotes).

## Frontera y consumidores

El plan de la API es de lectura. Solo la confirmación expresa del tramo
puede alcanzar `FECAESolicitar`. Verificar consulta por número y nunca envía.
La emisión inicial, el worker, el reintento de fallidos, la recuperación de
trabajos interrumpidos, la emisión individual y los scripts no adquieren
permisos de reanudación. Ningún control modifica importes, ítems, receptor,
asociados, fecha explícita, serie, comprobantes, permisos ni certificados.

Riesgos principales: duplicar un envío, cambiar su contenido, ignorar un cambio
real del punto o inmovilizar la reserva al fallar una consulta. La ausencia de
CAE o el mero paso del tiempo nunca prueban que no hubo transmisión.

## Comprobaciones equivalentes del punto de venta

Decisión del 28/12/2026. Mantener los controles comunes de elegibilidad,
vigencia, preferencia local y contención. En la reanudación y en la
[selección acreditada de los nunca enviados](pf-02-remanente.md#reapertura-y-comprobación-del-punto-de-venta),
aceptar que cambie el identificador de revisión si desde la original hasta la vigente
existe una serie consecutiva de verificaciones positivas de WSFE con la
misma evidencia técnica, clasificador vigente, emisor, CUIT, ambiente, punto,
número y revisión fiscal. Conservar el actor y el instante de cada observación.
Una constancia seguida de WSFE, una discontinuidad o una comprobación
intermedia incompatible requieren revisión, aunque el estado final sea positivo.
No modificar la referencia de la guarda ni las solicitudes originales.

Antes de confirmar se consulta además `FEParamGetPtosVenta` con el cliente
del emisor acreditado, sin sincronizar. La baja, el bloqueo, la ausencia,
una respuesta ambigua o una modalidad no habilitada impiden el envío.
Registrar las dos referencias de revisión. Probar renovación idéntica,
fuente antigua, cambio intermedio, salto, cambio real, respuesta negativa
o fallida y recuperación de CAE aunque corresponda bloquear un envío.
Las demás rutas mantienen la comparación de revisiones vigente.

## Orden y estados

1. Verificar acceso por emisor. La repetición de una confirmación ya registrada
   relee la misma operación antes de volver a consultar ARCA. La misma clave
   con otro contenido es un conflicto.
2. Contrastar selección, evidencia original, guardas y números consecutivos.
   Cotejar el correlativo con `FECompUltimoAutorizado`, el prefijo autorizado
   con `FECompConsultar` y el límite con `FECompTotXRequest`. No reanudar si
   falta registrar un CAE anterior. Exigir huella, fecha y punto vigentes.
3. Antes de guardar la confirmación, serializar por operación y releer lote,
   grupos, intentos, acceso, duplicados, punto y confirmaciones. En PostgreSQL
   bloquear la operación con las filas del grafo. En SQLite tomar la escritura
   antes de la relectura. No retener estos bloqueos durante llamadas remotas.
   Mantener las restricciones de unicidad y la reserva original, sin migración.
   Una revocación antes de confirmar impide actuar. La confirmación ya
   persistida autoriza exclusivamente ese tramo, incluso si después se revoca
   el acceso. Toda verificación posterior vuelve a comprobar permisos.
4. Registrar la confirmación antes de transmitir. Si su commit es ambiguo,
   no enviar. Volver a consultar el correlativo y comprobar el plazo con cada
   concepto. Si el control falla antes de invocar el envío, dejar evidencia
   durable específica de esa confirmación. No tocar la guarda, liberar
   numeración ni convertir los intentos originales en fallidos.
5. Solo una interrupción acreditada antes del envío permite preparar otra
   confirmación del mismo tramo con plan y clave nuevos. El plan anterior
   caduca. La clave usada sigue identificando su operación. Un corte del
   proceso sin esa evidencia, una confirmación histórica o una respuesta
   ambigua después de invocar el envío siguen exigiendo verificación.
6. Tras invocar el envío, conservar la reconciliación por comprobante y el
   cierre transaccional de grupo, filas y contadores. Una respuesta perdida,
   un rechazo sin verificar o un fallo de persistencia jamás habilitan otro
   envío automático. El remanente nunca enviado sigue separado.

## Recorrido administrativo y consulta durable

La pantalla del lote usa la misma API y la misma confirmación fiscal de
la reserva. El plan se calcula exclusivamente desde la evidencia congelada
del tramo y su huella. Presentar tipo, fecha, punto, números, receptor,
concepto, descripciones y totales por moneda. No duplicar esos datos en el
historial de eventos. Si se acreditó un prefijo aún no registrado, verificar
antes de ofrecer el siguiente tramo. No mostrar una confirmación ante un
resultado incompleto. Descartar planes y respuestas al cambiar de lote,
operación o emisor. Solo la acción expresa de confirmar usa la ruta de envío.
Probar cancelación, doble clic, cambio de contexto y error de transporte.

El botón de verificación puede encargar un recorrido de solo lectura fiscal
por el lote, con el actor y el emisor que lo pidieron. El worker vigente
atiende una página por ciclo después de la cola de emisión. Conservar el
cursor durable, impedir el doble avance y no repetir rondas indefinidamente.
Un corte después de guardar un CAE permite volver a consultar, nunca solicitar
CAE. Sin worker, conservar la verificación por página. Al revocar el permiso
interrumpir la tarea, sin atribuir la acción a otro operador. Un resultado
incierto no se convierte en rechazo. Probar reinicio, solicitudes repetidas,
revocación, consulta inconclusa y acceso cruzado con dobles sin conexión.
Conservar la separación del remanente. Su corrección o cambio de fecha y la
selección de fallidos pertenecen a los cortes siguientes.

## Comprobación previa a la integración

Con dobles fiscales y fechas explícitas, cubrir éxito, plan desactualizado,
clave y aceptación ausentes, misma y distinta clave, dos operadores, acceso
revocado, otro emisor, agotamiento del plazo en la última consulta,
correlativo cambiado, caída antes de transmitir y pérdida de respuesta
posterior. Simular pérdida del registro de interrupción y confirmar el
bloqueo conservador. Probar relectura en otra sesión y tramos sucesivos en
PostgreSQL desechable. Mantener las pruebas de recuperación individual,
reintentos y guardas. No cambiar contratos de migración ni inferir un estado
nuevo para datos anteriores. Revisar el cambio completo con `autoreview`.
