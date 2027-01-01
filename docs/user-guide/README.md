# Manual de usuario - FactuFlow

Última actualización: 04/11/2026

Este manual describe las capacidades aceptadas del producto, no el estado de una
instalación concreta.

El estado desplegado autoritativo vive en el plano de control `VPS Hostinger` /
`vps-admin`. No debe asumirse que una capacidad está operativa en una instalación
concreta a partir de este manual.

Las fechas visibles y las ingresadas manualmente por usuarios se expresan en
`DD/MM/AAAA`. Los formatos ISO quedan reservados a API, backend y ARCA.

Los horarios de carga, inicio y finalización de lotes, último ingreso y
actualizaciones se muestran en hora argentina, aunque el equipo esté configurado
en otra región. Las fechas fiscales y los vencimientos conservan su día original.
Cuando un antecedente histórico no tiene hora o zona acreditadas, la aplicación
informa ese límite en lugar de inventarlas.

## Contenido

1. Acceso al sistema
2. Emisor activo
3. Dashboard
4. Clientes
5. Comprobantes
6. Emisión masiva
7. Reportes
8. Certificados
9. Puntos de venta
10. Emisores
11. Usuarios
12. Sistema
13. Limitaciones actuales

## 1. Acceso al sistema

En una instalación local de Windows para desarrollo o QA, usar el acceso
`FactuFlow Local.vbs` ubicado en la carpeta del proyecto. Ese acceso inicia
FactuFlow en segundo plano sin dejar una ventana de PowerShell abierta, muestra
un ícono junto al reloj de Windows y abre el navegador cuando la aplicación está
lista. `FactuFlow Local.cmd` queda como acceso de compatibilidad.

Estados del ícono local:
- verde: FactuFlow está listo para usar
- amarillo: FactuFlow se está iniciando
- rojo: FactuFlow requiere atención

Desde el ícono junto al reloj podés:
- abrir FactuFlow
- consultar el estado del sistema
- reiniciar servicios
- detener servicios
- abrir logs
- salir del launcher local

Si el ícono queda rojo, usá `Estado del sistema` o `Abrir logs`. Los mensajes
están pensados para indicar si el problema está en el servidor local, la base de
datos, el frontend o un puerto ocupado por otra aplicación.

Si la pantalla de inicio de sesión indica que `FactuFlow no está listo para
iniciar sesión`, primero identificá qué acceso usaste. Si usaste el acceso
directo del escritorio que ejecuta `scripts\restart-local-dev.ps1`, volvé a
ejecutarlo y esperá que muestre `Backend OK` y `Frontend OK`; ese flujo no
muestra ícono junto al reloj. Si usaste el launcher `FactuFlow Local.vbs`, hacé
clic derecho en el ícono de FactuFlow junto al reloj de Windows y elegí
`Reiniciar servicios`. Luego presioná `Reintentar` en la pantalla.

En una instalación en VPS o servidor, no se usa el launcher local. En ese caso
se entra desde la URL publicada de FactuFlow. FactuFlow está pensado para poder
operar en un VPS pequeño, por lo que el servidor debe conservar solo los datos
necesarios para funcionar, auditar y recuperar la operación.

En una instalación VPS publicada, el acceso debe hacerse por HTTPS. Si la base
ya tiene usuarios, la opción `Configurar sistema` no aparece: los usuarios
nuevos se crean desde `Usuarios` con una cuenta administradora.

Luego:

1. Ingresar con tu correo electrónico y contraseña.
2. Si es la primera vez y no hay un usuario creado, usar la opción `Configurar sistema`.

Si se acumulan intentos de acceso, FactuFlow indica cuántos segundos esperar
antes de volver a intentar. Esa espera es temporal y no elimina la cuenta ni
los datos. Puede afectar a varios usuarios de una misma conexión si hay muchos
intentos seguidos.
Si olvidaste la contraseña, un administrador puede restablecerla desde
`Usuarios`. Si también se perdió el acceso administrativo, el responsable
autorizado de la instalación puede recuperar la cuenta por consola sin borrar
información. No hace falta volver a configurar el sistema ni restaurar la base.

En pantallas chicas, el menú lateral se abre con el botón de menú de la esquina
superior izquierda y se cierra desde el mismo botón o al elegir una sección.

La opción `Configurar sistema` solo aparece cuando la instalación no tiene
usuarios. Ese flujo crea el usuario administrador propietario inicial y el
primer emisor. Cuando ya existe al menos un usuario, el alta pública queda
cerrada: los usuarios nuevos se crean desde `Usuarios`, dentro de la aplicación.

## 2. Emisor activo

Todos los usuarios activos ven en el encabezado el selector `Emisor activo`.
Este modelo está pensado para contadores independientes o estudios chicos que
gestionan varios emisores desde la misma instalación, pero siempre trabajan con
un solo emisor activo por vez.

Todo lo que hagas en estas secciones queda asociado a ese emisor:
- dashboard
- clientes
- comprobantes
- emisión masiva
- certificados
- puntos de venta
- reportes
- nueva factura

Antes de emitir o consultar información, verifica siempre que el emisor activo sea el correcto.
Si cambias el emisor activo, las pantallas principales recargan la información
para mostrar solo datos de ese CUIT. En `Nueva Factura`, cambiar el emisor
recarga puntos de venta y limpia el cliente seleccionado. La vista previa se
habilita solo cuando FactuFlow pudo confirmar el próximo número.
Los detalles de cliente y comprobante, y el formulario de cliente, también
recargan su contexto: los datos del emisor anterior no se conservan en el
formulario ni se aplican al nuevo emisor. Si el registro abierto no pertenece
al nuevo emisor, vuelve al listado y selecciona el que corresponda.

El panel de numeración muestra emisor, punto de venta, tipo de comprobante,
último número guardado en FactuFlow, último número informado por ARCA y próximo
número. Si ARCA tiene comprobantes anteriores que no están en FactuFlow, verás
una advertencia, pero podrás continuar con el siguiente número de ARCA. Esta
política forma parte del contrato vigente de numeración individual.
Importar esa historia para completar informes será una función opcional
posterior y no es un requisito para emitir.

Si FactuFlow aparece adelantado respecto de ARCA, existe una emisión propia en
proceso o queda una respuesta incierta, la emisión continúa bloqueada. Además,
FactuFlow vuelve a consultar la numeración justo antes de solicitar el CAE. Si
otro sistema avanzó o esa consulta falla, no se solicita CAE: el número visible
se invalida y debes pulsar `Actualizar numeración`, revisar la vista previa y
confirmar nuevamente la fecha fiscal.

Si eliges Productos después de haber completado un período de Servicios, esas fechas se
limpian y no se envían a ARCA. Si modificas los datos de un cliente guardado, el
receptor pasa a carga manual para no conservar una vinculación incorrecta. Al
reducir la búsqueda de clientes a menos de dos caracteres, FactuFlow cierra los
resultados anteriores para evitar una selección obsoleta. Si cambia el emisor
mientras se guarda un punto de venta, la respuesta anterior no reemplaza la
lista visible del nuevo emisor. Si una emisión individual está pendiente de
verificación fiscal, cambiar el selector no descarta esa operación: la pantalla
conserva el emisor original y deshabilita la verificación hasta volver a
seleccionarlo.

Los datos del receptor guardados en el comprobante se conservan aunque no quede
vinculado a una ficha de cliente. Si cargás el receptor manualmente y hay varias
fichas con el mismo documento, FactuFlow no elige una al azar ni las fusiona.
La selección explícita de una ficha conserva su vínculo; una ambigüedad
administrativa no cambia el receptor ni impide guardar la autorización fiscal.

El emisor activo se mantiene por pestaña del navegador. Si abres otra pestaña y
cambias de emisor, esa nueva selección no cambia silenciosamente una factura o
un lote que ya estabas revisando en la pestaña anterior.

Al iniciar, FactuFlow recupera la última selección de esa pestaña solo si sigue
autorizada. Si tenés un único emisor, lo selecciona automáticamente; si tenés
varios y no hay una selección válida, debés elegir uno. Un operador sin
emisores puede iniciar sesión, pero debe pedir una asignación antes de operar.
Si un administrador revoca el emisor activo, FactuFlow refresca la lista,
descarta respuestas tardías y limpia la selección y los datos abiertos. No
cambia a otro emisor ni cierra la sesión automáticamente.

Como protección adicional, la emisión se bloquea si el punto de venta o el
cliente seleccionado no pertenecen al emisor activo.
La misma separación aplica a certificados, comprobantes, lotes, PDFs, reportes,
perfiles de carga y formatos de importación: no deben mezclarse entre emisores.

### Cifras conservadas al consultar

En la revisión, el detalle y el PDF de facturas y notas, el precio unitario
se muestra con dos decimales cuando alcanzan para explicar el renglón. Por
ejemplo, con una unidad y un subtotal de $ 27.272,73, el precio puede verse como
27.272,73. Si se necesitan más cifras para explicar el subtotal o el descuento,
aparecen automáticamente. Al editar el precio se ve el valor completo y se
usa la coma decimal. Las cantidades y los descuentos conservan sus cifras.
Los importes de listados,
lotes y reportes conservan su precisión al mostrarse. No se agregan pasos de
confirmación; la fecha fiscal y la confirmación irreversible siguen vigentes.

## 3. Dashboard

El dashboard muestra un resumen general y accesos rápidos.

Hoy informa:
- total de clientes
- comprobantes emitidos en el mes actual
- último comprobante emitido
- estado del certificado activo

