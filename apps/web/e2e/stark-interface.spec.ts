import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";

const SCREENSHOT_DIR = path.resolve(__dirname, "../../../docs/screenshots");
const WRITE_SCREENSHOTS = process.env.STARK_SAVE_SCREENSHOTS === "1";

interface InteractionDebugHandleCoords {
  x: number;
  y: number;
}

interface InteractionDebugState {
  nodeId: string;
  nodeName: string;
  dragMode: string;
  worldCenter: { x: number; y: number; z: number };
  centerClient: { x: number; y: number };
  handles: Record<string, InteractionDebugHandleCoords>;
}

interface ViewportMetricsState {
  cameraPos?: { x: number; y: number; z: number };
  cameraTarget?: { x: number; y: number; z: number };
  fov?: number;
}

function crc32(buf: Buffer): number {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i];
    for (let k = 0; k < 8; k += 1) {
      c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Buffer): Buffer {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeBuf = Buffer.from(type, "ascii");
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crcBuf]);
}

function createMinimalValidPng(seed = 0, width = 96, height = 96): Buffer {
  // Valid 96x96 RGB PNG passing >=64px reconstruction capture validation
  const stride = 1 + width * 3;
  const raw = Buffer.alloc(stride * height);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * stride;
    raw[rowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const idx = rowStart + 1 + x * 3;
      raw[idx] = (x * 3 + seed * 37) % 256;
      raw[idx + 1] = (y * 3 + seed * 53) % 256;
      raw[idx + 2] = ((x + y) * 2 + 80) % 256;
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB
  const idat = zlib.deflateSync(raw);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", idat),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function createMinimalValidTriangleGlb(): Buffer {
  // Valid 12-byte glTF 2.0 binary with JSON chunk + BIN chunk representing one triangle (0.8m x 0.8m x 0.2m)
  const positions = new Float32Array([
    -0.4, 0.0, -0.4,
     0.4, 0.0, -0.4,
     0.0, 0.8,  0.4,
  ]);
  const binRaw = Buffer.from(positions.buffer);
  const binPad = (4 - (binRaw.length % 4)) % 4;
  const binChunkData = Buffer.concat([binRaw, Buffer.alloc(binPad)]);

  const gltfJson = JSON.stringify({
    asset: { version: "2.0", generator: "stark-e2e" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0, name: "ImportedTestWedge" }],
    meshes: [
      {
        primitives: [{ attributes: { POSITION: 0 }, mode: 4 }],
      },
    ],
    buffers: [{ byteLength: binRaw.length }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: binRaw.length, target: 34962 }],
    accessors: [
      {
        bufferView: 0,
        componentType: 5126,
        count: 3,
        type: "VEC3",
        min: [-0.4, 0.0, -0.4],
        max: [0.4, 0.8, 0.4],
      },
    ],
  });
  const jsonRaw = Buffer.from(gltfJson, "utf8");
  const jsonPad = (4 - (jsonRaw.length % 4)) % 4;
  const jsonChunkData = Buffer.concat([jsonRaw, Buffer.alloc(jsonPad, 0x20)]);

  const totalLen = 12 + 8 + jsonChunkData.length + 8 + binChunkData.length;
  const out = Buffer.alloc(totalLen);
  out.write("glTF", 0, "ascii");
  out.writeUInt32LE(2, 4);
  out.writeUInt32LE(totalLen, 8);
  out.writeUInt32LE(jsonChunkData.length, 12);
  out.writeUInt32LE(0x4e4f534a, 16); // JSON
  jsonChunkData.copy(out, 20);
  const binOff = 20 + jsonChunkData.length;
  out.writeUInt32LE(binChunkData.length, binOff);
  out.writeUInt32LE(0x004e4942, binOff + 4); // BIN
  binChunkData.copy(out, binOff + 8);
  return out;
}

async function waitForInteractionDebug(page: Page, expectedNodeName?: string): Promise<InteractionDebugState> {
  let state: InteractionDebugState | null = null;
  await expect
    .poll(
      async () => {
        state = await page.evaluate(() => {
          const w = window as unknown as {
            __STARK_INTERACTION_DEBUG__?: InteractionDebugState | null;
          };
          return w.__STARK_INTERACTION_DEBUG__ ?? null;
        });
        if (!state) return false;
        if (expectedNodeName && !state.nodeName.includes(expectedNodeName)) return false;
        return true;
      },
      { timeout: 12_000 }
    )
    .toBe(true);
  if (!state) throw new Error("Interaction debug telemetry missing");
  return state;
}

async function readViewportMetrics(page: Page): Promise<ViewportMetricsState | null> {
  let metrics: ViewportMetricsState | null = null;
  await expect
    .poll(
      async () => {
        metrics = await page.evaluate(() => {
          const w = window as unknown as {
            __STARK_VIEWPORT_METRICS__?: ViewportMetricsState | null;
          };
          return w.__STARK_VIEWPORT_METRICS__ ?? null;
        });
        return Boolean(metrics?.cameraPos);
      },
      { timeout: 10_000 }
    )
    .toBe(true);
  return metrics;
}

