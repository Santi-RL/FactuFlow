# Dossiers de releases

Estado: HISTÓRICO Y OPERATIVO POR CANDIDATO.

Esta carpeta conserva inventario, migración, rollback y evidencia de candidatos
concretos. Un dossier no crea una release, no acredita un despliegue y no
autoriza producción.

- `CHANGELOG.md` resume cambios publicados.
- `ROADMAP.md` ordena trabajo futuro.
- `docs/agents/current-status.md` contiene el handoff del repositorio.
- `docs/agents/production-workflow.md` define el procedimiento reutilizable.
- El estado desplegado vive exclusivamente en `VPS Hostinger` / `vps-admin`.

## Índice

- [v0.3.20](v0.3.20-candidate.md) reúne la recuperación de comprobantes sin enviar, el control de plazo al emitir y las mejoras de concurrencia y duplicados.
- [v0.3.19](v0.3.19-candidate.md) reúne la validación y la recuperación de lotes, la presentación del resultado y las mejoras de PDF.
- [v0.3.18](v0.3.18-candidate.md) incorpora fechas y números argentinos en formularios, reportes, PDF y ejemplos de plantillas.
- [v0.3.17](v0.3.17-candidate.md) incorpora el precio unitario legible en la revisión, el detalle y el PDF.
- [`v0.3.16-candidate.md`](v0.3.16-candidate.md): recuperación de autorizaciones
  de lotes interrumpidos, con cierre por grupo y rollback acotado.
- [`v0.3.15-candidate.md`](v0.3.15-candidate.md): recuperación de la emisión
  individual interrumpida de facturas y notas.
- [`v0.3.14-candidate.md`](v0.3.14-candidate.md): vencimiento de pago en notas
  individuales y detalle de rechazos confirmados.
- [`v0.3.13-candidate.md`](v0.3.13-candidate.md): publicación de notas de crédito
  y débito individuales; alcance fiscal, revisión, CI, compatibilidad y recuperación.
- [`v0.3.12-candidate.md`](v0.3.12-candidate.md): publicación de descarga directa
  de PDF y ZIP completo de selección PF-18/PF-17; controles, actualización,
  respaldo/restauración y retorno; publicación y producción separadas.
- [`v0.3.11-candidate.md`](v0.3.11-candidate.md): publicación del PDF en pesos
  sin moneda/cotización visibles y mantenimiento de CI aceptado; datos, QR y
  bloqueos conservados, sin nuevas migraciones ni dependencias; CI, ensayo y
  recuperación documentados, con publicación y despliegue separados.
- [`v0.3.10-candidate.md`](v0.3.10-candidate.md): publicación del parche de
  presentación de comprobantes, sin leyendas técnicas; trazabilidad y bloqueos
  conservados, CI, compatibilidad y retorno sin cambios de esquema;
  publicación separada de la operación productiva.
- [`v0.3.9-candidate.md`](v0.3.9-candidate.md): publicación de evidencia previa
  e identidad histórica PF-04/PF-02, mantenimiento, migración y recuperación;
  CI y cierre de publicación separados de la operación productiva.
- [`v0.3.8-candidate.md`](v0.3.8-candidate.md): publicación de persistencia fiel,
  lecturas por moneda, receptor/importes P1, recuperación legacy, PDF y protección
  de acceso/sesiones; compatibilidad, ensayo y cierre documental operativo,
  separados del estado desplegado autoritativo.
- [`v0.3.7-candidate.md`](v0.3.7-candidate.md): publicación del corte de
  mantenimiento, contratos fiscales, compatibilidad y recuperación.
- [`rg5616-condicion-iva.md`](rg5616-condicion-iva.md): diseño fiscal, matriz
  oficial y validación del campo obligatorio del receptor.
- [`pf13-17-reintentos-seguros.md`](pf13-17-reintentos-seguros.md): diseño fiscal,
  compatibilidad y evidencia del parche de emisión parcial y reintentos.

- [`pf13-duplicados-candidate.md`](pf13-duplicados-candidate.md): cierre y
  publicación de `v0.3.6`, prevención de duplicados PF-13/PF-17.
- [`v0.3.5-candidate.md`](v0.3.5-candidate.md): cierre y publicación de
  operadores con permisos multiemisor PF-06/PF-07/PF-08; despliegue pendiente.
- [`v0.3.4-candidate.md`](v0.3.4-candidate.md): cierre y publicación de PF-19D,
  autoridad WSFE y preferencia operativa de puntos de venta.
- [`v0.3.3-candidate.md`](v0.3.3-candidate.md): cierre y publicación del
  contrato de ítems e importes PF-03B.
- [`v0.3.2-candidate.md`](v0.3.2-candidate.md): snapshot de cierre y publicación
  de `v0.3.2`.
- [`v0.3.2-design-qa.md`](v0.3.2-design-qa.md): evidencia visual asociada.
- [`v0.3.1-candidate.md`](v0.3.1-candidate.md): cierre de `v0.3.1`.
- [`v0.3.0-candidate.md`](v0.3.0-candidate.md): preparación de `v0.3.0`.
- [`v0.2.2-candidate.md`](v0.2.2-candidate.md): dossier de `v0.2.2`.

Los estados como “despliegue pendiente” dentro de un dossier reflejan el
momento en que fue congelado; no describen la instalación actual.