Desde ahí puedes ir directo a:
- nuevo cliente
- emitir factura
- emisión masiva
- configurar empresa

## 4. Clientes

En `Clientes` puedes:
- crear clientes
- editar clientes
- buscar por nombre o documento

Datos habituales:
- tipo y número de documento
- razón social o nombre
- condición frente al IVA
- domicilio, localidad y provincia
- email y teléfono si corresponden

## 5. Comprobantes

Al consultar un comprobante, FactuFlow conserva los datos originales del emisor
y el punto cuando cuenta con evidencia verificable. Cambiar sus fichas después
no cambia esa representación ni el número mostrado en PDF, QR o informes.
Los campos originales que no se conservaron permanecen sin informar. En los
comprobantes sin esa información histórica se mantiene la consulta y descarga
disponibles, usando los datos de la ficha del emisor.

Si aparece «El PDF no está disponible; consultá al responsable de la
instalación», podés seguir consultando el comprobante y los informes. Este aviso
no cambia la autorización, el CAE ni los importes y no requiere emitir otra vez.

En `Comprobantes` puedes:
- ver el listado de comprobantes emitidos
- filtrar por texto, tipo o rango de fechas
- crear un comprobante puntual
- abrir el detalle de un comprobante autorizado

### Emisiones individuales pendientes de verificación

Si FactuFlow pierde la respuesta de ARCA mientras emitís una factura o una
nota, elegí **Verificar estado** antes de volver a emitir. Si cerraste la
aplicación, entrá a **Comprobantes** con el mismo emisor y buscá la operación
en **Emisiones pendientes de verificación**. Cuando FactuFlow pueda acreditar
la autorización, vas a poder abrir el comprobante con su número y CAE
originales. Si sigue pendiente, volvé a verificar o pedí revisión a soporte.

### Notas de crédito y débito individuales

El botón **Nuevo comprobante** permite elegir factura, nota de crédito o nota
de débito A/B/C. También podés abrir una factura autorizada y usar **Crear nota
de crédito** o **Crear nota de débito**: se prepara la referencia y los datos
compatibles del original en el mismo formulario.

Para una factura emitida fuera de FactuFlow, elegí la clase de nota e indicá el
punto de venta y número del original en **Factura que se ajusta**. **Consultar
factura** obtiene sus datos desde ARCA; no la incorpora al historial. Completá
el nombre del receptor, su condición IVA y las descripciones comerciales que
ARCA no devuelve, usando la factura original. Si la consulta no puede verificar
el comprobante, revisá sus datos y volvé a consultar; no significa que haya sido
rechazado. Este formulario admite originales A/B/C consultables por WSFE, en
pesos y con las categorías de importes ya soportadas.

Para NC, elegí **Crédito total** o **Crédito parcial** y revisá los conceptos e
importes. Para ND, ingresá el ajuste adicional; no se copia una devolución total.
Para una nota por servicios, revisá el vencimiento de pago heredado. Si es
anterior a la fecha de emisión de la nota, indicá un vencimiento igual o
posterior antes de continuar. Si ARCA rechaza la emisión, el formulario muestra
el motivo cuando está disponible.
El importe original no representa un saldo disponible: puede haber otras notas
emitidas en FactuFlow o fuera del sistema. La nota conserva el receptor y la
clase del original. El punto de venta de la nota se elige por separado del punto
del original. Indicá explícitamente la fecha de la nota, revisá el asociado y
los totales y confirmá la emisión irreversible. El detalle y el PDF muestran la
referencia conservada en la evidencia fiscal de las notas nuevas.

Al crear un comprobante puntual, el selector sólo ofrece puntos `Listos para
emitir`: ARCA debe informarlos como compatibles con CAE, deben estar presentes,
activos, sin bloqueo ni baja, con una comprobación de menos de 90 días y con
`Usar en FactuFlow` habilitado. El servidor vuelve a comprobar el estado antes
de solicitar CAE y bloquea si cambió, aunque la pantalla hubiera quedado
abierta.

Cuando confirmás la emisión final, FactuFlow genera una clave interna de
idempotencia para esa operación. Si la conexión se corta o repetís el intento
con los mismos datos, la aplicación reutiliza esa clave y el backend no vuelve
a pedir CAE para el mismo comprobante. Si cambiás datos fiscales como fecha,
punto de venta, receptor, ítems o comprobantes asociados, la operación exige una
nueva confirmación.

Si FactuFlow no puede confirmar todavía si ARCA autorizó la operación, muestra
`Emisión pendiente de verificación` con emisor, tipo, fecha, punto de venta,
número planificado, total y CAE solo cuando sea válido. Mientras ese panel está
activo no permite editar, cancelar, navegar fuera de la pantalla ni volver a
emitir. `Verificar estado` reutiliza exactamente la misma clave y los mismos
datos; no crea otra solicitud fiscal.

Una autorización final abre el comprobante y un rechazo final permite corregir
los datos. Un nuevo `409`, un problema de red o un error no concluyente conserva
el bloqueo. Si seleccionás otro emisor, la operación no se borra y solo puede
verificarse después de volver al emisor original.

La operación pendiente se conserva únicamente en memoria de esa pestaña para no
guardar payloads fiscales o datos privados en el almacenamiento web. FactuFlow
advierte antes de cerrar o recargar. Si forzás la recarga y desaparece el panel,
no inicies otra emisión: el backend sigue siendo la autoridad durable y
corresponde pedir revisión o soporte con el emisor original.

Si FactuFlow detecta que el comprobante se parece mucho a otro ya autorizado,
muestra una advertencia de duplicado probable. Esa advertencia no bloquea por
sí sola la emisión, pero exige una confirmación adicional antes de solicitar
CAE. Revisá especialmente receptor, fecha fiscal, punto de venta, total,
ítems y comprobantes asociados antes de continuar.

### Validación de ítems e importes

Antes de emitir, la cantidad debe ser mayor a cero, el precio no negativo y el
descuento estar entre 0 y 100 inclusive. Un precio vacío exige corregir el campo;
para usar cero, escribilo explícitamente. Si un importe no es válido, FactuFlow
identifica el ítem y bloquea la vista previa hasta que lo corrijas. Editar datos
después de revisar exige abrir nuevamente la vista previa y confirmar.

La vista previa muestra el cálculo fiscal del servidor, conservando el redondeo
vigente; los importes mientras editás son estimados. Por ejemplo, un subtotal
de `1,005` se revisa como `1,00`. La revisión no reserva numeración ni solicita
CAE. Si falla o cambiás datos fiscales o emisor, volvé a abrirla antes de confirmar.
Una nota en observaciones no cambia por sí sola los importes revisados.

Las tasas disponibles son 0 %, 10,5 %, 21 % y 27 %. Una tasa distinta requiere
corrección antes de emitir, también en lotes pendientes anteriores. La opción
0 % no significa una categoría exenta: en A/B representa tasa cero y en C se
conserva la regla sin IVA. Se mantienen los comprobantes ya autorizados y las
operaciones pendientes de verificación; no los reemitas para cambiar una tasa.
El resumen de pendientes incluye el desglose IVA 27 % y suma importes fiscales
por comprobante.

En un Excel, un descuento ausente significa cero. Un descuento ilegible, fuera
de rango o un total informado inválido genera un error del grupo: corregí el
archivo o la plantilla y volvé a validar. La aplicación no inventa un importe
para continuar.

### Descargas desde el listado

En **Acciones**, el ojo abre el detalle y el botón **Descargar PDF** obtiene el
archivo de esa fila sin salir del listado. Para reunir varios comprobantes:

1. Seleccionar el emisor y aplicar los filtros deseados. Las fechas filtran la
   fecha de emisión, no el período del servicio.
2. Marcar casillas individuales o **Seleccionar esta página**. Para incluir
   también las demás páginas, usar **Seleccionar los N resultados filtrados**.
3. Desmarcar las excepciones y pulsar **Descargar N PDF en ZIP**. Cada
   comprobante sigue siendo un PDF separado dentro del ZIP.

La cantidad seleccionada permanece visible al cambiar de página. Aplicar o
limpiar filtros, cambiar de emisor o cerrar sesión limpia la selección. Volver
del detalle conserva el contexto del listado; recargar la aplicación puede
limpiarlo. Los comprobantes nuevos no se suman solos a una selección ya hecha.

El ZIP se entrega completo o no se entrega. Si algún PDF no puede generarse,
se informa cuál falla y se conserva la selección: podés quitarlo explícitamente
o descargar los demás por sus botones individuales. No reemitas una factura
para resolver un problema de descarga. Si el aviso lo indica, consultá al
responsable de la instalación.

La preparación de archivos puede tardar según la cantidad y extensión de los
comprobantes. El navegador controla la carpeta de destino. No quedan PDF ni ZIP
como archivo permanente en el servidor; esta descarga no reemplaza un backup
ni habilita borrar información.

### Detalle de comprobante

El detalle muestra:
- tipo y número
- fecha
- cliente
- ítems
- importes
- CAE y vencimiento

Si el comprobante está autorizado, verás:
- `Ver PDF`
- `Descargar PDF`

### Cómo funciona el PDF hoy

- Los comprobantes A muestran el IVA guardado por alícuota. Los B muestran
  «IVA Contenido» en el bloque de transparencia fiscal. Los valores pertenecen
  al comprobante original; no se recalculan al descargar.
- Si otros tributos históricos no tienen clasificación, el PDF lo indica y
  conserva el agregado en «Importe Otros Tributos».
