# Estado aceptado del repositorio

Última revisión: 31/12/2026.

Estado: VIGENTE.

Handoff breve del código aceptado y del punto de continuación. La historia,
evidencia de pruebas y cierres de release viven en changelog, contratos y dossiers.
El estado desplegado autoritativo vive en el plano de control `VPS Hostinger` /
`vps-admin`. No se infiere desde este documento, `main`, una release ni un tag.

## Línea base aceptada

- La release publicada más reciente es `v0.3.20`. Incluye verificación en
  segundo plano, reanudación de reservas por tramos, confirmación separada
  de los comprobantes nunca enviados, control del plazo antes del despacho
  y mejoras de concurrencia y detección de duplicados.
  El [dossier](../project/releases/v0.3.20-candidate.md) conserva el alcance,
  la evidencia de publicación, la CI y los criterios de retorno.
- FastAPI, Vue 3 y persistencia SQLAlchemy; Alembic es el camino canónico de
  esquema fuera de tests controlados. Topología y salud de cada instalación se
  consultan en el plano de control.
- Emisión individual y masiva, clientes, comprobantes, PDF, reportes,
  certificados, puntos, perfiles y formatos se aíslan por emisor activo explícito.
- Los operadores tienen cero, uno o varios accesos por emisor. La capacidad de
  crear/editar fichas no concede administración global ni borrado; contrato en
  [PF-06/PF-07/PF-08](pf-06-08-permisos-multiemisor-design.md).
- Fecha fiscal explícita, confirmación irreversible, idempotencia, reservas
  durables y reconciliación ante posible autorización son invariantes vigentes.

## Contratos implementados que deben conservarse

