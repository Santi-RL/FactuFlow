# Documentación para agentes

Última revisión: 28/12/2026

Este índice evita reconstruir el proyecto leyendo historia irrelevante. Abrir
sólo la fuente que gobierna la tarea actual.

## Fuentes de verdad

| Pregunta | Fuente |
|---|---|
| ¿Qué producto construimos y qué decisiones requieren autorización? | `VISION.md` |
| ¿Qué viene ahora y en qué orden? | `ROADMAP.md` |
| ¿Qué está aceptado en el repositorio y dónde retomar? | `current-status.md` |
| ¿Qué trabajo activo existe y de qué depende? | `development-portfolio.md` |
| ¿Qué cambió en cada versión? | `CHANGELOG.md` y dossiers |
| ¿Qué está desplegado realmente? | `VPS Hostinger` / `vps-admin` |
| ¿Dónde está la evidencia o documentación retirada? | `docs/project/history/` |

Ninguna release o tag prueba por sí solo el estado de una instalación.

## Lectura mínima por tarea

### Continuar donde quedamos

1. `current-status.md`;
2. primer resultado de «Ahora» en `ROADMAP.md`;
3. diseño enlazado por ese ítem;
4. `git status --short --branch` y sincronía con `origin/main`.

### Decisión de producto o UX

- `VISION.md`;
- `ROADMAP.md` si cambia prioridad;
- manual de usuario o diseño de la pantalla.

Aplicar siempre la regla de simplicidad segura. Si una solución agrega fricción
o reduce una protección, detener la decisión e involucrar al usuario.

### Cambio fiscal, ARCA o emisión

- `fiscal-change-checklist.md`;
- diseño PF aplicable;
- `arca.md` y `docs/arca-ws/NOTAS.md` cuando corresponda;
- `testing.md` y `manual-qa.md`.

### Backend, frontend o estructura

- `structure.md` para ubicar módulos;
- `architecture-direction.md` para fronteras compartidas y evolución hacia
  operación asistida, especialmente cuando un cambio cruza consumidores;
- README del módulo afectado;
- `overview.md` sólo si cambia arquitectura.

### QA y calidad