- En comprobantes en pesos no se muestra el bloque de moneda y cotización.
  Si un comprobante guardado está expresado en otra moneda, conserva esos datos
  visibles. Los valores originales no cambian al descargar.

- El PDF no se genera automáticamente al emitir.
- Se genera bajo demanda cuando usas `Ver PDF` o `Descargar PDF`.
- Esto evita guardar archivos innecesarios.
- En una instalación sobre VPS, los PDFs descargados deben quedar en la PC del
  usuario. FactuFlow no debe usarlos como almacenamiento permanente del
  servidor.
- El PDF muestra `ORIGINAL`, letra y código de comprobante, emisor, receptor,
  período facturado, detalle, totales, CAE, vencimiento CAE y QR ARCA en una
  formato A4 con ubicaciones principales similares a la factura oficial ARCA.
  Las facturas corrientes ocupan una hoja. Si el detalle ocupa varias,
  el pie de cada hoja indica su número y el total de páginas del comprobante,
  por ejemplo «Pág. 2/3». La numeración vuelve a empezar en cada PDF del ZIP.
- En facturas y notas de crédito y débito A, B y C, cualquiera sea la condición
  del receptor frente al IVA, el PDF muestra los teléfonos de orientación debajo de los totales
  y antes del QR. Pueden aparecer juntos el 147 de CABA y el 148 de la
  provincia de Buenos Aires. Por ejemplo, una factura A del 21/11/2026 emitida
  en CABA a un responsable inscripto con domicilio en La Plata, Buenos Aires,
  muestra ambos. Las leyendas no cambian la condición de IVA del receptor.
- Se toma la provincia del punto de venta o, si falta, la del emisor. También
  se considera la del receptor y la de entrega o prestación si se informó.
  Si cargás el domicilio a mano o en un archivo, escribí la provincia al final,
  por ejemplo «Calle 1 123, La Plata, Buenos Aires» o «Calle 2 456, CABA».
  La localidad o el código postal solos no alcanzan. También sirve la provincia
  de la ficha seleccionada si coincide el documento del receptor.
- Se usa la fecha de cada comprobante. El 147 se muestra desde el 31/07/2012
  y el 148 desde el 21/11/2026. Volver a descargar un PDF aplica el formato
  actualizado a los datos disponibles, sin volver a emitir el comprobante.
  En comprobantes antiguos que muestran datos de la ficha actual, las
  leyendas también pueden cambiar si se modifica esa ficha.
- Si el receptor es consumidor final sin documento, el PDF muestra `Doc.: -`,
  y consigna `Condición frente al IVA: Consumidor Final`; el número `0` queda
  como dato técnico para ARCA/QR y no se muestra como documento visible. Si el
  comprobante tiene una razón social real del receptor, el PDF la muestra; si
  solo trae un texto genérico como `A CONSUMIDOR FINAL`, el nombre queda vacío.
- Si el emisor tiene `Ingresos Brutos` cargado en `Emisores`, también se muestra
  en el PDF. Si no está cargado, figura como `No informado`.
- En comprobantes nuevos de servicios, el PDF muestra período facturado y
  vencimiento de pago cuando esos datos fueron informados al emitir.
- En comprobantes históricos emitidos por lote, una migración reconstruye el
  período y vencimiento desde el payload guardado del lote cuando esos datos no
  estaban persistidos en el comprobante.

## 6. Emisión masiva

La condición IVA del receptor debe corresponder al comprobante: A admite
Responsable Inscripto o Monotributo; B, Exento o Consumidor Final; C, las cuatro
condiciones. Esta regla también rige en la emisión individual. Si un cliente
anterior tiene «Responsable No Inscripto» u otro dato incompatible, revisá su
situación fiscal y corregí la condición antes de una nueva emisión.

En el archivo, la condición debe estar informada o resuelta por una configuración
fija válida. No se deduce de un documento vacío; para una venta anónima de bajo
importe elegí Consumidor Final. Los comprobantes ya autorizados no cambian.

La emisión masiva está pensada para cargar muchas facturas desde Excel. Puede
usar la plantilla oficial de FactuFlow o una plantilla configurada para un
emisor o para todos los emisores.

Flujo general:

1. Descargar la plantilla oficial, la plantilla recordada por el perfil o la
   plantilla configurada para ese emisor.
2. Si existe, revisar el perfil de carga masiva aplicado para el emisor activo.
3. Subir el Excel.
4. Revisar la plantilla/formato sugerido por FactuFlow.
5. Si es un archivo externo, elegir o confirmar la plantilla correcta.
6. Elegir si el punto de venta sale del archivo o si se fija un punto habilitado
   del emisor.
7. Elegir explícitamente si el lote corresponde a `Productos`, `Servicios` o
   `Definido por archivo`.
8. Definir la descripción/concepto facturado del ítem: desde el archivo o como
   texto fijo para todo el lote.
9. Definir explícitamente la fecha de emisión y, si corresponde, el período de
   servicios y vencimiento de pago. Para lotes de `Productos`, esas fechas de
   servicio no aplican; para `Servicios` o `Definido por archivo`, FactuFlow
   exige la política correspondiente antes de validar.
10. Revisar el checklist de validación y presionar `Validar lote` al cierre de
    la configuración fiscal.
11. Revisar comprobantes detectados, concepto fiscal ARCA, descripción del ítem,
   fechas, totales listos para emitir, receptor y punto de venta.
12. Confirmar la emisión con `Emitir comprobantes válidos`.
13. Revisar resultados del lote.
14. Si lo necesitas, descargar el archivo observado del lote.

La pantalla muestra un checklist de validación con emisor activo, archivo y
plantilla/formato, punto de venta, concepto ARCA, descripción facturada y fechas
fiscales. Usalo para ver qué falta antes de validar el lote.

Al validar el Excel en producción, FactuFlow comprueba con ARCA los puntos de
venta elegidos. Si alguno no está habilitado para emitir, revisá el archivo
observado y corregí la selección. Si no se pudo consultar a ARCA, volvé a
validar cuando se restablezca el servicio.

Si otra emisión del mismo punto de venta y tipo de comprobante sigue en curso
o pendiente de verificación, primero revisá esa emisión. Una vez resuelta,
usá `Actualizar lote`. No hace falta volver a cargar el Excel.

Cuando el lote está listo para emitir, se muestran los totales para revisar
antes de la confirmación. El resumen
operativo completo y el detalle de comprobantes quedan disponibles en secciones
plegables para auditoría, soporte o revisión puntual. Las acciones
excepcionales quedan agrupadas en `Resolver pendientes`; abrí ese modo solo
cuando necesites reintentar, descartar o reconciliar. Si una acción aplica sobre
comprobantes visibles, el detalle debe estar abierto para ver las filas
alcanzadas.

`Lotes recientes` funciona como navegación compacta para cambiar de lote. Cada
ítem muestra nombre de archivo, fecha de carga, estado y una métrica principal
según el estado del lote; el lote activo queda resaltado. El detalle completo de
contadores se consulta en el resumen del lote activo, no en el historial.

Validar un lote no emite comprobantes ni consume numeración fiscal. La emisión
recién ocurre cuando confirmás el lote validado.

Al confirmar la emisión de un lote, FactuFlow también usa una clave interna de
idempotencia. Esto evita que un doble click, un refresh o un retry de red vuelva
a pedir CAE para el mismo procesamiento. La clave se conserva para el retry de
la misma operación y se reemplaza si cambiás de lote, archivo, emisor o
selección de grupos.

Si ARCA ya tiene comprobantes de ese emisor, punto de venta y tipo que no fueron
creados por FactuFlow, el procesamiento batch toma como inicio el siguiente
número global informado por ARCA. No es necesario importar esa historia para
emitir. Antes de solicitar CAE, FactuFlow reserva todo el rango y vuelve a
consultar la numeración. Si otro sistema avanzó o la consulta no puede
completarse, el sublote se detiene sin solicitar CAE ni guardar comprobantes; no
se replanifica automáticamente. Esta política forma parte del contrato vigente
de numeración masiva.

Cuando el lote queda validado, la pantalla muestra `Totales listos para emitir`
con cantidad de comprobantes, neto, IVA 21%, IVA 10,5% y total. Compara esos
valores contra el Excel antes de presionar `Emitir comprobantes válidos`.

En lotes grandes, la pantalla no muestra todos los comprobantes a la vez. El
resumen, los totales y la confirmación fiscal se calculan sobre el lote
completo, pero la grilla de detalle carga una página de comprobantes por vez.
Podés cambiar de página o filtrar por estado para revisar listos, observados,
autorizados, fallidos o casos que requieren reconciliación. Para revisar el
detalle completo por fila, usa `Descargar observado`.

Cuando uses la plantilla oficial de FactuFlow, el sistema lee la hoja llamada
`Comprobantes`. Las hojas adicionales, por ejemplo `Resumen` o `Control`, son
solo informativas y no se usan para emitir. Si el archivo no tiene una hoja
llamada `Comprobantes`, FactuFlow intenta leer la primera hoja del Excel.
Si el XLSX está malformado o supera el límite operativo configurado como
`BATCH_MAX_UPLOAD_BYTES`, FactuFlow lo rechaza antes de validar el lote.

Si un lote termina `fallido` o `con_errores` sin haber emitido comprobantes,
podés volver a subir el mismo archivo para revalidarlo. FactuFlow conserva el
historial del intento anterior y solo permite el reintento cuando no hubo CAE
emitido. Si el lote ya quedó validado para emitir o emitió algún comprobante, el
archivo duplicado se bloquea para evitar facturación repetida.