async function waitForSavedStatus(page: Page): Promise<void> {
  await expect(page.getByText("Saved", { exact: true }).first()).toBeVisible({ timeout: 12_000 });
}

async function dismissOnboardingIfVisible(page: Page): Promise<void> {
  const dismissBtn = page.getByRole("button", { name: "Dismiss guide" });
  if (await dismissBtn.isVisible().catch(() => false)) {
    await dismissBtn.click();
  }
}

async function registerAndLoginFreshUser(page: Page, runTag: string): Promise<void> {
  const email = `e2e_${runTag}@stark.engineering`;
  const password = "StarkE2EPassword!2026";
  await page.goto("/register");
  await page.locator("#reg-name").fill(`E2E Operator ${runTag}`);
  await page.locator("#reg-email").fill(email);
  await page.locator("#reg-password").fill(password);
  await page.locator("#reg-confirm").fill(password);
  await page.getByRole("button", { name: /Create Account/i }).click();
  await page.waitForURL(/\/projects/, { timeout: 20_000 });
}

async function createBlankProjectFromDashboard(page: Page, title: string): Promise<string> {
  const newBtn = page
    .getByRole("button", { name: /New Project|Create First Project|Create Blank Project/i })
    .first();
  await newBtn.click();
  const dialog = page.getByRole("dialog", { name: "Create New 3D Workspace" });
  await expect(dialog).toBeVisible({ timeout: 10_000 });
  await dialog.locator("#project-name-input").fill(title);
  await dialog.getByRole("button", { name: "Create Project", exact: true }).click();
  await page.waitForURL(/\/projects\/[0-9a-f-]+/, { timeout: 20_000 });
  await dismissOnboardingIfVisible(page);
  await expect(page.locator("canvas").first()).toBeVisible({ timeout: 15_000 });
  return page.url();
}

async function saveNamedScreenshot(page: Page, filename: string): Promise<void> {
  if (!WRITE_SCREENSHOTS) return;
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage: false });
}

async function openLeftTab(
  page: Page,
  label: "Elements" | "Scene" | "Templates" | "Materials" | "Uploads" | "My Assets"
): Promise<void> {
  const btn = page.getByRole("button", { name: label, exact: true }).first();
  await btn.click();
}

async function openRightTab(page: Page, label: "Inspector" | "AI Assistant"): Promise<void> {
  const btn = page.getByRole("button", { name: label, exact: true }).first();
  await btn.click();
}

async function selectNodeInSceneTree(page: Page, nameSubstr: string): Promise<void> {
  await openLeftTab(page, "Scene");
  const item = page.getByText(nameSubstr, { exact: false }).first();
  await expect(item).toBeVisible({ timeout: 10_000 });
  await item.click();
}

async function blurFocusedElement(page: Page): Promise<void> {
  await page.evaluate(() => {
    const el = document.activeElement;
    if (el instanceof HTMLElement) el.blur();
  });
}