- `testing.md` para comandos y políticas;
- `manual-qa.md` para recorridos reutilizables;
- `change-quality-gates.md` para riesgo, PR y CI, y su
  [política central de autoreview](change-quality-gates.md#revisión-independiente-con-autoreview)
  para la revisión independiente.

### Seguridad, soporte o despliegue

- `security.md`;
- `support-runbook.md` u `operational-observability.md`;
- `production-workflow.md` sólo con autorización productiva.

## Diseños activos

- PF-03/PF-04/PF-17: [lecturas fiscales A-03](a03-lecturas-fiscales-design.md).
  Bases contrastadas, cobertura histórica explícita y moneda nominal separada.

- PF-03/PF-04/PF-14: [asociación administrativa del receptor](pf-03-04-14-asociacion-cliente.md).
  Define el vínculo opcional sin alterar el snapshot fiscal.

- PF-12/PF-15/PF-17: [instantes operativos y hora argentina](pf-12-15-17-tiempo-operativo.md).
  Separa instantes UTC y presentación argentina de fechas de calendario y
  antecedentes con zona desconocida.

- PF-03/PF-04/PF-13, P1 cerrado y ampliación P2 futura:
  [importes y previsualización fiscal común](pf-03-04-importes-previsualizacion-design.md).
  Separa corrección P1 implementada de admisibilidad/revisión, ampliación P2 de categorías y
  consumo por plantillas; preserva redondeos PF-03B.
- PF-02. El [control del plazo de emisión](pf-02-plazo-emision.md) cubre el
  cambio de día durante la preparación, el registro y la espera del envío.
- PF-02/PF-04. La [reconciliación fiscal integral](pf-02-04-reconciliacion-integral-design.md)
  abarca la recuperación legacy, individual y por grupo.
  Distingue la comparación anterior y el cierre moderno implementados del
  [recorrido P1 de lotes](development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).
  El primer corte P2 incorpora evidencia previa versionada y comparación pura;
  el [segundo corte](pf-04-lecturas-historicas-design.md) implementa las
  lecturas históricas de emisor/punto. El
  [cierre moderno individual](pf-02-04-reconciliacion-integral-design.md#cierre-moderno-individual)
  y la [recuperación por grupo](pf-02-04-reconciliacion-integral-design.md#recuperación-moderna-de-lotes)
  son la base del [seguimiento y la reanudación del lote](development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).
- PF-09, implementación futura:
  [WSAA coordinado y caché cifrada](pf-09-wsaa-coordinacion-cache-design.md).
- PF-18/PF-09, implementación futura:
  [padrón para clientes y alta de emisores](pf-18-09-padron-clientes-emisores-design.md),
  con consultas anticipadas, situación registral fechada y bootstrap sin dependencia circular.
- PF-11/PF-15, señal implementada y recuperación por operación pendiente:
  [recuperación y trazabilidad operativa](pf-11-15-recuperacion-trazabilidad-design.md).
- PF-13/PF-17, contrato del control de emisión masiva:
  [prevención de duplicados en lotes](pf-13-duplicados-lotes-design.md).
- PF-13/PF-17/PF-15. El [diagnóstico y la corrección de fallidos](pf-13-17-diagnostico-recuperacion-lotes-design.md)
  amplían la recuperación del lote con selección visual y seguimiento interno.
- PF-13/PF-17. El [vencimiento desde Excel](pf-13-plantillas-contables-design.md#vencimiento-desde-excel)
  tiene alcance propio dentro del [diseño de plantillas](pf-13-plantillas-contables-design.md).
  La ampliación prevista incluye alias inequívocos y procedencia del receptor y las fechas.
- PF-17. Tanto el [ancho de la carga masiva](pf-17-lotes-ui-design.md#ancho-completo-desde-validar-archivo)
  como la [UI compacta posterior](pf-17-lotes-ui-design.md) requieren revisión
  visual del usuario en la aplicación local antes de publicar cada implementación.
- PF-17/PF-13. La [emisión manual a consumidor final](development-portfolio.md#consumidor-final-en-emisión-manual)
  reutiliza la regla de identificación del receptor.
- PF-18/PF-17, implementación futura:
  [dashboard mensual y fechas de emisión](pf-18-dashboard-mensual-design.md).
- PF-17, implementación futura:
  [períodos rápidos en Reporte de ventas](pf-17-reportes-periodos-design.md) y
  [usuario e historial de actividad de lotes](pf-17-actividad-lotes-design.md),
  este último con trazabilidad PF-15.

El [portafolio](development-portfolio.md) distingue alcance aceptado de
contratos técnicos todavía por cerrar. Un diseño futuro no significa que la
implementación esté autorizada o terminada.
La [validación de planificación de confiabilidad ARCA](../project/analysis/confiabilidad-arca-roadmap.md)
conserva las hipótesis ensayadas, fuentes y límites; no acredita producción.
La [auditoría integral](../project/analysis/auditoria-integral-2026-10.md) conserva
la limpieza y hallazgos de estado actual; la
[dirección de arquitectura](architecture-direction.md) explica cómo encajan los
cortes y el horizonte MCP. Un hallazgo pendiente no es una capacidad terminada.
La [evaluación de Security Cloud y PR](../project/analysis/security-cloud-pr-2026-10.md)
conserva el contraste del escaneo y las actualizaciones propuestas; sus unidades
candidatas y dependencias se consultan en el portafolio. No modifica el orden
del roadmap ni acredita cierres de Security Cloud o una instalación productiva.

## Diseños cerrados de consulta

- PF-17/PF-13, formato argentino y precio unitario:
  [diseño del corte de presentación](pf-17-13-formato-argentino-design.md).

- PF-04/PF-17/PF-13: [notas de crédito y débito individuales](pf-04-17-notas-guiadas-design.md),
  desde factura o «Nuevo comprobante», con originales locales/externos verificables.

- PF-18/PF-17: [descarga directa y ZIP de comprobantes](pf-18-17-descargas-pdf-design.md).
  PDF junto al ojo, selección entre páginas y ZIP completo o ninguno; conserva
  historia, permisos y recursos acotados.

- PF-04: [IVA y legibilidad de PDF](pf-04-pdf-representacion-fiscal-design.md).
  Representación de importes guardados, sin recalcular ni reclasificar historia.

- SC-11: [login y reset concurrente](sc-11-login-reset-design.md).
  Sesiones nuevas vinculadas a la credencial verificada, con compatibilidad legacy.

- PF-13 P1: [fidelidad del receptor](pf-13-receptores-importacion-design.md).
  Conserva identificación y condición explícitas; transición autorizada para
  nuevas importaciones, sin reescribir lotes ni huellas históricas. Constructor,
  padrón y UI futuros consumen esta regla.

- SC-08: [intentos de acceso y recuperación asistida](sc-08-login-recuperacion-design.md).
  Presupuesto antes de bcrypt y reset por consola que conserva permisos y datos.

- SC-09: [correlación y coherencia de respuestas WSFE](sc-09-respuestas-wsfe-design.md).
  Cabecera/detalle atribuibles y cierre incierto sin liberar reservas ni reemitir.

- PF-03/PF-04/PF-14, A-01: [persistencia fiscal fiel](pf-03-04-14-persistencia-fiel-design.md).
  Representación, migración y consumidores implementados; A-03 mantiene bases IVA y moneda.

- PF-13/PF-17: [emisión parcial y reintentos seguros](pf-13-17-reintentos-seguros-parche.md).

- PF-19D:
  [`pf-19d-puntos-venta-authority-design.md`](pf-19d-puntos-venta-authority-design.md)
- PF-06/PF-07/PF-08:
  [`pf-06-08-permisos-multiemisor-design.md`](pf-06-08-permisos-multiemisor-design.md)
- Antecedente de lotes, cortes cerrados; la evolución pendiente está en PF-17:
  [`lotes-ux-redesign.md`](lotes-ux-redesign.md)

- PF-01A/PF-01B: [autorización y estado incierto](pf-01-authorization-integrity-design.md)
  e [integridad persistente](pf-01b-persistence-integrity-design.md).
- PF-02A/PF-02B: [numeración individual](pf-02a-numeracion-individual-design.md)
  y [numeración masiva](pf-02b-numeracion-masiva-design.md). Sus cortes originales
  están cerrados; no confundirlos con la ampliación moderna PF-04/PF-02 pendiente.
- PF-03A/PF-03B: [validación fiscal](pf-03-validacion-fiscal-design.md) e
  [ítems e importes](pf-03b-items-importes-design.md).
- PF-19A/PF-19B/PF-19C: [contención e inventario](pf-19a-rece-contencion-design.md),
  [elegibilidad durable](pf-19b-elegibilidad-rece-design.md) y
  [rechazo global/resolución legacy](pf-19c-rechazo-global-design.md).

Estos diseños se consultan sólo para preservar invariantes o rastrear decisiones.

## Runbooks

- Arquitectura estable: [`overview.md`](overview.md)
- Estructura del repositorio: [`structure.md`](structure.md)
- Integración ARCA: [`arca.md`](arca.md)
- Testing: [`testing.md`](testing.md)
- QA manual: [`manual-qa.md`](manual-qa.md)
- Seguridad: [`security.md`](security.md)
- Observabilidad: [`operational-observability.md`](operational-observability.md)
- Soporte: [`support-runbook.md`](support-runbook.md)
- Launcher local: [`local-launcher-runbook.md`](local-launcher-runbook.md)
- Producción: [`production-workflow.md`](production-workflow.md)
- Gobierno documental:
  [`documentation-governance.md`](documentation-governance.md)

## Reglas de continuidad

- No reabrir un corte cerrado sin evidencia nueva.
- No convertir findings automáticos en prioridades sin validación.
- No copiar conteos, SHAs o historia en roadmap, estado, testing o QA.
- No incluir nombres de ramas temporales en documentación viva.
- No versionar evidencia privada ni datos fiscales reales.
- Corregir hechos comprobables; presentar al usuario las decisiones abiertas.
- Usar ARCA en contenido nuevo y AFIP sólo para compatibilidad legacy.

La política completa de actualización y archivo vive en
[`documentation-governance.md`](documentation-governance.md).