### Revisión de coincidencias antes de emitir

Dentro de un lote, repetir fecha e importe en ventas a consumidores finales
anónimos no genera por sí solo una advertencia. Sí se señalan coincidencias de
nombre definido o documento en comprobantes comparables con la misma fecha e
importe. Revisá esos casos: una coincidencia no demuestra por sí sola que se
trate de la misma operación.

FactuFlow también compara el contenido con lotes anteriores del mismo emisor,
incluidos los de receptores anónimos. Cambiar el nombre del archivo, el orden de
las filas o su formato visual no vuelve nuevo un contenido contable idéntico.
En cambio, tener el mismo nombre, cantidad e importe total no basta para afirmar
que dos lotes estén duplicados. También se conserva el control de antecedentes
individuales ya autorizados.

La advertencia explica si coincide todo el lote o sólo una parte y muestra el
archivo y lote anterior, cantidades, importes, fechas y usuario que solicitó la
emisión. Si el lote anterior sólo se emitió parcialmente, distingue sus
resultados; no presenta todo su importe como emitido. Los importes se muestran
por moneda, sin sumar pesos y moneda extranjera. Si no se puede acreditar la
moneda histórica, se indica y se conserva la consulta del importe individual.
Cuando falta evidencia
histórica, indica «Usuario de emisión no registrado» o que la hora no es
confiable. Un comprobante individual se identifica como tal, sin atribuirle un
lote o archivo inexistente.

«Volver a revisar» es la acción principal y conserva el archivo y las opciones
de preparación. Podés consultar el lote anterior o el detalle de coincidencias
sin confirmar la emisión. Si verificaste que son operaciones distintas, marcá
el checkbox específico y después activá «Emitir como operaciones nuevas».
Marcar el checkbox no emite. Continuar crea otros comprobantes; no reemplaza
los anteriores ni elimina la confirmación irreversible de fecha y punto de venta.

FactuFlow vuelve a comprobar la evidencia antes de emitir. Si cambia una
coincidencia relevante, actualiza
el aviso y pide revisar la nueva coincidencia. Si otra emisión coincidente está
en curso o tiene resultado incierto, no permite una excepción mientras ese
estado siga sin resolver. La excepción tampoco permite emitir otra vez la misma
importación ni reintentar un comprobante que requiere reconciliación.

Un lote antiguo que conserva una confirmación anterior no comprobable y tiene
coincidencias actuales queda bloqueado para continuar o reintentar su emisión.
No se habilita mediante otra confirmación. Su historial sigue disponible; el
trabajo nuevo debe prepararse en un lote nuevo y pasar los controles habituales.
Esto no permite duplicar la misma importación ni eludir un resultado incierto.

Si el lote queda como `Requiere reconciliación`, no lo reintentes. Ese estado
significa que ARCA pudo haber autorizado comprobantes con CAE, pero FactuFlow no
pudo terminar de guardarlos. Primero hay que consultar ARCA y reconciliar los
datos locales. FactuFlow solo considera aprobado un resultado ARCA explícito
`A`; una respuesta parcial no se presenta como comprobante autorizado.

Si un lote que estaba `Procesando` queda vencido, FactuFlow separa los grupos
intactos de aquellos con
evidencia fiscal. La recuperación stale solo reencola pendientes intactos cuando
puede demostrar que no tuvieron intento fiscal, número, CAE ni comprobante local
candidato. Si ARCA tiene historia externa legítima, esa diferencia no bloquea
por sí sola; FactuFlow todavía no asigna números ni solicita CAE durante la
recuperación. Los grupos con evidencia o incertidumbre pasan a reconciliación;
si la comprobación no puede completarse, el lote queda bloqueado y los grupos
intactos conservan su estado sin emitirse. En ese caso no reintentes
manualmente: primero auditá el lote.

Si un reintento se interrumpe después de tomar un comprobante para emisión y no
puede demostrarse que aún no se envió a ARCA, ese grupo queda para reconciliación
porque reemitirlo podría duplicar una autorización fiscal. Un cambio de
coincidencias detectado antes del envío vuelve a revisión y conserva los
comprobantes que ya se autorizaron.

### Gestión de lotes parciales y limpieza

Cuando un lote queda con comprobantes emitidos y otros pendientes, FactuFlow
puede mostrar acciones de resolución. Estas acciones aparecen agrupadas bajo
`Resolver pendientes` y el panel arranca cerrado para no mezclar casos
excepcionales con la revisión normal del lote:

- **Verificar estado** consulta en ARCA los comprobantes de esta operación.
  No emite comprobantes. Si ves **Verificación en curso**, podés cerrar la
  pantalla y volver al mismo lote. Si aparece **Continuar verificación**,
  elegí esa opción para consultar el bloque siguiente. Podés abrir cada
  comprobante recuperado aunque queden otros pendientes.
- **Revisar numeración reservada** permite consultar los números que quedaron
  reservados tras una interrupción. Revisá la fecha, el punto de venta, los
  destinatarios, las descripciones y los importes. **Cancelar** conserva la
  reserva. **Confirmar y emitir este tramo** solicita la autorización solo
  para esos números y con los datos originales. Si hay más tramos, verificá
  el resultado y revisá el siguiente por separado.
  Si cambió la habilitación del punto o queda un resultado sin confirmar,
  conservá el lote y seguí la indicación de la pantalla. Ante una interrupción,
  volvé a **Verificar estado** antes de decidir cómo continuar.
  **Sin enviar** identifica comprobantes que quedaron fuera del envío.
  Esos comprobantes no forman parte del tramo reservado.
- **Revisar comprobantes sin enviar** muestra los que nunca llegaron a ARCA.
  Podés revisar las referencias, las filas del Excel, los destinatarios,
  las fechas y los importes de todas las páginas mientras se verifica el
  resto. Si hubo un rechazo anterior, el comprobante queda fuera de esta
  selección. **Cerrar revisión** no emite nada. Podés volver al mismo lote.
  Cuando termine la verificación, revisá el total y el punto de venta.
  **Confirmar y emitir solo esta selección** pide la emisión en segundo plano
  con los datos originales. Si la fecha venció, hay otra emisión pendiente
  en la misma serie o no se pudo verificar el punto de venta, la revisión
  muestra el motivo. Consultá el resultado del lote para saber cuáles se emitieron.
- **Reintentar fallidos** abarca todos los comprobantes fallidos habilitados
  del lote, incluso los de otras páginas. Si quedaron comprobantes sin enviar,
  la opción **Reintentar todo el conjunto** también los incluye. Para emitir
  únicamente los que nunca llegaron a ARCA, elegí **Revisar comprobantes sin enviar**.
  El total del lote puede ser mayor que la cantidad de pendientes de la página.
  Si la selección no coincide con lo que necesitás, cancelá antes de confirmar.
  El procesamiento continúa en segundo plano.
  La pantalla muestra la fecha fiscal y el punto de venta. Si esos
  datos no son correctos, cancelá y revisá el lote. No se habilita para lotes en
  `Requiere reconciliación`. Si ARCA registra actividad externa legítima,
  FactuFlow usa el siguiente número global y vuelve a verificarlo antes del
  CAE. Un cambio, error o intento propio incierto detiene la selección sin tocar
  los comprobantes posteriores. Solo un rechazo ARCA explícito permite seguir
  con el siguiente comprobante o bloque compatible. El avance muestra los
  seleccionados, autorizados, fallidos, pendientes e inciertos de este reintento;
  no cuenta lo emitido antes. Podés salir y volver al mismo lote para recuperar
  el seguimiento. Si falla la conexión antes de emitir, el motivo queda guardado
  y los pendientes seguros pueden reintentarse después de resolverla; ese fallo
  no exige cambiar fecha ni numeración. Si el resultado es incierto, primero
  corresponde reconciliar.
- `Reconciliar ARCA Web`: úsalo cuando el comprobante pendiente ya fue emitido
  manualmente desde ARCA Web. Debes cargar el comprobante visible, número
  autorizado, CAE si lo tienes y motivo operativo. FactuFlow consulta ARCA antes
  de registrar el comprobante localmente. Los envíos propios con evidencia de FactuFlow se resuelven desde **Verificar estado**.
- `Descartar visibles`: cierra comprobantes pendientes que no deben emitirse
  desde ese lote. No se usa para comprobantes con incertidumbre post-ARCA.

Si ARCA autorizó pero FactuFlow falla al cerrar el registro local, el reintento
queda en `Requiere reconciliación` aunque el comprobante todavía no aparezca en
la lista local. No vuelvas a pulsar `Reintentar`: el sistema conserva el número
y el CAE conocidos para que soporte pueda verificar el comprobante sin riesgo
de duplicarlo.

Estados de cierre:

- `Completado`: todos los comprobantes fueron emitidos por FactuFlow.
- `Cerrado reconciliado`: todos quedaron autorizados, pero uno o más fueron
  emitidos fuera de FactuFlow y verificados contra ARCA.
- `Cerrado con descartes`: el lote se cerró con comprobantes descartados por una
  decisión operativa.

Para ahorrar almacenamiento en VPS pequeños, un lote cerrado puede compactarse.
Compactar elimina el detalle original por fila del Excel y conserva el resumen,
los comprobantes agrupados, los importes, el estado y la auditoría. Después de
presionar `Compactar detalle`, FactuFlow muestra una confirmación con estas
consecuencias. Si confirmas, ya no se puede descargar el archivo observado de
ese lote. No hace falta indicar un motivo: la compactación se registra como
ahorro de almacenamiento.