| Área | Conducta aceptada y fuente dueña |
|---|---|
| Numeración e integridad | Cortes originales PF-01/PF-02 y PF-19A/B/C/D cerrados. La recuperación moderna individual usa el mismo comprobante y CAE acreditados. [Recuperación individual](pf-02-04-reconciliacion-integral-design.md#cierre-moderno-individual) |
| Puntos de venta | WSFE acredita puntos CAE por emisor/ambiente; preferencia compartida de uso y constancia descriptiva opcional separadas. Revisión fiscal y preflight vigentes. [PF-19D](pf-19d-puntos-venta-authority-design.md) |
| Importes e historia | PF-03B calcula; A-01 conserva decimales exactos; A-03 lee bases contrastadas y separa monedas sin conversión. No inferir categorías desde IVA cero o letra C. [Persistencia](pf-03-04-14-persistencia-fiel-design.md), [lecturas](a03-lecturas-fiscales-design.md) |
| Receptor y asociación | Condición IVA explícita y compatible; PF-13 conserva documento/nombre y CF identificado, sin inferir por documento ni reemplazar inválidos por CF. A-02 no elige al azar entre fichas coincidentes. [RG 5616](rg-5616-condicion-iva-receptor-parche.md), [PF-13](pf-13-receptores-importacion-design.md), [A-02](pf-03-04-14-asociacion-cliente.md) |
| Admisibilidad y revisión | P1 cerrado: tasas soportadas explícitas, vista previa decimal del backend y revisión masiva coherente con IVA 27 %. Categorías completas siguen P2. [Contrato](pf-03-04-importes-previsualizacion-design.md) |
| Notas individuales | NC total/parcial y ND A/B/C en pesos desde factura o «Nuevo comprobante», originales locales/externos verificables y asociado en revisión/detalle/PDF. Consumidores técnicos sin alcance declarado conservados. [Contrato y límites](pf-04-17-notas-guiadas-design.md) |
| Descargas | PDF por fila y ZIP completo de la selección entre páginas o de todos los resultados filtrados. Las facturas y notas A, B y C incluyen [orientación de CABA y PBA](pf-04-pdf-representacion-fiscal-design.md#orientación-al-consumidor-en-caba-y-pba) según fecha y jurisdicción, para cualquier condición de IVA. [Contrato de descargas](pf-18-17-descargas-pdf-design.md) |
| Duplicados y retries | Aceptación específica y revalidación; autorizados anteriores intactos y retry sólo de fallidos seleccionados por cola durable. Replay, ownership y reservas conservados. [Duplicados](pf-13-duplicados-lotes-design.md), [reintentos](pf-13-17-reintentos-seguros-parche.md) |
| Respuestas y recuperación legacy | SC-09 conserva correlación e incertidumbre. El P1 legacy exige comparación suficiente; diferencias o cobertura insuficiente conservan CAE atribuible y reserva. No abrir guardas modernas. [SC-09](sc-09-respuestas-wsfe-design.md), [reconciliación](pf-02-04-reconciliacion-integral-design.md) |
| PDF y tiempo | IVA guardado en A/B y detalle legible, sin recalcular; el PDF en pesos omite el bloque visible de moneda/cotización y conserva los datos y el QR. Instantes UTC explícitos y presentación argentina, sin desplazar fechas fiscales. [PDF](pf-04-pdf-representacion-fiscal-design.md), [moneda](a03-lecturas-fiscales-design.md#monedas-y-compatibilidad-http), [tiempo](pf-12-15-17-tiempo-operativo.md) |
| Acceso y recuperación | Presupuesto de login previo a bcrypt, recuperación asistida y sesiones nuevas vinculadas a la credencial verificada, con compatibilidad legacy. [SC-08](sc-08-login-recuperacion-design.md), [SC-11](sc-11-login-reset-design.md) |
| Respaldo | PF-11/PF-15 conserva evidencia externa y señal administrativa de Sistema; cobertura actual desconocida. No garantiza un respaldo actual ni crea otro journal. [Contrato](pf-11-15-recuperacion-trazabilidad-design.md) |

El mantenimiento publicado se consulta en el [historial](../../CHANGELOG.md)
y sus dossiers. Los antecedentes del [análisis de dependencias](../project/analysis/dependencias-2026-10.md)
describen sus propios cortes. Ninguno acredita una instalación.
Versiones, comandos y políticas de pruebas se consultan en sus archivos dueños y
en [testing](testing.md).

## Recuperación de emisiones individuales y de lotes

El [primer corte PF-04/PF-02](pf-02-04-reconciliacion-integral-design.md#primer-corte-p2-evidencia-previa-compartida)
incorpora evidencia previa versionada e inmutable para intentos nuevos,
verificación durable antes de CAE, lector/comparador puros y traslado v6 con
compatibilidad v3/v4/v5. No habilita recuperación moderna ni corrige todavía
las lecturas históricas del emisor; ambas continuaciones conservan su alcance.
El [segundo corte](pf-04-lecturas-historicas-design.md) implementa la lectura
de emisor y punto originales en PDF/QR, comprobantes e informes,
cobertura antigua en los metadatos internos y la contención aceptada de PDF/QR
ante evidencia presente no verificable. La interfaz habitual y el PDF omiten
leyendas técnicas; el bloqueo conserva un mensaje accionable. Reutiliza el
vínculo del intento y no abre recuperación moderna ni cambia la compactación
o el traslado vigentes. El
[cierre moderno individual](pf-02-04-reconciliacion-integral-design.md#cierre-moderno-individual)
permite retomar la verificación desde Comprobantes, acreditar la autorización
y registrar el comprobante original en una transacción. En los lotes, el
[cierre por grupo](pf-02-04-reconciliacion-integral-design.md#recuperación-moderna-de-lotes)
recupera los comprobantes confirmados y conserva pendientes los resultados
inciertos. El [flujo de reservas](pf-02-reanudacion-reservas.md) separa
la consulta en segundo plano de la confirmación de un tramo desde el lote.
Los cambios de fuente permanecen en revisión. La
[revisión de los nunca enviados](pf-02-remanente.md) se puede abrir durante
la verificación. Solo se habilita el envío tras el cierre, con los datos
originales y una nueva confirmación fiscal de esa selección.
Al reabrir, la [continuidad del punto de venta](pf-02-remanente.md#reapertura-y-comprobación-del-punto-de-venta)
se acredita con el mismo criterio que para las reservas. La revisión
comprueba la serie y el punto antes de ofrecer la confirmación. La pantalla
separa los fallidos de los comprobantes sin enviar y distingue la página
del conjunto del lote.
El [plazo de emisión](pf-02-plazo-emision.md)
se comprueba con el día argentino hasta el despacho de cada solicitud.
La revisión, el detalle y el PDF comparten el
[precio unitario legible](pf-17-13-formato-argentino-design.md).
Los formularios muestran fechas argentinas y transmiten ISO. Los reportes y los
ejemplos de plantillas comparten la presentación argentina. Consultar los cierres operativos de
notas y descargas en el plano de control. No repetir sus preflight por un
handoff reemplazado.

El orden y alcance macro se toman exclusivamente de
[`ROADMAP.md`](../../ROADMAP.md); el inventario y dependencias están en el
[portafolio](development-portfolio.md). Los diseños futuros no describen
capacidades implementadas. La preparación no autoriza por sí sola implementar,
publicar o desplegar; cada operación conserva su alcance autorizado.

## Condiciones de continuidad

- Antes de usar un formato antiguo para una nueva importación, revisar tipo
  documental y condición IVA explícitos según PF-13. La adaptación del formato
  seleccionado sigue pendiente y no modifica lotes anteriores.
- La comparación entre IVA fijo y por fila sigue como análisis, sin
  compromiso de versión ni cambios de configuración autorizados.
- La revisión visual local acordada para la [UI de lotes](pf-17-lotes-ui-design.md)
  precede a publicar esa implementación; no queda cerrada por otros controles.
- Cada operación requiere su respaldo y controles aplicables. El historial
  de una instalación se consulta en el plano de control.

## Cómo retomar

1. Revisar estado de Git y sincronía con `origin/main`, preservando cambios ajenos.
2. Leer `VISION.md`, el primer P1 del roadmap y la
   [aceptación de recuperación](development-portfolio.md#recuperación-de-lotes-de-emisión-masiva).
   Distinguir la revalidación de reservas del seguimiento de consultas.
3. Usar el [índice de agentes](README.md) para abrir sólo contratos/runbooks
   aplicables; completar el checklist fiscal antes de implementar si corresponde.
4. No consultar ni modificar producción sin autorización explícita y el
   enrutamiento hacia `vps-admin`.

El [archivo histórico](../project/history/README.md) preserva el handoff anterior.
No es necesario leer auditorías o diseños cerrados para reconstruir el siguiente
paso; sólo se consultan para rastrear una decisión o proteger un contrato afectado.
