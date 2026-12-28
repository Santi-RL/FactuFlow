# Validación preventiva y resultado de lotes

## Alcance fiscal y orden de operaciones

La carga de un Excel nuevo en producción comprueba los puntos de venta con
`FEParamGetPtosVenta` una vez por archivo y emisor. Usa el certificado activo
del ambiente, después de verificar la identidad del archivo, el emisor, la
estructura y las opciones explícitas. La consulta ocurre sin escrituras del
lote ni bloqueos sobre sus puntos. Homologación conserva el flujo local por
las respuestas vacías documentadas de ese ambiente.

Se aplica la política de punto fijo o por archivo antes de comparar. Un punto
ausente, bloqueado, de baja o sin modalidad CAE compatible deja el grupo con
error, sin solicitud emitible. Un listado inconsistente, vacío o no disponible
impide registrar el lote y conserva el archivo anterior. El reemplazo del hash
de un archivo fallido y la creación del nuevo lote comparten transacción y
restricción de unicidad. No se sincronizan puntos ni se actualizan marcas de
comprobación, revisiones, evidencia o preferencias.

La validación y el resumen consultan los intentos bloqueantes de la misma
empresa, punto y tipo para grupos válidos. El aviso es transitorio. La UI
inhabilita la emisión mientras persista y lo recalcula al actualizar el detalle.
No se resuelve un intento vencido al leer. El control definitivo de emisión
conserva la autoridad ante carreras o cambios posteriores a la validación.

## Invariantes y pruebas

- Solo cambian el alta, el resumen y la presentación del lote. No hay migración
  ni modificación de la emisión individual, el procesamiento, los reintentos,
  el worker, la verificación o la reanudación. Se conservan la autorización
  por emisor, la fecha explícita, el contenido, el control de duplicados y la
  confirmación irreversible. La lectura no crea una operación ni solicita CAE.
- Mantener el índice único de reservas activas, la clave idempotente, el orden
  de replay y el alcance de las operaciones ya aceptadas. Una interrupción con
  posible autorización exige verificación. No habilitar reenvíos automáticos.
- Probar con ARCA simulada los puntos fijos y por archivo, listado inválido,
  indisponibilidad, archivos repetidos, separación por serie y emisor, recarga
  tras reconciliar y validación con reserva abierta. En PostgreSQL verificar la
  reanudación concurrente, el contenido y los números originales, la pérdida
  de respuesta y la ausencia de reenvío en replay. Conservar la cobertura de
  claves, confirmaciones, rechazos y persistencia posterior al CAE.
- En la pantalla distinguir validación, cola, procesamiento, fallo total,
  autorización parcial, resultado incierto y cierre. Solo mostrar avance
  mientras haya trabajo activo. La verificación conserva su acción separada.