También puede eliminarse físicamente un lote sin emisión ni incertidumbre
fiscal, por ejemplo una carga equivocada que no llegó a emitir comprobantes.
FactuFlow no elimina lotes con comprobantes autorizados, reconciliados o
inciertos. Si el lote tiene valor fiscal o dudas sobre ARCA, debe conservarse o
cerrarse por reconciliación/descarte, no borrarse.

Si cambia el día mientras se procesa el lote, FactuFlow vuelve a comprobar
las fechas con la hora argentina. Si alguna queda fuera de plazo, se detiene
el envío de ese bloque. Los comprobantes ya emitidos siguen vigentes.
Revisá el resultado antes de continuar. Si la numeración quedó reservada,
usá **Verificar estado** en el lote original. No vuelvas a cargar el archivo
completo ni cambies la fecha de un comprobante reservado.

Cuando presionas `Emitir comprobantes válidos`, el lote queda en seguimiento y
la pantalla muestra una barra de avance real. La barra informa comprobantes
procesados, emitidos, fallidos, pendientes, tiempo transcurrido y tiempo
estimado restante. Si el lote todavía está `En cola`, el avance se muestra como
estimación hasta que empieza el procesamiento. Al finalizar, la barra da
lugar al resultado. Si ves «Emisión sin confirmar», abrí `Resolver pendientes
del lote` y usá `Verificar estado` cuando esté disponible. No vuelvas a emitir
mientras haya resultados inciertos. El sistema bloquea una segunda ejecución del mismo lote si
ya está procesando o si ya fue procesado.

El seguimiento consulta solo el estado y los contadores necesarios: no vuelve a
cargar todas las filas ni los grupos en cada ciclo. La pantalla consulta cada
`3 s` durante los primeros `30 s`, cada `5 s` hasta los `2 min` y cada `10 s`
desde entonces, siempre con una sola solicitud en vuelo. Si hay un error
temporal, aumenta la espera hasta un máximo de `15 s` y vuelve al ritmo normal
después de una respuesta satisfactoria. Si un proceso queda trabado y supera
la ventana operativa configurada como `BATCH_PROCESSING_STALE_MINUTES`,
FactuFlow no vuelve a pedir CAE automáticamente. Primero vincula comprobantes
locales ya autorizados si puede hacerlo sin consultar ARCA. Si quedan
comprobantes pendientes, solo vuelve a poner el lote en cola cuando puede probar
que esos pendientes no tuvieron intento fiscal, CAE, número ni comprobante local
candidato y que la numeración es segura, tanto si está alineada como si ARCA
registra historia externa legítima. El procesamiento normal vuelve a consultar
la numeración antes de solicitar CAE. Si no puede probarlo, el lote pasa a
`Requiere reconciliación` y debe auditarse antes de continuar.

Si FactuFlow informa que el worker de lotes no está disponible, el lote no fue
puesto en cola y no se solicitó CAE desde ese intento. Conserva el lote y vuelve
a intentar cuando el servicio esté habilitado; no vuelvas a cargar el Excel como
un lote nuevo.

Si una emisión responde `503`, FactuFlow confirmó que ARCA no fue llamada, que no
hay intentos fiscales y que la operación quedó guardada para reanudarse. Espera
y reintenta con la misma clave; no crees otra carga. Ante
`409 pre_arca_estado_bloqueado`, conserva también esa clave, no abras otra
operación y espera o pide revisión. Ese bloqueo no requiere reconciliar ARCA
porque la solicitud fiscal no comenzó. Si el `409` es posterior al inicio de la
solicitud o indica `Requiere reconciliación`, no reintentes: pide revisión y
reconciliación. FactuFlow conserva la respuesta con la misma clave cuando puede;
repetir esa misma operación sirve para consultar su estado, no para pedir otro
CAE. En lotes, el worker detiene el ciclo y solo vuelve a poner el lote en cola
pre-ARCA cuando comprobó que no hay intentos fiscales.

Si la pantalla no puede refrescar el seguimiento por timeout o error del
servidor, eso no significa por sí mismo que el lote haya desaparecido. No vuelvas
a cargar ni emitir el mismo archivo hasta refrescar el estado, revisar la
pantalla `Sistema > Estado` o pedir soporte para auditar/reconciliar antes de
continuar.

Para acelerar lotes grandes, FactuFlow consulta a ARCA cuántos comprobantes
pueden enviarse por request (`RegXReq`) y divide la emisión en sublotes por
punto de venta y tipo de comprobante. Esto no cambia la confirmación fiscal: el
usuario sigue revisando fecha, punto de venta, concepto, descripción y totales
antes de solicitar CAE.

Si ARCA no informa la capacidad máxima por request, FactuFlow emite en modo
unitario para no bloquear la operación. En ese caso la pantalla del lote muestra
un aviso indicando que el procesamiento pudo demorar más por esa degradación.

Regla importante: FactuFlow no completa la fecha de emisión con la fecha del día
por defecto. Antes de validar un lote debes elegir si la fecha de emisión sale
del archivo o si se usará una fecha fija para todos los comprobantes. Para
comprobantes de servicios también debes definir cómo se completan `desde`,
`hasta` y vencimiento de pago. Si una fecha elegida queda fuera de la ventana
que ARCA permite para autorizar comprobantes, el lote queda observado antes de
emitir. Para emitir, debes elegir una fecha permitida por el web service; el
sistema no la reemplaza automáticamente.

Las fechas visibles del flujo se muestran en `DD/MM/AAAA`. Si el archivo o el
backend usan formatos técnicos, FactuFlow debe convertirlos en los bordes sin
mostrar `YYYY-MM-DD`, ISO datetime o `CbteFch` como formato principal para el
usuario.

Antes de emitir, FactuFlow debe mostrar una confirmación final de fecha fiscal
con este texto: `Está seguro que quiere emitir comprobantes con fecha
XX/XX/XX? Recuerde que luego no podrá emitir comprobantes con fecha anterior
para ese mismo punto de venta.` Si la fecha o el punto de venta no son los que
corresponden, cancela la emisión y vuelve a revisar el lote. En lotes con más
de una fecha o punto de venta, la confirmación debe mostrar todos los valores
concretos; el backend solo procesa si la UI envía el token exacto calculado
desde esos grupos validados.

Regla crítica de concepto fiscal ARCA: FactuFlow no asume que el lote sea de
productos o de servicios. Antes de validar debes elegir `Productos`,
`Servicios` o `Definido por archivo`. Esta decisión es fiscal y define cómo se
arma el comprobante para ARCA, qué ventana de fechas aplica y si hacen falta
fechas de servicio. Si eliges `Definido por archivo`, el Excel debe traer una
columna válida con `Producto` o `Servicio` en todas las filas. Si falta la
columna o hay un valor distinto, FactuFlow informa el problema y no deja emitir
ese lote hasta corregirlo o elegir un criterio válido.

Regla crítica de descripción del ítem: el concepto fiscal ARCA no es el texto
que aparece facturado en el renglón del comprobante. Textos como `Honorarios`,
`Zapatillas`, `Servicio mensual` o `Abono` son la descripción/concepto facturado
del ítem. Esa descripción también debe definirse antes de validar: puede venir
de una columna del archivo o fijarse como un valor único para todo el lote. No
debe completarse con un default oculto del formato.

Los lotes viejos validados antes de esta regla deben revalidarse. FactuFlow no
permite procesarlos sin una política de concepto fiscal guardada.

Regla de punto de venta en lotes: podés usar el punto definido en el archivo o
fijar uno del emisor. En ambos modos, cada grupo debe resolver un punto que ARCA
informe como compatible con CAE, disponible y habilitado para usar en FactuFlow;
no alcanza con que su nombre indique Web Services. Si el emisor no tiene puntos
elegibles, usá `Comprobar con ARCA`, habilitá uno desde `Puntos de venta` o
regularizalo en ARCA antes de validar o emitir.

Al emitir, FactuFlow vuelve a verificar en backend que el punto de venta y un
cliente precargado opcional pertenezcan al emisor activo.

### Perfiles de carga masiva

Cada emisor puede tener perfiles de carga masiva para completar más rápido la
pantalla de emisión masiva. Se administran desde `Emisores > Carga masiva`.

Un perfil de carga masiva puede recordar:
- plantilla opcional
- punto de venta: utilizar el definido en el archivo o fijar uno habilitado del
  emisor
- concepto fiscal ARCA
- descripción facturada desde archivo o fija
- fecha de emisión desde archivo, a completar en carga masiva o personalizada de forma explícita
- período de servicios, por ejemplo mes anterior completo o mes actual completo
- vencimiento de pago, por ejemplo mismo día de emisión o emisión más una
  cantidad de días

Si un emisor tiene un solo perfil de carga masiva, FactuFlow lo aplica al entrar
en `Emisión masiva`. Si tiene varios, se aplica el marcado como predeterminado.
Si no hay predeterminado, el usuario elige uno.

Si una plantilla se edita y queda una versión nueva, los perfiles que recordaban
la versión anterior deben actualizarse antes de validar nuevos lotes. FactuFlow
rechaza versiones reemplazadas para nuevas cargas para evitar usar mapeos
obsoletos.