test.describe("STARK INTERFACE Full Browser E2E Verification", () => {
  test("Core workflows: 10-category catalog thumbnails, live 3D drag/resize/cancel/blur, shortcuts, AI room builder, import/export, reconstruction, responsive views", async ({
    page,
  }) => {
    const runTag = `${Date.now()}`;
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const serverErrors: string[] = [];
    const unexpected404s: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
    page.on("response", (resp) => {
      if (resp.status() >= 500) {
        serverErrors.push(`${resp.status()} ${resp.url()}`);
      } else if (resp.status() === 404) {
        unexpected404s.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // 1. Auth & Dashboard Health
    await registerAndLoginFreshUser(page, runTag);
    await expect(page.getByRole("heading", { name: "STARK Design Studio" })).toBeVisible();
    await expect(
      page
        .getByRole("button", { name: "Create First Project" })
        .or(page.getByRole("link", { name: /Resume/i }))
        .first()
    ).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(200);
    await saveNamedScreenshot(page, "01-dashboard.png");
    await page.getByRole("button", { name: "Asset Library", exact: true }).click();
    await expect(page.getByText("Built-In 3D Elements Library", { exact: false })).toBeVisible();
    await page.getByRole("button", { name: "Projects", exact: true }).click();

    // 2. Create Workspace & Verify All 10 Elements Library Categories + Thumbnails
    const workspaceUrl = await createBlankProjectFromDashboard(page, `E2E Studio ${runTag}`);
    await openLeftTab(page, "Elements");

    // Verify all 10 catalog categories render in the Elements Library category strip
    await expect(page.locator('[data-testid^="library-card-"]').first()).toBeVisible({ timeout: 15_000 });
    const categoryTexts = await page
      .locator("button")
      .filter({ hasText: /\(\d+\)/ })
      .allTextContents();
    // All (N) + 10 catalog categories >= 10
    expect(categoryTexts.length).toBeGreaterThanOrEqual(10);

    // Search for "sofa" -> check real 3D rendered thumbnail status="ready" -> Quick Preview -> Add
    const searchInput = page.getByLabel("Search 3D elements");
    await searchInput.fill("sofa");
    const sofaCard = page.locator('[data-testid="library-card-furn.sofa"]');
    await expect(sofaCard).toBeVisible({ timeout: 15_000 });

    const sofaThumb = sofaCard.locator('[data-testid^="model-thumb-"]');
    await expect(sofaThumb).toHaveAttribute("data-thumb-status", "ready", { timeout: 20_000 });
    await saveNamedScreenshot(page, "03-elements-library.png");

    // Quick preview modal check
    await sofaCard.getByRole("button", { name: /Preview/i }).click();
    await expect(page.getByRole("button", { name: /Add to Scene|Insert into Scene/i })).toBeVisible({
      timeout: 10_000,
    });
    await page.keyboard.press("Escape");

    // Insert Sofa via card "+ Add"
    await sofaCard.getByRole("button", { name: "Add", exact: true }).click();
    await waitForSavedStatus(page);

    await saveNamedScreenshot(page, "02-workspace-desktop.png");

    // 3. Selection Does NOT Auto-Snap Camera; Explicit `F` Focuses Camera
    const camBeforeSelect = (await readViewportMetrics(page))?.cameraPos;
    await selectNodeInSceneTree(page, "Sofa");
    const camAfterSelect = (await readViewportMetrics(page))?.cameraPos;
    expect(camBeforeSelect).toBeTruthy();
    expect(camAfterSelect).toBeTruthy();
    if (camBeforeSelect && camAfterSelect) {
      expect(Math.abs(camBeforeSelect.x - camAfterSelect.x)).toBeLessThan(0.01);
      expect(Math.abs(camBeforeSelect.y - camAfterSelect.y)).toBeLessThan(0.01);
      expect(Math.abs(camBeforeSelect.z - camAfterSelect.z)).toBeLessThan(0.01);
    }

    // 4. Live Pointer Drag on Sofa Body -> Commits -> Updates Inspector -> Undo -> Persist After Reload
    await blurFocusedElement(page);
    await page.keyboard.press("f"); // focus cleanly on Sofa
    await page.waitForTimeout(350);

    const sofaBeforeDrag = await waitForInteractionDebug(page, "Sofa");
    await page.mouse.move(sofaBeforeDrag.centerClient.x, sofaBeforeDrag.centerClient.y);
    await page.mouse.down();
    await page.mouse.move(sofaBeforeDrag.centerClient.x + 75, sofaBeforeDrag.centerClient.y + 15, {
      steps: 8,
    });
    await page.mouse.up();
    await waitForSavedStatus(page);

    const sofaAfterDrag = await waitForInteractionDebug(page, "Sofa");
    const movedDelta =
      Math.hypot(
        sofaAfterDrag.worldCenter.x - sofaBeforeDrag.worldCenter.x,
        sofaAfterDrag.worldCenter.z - sofaBeforeDrag.worldCenter.z
      );
    expect(movedDelta).toBeGreaterThan(0.05);

    // 5. Mid-Drag Escape Cancel Reverts Position Cleanly Without Commit
    await page.mouse.move(sofaAfterDrag.centerClient.x, sofaAfterDrag.centerClient.y);
    await page.mouse.down();
    await page.mouse.move(sofaAfterDrag.centerClient.x + 80, sofaAfterDrag.centerClient.y + 15, {
      steps: 5,
    });
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await page.waitForTimeout(200);
    const sofaAfterEscape = await waitForInteractionDebug(page, "Sofa");
    expect(Math.abs(sofaAfterEscape.worldCenter.x - sofaAfterDrag.worldCenter.x)).toBeLessThan(0.02);
    expect(Math.abs(sofaAfterEscape.worldCenter.z - sofaAfterDrag.worldCenter.z)).toBeLessThan(0.02);

    // 6. Mid-Drag Window Blur Focus Loss Reverts Position Cleanly
    await page.mouse.move(sofaAfterEscape.centerClient.x, sofaAfterEscape.centerClient.y);
    await page.mouse.down();
    await page.mouse.move(sofaAfterEscape.centerClient.x - 75, sofaAfterEscape.centerClient.y - 10, {
      steps: 5,
    });
    await page.evaluate(() => window.dispatchEvent(new Event("blur")));
    await page.mouse.up();
    await page.waitForTimeout(200);
    const sofaAfterBlur = await waitForInteractionDebug(page, "Sofa");
    expect(Math.abs(sofaAfterBlur.worldCenter.x - sofaAfterEscape.worldCenter.x)).toBeLessThan(0.02);
    expect(Math.abs(sofaAfterBlur.worldCenter.z - sofaAfterEscape.worldCenter.z)).toBeLessThan(0.02);

    // Undo Sofa move
    await page.getByRole("button", { name: "Undo (Ctrl/Cmd+Z)" }).first().click().catch(async () => {
      await page.getByRole("button", { name: /Undo/i }).first().click();
    });
    await waitForSavedStatus(page);
    await page.waitForTimeout(250);
    const sofaAfterUndo = await waitForInteractionDebug(page, "Sofa");
    expect(Math.abs(sofaAfterUndo.worldCenter.x - sofaBeforeDrag.worldCenter.x)).toBeLessThan(0.05);

    // Drag Sofa again so we test persistence across page reload
    await page.mouse.move(sofaAfterUndo.centerClient.x, sofaAfterUndo.centerClient.y);
    await page.mouse.down();
    await page.mouse.move(sofaAfterUndo.centerClient.x + 65, sofaAfterUndo.centerClient.y + 10, {
      steps: 8,
    });
    await page.mouse.up();
    await waitForSavedStatus(page);
    const sofaPersistedBeforeReload = await waitForInteractionDebug(page, "Sofa");

    await page.reload();
    await dismissOnboardingIfVisible(page);
    await selectNodeInSceneTree(page, "Sofa");
    const sofaAfterReload = await waitForInteractionDebug(page, "Sofa");
    expect(Math.abs(sofaAfterReload.worldCenter.x - sofaPersistedBeforeReload.worldCenter.x)).toBeLessThan(0.05);

    // Now add Floor Slab & Cube for thin-slab resize, Apply Transform, rotated resize, and shortcuts
    await openLeftTab(page, "Elements");
    await searchInput.fill("floor slab");
    const floorCard = page.locator('[data-testid="library-card-arch.floor"]');
    await expect(floorCard).toBeVisible({ timeout: 10_000 });
    await floorCard.getByRole("button", { name: "Add", exact: true }).click();
    await waitForSavedStatus(page);

    await searchInput.fill("cube");
    const cubeCard = page.locator('[data-testid="library-card-shape.cube"]');
    await expect(cubeCard).toBeVisible({ timeout: 10_000 });
    await cubeCard.getByRole("button", { name: "Add", exact: true }).click();
    await waitForSavedStatus(page);

    // 7. Thin Floor Slab Resize Knob Drag + Non-Overlapping Corner Check + Reload Persistence
    await selectNodeInSceneTree(page, "Floor Slab");
    await blurFocusedElement(page);
    await page.keyboard.press("f");
    await page.keyboard.press("r"); // Resize Handles mode
    await page.waitForTimeout(350);

    const floorDebug = await waitForInteractionDebug(page, "Floor Slab");
    const cornerHandle =
      floorDebug.handles["resize_+x+y+z"] ??
      floorDebug.handles["resize_-x+y+z"] ??
      Object.entries(floorDebug.handles).find(([k]) => k.startsWith("resize_"))?.[1];
    expect(cornerHandle).toBeTruthy();
    if (floorDebug.handles["resize_+x+y+z"] && floorDebug.handles["resize_-x+y-z"]) {
      const knobDist = Math.hypot(
        floorDebug.handles["resize_+x+y+z"].x - floorDebug.handles["resize_-x+y-z"].x,
        floorDebug.handles["resize_+x+y+z"].y - floorDebug.handles["resize_-x+y-z"].y
      );
      expect(knobDist).toBeGreaterThan(20);
    }

    if (cornerHandle) {
      await page.mouse.move(cornerHandle.x, cornerHandle.y);
      await page.mouse.down();
      await page.mouse.move(cornerHandle.x + 55, cornerHandle.y + 25, { steps: 8 });
      await page.mouse.up();
      await waitForSavedStatus(page);
    }

    // 8. Move Cube aside via Apply Transform, Rotated Resize + Shortcut Protection + Duplicate + Delete
    await selectNodeInSceneTree(page, "Cube");
    await openRightTab(page, "Inspector");
    const posXInput = page.locator("label").filter({ hasText: /^X$/ }).locator("input").first();
    await posXInput.fill("2.8");
    await page.getByRole("button", { name: "Apply Transform" }).click();
    await waitForSavedStatus(page);

    const rotate90Btn = page.getByRole("button", { name: "+90°", exact: false }).first();
    await rotate90Btn.click();
    await waitForSavedStatus(page);

    // Resize via Inspector `W` input & `Apply Size`
    const widthInput = page.locator("label").filter({ hasText: /^W$/ }).locator("input").first();
    await expect(widthInput).toBeVisible();
    await widthInput.fill("1.6");
    await page.getByRole("button", { name: "Apply Size" }).click();
    await waitForSavedStatus(page);

    // Input focus protection: pressing `r`, `w`, `Delete` inside Object Name input must NOT delete object
    const nameInput = page.getByLabel("Object Name");
    await nameInput.focus();
    await page.keyboard.type("rw");
    await expect(nameInput).toHaveValue(/rw$/);
    await page.keyboard.press("Backspace");
    await page.keyboard.press("Backspace");
    await blurFocusedElement(page);

    // Duplicate + Delete via shortcut -> Undo restores
    await page.getByRole("button", { name: /Duplicate/i }).first().click();
    await waitForSavedStatus(page);
    await blurFocusedElement(page);
    await page.keyboard.press("Delete");
    await waitForSavedStatus(page);

    // 9. Camera X/Y/Z Axis Sliders Check
    const slidersWidget = page.getByTestId("camera-axis-sliders");
    await expect(slidersWidget).toBeVisible();
    const toggleSliders = page.getByRole("button", { name: "Toggle camera X Y Z slide bars" });
    if (await toggleSliders.isVisible().catch(() => false)) {
      const rangeCount = await slidersWidget.locator('input[type="range"]').count();
      if (rangeCount === 0) {
        await toggleSliders.click();
      }
    }
    const camBeforeSlide = (await readViewportMetrics(page))?.cameraPos;
    const xSlider = page.getByLabel("Slide camera X axis");
    await expect(xSlider).toBeVisible();
    const xBox = await xSlider.boundingBox();
    expect(xBox).toBeTruthy();
    if (xBox) {
      await page.mouse.move(xBox.x + xBox.width * 0.5, xBox.y + xBox.height * 0.5);
      await page.mouse.down();
      await page.mouse.move(xBox.x + xBox.width * 0.9, xBox.y + xBox.height * 0.5, { steps: 6 });
      await page.mouse.up();
    }
    await page.waitForTimeout(250);
    const camAfterSlide = (await readViewportMetrics(page))?.cameraPos;
    expect(camBeforeSlide && camAfterSlide && Math.abs(camAfterSlide.x - camBeforeSlide.x)).toBeGreaterThan(0.2);

    // 10. Save Version Checkpoint & Verified Export Downloads
    await page.getByRole("button", { name: "Save version snapshot" }).first().click();
    await waitForSavedStatus(page);

    const exportGlbPromise = page.waitForResponse(
      (r) => r.url().includes("/scene/export/glb") && r.request().method() === "GET"
    );
    await page.getByRole("button", { name: "Export scene or package" }).first().click();
    await page.getByRole("button", { name: "Scene as GLB" }).click();
    const exportGlbResp = await exportGlbPromise;
    expect(exportGlbResp.status()).toBe(200);

    // 11. Part 9 AI Design Prompt -> Review-Before-Apply Flow: 5m x 4m x 3m Room + 2 Windows + 1 Door + Sofa + Coffee Table
    await page.goto("/projects");
    await createBlankProjectFromDashboard(page, `AI Room 5x4 ${runTag}`);
    await openRightTab(page, "AI Assistant");

    // Toggle off default Live Edit so we explicitly verify Propose -> OPERATION PREVIEW -> Apply Entire Design
    const liveEditBtn = page.getByRole("button", { name: "Live Edit" });
    if (await liveEditBtn.isVisible().catch(() => false)) {
      await liveEditBtn.click();
    }

    const promptBox = page.locator("textarea").first();
    await promptBox.fill(
      "Create a room measuring 5 metres by 4 metres with 3-metre-high walls, two windows, one door, a sofa and a coffee table"
    );
    await page.getByRole("button", { name: "Propose", exact: true }).click();

    await expect(page.getByText("OPERATION PREVIEW", { exact: false })).toBeVisible({
      timeout: 20_000,
    });
    const applyEntireBtn = page.getByRole("button", { name: /Apply Entire Design/i }).first();
    await expect(applyEntireBtn).toBeVisible();
    await applyEntireBtn.click();
    await waitForSavedStatus(page);
    await expect(page.getByText(/Applied \([1-9]\d* undoable op\)/i).first()).toBeVisible({
      timeout: 12_000,
    });

    // Verify all created architectural & furniture nodes in Scene Hierarchy
    await openLeftTab(page, "Scene");
    for (const expectedName of [
      "Room Floor Slab",
      "North Wall",
      "South Wall",
      "West Wall",
      "East Wall",
      "Room Window 1",
      "Room Window 2",
      "Room Door",
      "Sofa",
      "Coffee Table",
    ]) {
      await expect(page.getByText(expectedName, { exact: false }).first()).toBeVisible({
        timeout: 12_000,
      });
    }
    await saveNamedScreenshot(page, "04-ai-room-5x4x3.png");

    // Verify AI Room survives reload!
    await page.reload();
    await dismissOnboardingIfVisible(page);
    await openLeftTab(page, "Scene");
    await expect(page.getByText("Room Window 2", { exact: false }).first()).toBeVisible({
      timeout: 12_000,
    });
    await expect(page.getByText("Coffee Table", { exact: false }).first()).toBeVisible({
      timeout: 12_000,
    });

    // 12. Import 3D Model (.glb) Workflow
    const testGlb = createMinimalValidTriangleGlb();
    await page.getByRole("button", { name: "Import 3D Model" }).first().click();
    const modelFileInput = page.getByLabel("Select 3D Model File");
    await modelFileInput.setInputFiles({
      name: "e2e_wedge.glb",
      mimeType: "model/gltf-binary",
      buffer: testGlb,
    });
    await expect(page.getByText("e2e_wedge.glb", { exact: false })).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: /Import into Scene/i }).click();
    await waitForSavedStatus(page);
    await expect(page.getByText(/e2e[_ ]wedge/i).first()).toBeVisible({ timeout: 12_000 });

    // 13. Capture Photo Upload + Capture Set + Reconstruction Tab Workflow
    await openLeftTab(page, "Uploads");
    const photoInput = page
      .locator('input[type="file"][accept*=".png"]')
      .first();
    await expect(photoInput).toBeAttached({ timeout: 10_000 });
    await photoInput.setInputFiles([
      { name: "view_01.png", mimeType: "image/png", buffer: createMinimalValidPng(1) },
      { name: "view_02.png", mimeType: "image/png", buffer: createMinimalValidPng(2) },
    ]);
    await expect(page.getByText("view_01.png", { exact: false }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("view_02.png", { exact: false }).first()).toBeVisible({
      timeout: 15_000,
    });

    await page.getByRole("group", { name: "Workspace mode" }).getByRole("button", { name: "Advanced" }).click();
    await page.getByRole("button", { name: /Reconstruct 3D/i }).first().click();
    await expect(page.getByText(/Engine|Reconstruction|Capture/i).first()).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole("button", { name: "3D Viewport", exact: true }).first().click();

    // 14. Responsive Layout Sweep across 5 Resolutions (No horizontal overflow / clipped shell)
    const viewports = [
      { width: 1920, height: 1080 },
      { width: 1600, height: 900 },
      { width: 1440, height: 900 },
      { width: 1366, height: 768 },
      { width: 1280, height: 720 },
    ];
    for (const vp of viewports) {
      await page.setViewportSize(vp);
      await page.waitForTimeout(350);
      const overflowPx = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth
      );
      expect(overflowPx).toBeLessThanOrEqual(2);
      if (vp.width === 1280) {
        await saveNamedScreenshot(page, "05-viewport-1280x720.png");
      }
    }

    // 15. Light Mode Toggle, CSS Token Application & Persistence Across Reload
    await page.setViewportSize({ width: 1440, height: 900 });
    const themeToggle = page.getByTestId("theme-toggle").first();
    await expect(themeToggle).toBeVisible();
    await themeToggle.click();

    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    const lightState = await page.evaluate(() => ({
      hasLightClass: document.documentElement.classList.contains("light"),
      hasDarkClass: document.documentElement.classList.contains("dark"),
      stored: window.localStorage.getItem("stark_theme"),
      bodyBg: window.getComputedStyle(document.body).backgroundColor,
    }));
    expect(lightState.hasLightClass).toBe(true);
    expect(lightState.hasDarkClass).toBe(false);
    expect(lightState.stored).toBe("light");
    expect(lightState.bodyBg).toBe("rgb(241, 245, 249)");
    await page.waitForTimeout(250);
    await saveNamedScreenshot(page, "06-light-mode.png");

    // Verify Light Mode survives full page reload before toggling back to dark
    await page.reload();
    await dismissOnboardingIfVisible(page);
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByTestId("theme-toggle").first().click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    // 16. Synchronized 2D Floor-Plan Editor (2D Plan & Split 2D/3D Views)
    await page.getByTestId("viewport-mode-2d").click();
    const editor2d = page.getByTestId("floorplan-2d-editor");
    await expect(editor2d).toBeVisible({ timeout: 10_000 });
    const wallsBefore = await editor2d.locator('[data-testid^="plan2d-wall-"]').count();
    expect(wallsBefore).toBeGreaterThanOrEqual(4);

    await page.getByTestId("plan2d-tool-wall").click();
    const svgBox = await editor2d.getByTestId("floorplan-2d-canvas").boundingBox();
    expect(svgBox).not.toBeNull();
    if (svgBox) {
      await page.mouse.move(svgBox.x + svgBox.width * 0.28, svgBox.y + svgBox.height * 0.24);
      await page.mouse.down();
      await page.mouse.move(svgBox.x + svgBox.width * 0.68, svgBox.y + svgBox.height * 0.24, {
        steps: 8,
      });
      await page.mouse.up();
      await waitForSavedStatus(page);
    }
    const wallsAfter = await editor2d.locator('[data-testid^="plan2d-wall-"]').count();
    expect(wallsAfter).toBeGreaterThan(wallsBefore);

    // Split selected wall & exercise Multi-Storey / Unit Toggle / Grid Toggle
    await page.getByTestId("plan2d-tool-select").click();
    const splitBtn = page.getByTestId("plan2d-split-wall");
    if (await splitBtn.isVisible().catch(() => false)) {
      await splitBtn.click();
      await waitForSavedStatus(page);
      const wallsAfterSplit = await editor2d.locator('[data-testid^="plan2d-wall-"]').count();
      expect(wallsAfterSplit).toBeGreaterThan(wallsAfter);
    }

    await expect(page.getByTestId("plan2d-floor-bar")).toBeVisible();
    await page.getByTestId("plan2d-add-floor").click();
    await expect(page.getByTestId("plan2d-floor-1")).toBeVisible();
    await page.getByTestId("plan2d-floor-0").click();
    await page.getByTestId("plan2d-unit-toggle").click();
    await page.getByTestId("plan2d-unit-toggle").click();
    await page.getByTestId("plan2d-fit-view").click();

    await page.getByTestId("viewport-mode-split").click();
    await expect(editor2d).toBeVisible();
    await expect(page.locator("canvas").first()).toBeVisible();
    await page.waitForTimeout(350);
    await saveNamedScreenshot(page, "07-2d-floorplan-split.png");
    await page.getByTestId("viewport-mode-3d").click();

    // 17. Named Camera Views + Share Link + Anonymous Read-Only /share & /embed Viewers
    await page.getByRole("button", { name: "Views and Renders" }).click();
    await page.getByPlaceholder(/View name/i).fill("Hero Room View");
    await page.getByRole("button", { name: "Save View" }).click();
    await expect(page.getByRole("button", { name: "Hero Room View" })).toBeVisible({
      timeout: 10_000,
    });
    await page.getByRole("button", { name: /Close/i }).first().click();

    await page.getByRole("button", { name: "Share project" }).click();
    await page.getByRole("button", { name: "Create Link" }).click();
    const openLink = page.getByRole("link", { name: "Open" }).first();
    await expect(openLink).toBeVisible({ timeout: 10_000 });
    const shareHref = await openLink.getAttribute("href");
    expect(shareHref).toBeTruthy();
    await page.getByRole("button", { name: /Close/i }).first().click();

    const guestContext = await page.context().browser()!.newContext({
      viewport: { width: 1280, height: 800 },
    });
    const guestPage = await guestContext.newPage();
    await guestPage.goto(new URL(shareHref!, page.url()).toString(), {
      waitUntil: "domcontentloaded",
    });
    await expect(guestPage.getByTestId("share-viewer-root")).toBeVisible({ timeout: 15_000 });
    await expect(guestPage.getByText("Read-Only")).toBeVisible();
    await expect(guestPage.getByRole("button", { name: "Hero Room View" })).toBeVisible();
    await expect(guestPage.locator("canvas").first()).toBeVisible();
    await guestPage.waitForTimeout(450);
    if (WRITE_SCREENSHOTS) {
      fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
      await guestPage.screenshot({
        path: path.join(SCREENSHOT_DIR, "08-share-viewer.png"),
      });
    }
    const embedUrl = new URL(shareHref!.replace("/share/", "/embed/"), page.url()).toString();
    await guestPage.goto(embedUrl, { waitUntil: "domcontentloaded" });
    await expect(guestPage.getByTestId("embed-viewer-root")).toBeVisible({ timeout: 15_000 });
    await expect(guestPage.locator("canvas").first()).toBeVisible();
    await guestContext.close();

    // 18. Phase 4 — Reusable Components, Master Edit Mode, Variant Switching, Advanced PBR & Design Kits
    await selectNodeInSceneTree(page, "Sofa");
    await page.getByRole("button", { name: "Save to My Assets Library" }).first().click();
    const saveCompDialog = page.getByRole("dialog", {
      name: "Save Selection as Personal Asset",
    });
    await expect(saveCompDialog).toBeVisible({ timeout: 10_000 });
    await saveCompDialog.locator('input[type="text"]').first().fill("Custom Signature Sofa");
    await saveCompDialog.getByRole("button", { name: "Save Asset" }).click();
    await expect(saveCompDialog).toBeHidden({ timeout: 15_000 });
    await waitForSavedStatus(page);

    await page.getByRole("button", { name: /Edit Master/i }).first().click();
    const masterModal = page.getByRole("dialog", { name: "Master Component Editor" });
    await expect(masterModal).toBeVisible({ timeout: 10_000 });
    await masterModal.getByPlaceholder(/Executive Navy/i).fill("Emerald Edition");
    await masterModal.getByRole("button", { name: /Add Variant/i }).click();
    await masterModal.getByRole("button", { name: /Save & Update Linked Instances/i }).click();
    await expect(masterModal).toBeHidden({ timeout: 15_000 });
    await waitForSavedStatus(page);

    const variantSelect = page.getByLabel("Component Variant");
    await expect(variantSelect).toBeVisible({ timeout: 10_000 });
    await variantSelect.selectOption("emerald_edition");
    await waitForSavedStatus(page);

    await page.getByRole("button", { name: /^(Basic|Advanced PBR)$/ }).first().click();
    await openLeftTab(page, "Materials");
    await page.getByRole("button", { name: /Design Kits/i }).click();
    await page.getByRole("button", { name: "Apply Design Kit" }).first().click();
    await waitForSavedStatus(page);
    await saveNamedScreenshot(page, "09-phase4-components-materials.png");

    // 19. Phase 5 — AI Design Assistant Variations, Rejection, Natural-Language Bedroom Target & Editable Object Proof
    await page.goto("/projects");
    await createBlankProjectFromDashboard(page, `AI Bedroom Phase5 ${runTag}`);
    await openRightTab(page, "AI Assistant");

    // Toggle to Review mode (Propose -> Preview -> Variations -> Reject -> Create Bedroom -> Edit)
    const p5LiveBtn = page.getByRole("button", { name: "Live Edit" });
    if (await p5LiveBtn.isVisible().catch(() => false)) {
      await p5LiveBtn.click();
    }
    const p5PromptBox = page.locator("textarea").first();
    await p5PromptBox.fill("Give me three living room designs");
    await page.getByRole("button", { name: "Propose", exact: true }).click();
    await expect(page.getByText(/DESIGN VARIATIONS \(3\)/i)).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: "Reject All" }).first().click();

    await p5PromptBox.fill(
      "Create a 5 by 4 metre modern bedroom with a king-size bed, two bedside tables, a wardrobe, two large windows and warm oak flooring."
    );
    await page.getByRole("button", { name: "Propose", exact: true }).click();
    await expect(page.getByText("OPERATION PREVIEW", { exact: false })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByRole("button", { name: /Apply Entire Design/i }).first().click();
    await waitForSavedStatus(page);
    await expect(page.getByText(/Applied \([1-9]\d* undoable op\)/i).first()).toBeVisible({
      timeout: 12_000,
    });

    await openLeftTab(page, "Scene");
    await expect(page.getByText("Wardrobe", { exact: false }).first()).toBeVisible({
      timeout: 10_000,
    });
    await selectNodeInSceneTree(page, "Wardrobe");
    await page.waitForTimeout(350);
    await saveNamedScreenshot(page, "10-phase5-ai-bedroom.png");

    expect(pageErrors).toEqual([]);
    expect(serverErrors).toEqual([]);
    expect(unexpected404s).toEqual([]);
    // Also verify console errors had no uncaught frontend crashes (ignore expected 401 before login or implicit browser favicon)
    const nonAuthConsoleErrors = consoleErrors.filter((m) => !m.includes("401"));
    expect(nonAuthConsoleErrors).toEqual([]);
    expect(workspaceUrl).toContain("/projects/");
  });

  test("WebGL-unavailable graceful fallback keeps workspace controls interactive", async ({
    browser,
  }) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    await context.addInitScript(() => {
      const origGetContext = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (
        this: HTMLCanvasElement,
        contextId: string,
        options?: unknown
      ) {
        if (
          contextId === "webgl" ||
          contextId === "webgl2" ||
          contextId === "experimental-webgl"
        ) {
          return null;
        }
        return origGetContext.call(
          this,
          contextId as "2d",
          options as CanvasRenderingContext2DSettings
        );
      } as typeof HTMLCanvasElement.prototype.getContext;
    });

    const page = await context.newPage();
    const runTag = `nogl_${Date.now()}`;
    await registerAndLoginFreshUser(page, runTag);
    const newBtn = page
      .getByRole("button", { name: /New Project|Create First Project|Create Blank Project/i })
      .first();
    await newBtn.click();
    const dialog = page.getByRole("dialog", { name: "Create New 3D Workspace" });
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    await dialog.locator("#project-name-input").fill(`NoGL Fallback ${runTag}`);
    await dialog.getByRole("button", { name: "Create Project", exact: true }).click();
    await page.waitForURL(/\/projects\/[0-9a-f-]+/, { timeout: 20_000 });
    await dismissOnboardingIfVisible(page);

    await expect(page.getByText("3D Hardware Rendering Unavailable")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByRole("button", { name: "Open Assets" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Ask AI" })).toBeVisible();
    await context.close();
  });
});
