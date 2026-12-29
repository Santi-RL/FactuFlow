import { expect, test } from "@playwright/test";
import { loginAsAdmin, mockApi } from "./helpers";

test.describe("Emisión masiva", () => {
  test.beforeEach(async ({ page }) => {
    await mockApi(page);
    await loginAsAdmin(page);
    await Promise.all([
      page.waitForResponse(
        (response) =>
          new URL(response.url()).pathname === "/api/perfiles-carga-masiva" &&
          response.ok(),
      ),
      page.waitForURL(/comprobantes\/lotes/),
      page.getByTestId("nav-lotes-comprobantes").click(),
    ]);
  });

  test("debe permitir cambiar la empresa activa", async ({ page }) => {
    await expect(page.getByLabel(/emisor activo/i)).toBeVisible();
    await Promise.all([
      page.waitForResponse(
        (response) =>
          new URL(response.url()).pathname === "/api/perfiles-carga-masiva" &&
          response.request().headers()["x-empresa-id"] === "2" &&
          response.ok(),
      ),
      page.getByLabel(/emisor activo/i).selectOption("2"),
    ]);
    await expect(page.getByLabel(/emisor activo/i)).toHaveValue("2");
    await expect(
      page.getByText("Sucursal Norte SRL", { exact: true }).first(),
    ).toBeVisible();
  });

  test("debe validar y procesar un lote", async ({ page }) => {
    await page.locator('input[type="file"]').setInputFiles({
      name: "lote-prueba.xlsx",
      mimeType:
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      buffer: Buffer.from("archivo e2e"),
    });

    await page.getByRole("radio", { name: /productos/i }).check();
    await page
      .getByRole("radio", { name: /utilizar la descripción del archivo/i })
      .check();
    await page
      .getByRole("radio", { name: /^utilizar la fecha del archivo$/i })
      .first()
      .check();

    await expect(page.getByTestId("validar-lote-final")).toBeEnabled();
    await page.getByTestId("validar-lote-final").click();

    await expect(page.getByText(/archivo validado/i)).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /lote-e2e-1\.xlsx/i }),
    ).toBeVisible();
    await expect(
      page.getByText("Totales listos para emitir", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText(/Siguiente acción:/i)).toBeVisible();
    await expect(
      page.getByText("Resumen operativo completo", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: /emitir comprobantes válidos/i }),
    ).toBeEnabled();

    await page
      .getByRole("button", { name: /emitir comprobantes válidos/i })
      .click();
    await page.getByRole("button", { name: /emitir con esta fecha/i }).click();

    await expect(page.getByTestId("resultado-lote")).toContainText("Emisión completa");
    await expect(page.getByTestId("avance-lote")).toHaveCount(0);
    await expect(
      page.getByRole("main").getByText("Completado", { exact: true }).first(),
    ).toBeVisible();
    await expect(page.getByTestId("resultado-lote")).toContainText(/\d+ emitido/);
  });

  for (const ancho of [390, 1366]) {
    test(`prepara los nunca enviados y confirma el conjunto exacto a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 844 });
      const estado = {
        operacion_id: 71,
        autorizados: 1,
        pendientes: 1,
        rechazados: 1,
        sin_enviar: 2,
        siguiente: null,
        en_curso: false,
      };
      const lote = {
        id: 43,
        empresa_id: 1,
        nombre_archivo: "Pendientes.xlsx",
        estado: "requiere_reconciliacion",
        total_grupos: 5,
        total_filas: 6,
        grupos_validos: 0,
        grupos_con_error: 0,
        grupos_emitidos: 1,
        grupos_fallidos: 1,
        grupos_descartados: 0,
        grupos_reconciliados_externos: 0,
        created_at: "2026-12-10T19:34:00Z",
        control_duplicados: { estado: "sin_coincidencias" },
      };
      const api = "**/api/lotes-comprobantes";
      await page.route(api, (route) => route.fulfill({ json: [lote] }));
      await page.route(api + "/43/resumen", (route) =>
        route.fulfill({
          json: {
            ...lote,
            verificacion: estado.pendientes ? estado : null,
            metadata_json: {
              operacion_idempotente_id: 71,
              verificacion_final: estado.pendientes ? null : estado,
            },
          },
        }),
      );
      await page.route(api + "/43/grupos**", (route) =>
        route.fulfill({
          json: { items: [], total: 5, page: 1, per_page: 2, total_pages: 3 },
        }),
      );
      await page.route(api + "/43/verificar-estado**", (route) => {
        estado.pendientes = 0;
        estado.autorizados = 2;
        lote.estado = "autorizado_parcial";
        lote.grupos_emitidos = 2;
        lote.grupos_fallidos = 3;
        return route.fulfill({ json: estado });
      });
      let envios = 0;
      let vencido = false;
      await page.route(api + "/43/plan-remanente**", (route) => {
        expect(route.request().url()).toContain("operacion_id=71");
        const bloqueo = estado.pendientes
          ? "Primero completá la verificación del lote."
          : vencido
            ? "La fecha de emisión queda fuera de la ventana de ARCA."
            : null;
        return route.fulfill({
          json: {
            lote_id: 43,
            operacion_id: 71,
            bloqueo,
            confirmacion_fecha_fiscal: bloqueo ? null : "seleccion-43",
            mensaje_confirmacion_fecha_fiscal: bloqueo
              ? null
              : "Está seguro que quiere emitir comprobantes con fecha 10/12/2026? Recuerde que luego no podrá emitir comprobantes con fecha anterior para ese mismo punto de venta.",
            comprobantes: [405, 901].map((grupo_id, i) => ({
              grupo_id,
              referencia: "Servicio " + (i + 1),
              filas: i ? [6, 7] : [5],
              receptor: "Receptor de prueba " + (i + 1),
              fecha_emision: "2026-12-10",
              fecha_servicio_desde: "2026-11-01",
              fecha_servicio_hasta: "2026-11-30",
              fecha_vto_pago: "2026-12-20",
              concepto: 2,
              punto_venta: 4,
              tipo_comprobante: 6,
              descripciones: ["Mantenimiento mensual"],
              total: "1250.15",
              moneda: "PES",
            })),
            totales_por_moneda: { PES: "2500.30" },
          },
        });
      });
      await page.route(api + "/43/reintentar-fallidos**", async (route) => {
        envios++;
        const req = route.request();
        expect(req.url()).toContain("background=true");
        expect(req.headers()["x-idempotency-key"]).toBeTruthy();
        expect(req.headers()["x-confirmacion-fecha-fiscal"]).toBe(
          "seleccion-43",
        );
        expect(req.postDataJSON()).toEqual({
          grupo_ids: [405, 901],
          operacion_remanente_id: 71,
        });
        if (ancho === 390) {
          return route.fulfill({
            status: 409,
            json: { detail: "Cambió la habilitación del punto de venta." },
          });
        }
        lote.estado = "en_cola";
        await route.fulfill({ json: { lote, mensaje: "En cola." } });
      });
      await page
        .getByRole("button", { name: "Actualizar", exact: true })
        .click();
      await page.getByTestId("lote-reciente-43").press("Enter");
      const panel = page.getByTestId("resolucion-pendientes-lote");
      await panel.locator("summary").first().press("Enter");
      const abrir = panel.getByRole("button", {
        name: "Revisar comprobantes sin enviar",
      });
      const revision = panel.locator(
        "section[aria-labelledby=titulo-remanente]",
      );
      const confirmar = revision.getByRole("button", {
        name: "Confirmar y emitir solo esta selección",
      });
      const cerrar = revision.getByRole("button", { name: "Cerrar revisión" });
      await abrir.press("Enter");
      await expect(revision.getByRole("heading")).toBeFocused();
      await expect(revision).toContainText("Filas 6, 7 del Excel");
      await expect(revision).toContainText("Total sin enviar $ 2.500,30");
      await expect(revision).toContainText("Primero completá");
      await expect(confirmar).toHaveCount(0);
      await cerrar.click();
      await expect(abrir).toBeFocused();
      await abrir.click();
      await panel.getByRole("button", { name: "Verificar estado" }).click();
      await expect(confirmar).toBeVisible();
      await expect(panel).toContainText("3 pendientes en el lote");
      await expect(panel).toContainText("2 sin enviar y 1 fallido");
      await expect(
        panel.getByRole("button", { name: "Reintentar todo el conjunto" }),
      ).toBeDisabled();
      expect(
        await revision.evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBe(true);
      await page
        .getByText("Verificación del lote", { exact: true })
        .waitFor({ state: "hidden", timeout: 10000 });
      await revision.screenshot({
        path: test.info().outputPath("remanente.png"),
      });
      expect(envios).toBe(0);
      if (ancho === 390) {
        await confirmar.click();
        await expect(revision).toContainText("Cambió la habilitación");
        await expect(confirmar).toHaveCount(0);
        await expect(revision.getByRole("status")).toBeFocused();
        await cerrar.click();
        vencido = true;
        await abrir.click();
        await expect(revision).toContainText("fuera de la ventana");
        await expect(confirmar).toHaveCount(0);
        await page.getByLabel(/emisor activo/i).selectOption("2");
        await expect(revision).toHaveCount(0);
        expect(envios).toBe(1);
      } else {
        await confirmar.dblclick();
        await expect(revision).toHaveCount(0);
        expect(envios).toBe(1);
      }
    });

    test(`permite revisar y confirmar solo el tramo reservado a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 844 });
      const estado = {
        operacion_id: 71,
        autorizados: 1,
        pendientes: 2,
        rechazados: 0,
        sin_enviar: 1,
        siguiente: null,
        en_curso: false,
      };
      const lote = {
        id: 42,
        empresa_id: 1,
        nombre_archivo: "Reserva.xlsx",
        estado: "requiere_reconciliacion",
        total_grupos: 4,
        total_filas: 4,
        grupos_validos: 0,
        grupos_con_error: 0,
        grupos_emitidos: 1,
        grupos_fallidos: 0,
        grupos_descartados: 0,
        grupos_reconciliados_externos: 0,
        created_at: "2026-12-10T19:34:00Z",
        control_duplicados: { estado: "sin_coincidencias" },
        verificacion: estado,
      };
      const api = "**/api/lotes-comprobantes";
      await page.route(api, (route) => route.fulfill({ json: [lote] }));
      await page.route(api + "/42/resumen", (route) =>
        route.fulfill({
          json: { ...lote, verificacion: estado.pendientes ? estado : null },
        }),
      );
      await page.route(api + "/42/grupos**", (route) =>
        route.fulfill({
          json: { items: [], total: 4, page: 1, per_page: 100, total_pages: 1 },
        }),
      );
      await page.route(api + "/42/verificar-estado**", async (route) => {
        expect(route.request().url()).toContain("background=true");
        estado.en_curso = true;
        await route.fulfill({ json: estado });
      });
      const plan = {
        lote_id: 42,
        operacion_id: 71,
        punto_venta: 4,
        tipo_comprobante: 6,
        fecha_emision: "2026-12-10",
        primer_numero_a_enviar: 18,
        ultimo_numero_a_enviar: 19,
        requiere_verificacion: false,
        huella: "a".repeat(64),
        mensaje_confirmacion:
          "Está seguro que quiere emitir comprobantes con fecha 10/12/2026? Recuerde que luego no podrá emitir comprobantes con fecha anterior para ese mismo punto de venta.",
        comprobantes: [18, 19].map((numero) => ({
          numero,
          concepto: 2,
          receptor: "Cliente de prueba " + numero,
          descripciones: ["Servicio mensual"],
          moneda: "PES",
          total: "1250.15",
        })),
        totales_por_moneda: { PES: "2500.30" },
      };
      await page.route(api + "/42/plan-reanudacion**", (route) =>
        route.fulfill({ json: plan }),
      );
      let envios = 0;
      await page.route(
        api + "/42/reanudar-numeracion-reservada**",
        async (route) => {
          envios++;
          const request = route.request();
          expect(request.headers()["x-idempotency-key"]).toBeTruthy();
          expect(request.url()).toContain("operacion_id=71");
          expect(request.postDataJSON()).toEqual({
            fecha_emision: plan.fecha_emision,
            acepta_emision: true,
            huella: plan.huella,
            punto_venta: 4,
          });
          if (ancho === 390) return route.abort();
          estado.autorizados = 3;
          estado.pendientes = 0;
          lote.grupos_emitidos = 3;
          lote.estado = "autorizado_parcial";
          lote.grupos_fallidos = 1;
          await route.fulfill({ json: estado });
        },
      );
      await page
        .getByRole("button", { name: "Actualizar", exact: true })
        .click();
      await page.getByTestId("lote-reciente-42").press("Enter");
      const panel = page.getByTestId("resolucion-pendientes-lote");
      const abrir = async () => panel.locator("summary").first().press("Enter");
      await abrir();
      await panel.getByRole("button", { name: "Verificar estado" }).click();
      await expect(panel).toContainText("Podés cerrar esta pantalla");
      const revisar = panel.getByRole("button", {
        name: "Revisar numeración reservada",
      });
      await expect(revisar).toHaveCount(0);
      estado.en_curso = false;
      await expect(revisar).toBeVisible({ timeout: 10000 });
      await page.route(
        api + "/42/plan-reanudacion**",
        (route) =>
          route.fulfill({
            status: 409,
            json: { detail: "Cambió la habilitación. Se conserva la reserva." },
          }),
        { times: 1 },
      );
      await revisar.click();
      await expect(panel.getByRole("alert")).toContainText(
        "Se conserva la reserva",
      );
      await expect(
        panel.getByRole("button", { name: "Confirmar y emitir este tramo" }),
      ).toHaveCount(0);
      await revisar.click();
      const tramo = panel.locator("section[aria-labelledby=titulo-tramo]");
      await expect(tramo.getByRole("heading")).toBeFocused();
      await expect(tramo).toContainText("10/12/2026 · Punto de venta 0004");
      await expect(tramo).toContainText("00000018");
      await expect(tramo).toContainText("Servicios · Servicio mensual");
      await expect(tramo).toContainText("Total del tramo $ 2.500,30");
      expect(
        await tramo.evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBe(true);
      await tramo.screenshot({ path: test.info().outputPath("tramo.png") });
      await tramo.getByRole("button", { name: "Cancelar" }).click();
      await expect(revisar).toBeFocused();
      expect(envios).toBe(0);
      await revisar.click();
      await tramo
        .getByRole("button", { name: "Confirmar y emitir este tramo" })
        .dblclick();
      if (ancho === 390) {
        await expect(panel.getByRole("alert")).toContainText("Verificá");
        await revisar.click();
        await expect(tramo).toBeVisible();
        await page.getByLabel(/emisor activo/i).selectOption("2");
      } else {
        await expect(page.getByTestId("resultado-lote")).toContainText(
          "3 emitidos",
        );
      }
      await expect(tramo).toHaveCount(0);
      expect(envios).toBe(1);
    });

    test(`un lote con 14 fallidos no presenta el avance como éxito a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 844 });
      const lote = {
        id: 41,
        empresa_id: 1,
        nombre_archivo: "Servicios de noviembre.xlsx",
        estado: "fallido",
        total_grupos: 14,
        total_filas: 14,
        grupos_validos: 0,
        grupos_con_error: 0,
        grupos_emitidos: 0,
        grupos_fallidos: 14,
        grupos_descartados: 0,
        grupos_reconciliados_externos: 0,
        created_at: "2026-12-10T19:34:00Z",
        started_at: "2026-12-10T19:34:03Z",
        finished_at: "2026-12-10T19:34:05Z",
        mensaje_resumen: "No se pudo emitir ningún comprobante del lote.",
        control_duplicados: { estado: "sin_coincidencias" },
      };
      await page.route("**/api/lotes-comprobantes", (route) =>
        route.fulfill({ json: [lote] }),
      );
      await page.route("**/api/lotes-comprobantes/41/resumen", (route) =>
        route.fulfill({ json: lote }),
      );
      await page.route("**/api/lotes-comprobantes/41/grupos**", (route) =>
        route.fulfill({
          json: {
            items: [],
            total: 14,
            page: 1,
            per_page: 100,
            total_pages: 1,
          },
        }),
      );
      await page
        .getByRole("button", { name: "Actualizar", exact: true })
        .click();
      await page.getByTestId("lote-reciente-41").press("Enter");
      const resultado = page.getByTestId("resultado-lote");
      await expect(resultado).toContainText("No se emitió ningún comprobante");
      await expect(resultado).toContainText("0 emitidos · 14 fallidos");
      await expect(page.getByTestId("avance-lote")).toHaveCount(0);
      await expect(page.getByTestId("totales-lote")).toHaveCount(0);
      await resultado.evaluate((element) =>
        element.scrollIntoView({ block: "center" }),
      );
      const limites = await resultado.boundingBox();
      expect(limites!.x).toBeGreaterThanOrEqual(0);
      expect(limites!.x + limites!.width).toBeLessThanOrEqual(ancho);
    });
  }

  test("advierte una segunda carga contablemente equivalente sin avisar duplicados anónimos internos", async ({
    page,
  }) => {
    let processRequests = 0;
    const processUrl = /\/api\/lotes-comprobantes\/\d+\/procesar/;
    page.on("request", (request) => {
      if (processUrl.test(request.url())) {
        processRequests += 1;
      }
    });

    const prepareFile = async (name: string) => {
      await page.locator('input[type="file"]').setInputFiles({
        name,
        mimeType:
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        buffer: Buffer.from(`contenido visual ${name}`),
      });
      await page.getByRole("radio", { name: /productos/i }).check();
      await page
        .getByRole("radio", { name: /utilizar la descripción del archivo/i })
        .check();
      await page
        .getByRole("radio", { name: /^utilizar la fecha del archivo$/i })
        .first()
        .check();
      await page.getByTestId("validar-lote-final").click();
      await expect(page.getByText(/archivo validado/i)).toBeVisible();
    };

    await prepareFile("ventas-anonimas-original.xlsx");
    await expect(page.getByTestId("resumen-control-duplicados")).toHaveCount(0);
    await page
      .getByRole("button", { name: /emitir comprobantes válidos/i })
      .click();
    await page.getByRole("button", { name: /emitir con esta fecha/i }).click();
    await expect(
      page.getByRole("main").getByText("Completado", { exact: true }).first(),
    ).toBeVisible();

    await page.setViewportSize({ width: 390, height: 844 });
    await prepareFile("ventas-anonimas-reordenadas.xlsx");
    await expect(page.getByTestId("resumen-control-duplicados")).toContainText(
      "Hay coincidencias que requieren revisión",
    );
    await page
      .getByRole("button", { name: /emitir comprobantes válidos/i })
      .click();
    await page.getByRole("button", { name: /emitir con esta fecha/i }).click();

    const dialog = page.getByRole("dialog", {
      name: /coincide por completo con otro ya emitido/i,
    });
    await expect(dialog).toBeVisible();
    await page.evaluate(() => {
      document.body.style.zoom = "150%";
    });
    await expect(dialog).toBeVisible();
    const review = dialog.getByRole("button", { name: "Volver a revisar" });
    await expect(review).toBeFocused();
    await expect(dialog).toContainText("Usuario de emisión no registrado");
    const checkbox = dialog.getByRole("checkbox");
    await expect(checkbox).not.toBeChecked();
    await checkbox.focus();
    await checkbox.press("Enter");
    await expect(checkbox).not.toBeChecked();
    expect(processRequests).toBe(2);
    await checkbox.press("Space");
    await expect(checkbox).toBeChecked();
    const accept = dialog.getByRole("button", {
      name: "Emitir como operaciones nuevas",
    });
    await expect(accept).toBeEnabled();
    const [response] = await Promise.all([
      page.waitForResponse(processUrl),
      accept.dblclick(),
    ]);
    expect(response.ok()).toBe(true);
    await expect(dialog).toHaveCount(0);
    await expect(
      page.getByRole("main").getByText("Completado", { exact: true }).first(),
    ).toBeVisible();
    expect(processRequests).toBe(3);
  });
});