El perfil de carga masiva no valida ni emite automáticamente. Solo completa la
pantalla con valores visibles. Antes de validar podés cambiar cualquier selector
o fecha. La fecha de emisión del perfil no puede ser relativa: debe venir del
archivo, quedar para completar en la carga o ser una fecha personalizada cargada
de forma explícita. Si cambiás un dato precargado, esa carga queda como
configuración manual y no como snapshot del perfil de carga masiva.

Por seguridad fiscal, un perfil de carga masiva no ofrece `Fecha actual` como
regla de fecha de emisión.

Las fechas personalizadas de emisión, período de servicios y vencimiento deben
ser fechas reales en `DD/MM/AAAA`. FactuFlow rechaza valores vacíos o
calendarios inválidos como `31/02/2026` y guarda internamente la fecha
normalizada.

Para guardar un perfil con punto de venta fijo, el punto debe pertenecer al
emisor, estar informado por ARCA como compatible con CAE y tener `Usar en
FactuFlow` habilitado. El perfil no cambia esa disponibilidad: al validar el
lote, FactuFlow vuelve a comprobar el estado efectivo. Si todavía no hay un
punto elegible, seguí la acción indicada en `Puntos de venta`.

### Plantillas de carga masiva

La pantalla habla de `Plantillas`, aunque internamente el backend las guarda
como formatos de importación versionados. Se administran desde
`Emisores > Carga masiva > Plantillas`.

Una plantilla puede ser:
- global, reutilizable por cualquier emisor y administrada solo por usuarios
  administradores
- exclusiva del emisor activo, administrable por usuarios activos
- del sistema, protegida contra edición directa

FactuFlow lee los encabezados del Excel, muestra las columnas detectadas y
sugiere la plantilla/formato con mayor coincidencia. Si la coincidencia es alta,
esa plantilla queda seleccionada automáticamente y podés cambiarla si no estás
de acuerdo. Si no hay una sugerencia confiable, debes elegir la plantilla antes
de validar. Si los encabezados no se analizaron automáticamente, la pantalla
muestra la acción `Analizar encabezados` y mantiene bloqueada la validación
hasta completar ese paso.

Desde `Emisores > Carga masiva > Plantillas` puedes crear una plantilla desde
cero o subir un Excel de ejemplo para tomar encabezados. El constructor permite
ordenar, agregar y quitar columnas, elegir qué campo FactuFlow representa cada
columna, definir valores fijos, revisar compatibilidad con el emisor activo y
descargar un `.xlsx` con hoja `Comprobantes`, hoja `Instrucciones` y metadatos
no fiscales en una hoja oculta.

Las plantillas pueden mapear datos de cuatro maneras:
- por encabezado, usando nombres o alias de columnas
- por columna fija, usando letra o índice cuando el archivo no tiene encabezados
  confiables
- por constante, para completar campos que siempre tienen el mismo valor
- por emisor, solo para datos que FactuFlow resuelve explícitamente, como el
  CUIT del emisor activo

El tipo de documento del receptor y su condición IVA son datos distintos. Un
consumidor final puede tener CUIT, CUIL o DNI; FactuFlow conserva el documento
y nombre informados aunque el importe no obligue a identificarlo. Configurá
el tipo desde una columna o un valor fijo y declará la condición IVA de la
misma manera. Una columna fiscal vacía, inválida o contradictoria requiere
corrección antes de emitir. No se deduce CUIT por la longitud del número.

Si una plantilla antigua no declara esos datos, corregí su configuración antes
de una nueva importación. Si es del sistema, clonala y configurá la copia; los
lotes ya guardados conservan sus datos. Un archivo homogéneo puede usar valores
fijos y no necesita agregar columnas. Para CF sin documento siguen vigentes
las reglas de identificación por el total del comprobante.

El IVA del ítem debe estar definido de forma explícita en la plantilla: puede
venir desde una columna del Excel o quedar fijo como constante. Para Factura C,
esa constante debe ser `0`; FactuFlow no debe completar el IVA por un valor
oculto.

Si el archivo externo trae un total informado, FactuFlow compara ese total con
el total calculado desde los ítems e IVA. Si no coinciden, el comprobante queda
observado antes de emitir. Esta validación evita usar por error una columna de
total final como si fuera precio neto.

Descargar una plantilla no valida ni emite comprobantes. Los metadatos ocultos
del Excel solo ayudan a sugerir la plantilla al subirlo; FactuFlow no confía en
esos metadatos para emitir. Siempre vuelve a validar archivo, perfil, emisor,
fechas, tipo de comprobante, punto de venta y comprobantes asociados.

### Plantillas privadas de una instalación

Una instalación puede tener plantillas y perfiles particulares creados por usuarios
autorizados. Su mapeo, punto de venta y ejemplos pertenecen a la
configuración privada y no forman parte de este manual público.

Antes de usar una plantilla particular, revisa en la interfaz sus campos,
constantes, emisor, punto de venta, fechas y total de referencia. Las fechas
ingresadas manualmente se cargan en `DD/MM/AAAA` y una discrepancia de totales
deja el comprobante observado.

### Extractos bancarios

Hay un formato global para extractos bancarios de créditos con estas columnas:
- `Fecha`: fecha de origen del movimiento, usada como fecha del archivo cuando
  el usuario elige esa opción. FactuFlow también interpreta fechas que Excel
  entregue internamente como número serial.
- `Créditos`: importe acreditado, obligatorio
- `Leyendas Adicionales1`: receptor o leyenda equivalente, opcional
- `Leyendas Adicionales2`: documento del receptor, opcional
- `Pto Vta`: punto de venta, obligatorio

Cada fila del extracto genera un comprobante. El formato global está pensado
para emisores Exento o Monotributo y usa Factura C e IVA `0`; no crea cliente
persistente por defecto. No define por si solo si el lote es de productos o
servicios, ni qué descripción del ítem se va a facturar: debes elegir el tipo de
concepto fiscal ARCA y definir la descripción facturada antes de validar. Si el
documento o receptor vienen vacíos, aplican las reglas vigentes de consumidor
final. Si el extracto aporta un documento, cloná la plantilla protegida y
declará su tipo desde una columna o un valor fijo explícito antes de importar. Para emisores Responsable Inscripto, el lote queda observado y se debe
crear un formato particular con Factura A/B según corresponda.

En Factura C los ítems deben tener IVA 0. En nueva factura, FactuFlow limita el
selector de IVA a 0 cuando elegís Factura C; en emisión masiva, los lotes tipo C
con IVA distinto de 0 quedan con error antes de emitir. FactuFlow no informa el
bloque IVA a ARCA para ese tipo de comprobante, porque el web service lo rechaza
aunque la alícuota sea cero.

### Notas de crédito por lote

La plantilla oficial también puede usarse para notas de crédito. Para Nota de
Crédito C se usa `tipo_comprobante = 13`.

Cuando una nota de crédito anula o ajusta una factura, el Excel debe incluir el
comprobante asociado:
- `asociado_tipo_comprobante`
- `asociado_punto_venta`
- `asociado_numero`
- `asociado_fecha`
- `asociado_cuit`

FactuFlow valida que esos datos existan antes de dejar la nota de crédito lista
para emitir, y los informa a ARCA como `CbtesAsoc`. No cargues importes
negativos: el importe se carga positivo y el tipo de comprobante define que se
trata de un crédito.

Si elegís servicios, no se debe emitir sin revisar el período de servicios. La
fecha del extracto puede usarse como fecha de emisión o como base del período
solo si el usuario lo confirma y ARCA la admite para la fecha en que se solicita
el CAE.

Si el archivo observado informa que un punto no está habilitado, primero usá
`Puntos de venta > Comprobar con ARCA` para el emisor activo. Esa acción solo
actualiza la disponibilidad informada por ARCA. Si el punto está disponible pero
no se usa en FactuFlow, habilitalo desde su editor; si ARCA lo informa bloqueado,
dado de baja, ausente o de otro sistema, regularizalo allí o elegí otro. Los
campos técnicos no se pueden editar manualmente.

Si el archivo externo trae una columna para distinguir productos y servicios,
usa `Definido por archivo` solo cuando todas las filas estén completas con
`Producto` o `Servicio`. No cargues el archivo esperando que FactuFlow decida el
concepto por defecto.

Si el archivo externo trae una columna con la descripción a facturar, usala como
descripción del ítem. Si no la trae, define un texto fijo para todo el lote
antes de validar. No confundas esa descripción con `Productos` o `Servicios`:
son datos distintos.

Reglas principales:
- un lote pertenece a un solo emisor activo
- un comprobante puede ocupar varias filas agrupadas por `comprobante_ref`
- los clientes precargados son opcionales para emisión masiva
- para consumidor final en comprobantes B/C de importe menor a `$10.000.000`,
  puedes dejar vacíos tipo de documento, número, nombre y domicilio; FactuFlow
  lo normaliza como `A CONSUMIDOR FINAL`
- si el importe de consumidor final es igual o superior a `$10.000.000`, debes
  informar CUIT, CUIL, CDI, DNI, pasaporte u otro documento válido
- los comprobantes guardan una copia fiscal del receptor al emitir; editar un
  cliente después no cambia el receptor histórico del comprobante
- los errores se muestran por fila o por comprobante
- las alícuotas de IVA permitidas son `0`, `10.5`, `21` y `27`
- el concepto fiscal ARCA del lote siempre debe ser confirmado por el usuario:
  productos, servicios o definido por archivo
- la descripción/concepto facturado del ítem siempre debe venir del archivo o de
  un valor fijo confirmado para el lote
