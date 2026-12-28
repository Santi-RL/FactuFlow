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
