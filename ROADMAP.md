# Roadmap de FactuFlow

Última revisión: 28/12/2026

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

## Controles transversales

Cada integración de código requiere auditoría verde. El
[portafolio](docs/agents/development-portfolio.md) define los resultados,
dependencias y criterios de aceptación por dominio. Compartir la preparación
fiscal y conservar la comparación y recuperación aceptadas. Cada reparación
puede integrarse con sus propios controles. Las capacidades nuevas esperan
el cierre de los P1 que afectan a sus consumidores.

### Seguridad de dependencias

Revisar la [excepción temporal de Pillow](docs/agents/security.md#excepción-temporal-de-pillow)
ante una nueva publicación, una corrección informada por el auditor o el
22/01/2027 a las 00:00 UTC, lo que ocurra primero. Sin prórroga automática.
Cuando haya versión oficial corregida, actualizar, retirar la excepción y
[verificar PDF y QR](docs/agents/development-portfolio.md#mantenimiento-de-dependencias).

### Puerta de release y despliegue

Cada corte destinado a producción completa validaciones, dossier y publicación
antes de su preflight y despliegue por SHA inmutable, con las autorizaciones
aplicables. El rango, las evidencias, el ensayo y la recuperación van en el
dossier del corte, aplicando la [puerta adicional de release](docs/agents/change-quality-gates.md#puerta-adicional-de-release)
y el [flujo de producción](docs/agents/production-workflow.md). La operación
productiva se acredita en su plano de control; no repetir operaciones cerradas
por un handoff anterior ni exigir completar iniciativas ajenas al rango aceptado.

## Ahora

### 1. PF-02/PF-13/PF-17 — recuperación de lotes de emisión masiva

**P1.** Entregar juntos el seguimiento en segundo plano y la recuperación
desde el lote original. Resolver primero las reservas que quedan inmovilizadas.

- Distinguir una nueva comprobación equivalente de un cambio real del punto
  de venta. Separar una interrupción demostrable antes del envío de una
  autorización incierta. Conservar numeración, contenido, fecha y evidencia.
- Continuar la verificación aunque se cierre la pantalla. Al volver, mostrar
  autorizados, rechazados, pendientes de verificación y comprobantes sin enviar,
  con su próxima acción. Verificar nunca solicita un nuevo CAE.
- Revisar y confirmar cada tramo habilitado con sus datos e importes exactos,
  según el límite vigente de ARCA. Preparar aparte el remanente acreditado
  como nunca enviado mientras continúa la verificación.
- Probar el cambio de día entre la preparación y la solicitud de CAE. Si se
  confirma una brecha, evaluar su corrección antes de los P2 independientes.

Ver [alcance, dependencias y aceptación](docs/agents/development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).

### Ajustes independientes de carga masiva

Los dos ajustes P2 se pueden entregar por separado y no condicionan el P1.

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

**P1.** Mostrar el plazo en hora argentina y el estado de la cola antes de
confirmar. Revalidar junto al envío. Si vence, permitir una fecha explícita
nueva solo para lo acreditado como nunca enviado, con período de servicio y
vínculo de origen. Esta preparación depende de la
[clasificación del lote original](docs/agents/development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).

### 2. PF-18/PF-09 — padrón de clientes y alta de emisores

**P2 fiscal y administrativa.** Con WSAA coordinado y preparación común,
consultar por CUIT y conservar fuente, fecha y datos aceptados. Agrupar y
renovar antes de emitir. En Excel, completar nombre y condición solo a pedido
por archivo. Preservar el alta inicial manual, la opción PDF y las solicitudes
congeladas. Una consulta fallida no acredita consumidor final. Ver
[alcance y aceptación](docs/agents/pf-18-09-padron-clientes-emisores-design.md).

## Más adelante

El [portafolio](docs/agents/development-portfolio.md) detalla las dependencias
y la aceptación de estas líneas sin compromiso inmediato.

- **Análisis de tipos.** Probar [mypy](docs/agents/testing.md#análisis-de-tipos-del-backend)
  en un módulo de entradas externas. Evaluar su ampliación y un informe
  opcional en CI según defectos reproducibles y esfuerzo de revisión.
- **Migraciones mayores ordinarias.** En la revisión trimestral evaluar
  qrcode 8, Pinia 4 y Vue Router 5 por separado. Priorizar
  compatibilidad y soporte, y adelantar cualquier corrección de seguridad.
  Consultar el [inventario y las pruebas por dependencia](docs/agents/development-portfolio.md#mantenimiento-de-dependencias).

- **PF-12/PF-14 — «Olvidé mi contraseña», sin prioridad asignada.** Evaluar
  un canal verificado y una prueba de identidad de un solo uso. Preservar la
  recuperación asistida, las cuentas, los permisos y los datos.
- **PF-05, P2 fiscal.** Reconstrucción histórica externa opcional desde ARCA,
  reanudable y con procedencia y cobertura explícitas. Independiente de emitir
  y reconciliar intentos locales. Ver [alcance](docs/agents/development-portfolio.md#pf-04pf-05).
- **PF-04/PF-17 — ranking, P2.** Separar ventas sin receptor identificable
  de la [atribución individual](docs/agents/development-portfolio.md#pf-04pf-05)
  por tipo y número de documento. Preservar moneda, importes e historia.
- **PF-03/PF-04/PF-13, P2 fiscal:** separar tasa cero, exento, no gravado y
  tributos, y ampliar alícuotas con soporte completo hasta PDF/informes.
  Preservar interpretación histórica y consumir el
  [dominio común de importes](docs/agents/pf-03-04-importes-previsualizacion-design.md).
- **PF-10, P2.** Revisar exportaciones interrumpidas o abandonadas, propiedad
  de archivos y liberación efectiva de espacio sin perder evidencia PF-04/PF-11.
  Ver [almacenamiento](docs/agents/development-portfolio.md#pf-10pf-13pf-16pf-17pf-18).
- **PF-13 — [plantillas contables](docs/agents/pf-13-plantillas-contables-design.md), P2.**
  Interpretar tipo y letra por fila o fijos, documento y condición IVA.
  Guiar la adaptación de formatos anteriores. Mostrar origen de los datos,
  neto, IVA, total y requisitos de facturas y notas con la preparación común.
- **PF-13 — análisis de alícuotas por fila.** Comparar la claridad de «IVA %»
  por columna y valor fijo con las tasas admitidas, verificando neto, IVA y
  total. [Análisis sin prioridad de implementación](docs/agents/development-portfolio.md#trabajo-agrupado-por-línea).
- **PF-13 — procesos largos, P2.** Medir y acotar recursos en tareas
  reanudables sin alterar las garantías de [reintentos](docs/agents/pf-13-17-reintentos-seguros-parche.md).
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
- **PF-17 — [períodos de ventas](docs/agents/pf-17-reportes-periodos-design.md), P3.**
  Mostrar el rango calendario de mes actual, anterior o personalizado.
- **PF-17/PF-15 — actividad de lotes, P2:** mostrar en cada lote el nombre del
  usuario de la última emisión confirmada y desplegar la actividad histórica al
  seleccionarlo, conservando la vista compacta. Ubicación, atribución y aceptación en el
  [diseño de actividad de lotes](docs/agents/pf-17-actividad-lotes-design.md).
- **PF-17 — preparación de lotes, P2.** Compactar la configuración, mantener
  visibles los requisitos y distinguir el archivo nuevo del historial. Aclarar
  el tipo de comprobante del perfil y el origen de los datos del receptor y
  las fechas. El [diseño de emisión masiva](docs/agents/pf-17-lotes-ui-design.md)
  coordina PF-13, PF-15 y PF-10 y requiere revisión local con el usuario.
- **PF-18/PF-17 — tablero, P2.** Distinguir una consulta fallida de cero
  emisiones o ausencia de certificado. Mostrar cantidad y total en pesos del
  mes actual y anterior por fecha fiscal, descontando las notas de crédito del
  importe. Acreditar la última emisión por su instante y mostrar ambas fechas.
  Ver [cálculo, cobertura y estados](docs/agents/pf-18-dashboard-mensual-design.md).
- **PF-18/PF-17 — ícono del certificado, P3.** Mostrar un tilde para «Válido»
  y señales coherentes en los demás estados. Es independiente del resumen mensual.
- **PF-11/PF-15 — automatización de backups, P2:** cifrado, retención, alertas y
  recuperación ensayada hacia un VPS nuevo, después de definir la evidencia
  recuperable del corte operativo. El [diseño de recuperación](docs/agents/pf-11-15-recuperacion-trazabilidad-design.md)
  delimita su alcance; la instalación se documenta en el plano de control.
- **PF-16/PF-17, P2/P3.** Calidad por riesgo, portabilidad, accesibilidad,
  conectividad visible y ayudas contextuales. Delimitar cada resultado en el
  [portafolio](docs/agents/development-portfolio.md#pf-10pf-13pf-16pf-17pf-18).
  - **P3.** Evitar errores falsos al cambiar de emisor durante una búsqueda en
    Clientes. Distinguir listas vacías de filtros sin coincidencias y facilitar
    su limpieza en Clientes y Comprobantes, conservando aislamiento y orden.
  - **P3.** Reproducir la apertura del PDF y ofrecer descarga si la ventana
    falla. Elevar la prioridad ante bloqueo operativo acreditado.
  - **P3.** Verificar duplicados con zoom real al 200 % y lector de pantalla.
    Unificar estado, autoría y avisos por grupo afectado, preservando evidencia
    y bloqueos. Impedir una revisión o decisión consciente es bloqueante.
- **PF-18 — distribución e integraciones, P3.** Simplificar instalación y
  preparar una demo sintética tras estabilizar la operación y cumplir PF-16.
  Acotar soporte, correo e integraciones a tareas de facturación por emisor.
  Preservar PF-10 y reutilizar [descargas y ZIP](docs/agents/pf-18-17-descargas-pdf-design.md).
  El acceso desde Lotes requiere un alcance propio.
- **PF-18 — [operación asistida mediante MCP](docs/agents/architecture-direction.md).**
  Tras estabilizar el núcleo, evaluar consulta, revisión y preparación desde
  los casos de uso de la web. Toda emisión conserva autorización humana
  verificable del contenido exacto, permisos por emisor, idempotencia y
  reconciliación. Sin calendario de implementación.
- **PF-17 — numeración, P3.** Ofrecer desde el editor del punto de venta la
  consulta existente de último y próximo número por tipo. Informativa y a
  pedido, sin reservar ni condicionar la emisión. Preservar PF-02/PF-19.

La [historia de versiones](docs/project/releases/README.md) no acredita
el estado de una instalación.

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