- los lotes chicos y grandes se procesan con seguimiento automático desde la UI
- la barra de progreso muestra avance, tiempo transcurrido y estimación restante
- los lotes grandes pueden quedar `En cola` antes de pasar a `Procesando`

## 7. Reportes

La sección `Reportes` muestra consultas básicas:
- ventas
- IVA
- ranking de clientes

Los reportes usan el emisor activo seleccionado.
Si cambias el emisor activo mientras un reporte está cargando, FactuFlow
descarta la respuesta anterior para no mostrar datos de otro CUIT. El subdiario
IVA muestra detalle por alícuota, incluyendo gravado e IVA 27% cuando
corresponde, también con signo negativo en notas de crédito.

Ventas, IVA y ranking muestran una moneda por vez. Si el período contiene varias,
podés cambiar `Moneda del reporte` para consultar sus filas, totales y posiciones.
Cada moneda tiene un ranking independiente; no se suman pesos con dólares ni se
convierten importes automáticamente. El total del ranking corresponde a los
clientes mostrados. La lista y el detalle identifican la moneda nominal; el
detalle incluye la cotización guardada. El PDF omite ese bloque en pesos y lo
conserva para comprobantes guardados en otras monedas.

Las bases de IVA se obtienen del detalle guardado y se contrastan con los
importes del comprobante. Si la historia no permite acreditarlas, se indica
`No acreditado`; neto e IVA conservan sus valores. IVA cero no acredita por sí
solo exención o categoría no gravada: aparece como `Sin clasificación acreditada`.
En los C se muestra el importe `Sin IVA discriminado`. Esto no modifica
comprobantes emitidos ni exige acciones adicionales para seguir operando.

## 8. Certificados

En `Certificados` gestionás los certificados de ARCA por ambiente.

Uso recomendado:
- en homologación, probar certificado, conexión y lecturas seguras sin
  solicitar CAE; después usar `Comprobar con ARCA` para registrar el snapshot
  WSFE propio de ese ambiente
- verificar vigencia del certificado antes de emitir
- mantener un solo certificado activo por empresa y ambiente

Las claves privadas generadas por FactuFlow quedan guardadas dentro del
directorio de certificados configurado y cifradas por la aplicación. Si subís
una renovación para el mismo emisor y ambiente, FactuFlow deja activo el
certificado nuevo y conserva el anterior como histórico inactivo.

Los archivos de certificado de ARCA son pequeños. Si el `.crt`, `.cer` o `.pem`
supera el límite técnico `CERTIFICATE_MAX_UPLOAD_BYTES`, FactuFlow lo rechaza
antes de guardarlo para proteger memoria y almacenamiento del servidor.

En la pantalla actual puedes:
- ver nombre, CUIT, ambiente y vencimiento
- agregar un certificado
- probar la conexión del certificado activo contra ARCA antes de emitir
- eliminar un certificado

Si cambias el emisor activo mientras la lista está cargando, FactuFlow descarta
la respuesta anterior para evitar mezclar certificados entre CUITs. También
cierra una confirmación de borrado que haya quedado abierta: vuelve a seleccionar
el certificado desde el nuevo emisor antes de ejecutar cualquier acción.

Al cargar un certificado nuevo, el wizard muestra una barra de pasos con avance
visual y estados de completado. Incluye un paso obligatorio para autorizar el
servicio `WSFE` en ARCA antes de probar la conexión. En producción esa
autorización se hace desde `Administrador de Relaciones de Clave Fiscal`; en
homologación se hace desde WSASS. El certificado puede ser válido y aun así
fallar si no está asociado a ese servicio.

Antes de emitir comprobantes reales en producción, usa `Probar conexión` sobre
el certificado productivo del emisor activo. La prueba valida la comunicación
con ARCA usando ese certificado, sin generar comprobantes ni consumir
numeración fiscal. Mientras la consulta está en curso, `Reintentar` permanece
bloqueado para no enviar verificaciones concurrentes. Los tickets técnicos de ARCA quedan asociados al certificado
que los generó, por lo que una renovación no reutiliza credenciales cacheadas de
otro certificado del mismo emisor.

En `Puntos de venta`, la sincronización con ARCA se habilita solo cuando existe
un certificado activo del emisor para el ambiente backend actual
(`homologación` o `producción`) y siguen disponibles tanto el certificado
público como su clave privada. Un certificado activo de otro ambiente o con
archivos locales faltantes no habilita esa acción. En ese caso, revisá
`Certificados` y restaurá o cargá nuevamente el material correspondiente antes
de sincronizar.

## 9. Puntos de venta

En `Puntos de venta` podés ver cuáles puntos del emisor activo están disponibles
para facturar.

Importante:
- el número debe coincidir con el punto habilitado en ARCA para el sistema usado
- cualquier usuario autorizado puede usar `Comprobar con ARCA`; esta acción
  consulta el listado técnico del emisor y actualiza los puntos en una sola
  operación
- la vista habitual muestra sólo los puntos marcados `Usar en FactuFlow`;
  `Mostrar todos` permite revisar también los demás y el contador sigue el filtro
- los puntos CAE compatibles nuevos quedan habilitados para uso por defecto,
  incluso si un bloqueo o una baja temporal impide seleccionarlos en ese momento
- cualquier usuario autorizado puede editar nombre interno, domicilio, nombre de
  fantasía y la preferencia `Usar en FactuFlow`; deshabilitarla exige confirmar
  la acción y no borra el punto ni el trabajo cargado
- número, sistema, presencia, bloqueo y baja provienen de ARCA y no se pueden
  editar manualmente, tampoco por un administrador
- los estados normales son breves: `Listo para emitir` / `Web Services activo`
  o `No disponible en FactuFlow` / `Otro sistema`
- cuando hace falta intervenir, FactuFlow muestra la acción concreta: habilitar
  el uso local, regularizar el punto en ARCA o volver a comprobar
- si cambias el emisor activo mientras la pantalla está cargando, FactuFlow
  descarta la respuesta anterior para no mezclar puntos de venta entre CUITs y
  cierra cualquier editor pendiente del emisor anterior
- `Importar constancia` es opcional y está disponible para administradores. El
  PDF puede completar domicilio, nombre de fantasía y puntos informativos de
  otros sistemas; no habilita emisiones, no consulta WSFE y no se conserva
- una constancia posterior sobrescribe los datos descriptivos coincidentes. La
  pantalla identifica discretamente si cada dato fue informado por la constancia,
  ingresado manualmente o todavía no está disponible
- antes de mostrar opciones, FactuFlow comprueba una sola vez los puntos
  seleccionables que cumplieron 90 días y recarga la lista. Durante ese paso
  muestra `Comprobando con ARCA…` y no preselecciona ninguna opción
- si ARCA no responde cuando hace falta renovar la comprobación, la acción queda
  pendiente y no se inicia una emisión nueva. Usá `Comprobar con ARCA` para
  reintentar
- un punto bloqueado, dado de baja o ausente queda deshabilitado hasta
  regularizarlo en ARCA y volver a comprobar
- una deshabilitación local se conserva aunque ARCA bloquee, desbloquee o vuelva
  a informar el punto

La autoridad inicial proviene de una comprobación WSFE completa. La comprobación
se renueva al cumplir 90 días y el servidor mantiene una segunda guarda
inmediatamente antes del flujo fiscal para cubrir clientes API, sesiones largas
y carreras. Si ARCA no responde en esa guarda, devuelve un error temporal y no
inicia una emisión nueva.

## 10. Emisores

En `Emisores` podés consultar los datos fiscales y generales del emisor activo.
Los administradores y los operadores con `Puede crear y editar emisores` pueden
agregar otro CUIT. Para editar una ficha, un operador necesita además tener ese
emisor entre sus asignaciones. La capacidad no permite eliminar emisores,
administrar usuarios, entrar a `Sistema` ni modificar plantillas globales.
Completá `Ingresos Brutos` cuando corresponda para que salga informado en los
PDFs.

La pantalla tiene dos secciones:
- `Datos del emisor`: datos fiscales y de contacto.
- `Carga masiva`: perfiles y plantillas de carga masiva.

Desde `Carga masiva > Perfiles` puedes crear, editar, eliminar y marcar un
perfil de carga masiva como predeterminado. Ese perfil se usará para precargar
la pantalla de emisión masiva del mismo emisor.

Desde `Carga masiva > Plantillas` puedes crear plantillas visuales del emisor
activo, iniciar una plantilla desde un Excel de ejemplo, revisar compatibilidad,
descargar el Excel generado, clonar plantillas del sistema y desactivar
plantillas propias. Las plantillas globales solo pueden crearlas o modificarlas
usuarios administradores. El alcance de una plantilla existente no se cambia
editándola; si necesitás otro alcance, cloná la plantilla y elegí el destino de
la copia.

Al agregar un emisor con autorización, podés subir una constancia de inscripción
ARCA en PDF o una constancia de opción de Monotributo. FactuFlow intenta completar
automáticamente nombre fiscal, CUIT, condición IVA, domicilio fiscal, localidad,
provincia, código postal e inicio de actividades. Provincia se elige desde un
catálogo cerrado de provincias argentinas; si la constancia no permite
detectarla con seguridad, queda pendiente de revisión manual.
Antes de guardar, revisa y corrige cualquier dato detectado.

Revisa especialmente:
- CUIT
- razón social
- domicilio
- condición IVA
- fecha de inicio de actividades
- email y teléfono de contacto

## 11. Usuarios

