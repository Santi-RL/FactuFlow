# Roadmap de FactuFlow

Última revisión: 22/12/2026

Estado: VIGENTE.

Este documento muestra hacia dónde avanza FactuFlow y en qué orden. La visión
canónica vive en [`VISION.md`](VISION.md), el inventario completo de trabajo en
[`docs/agents/development-portfolio.md`](docs/agents/development-portfolio.md) y
la historia en [`CHANGELOG.md`](CHANGELOG.md).

## Cómo leerlo

- **Ahora:** unidades aceptadas y ordenadas para los próximos cortes.
- **Después:** trabajo aceptado cuya ejecución depende de cerrar «Ahora».
- **Más adelante:** líneas válidas sin compromiso inmediato ni orden interno.

Las prioridades expresan impacto, no tamaño:

- **P0:** incidente activo, autorización fiscal incorrecta, pérdida o exposición
  de datos. Interrumpe el orden normal.
- **P1:** seguridad fiscal, continuidad operativa o bloqueo real de facturación.
- **P2:** robustez, recuperación y mejora importante del trabajo administrativo.
- **P3:** evolución opcional de UX, UI, distribución o conveniencia.

Una mejora visual puede ascender si bloquea la operación. Una herramienta no
decide prioridades por su severidad automática. Las fechas y versiones se fijan
solo cuando el usuario aprueba un corte concreto.

Cada PF identifica una línea, no una tarea indivisible. Sus cortes pueden tener
prioridades y horizontes distintos. Una dependencia compartida exige la
capacidad necesaria, no terminar toda la línea relacionada. La prioridad mide
impacto; el orden de ejecución lo fijan «Ahora» y «Después».

## Ahora

El [portafolio](docs/agents/development-portfolio.md) adjudica responsables y
aceptación. Los cortes P1 conservan sus dueños; coordinar su preparación
común para no crear validaciones o máquinas fiscales paralelas.
Cada integración de runtime exige auditoría verde. Las
reparaciones fiscales preservan la comparación y recuperación aceptadas: cada unidad
puede integrarse al cumplir su contrato y sus checks, sin esperar una reparación
conjunta de todo el proyecto. Las capacidades nuevas esperan el cierre de los
P1 que afectan sus consumidores.

### Seguridad de dependencias