La pantalla `Usuarios` solo aparece para usuarios administradores.

Desde esa pantalla podés:
- crear usuarios
- editar nombre, email, estado y rol
- asignar cero, uno o varios `Emisores habilitados`
- seleccionar todos los emisores actuales como asignaciones explícitas
- habilitar `Puede crear y editar emisores`
- desactivar usuarios
- reactivar usuarios
- restablecer contraseñas

Un operador puede emitir comprobantes, administrar certificados, sincronizar
puntos de venta, usar emisión masiva y consultar reportes únicamente dentro de
los emisores asignados. `Seleccionar todos` toma la lista actual: los emisores
que se creen después no quedan asignados automáticamente. Dejar la lista vacía
permite iniciar sesión, pero bloquea toda operación scopiada.

La capacidad `Puede crear y editar emisores` no amplía por sí sola la lista
visible. Permite crear un emisor, que se asigna automáticamente al creador, y
editar fichas ya asignadas. Un administrador puede revocar tanto la capacidad
como accesos concretos en una sola actualización.

El rol `Administrador` significa que puede administrar usuarios, crear y
editar emisores, y operar todos los emisores configurados. Sus asignaciones
explícitas se conservan y vuelven a regir si pasa a ser operador; la pantalla
muestra ese alcance antes de confirmar la degradación. El borrado físico de
un emisor queda reservado a administradores porque puede afectar historial
fiscal y relaciones internas.

Al revocar un acceso, tené en cuenta que una solicitud individual ya aceptada y
un lote ya confirmado o encolado pueden terminar. La revocación bloquea nuevas
cargas, confirmaciones, reintentos y consultas de resultado del usuario sobre
ese emisor.

Desactivar un usuario impide que vuelva a iniciar sesión, pero no borra su
historial. FactuFlow no permite que un administrador se desactive a sí mismo ni
se quite su propio permiso de administrador desde la pantalla.

## 12. Sistema

La sección `Sistema` solo aparece para usuarios administradores. Incluye las
pestañas `Estado` y `Almacenamiento`.

Desde `Sistema > Estado` puedes ver señales operativas básicas:
- aplicación backend disponible
- base de datos disponible
- worker de lotes y separación de capacidad entre API y worker
- certificado local del emisor activo para el ambiente ARCA configurado
- conexión ARCA como prueba manual explícita
- resumen de almacenamiento
- evidencia histórica del respaldo de la instalación y acceso a logs según entorno
- guía rápida de soporte con qué revisar, próximo paso seguro y cuándo detenerse
  ante fallas frecuentes
- ficha para soporte con datos mínimos: entorno, emisor activo, recurso afectado,
  estado visible, acción ARCA si existió y evidencia privada fuera de Git

La pantalla usa estados simples: `Correcto`, `Necesita atención` y
`No disponible`. En PostgreSQL, la configuración esperada reserva hasta `4`
conexiones para la API, sin overflow, y `1` conexión dedicada al worker. En
SQLite, que API y worker compartan un único engine es el comportamiento esperado
y no se muestra como degradación. El diagnóstico no expone DSN, credenciales,
rutas privadas ni errores internos crudos.

Si la base responde `503` antes de iniciar la solicitud fiscal, FactuFlow confirmó
una recuperación durable sin intentos: reintentá la misma operación con la misma
clave. Ante `409 pre_arca_estado_bloqueado`, conservá la clave y pedí revisión o
esperá, sin abrir otra operación ni reconciliar ARCA si FECAE no comenzó. Si el
`409` es posterior a esa frontera, indica `Requiere reconciliación` o no sabés si
ARCA fue llamada, no generes otra clave ni cambies los datos: conservá la
operación y verificá su estado. Para una emisión individual, podés retomarla
desde **Comprobantes** con el emisor original. La acción `Probar conexión`
puede llamar a ARCA; no se ejecuta automáticamente al abrir la pantalla. La guía
rápida y la ficha para soporte no reemplazan el runbook privado del VPS ni
autorizan reintentos fiscales automáticos cuando existe incertidumbre post-ARCA.

La separación `4+1` forma parte del contrato aceptado y fue verificada con una
prueba PostgreSQL efímera que no creó lotes ni llamó a ARCA. Para una instalación
concreta, soporte debe confirmar siempre el commit o tag activo.

Antes de una recuperación, soporte comprueba un respaldo apropiado y las
escrituras posteriores. `Evidencia de recuperación` distingue creación,
integridad, ensayo, copia externa y último cotejo por sus fechas y componentes.
Si falta evidencia aparece `No verificado`; incluso un ensayo exitoso no
garantiza cobertura actual ni autoriza restaurar. No hay pasos nuevos por factura.

Desde `Sistema > Almacenamiento` puedes ver:
- uso medido de la instalación
- espacio estimado recuperable
- límite lógico configurado, si existe
- espacio libre real del disco donde corre FactuFlow
- desglose por categorías: base de datos, lotes, certificados, logs,
  temporales y caché
- desglose resumido por emisor, sin mostrar CUIT completo ni datos de clientes
- lotes cerrados que todavía conservan filas originales compactables
- logs antiguos rotados, sin incluir el log activo
- temporales administrados por FactuFlow
- certificados huérfanos gestionados por FactuFlow y no referenciados por la
  base

### Resguardar antes de liberar espacio

Para lotes, logs antiguos y temporales, FactuFlow no libera espacio
directamente desde la selección. Primero debes:

1. Seleccionar los lotes, logs o temporales que quieres liberar.
2. Presionar `Preparar ZIP`.
3. Descargar el archivo de resguardo a tu PC con `Descargar resguardo`.
4. Verificar que el archivo quedó guardado localmente.
5. Recién entonces presionar `Liberar espacio` y confirmar `Ya lo descargué`.

El ZIP incluye un manifest con el contenido exportado, tamaño y checksum. Al
descargar, FactuFlow confirma el checksum del ZIP antes de habilitar la
liberación desde la pantalla. En lotes cerrados, el resguardo incluye resumen y
archivo observado cuando todavía
puede generarse. Después de liberar espacio, FactuFlow compacta esos lotes y
elimina el detalle original por fila del servidor. El lote, los comprobantes,
grupos, totales y auditoría se conservan, pero el archivo observado ya no puede
regenerarse desde el servidor.

La liberación de logs y temporales solo afecta archivos revalidados por el
backend dentro de rutas administradas. FactuFlow no acepta rutas manuales del
usuario ni escanea carpetas generales del sistema.

### Certificados huérfanos

Los certificados huérfanos se limpian en una acción separada. FactuFlow solo
muestra archivos que:
- están dentro de la carpeta configurada de certificados
- fueron generados o gestionados con el patrón interno de FactuFlow
- no están referenciados por ningún certificado registrado en la base

No se exportan claves privadas en los ZIPs de almacenamiento. Antes de limpiar
certificados huérfanos, revisa que la lista corresponda a archivos gestionados
que ya no se usan. Los certificados activos o referenciados no aparecen como
limpiables.

## 13. Limitaciones actuales

- la descarga conjunta desde Comprobantes es un ZIP de la selección; no envía
  archivos por correo ni genera un único PDF combinado
- el PDF se genera bajo demanda y no debe quedar como archivo permanente en el
  servidor cuando la instalación corre en VPS
- los artefactos descargables no vitales, como PDFs, ZIPs, archivos observados
  y temporales, deben descargarse a la PC del usuario y limpiarse del servidor
  después de cumplir su propósito operativo
- el gestor de almacenamiento ya permite diagnóstico, resguardo ZIP y limpieza
  manual de lotes compactables, logs antiguos, temporales y certificados
  huérfanos; todavía no reemplaza una política completa de backup y
  restauración
- los reportes son de consulta, no de exportación
- certificado, conexión y puntos de homologación se validan por webservice, no
  por QR; la evidencia WSFE queda separada por ambiente y nunca se reutiliza en
  producción
- el launcher local de Windows es manual y está orientado a desarrollo/QA; no
  es todavía un instalador ni configura inicio automático con Windows
- antes de cada emisión productiva hay que revisar punto de venta, fecha fiscal,
  formato, concepto fiscal ARCA, descripción facturada, totales y confirmación
  irreversible; backup, logs y salud desplegada se verifican en el plano de
  control cuando el procedimiento operativo lo requiera
- PF-19D usa la consulta WSFE como autoridad técnica por ambiente y conserva las
  guardas fail-closed de PF-19B antes de solicitar CAE. La disponibilidad concreta
  de estas capacidades en una instalación no se infiere desde este manual
- `Sistema > Estado` ya muestra un diagnóstico operativo con API, base, worker,
  separación de pools, certificado local, ARCA manual, almacenamiento, guía
  rápida, ficha para soporte y evidencia histórica de recuperación cuando el
  responsable de la instalación aporta el resumen privado; la trazabilidad
  histórica más completa sigue pendiente
- la gestión de lotes ya permite cerrar parciales, reconciliar externos,
  descartar pendientes, compactar y eliminar cargas sin emisión; todavía falta
  una vista administrativa más completa de eventos y trazabilidad histórica
  para soporte
- el seguimiento liviano evita polling solapado y usa
  intervalos adaptativos; PostgreSQL separa el pool API del worker y el contrato
  `4+1` fue probado en una instancia efímera. Antes de ampliar volumen debe
  verificarse la instalación real en su plano de control; no ejecutes varios
  lotes grandes en paralelo ni reintentes uno demorado sin revisar antes su
  estado