**Actualizar Pillow en cuanto haya una versión oficial corregida.** Retirar
en el mismo cambio la [excepción temporal de CVE-2026-137940](docs/agents/security.md#excepción-temporal-de-pillow).
Revisar antes del 22/01/2027 a las 00:00 UTC si aún no hay corrección.
No renovar automáticamente la excepción.
Ver el [alcance y los criterios de aceptación](docs/agents/development-portfolio.md#mantenimiento-de-dependencias).

### Puerta de release y despliegue

Cada corte destinado a producción completa validaciones, dossier y publicación
antes de su preflight y despliegue por SHA inmutable, con las autorizaciones
aplicables. El rango, las evidencias, el ensayo y la recuperación van en el
dossier del corte, aplicando la [puerta adicional de release](docs/agents/change-quality-gates.md#puerta-adicional-de-release)
y el [flujo de producción](docs/agents/production-workflow.md). La operación
productiva se acredita en su plano de control; no repetir operaciones cerradas
por un handoff anterior ni exigir completar iniciativas ajenas al rango aceptado.

### 1. PF-02/PF-13/PF-17 — recuperación de lotes de emisión masiva

**Prioridad:** P1 para la próxima versión. Los dos resultados se entregan juntos.

**Continuidad en producción.** Mantener los parches de recuperación en
producción hasta que los reemplace la próxima versión. Antes de desplegar esa
versión, integrar los parches en `main` como base del corte P1 y verificar el
recorrido completo de recuperación.

1. **Recuperar desde el lote original.** Distinguir comprobantes autorizados,
   rechazados, con autorización por verificar y sin enviar. Permitir preparar
   el remanente mientras se verifica el envío anterior y confirmar la
   reanudación segura por tramos con su numeración y el límite vigente de ARCA.
2. **Verificar en segundo plano.** Guardar los CAE por grupos de comprobantes
   y recuperar el avance al volver al lote, incluso después de una desconexión.
   Conservar el motivo original y el rango afectado en el historial de soporte.

**Criterio de aceptación.** Una persona administrativa puede entender qué pasó,
qué comprobantes están afectados, qué está haciendo FactuFlow y cómo retomar el
trabajo desde el lote. La pantalla indica la acción disponible o explica qué se
está verificando mientras corresponde esperar. Consultar el
[alcance y la aceptación](docs/agents/development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).

### Ajustes de carga masiva para la próxima versión

Estos dos ajustes P2 se planifican por separado del P1 de recuperación.

- **PF-13/PF-17 — vencimiento desde Excel.** Permitir guardar el perfil y
  calcular el vencimiento el mismo día o sumando días a la fecha de emisión
  de cada comprobante. Mostrar las fechas antes de confirmar. Ver el
  [contrato de vencimiento](docs/agents/pf-13-plantillas-contables-design.md#vencimiento-desde-excel).
- **PF-17 — ancho útil.** Desde «Validar archivo», aprovechar todo el ancho
  sin plegar el menú ni mover columnas al desplazarse. Mantener importes
  legibles e historial accesible. Ver el [alcance y la revisión local](docs/agents/pf-17-lotes-ui-design.md#ancho-completo-desde-validar-archivo).

### 2. PF-09/PF-12/PF-14 — contratos e invariantes de plataforma

**Prioridad:** P2, elevable por evidencia.

Priorizar coordinación WSAA entre consumidores/procesos y tickets cifrados,
con identidad, renovación y recuperación seguras. Contrato en el
[diseño WSAA](docs/agents/pf-09-wsaa-coordinacion-cache-design.md).
Endurecer certificados/ambientes, constraints reversibles y contratos HTTP por
cortes de dominio; no exigir terminar toda la plataforma para un consumidor.

### 3. PF-13/PF-17/PF-15 — diagnóstico y corrección de fallidos

**P2 operativa, con alcance por delimitar.** Sobre la recuperación del lote
original, explicar los rechazos por fila, permitir seleccionar y excluir
comprobantes y luego corregir datos en una nueva preparación. Conservar el
vínculo solo en el seguimiento interno, sin marcas en la factura ni consulta
previa de APOC. Ver el [diseño de diagnóstico y recuperación](docs/agents/pf-13-17-diagnostico-recuperacion-lotes-design.md).

## Después

### 1. PF-13/PF-17 — plazo fiscal de emisión y recuperación del remanente

**Prioridad:** P1. Mostrar el plazo en hora argentina y el estado de la cola
antes de confirmar. Revalidar el plazo antes de solicitar CAE. Si vence,
preparar solo las filas nunca enviadas con una nueva fecha confirmada, conservar
el período de servicio y registrar el vínculo de origen. Depende del corte P1
de recuperación del lote original.

### 2. PF-18/PF-09 — padrón de clientes y alta de emisores

**Prioridad:** P2 fiscal y administrativa. Consultar ARCA para completar datos
por CUIT y detectar cambios de régimen; conservar fuente y fecha de verificación.
En Excel, ofrecer completar razón social/nombre y condición registral desde
CUIT como opción explícita por archivo, desactivada por defecto; conservar los
datos aceptados para reportes y PDFs. No consultar cada Excel automáticamente
ni prometer obtener CUIT desde cualquier documento.
Anticipar y agrupar consultas, reutilizar caché y renovar fuera del tramo de CAE.
Mantener alternativas manual/PDF y resolver credenciales del primer emisor;
no convertir ausencia de respuesta en CF ni alterar solicitudes congeladas.
Depende de la capacidad WSAA necesaria, receptor P1 y preparación común.
Política de actualización, límites y aceptación en el
[diseño de padrón](docs/agents/pf-18-09-padron-clientes-emisores-design.md).

## Más adelante

Estas líneas están aceptadas, pero no deben desplazar problemas fiscales u
operativos confirmados:

- **Adopción gradual de mypy.** Empezar con un módulo pequeño del backend
  que procese datos externos y revisar los casos en que pueda faltar un valor.
  Confirmar los problemas con pruebas específicas. Ampliar el análisis por
  módulo según los defectos detectados y el esfuerzo de revisión. Evaluar
  un informe optativo en CI solo si los resultados son reproducibles y útiles.
  Ver la [guía de análisis manual](docs/agents/testing.md#análisis-de-tipos-del-backend).

- **Migraciones mayores ordinarias.** En la revisión trimestral evaluar
  qrcode 8, Pinia 4 y Vue Router 5 por separado. Priorizar
  compatibilidad y soporte, y adelantar cualquier corrección de seguridad.
  Consultar el [inventario y las pruebas por dependencia](docs/agents/development-portfolio.md#mantenimiento-de-dependencias).

- **PF-12/PF-14 — «Olvidé mi contraseña», sin prioridad asignada:** considerar
  recuperación autónoma mediante un canal verificado y una prueba de identidad
  de un solo uso. Conservar cuentas, permisos y datos, y la recuperación asistida
  por el administrador o responsable de la instalación. Canal, configuración y
  diseño pendientes; sin compromiso de implementación ni inclusión en el corte
  actual. Inventario relacionado en el [portafolio](docs/agents/development-portfolio.md).
- **PF-05, P2 fiscal:** reconstrucción histórica externa opcional, reanudable y
  con procedencia desde ARCA, después del snapshot PF-04. No es requisito para
  emitir ni para reconciliar intentos locales. Alcance en el portafolio.
- **PF-04/PF-17 — atribución del ranking, P2 administrativa:** evitar agrupar
  receptores sin identificar bajo el nombre de una persona. Separar ese agregado
  del ranking individual y distinguir tipo y número de documento en los
  identificados, conservando moneda, importes e historia. No adelanta «Ahora» ni
  «Después»; alcance y aceptación en el [portafolio](docs/agents/development-portfolio.md#pf-04pf-05).
- **PF-03/PF-04/PF-13, P2 fiscal:** separar tasa cero, exento, no gravado y
  tributos, y ampliar alícuotas con soporte completo hasta PDF/informes.
  Preservar interpretación histórica y consumir el
  [dominio común de importes](docs/agents/pf-03-04-importes-previsualizacion-design.md).
- **PF-10:** exportaciones, resguardo confirmado y liberación segura de
  almacenamiento. **P2**; depende de preservación histórica PF-04 y recuperación
  PF-11. Alcance en el [portafolio](docs/agents/development-portfolio.md).
- **PF-13 — plantillas contables e importación fiscal, P2.** Configurar tipo
  y letra fijos o por fila. Distinguir documento y condición IVA, aceptar
  alias inequívocos y anticipar los requisitos de A y de las notas. Mostrar
  neto, IVA, total y origen de cada dato sin exigir códigos técnicos. El
  [constructor](docs/agents/pf-13-plantillas-contables-design.md) reutiliza la
  preparación fiscal común, la regla de receptor y el padrón opcional. Conserva
  PF-01/PF-03, aislamiento por emisor y coordinación con PF-14/PF-17.
- **PF-13 — alícuotas por fila, análisis para la próxima versión:** evaluar
  cuándo conviene declarar «IVA %» en una columna y cuándo conservar un valor
  fijo en la plantilla, usando las tasas ya soportadas (0 %, 10,5 %, 21 % y
  27 %). Revisar la claridad del constructor y la validación de neto, IVA y
  total, sin ampliar tasas ni reinterpretar lotes históricos. Sin prioridad de
  implementación asignada; no cambia las configuraciones actuales ni forma
  parte de v0.3.8. Alcance en el
  [portafolio](docs/agents/development-portfolio.md#trabajo-agrupado-por-línea).
- **PF-13 — procesos largos y eficiencia, P2:** límites de recursos y tareas
  reanudables generales, conservando invariantes fiscales. El reintento de lotes
  parciales, su progreso y la recuperación de reservas terminales están cubiertos
  por el [contrato del parche cerrado](docs/agents/pf-13-17-reintentos-seguros-parche.md). Alcance restante en el
  [portafolio](docs/agents/development-portfolio.md).
- **PF-13/PF-15/PF-17 — cierre por fila y rendimiento, P2.** Extender el
  [seguimiento interno](docs/agents/development-portfolio.md#recuperación-de-lotes-de-emisión-masiva)
  a cada fila resuelta, identificar borradores sustituidos y medir por etapa
  el tiempo de procesamiento.
- **PF-17/PF-13 — consumidor final en emisión manual, sin prioridad asignada.**
  Admitir facturas B/C con nombre y sin documento cuando corresponda.
  Aplicar la [regla común de identificación](docs/agents/development-portfolio.md#consumidor-final-en-emisión-manual)
  antes de emitir.
- **PF-17 — claridad del documento del receptor, P3:** mostrar «Sin identificar»
  cuando se acredite el tipo documental 99. Conservar nombre y condición IVA
  por separado, sin inferir consumidor final por falta de documento. Si la
  historia no acredita el tipo, usar «Sin documento informado».
  Alcance en el [portafolio](docs/agents/development-portfolio.md#trabajo-agrupado-por-línea).
- **PF-17 — períodos rápidos, P3:** facilitar el Reporte de ventas con
  «Mes actual», «Mes anterior» y selección
  personalizada, completando Desde/Hasta y mostrando el rango calendario.
  Alcance y aceptación en el
  [diseño de períodos rápidos](docs/agents/pf-17-reportes-periodos-design.md).
- **PF-17/PF-15 — actividad de lotes, P2:** mostrar en cada lote el nombre del
  usuario de la última emisión confirmada y desplegar la actividad histórica al
  seleccionarlo, conservando la vista compacta. Ubicación, atribución y aceptación en el
  [diseño de actividad de lotes](docs/agents/pf-17-actividad-lotes-design.md).
- **PF-17 — preparación de lotes, P2.** Compactar la configuración, mantener
  visibles los requisitos y distinguir el archivo nuevo del historial. Aclarar
  el tipo de comprobante del perfil y el origen de los datos del receptor y
  las fechas. El [diseño de emisión masiva](docs/agents/pf-17-lotes-ui-design.md)
  coordina PF-13, PF-15 y PF-10 y requiere revisión local con el usuario.
- **PF-18/PF-17 — dashboard mensual, P2:** mostrar cantidad y total en pesos del
  mes actual y anterior según fecha del comprobante, con mes/año y alcance
  explícitos; descontar notas de crédito del importe. El último comprobante
  debe reflejar la emisión más
  reciente e incluir fecha del comprobante y fecha/hora de emisión acreditada.
  Complementa la prevención de duplicados PF-13, con UX PF-17 y trazabilidad
  PF-15. Contrato, límites históricos y aceptación en el
  [diseño de resumen mensual](docs/agents/pf-18-dashboard-mensual-design.md).
- **PF-18/PF-17 — estado del certificado, P3:** «Válido» debe mostrar un
  tilde de éxito; ícono y color deben acompañar cada estado, sin advertencia
  fija para un certificado válido. Es independiente de los nuevos agregados
  mensuales; comparte el [diseño del dashboard](docs/agents/pf-18-dashboard-mensual-design.md).
- **PF-11/PF-15 — automatización de backups, P2:** cifrado, retención, alertas y
  recuperación ensayada hacia un VPS nuevo, después de definir la evidencia
  recuperable del corte operativo. El [diseño de recuperación](docs/agents/pf-11-15-recuperacion-trazabilidad-design.md)
  delimita su alcance; la instalación se documenta en el plano de control.
- **PF-16/PF-17 — calidad y uso administrativo, P2/P3:** cobertura dirigida por
  riesgo y portabilidad de herramientas; accesibilidad, conectividad visible y
  ayudas contextuales. Los cortes se priorizan por riesgo concreto en el
  [portafolio](docs/agents/development-portfolio.md), sin refactor global.
  En Clientes, evitar avisos falsos de error al combinar búsqueda y cambio de
  emisor; en Clientes y Comprobantes, distinguir listas vacías de filtros sin
  coincidencias y facilitar limpiar los filtros (**PF-17, P3, Más adelante**).
  Ambos conservan el aislamiento por emisor y el orden vigente.
  Comprobar localmente la previsualización PDF y ofrecer una alternativa clara
  si el navegador bloquea la ventana (**P3**, elevable ante bloqueo operativo
  comprobado); no atribuirle una causa sin reproducirla.
  Después del primer release de prevención de duplicados, completar la
  verificación adicional de zoom real al 200 % y lector de pantalla del diálogo,
  junto con ajustes visuales menores que no bloqueen la operación (**P3**).
  Aclarar también el resumen y la atribución visibles cuando una coincidencia
  corresponde a una emisión todavía en curso, conservando su bloqueo.
  Unificar el estado informado de esos avisos bloqueados y limitar las
  advertencias de filas a los grupos realmente afectados, sin modificar la
  evidencia ni las restricciones de emisión del control de duplicados.
  Este seguimiento no retrasa el control fiscal; cualquier defecto que impida
  revisar, cancelar o confirmar conscientemente conserva prioridad de bloqueo.
- **PF-18 — distribución e integraciones, P3:** soporte, correo e integraciones;
  instalación simplificada y demo controlada para terceros tras
  estabilizar operación y cumplir la puerta de calidad PF-16. Preservar
  almacenamiento seguro PF-10 y consumir el
  [contrato de descarga ZIP y selección múltiple](docs/agents/pf-18-17-descargas-pdf-design.md),
  sin crear otro pendiente equivalente aquí. Un acceso
  específico desde Lotes queda fuera de ese corte. Alcance restante en el
  [portafolio](docs/agents/development-portfolio.md).
- **PF-18 — operación asistida mediante MCP, horizonte futuro:** permitir que
  un agente consulte, revise un Excel y prepare facturas o lotes sobre los mismos
  casos de uso de la web. La emisión conserva autorización humana verificable
  sobre los datos exactos, permisos por emisor, idempotencia y reconciliación.
  La [dirección de arquitectura](docs/agents/architecture-direction.md) orienta
  las piezas previas; sin calendario ni plan de implementación detallado y tras
  estabilizar el núcleo. No introduce otro motor fiscal ni administración ajena
  a la facturación.
- **PF-17 — consulta opcional de numeración, P3:** dentro del editor de punto de
  venta y bajo demanda, consultar el
  último comprobante autorizado y el próximo número mediante
  `FECompUltimoAutorizado`. No será columna permanente ni requisito para emitir.
  Preserva PF-02/PF-19; delimitar el corte en el
  [portafolio](docs/agents/development-portfolio.md).

El detalle, dependencias y adjudicación de estos temas viven en el
[`portafolio de desarrollo`](docs/agents/development-portfolio.md).

Los cortes completados, releases y su evidencia se consultan en
[`CHANGELOG.md`](CHANGELOG.md) y
[`docs/project/releases/`](docs/project/releases/README.md). El estado
desplegado no se infiere desde este repositorio.

## Gobierno del roadmap

- Cada iniciativa debe explicar problema, resultado, prioridad, dependencias y
  enlace al detalle; no copiar su plan de implementación.
- Sólo se actualiza cuando cambia una prioridad, entra o sale una iniciativa o
  se acepta un resultado macro.
- El trabajo terminado sale de las secciones prospectivas y pasa al changelog,
  dossier o archivo histórico.
- Un agente no puede agregar fricción operativa ni reducir seguridad por cuenta
  propia. Debe aplicar la regla de simplicidad segura de `VISION.md` y solicitar
  una decisión explícita del usuario.
- El snapshot íntegro anterior a esta estructura está en
  [`docs/project/history/roadmap-through-2026-08-29.md`](docs/project/history/roadmap-through-2026-08-29.md).
