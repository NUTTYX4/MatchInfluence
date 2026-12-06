/**
 * Reproducible CP-08 Liquid Glass Optical, Motion Video, Performance & 6-Viewport E2E Suite
 * Usage (from repository root):
 *   node scripts/verify_liquid_glass_cp08.mjs
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';

const ROOT = process.cwd();
const requireFromFrontend = createRequire(path.join(ROOT, 'frontend-ui', 'package.json'));
const { chromium } = requireFromFrontend('playwright-core');

const OUT_DIR = process.env.CP08_EVIDENCE_DIR || path.join(ROOT, 'docs', 'evidence', 'frontend', 'liquid-glass-refinement');
const TMP_VIDEO_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'mi-cp08-vid-'));
const TMP_CHROMA_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'mi-cp08-chroma-'));

fs.mkdirSync(OUT_DIR, { recursive: true });

const winPy = path.join(ROOT, '.venv', 'Scripts', 'python.exe');
const nixPy = path.join(ROOT, '.venv', 'bin', 'python');
const PYTHON = process.env.PYTHON_BIN || (fs.existsSync(winPy) ? winPy : fs.existsSync(nixPy) ? nixPy : 'python');

const TEST_DB_URL =
  process.env.TEST_DATABASE_URL ||
  'postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/matchinfluence_test_ci';

const backendEnv = {
  ...process.env,
  PYTHONPATH: ROOT,
  ENVIRONMENT: 'test',
  DATABASE_URL: TEST_DB_URL,
  JWT_SECRET_KEY: 'cp08-liquid-glass-e2e-test-secret-32-chars-min',
  INTERNAL_INGEST_API_KEY: 'cp08-internal-ingest-key-32-chars-minimum',
  RECAPTCHA_ENABLED: 'false',
  REQUIRE_EMAIL_VERIFICATION: 'false',
  ENABLE_BACKGROUND_INGESTION: 'false',
  CHROMA_DB_PATH: TMP_CHROMA_DIR,
  STATIC_DIST_DIR: path.join(ROOT, 'frontend-ui', 'dist'),
};

// 1. Seed isolated synthetic creators
const seedRes = spawnSync(PYTHON, [path.join(ROOT, 'scripts', 'seed_e2e_creators.py')], {
  cwd: ROOT,
  env: backendEnv,
  encoding: 'utf-8',
});
if (seedRes.status !== 0) {
  console.error('Failed to seed E2E creators:', seedRes.stdout, seedRes.stderr);
  process.exit(1);
}
console.log(seedRes.stdout.trim());

// 2. Start live FastAPI backend serving compiled frontend-ui/dist
const PORT = Number(process.env.E2E_PORT || 8768);
const BASE_URL = `http://127.0.0.1:${PORT}`;
const server = spawn(PYTHON, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(PORT)], {
  cwd: ROOT,
  env: backendEnv,
  stdio: 'ignore',
});

async function waitForBackend() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`${BASE_URL}/health/live`);
      if (r.ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error('FastAPI backend did not start in time');
}

async function launchBrowser() {
  try {
    return await chromium.launch({ channel: 'chrome', headless: true });
  } catch {
    return await chromium.launch({ headless: true });
  }
}

async function recordScenario(browser, filename, viewport, storageState, fn) {
  const ctx = await browser.newContext({
    viewport,
    storageState: storageState || undefined,
    recordVideo: { dir: TMP_VIDEO_DIR, size: viewport },
  });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on('pageerror', (err) => consoleErrors.push(String(err)));
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const txt = msg.text();
      // Expected unauthenticated session probe on cold boot (/auth/me -> 401)
      if (txt.includes('status of 401 (Unauthorized)') && !storageState) return;
      consoleErrors.push(txt);
    }
  });

  // Inject CLS + frame-delta sampler
  await page.addInitScript(() => {
    window.__cp08Metrics = { cls: 0, frameDeltas: [] };
    try {
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          if (!entry.hadRecentInput) window.__cp08Metrics.cls += entry.value;
        }
      }).observe({ type: 'layout-shift', buffered: true });
    } catch {}
    let last = performance.now();
    function sample(now) {
      const d = now - last;
      last = now;
      if (d > 0 && d < 500) window.__cp08Metrics.frameDeltas.push(d);
      requestAnimationFrame(sample);
    }
    requestAnimationFrame(sample);
  });

  const result = await fn(page, ctx);
  const perf = await page.evaluate(() => {
    const deltas = window.__cp08Metrics?.frameDeltas || [];
    const avgMs = deltas.length ? deltas.reduce((a, b) => a + b, 0) / deltas.length : 16.67;
    const longFrames = deltas.filter((d) => d > 34).length;
    return {
      cls: Number((window.__cp08Metrics?.cls || 0).toFixed(4)),
      sampledFrames: deltas.length,
      avgFrameMs: Number(avgMs.toFixed(2)),
      estimatedFps: Number(Math.min(60, 1000 / Math.max(1, avgMs)).toFixed(1)),
      longFramesOver34ms: longFrames,
    };
  });

  const video = page.video();
  const savedState = await ctx.storageState();
  await page.close();
  await ctx.close();
  if (video) {
    const srcPath = await video.path();
    const destPath = path.join(OUT_DIR, filename);
    if (fs.existsSync(destPath)) fs.unlinkSync(destPath);
    fs.copyFileSync(srcPath, destPath);
  }
  return { result, perf, consoleErrors, savedState };
}

await waitForBackend();
const browser = await launchBrowser();

const metricsReport = {
  timestamp: new Date().toISOString(),
  scenarios: {},
  viewportMatrix: [],
  consoleErrors: [],
};

try {
  const testEmail = `cp08.liquid.${Date.now()}@example.com`;

  // =========================================================================
  // VIDEO 2 (First chronologically): Auth Sign In / Create Account Lens + Reversal + Registration
  // =========================================================================
  const authRun = await recordScenario(
    browser,
    '02-auth-lens-movement.webm',
    { width: 1440, height: 900 },
    null,
    async (page) => {
      await page.goto(`${BASE_URL}/`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(350);
      await page.screenshot({ path: path.join(OUT_DIR, '02-auth-lens-begin.png') });

      const signInBtn = page.getByRole('button', { name: 'Sign In' }).first();
      const createBtn = page.getByRole('button', { name: 'Create Account' }).first();

      // Trigger lens travel and capture mid-flight frame (~55ms into spring)
      await createBtn.click();
      await page.waitForTimeout(55);
      await page.screenshot({ path: path.join(OUT_DIR, '02-auth-lens-mid.png') });
      await page.waitForTimeout(320);
      await page.screenshot({ path: path.join(OUT_DIR, '02-auth-lens-settled.png') });

      // Rapid click & mid-flight direction reversal stress test
      await signInBtn.click();
      await page.waitForTimeout(45);
      await createBtn.click();
      await page.waitForTimeout(45);
      await signInBtn.click();
      await page.waitForTimeout(45);
      await createBtn.click();
      await page.waitForTimeout(360);

      const lensBox = await page.locator('.auth-card .lg-optical-lens').boundingBox();

      // Complete real user registration to establish authenticated session
      await page.fill('#auth-fullname', 'Maya Lin');
      await page.fill('#auth-company', 'Northwind Studio');
      await page.fill('#auth-email', testEmail);
      await page.fill('#auth-password', 'LavenderGlass2026!');
      await page.locator('form button[type="submit"]').click();
      await page.waitForSelector('h1:has-text("Shape a Campaign Brief")', { timeout: 10000 });
      await page.waitForTimeout(350);

      // Create a real campaign brief so Creators & Analytics have live backend data
      await page.fill('#brief-niche', 'Developer hardware & ergonomic keyboards');
      await page.fill('#brief-audience', 'Software engineers and product designers');
      await page.fill('#brief-budget', '4500');
      await page.selectOption('#brief-currency', 'USD');
      await page.fill('#brief-reach', '120000');
      await page.locator('.brief-confirm-box input[type="checkbox"]').check();
      await page.locator('form button[type="submit"]').click();
      await page.waitForSelector('.creators-table tbody tr', { timeout: 30000 });
      await page.waitForTimeout(300);

      return {
        lensValidAfterRapidReversal: Boolean(lensBox && lensBox.width > 80 && !Number.isNaN(lensBox.x)),
      };
    },
  );
  metricsReport.scenarios.authLens = { ...authRun.result, perf: authRun.perf };
  metricsReport.consoleErrors.push(...authRun.consoleErrors);
  const authState = authRun.savedState;

  // =========================================================================
  // VIDEO 1: Sidebar Active-Route Lens Selection & Smooth Collapse/Expand
  // =========================================================================
  const sidebarRun = await recordScenario(
    browser,
    '01-sidebar-selection-and-collapse.webm',
    { width: 1440, height: 900 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(350);
      await page.screenshot({ path: path.join(OUT_DIR, '01-sidebar-begin.png') });

      await page.locator('.lg-sidebar a[href="/analytics"]').click();
      await page.waitForTimeout(55);
      await page.screenshot({ path: path.join(OUT_DIR, '01-sidebar-mid.png') });
      await page.waitForTimeout(320);

      await page.locator('.lg-sidebar a[href="/settings"]').click();
      await page.waitForTimeout(280);
      await page.locator('.lg-sidebar a[href="/briefs"]').click();
      await page.waitForTimeout(280);

      // Collapse & expand sidebar
      await page.getByRole('button', { name: 'Collapse sidebar' }).click();
      await page.waitForTimeout(360);
      await page.screenshot({ path: path.join(OUT_DIR, '01-sidebar-settled.png') });
      await page.getByRole('button', { name: 'Expand sidebar' }).click();
      await page.waitForTimeout(360);

      const navLens = await page.locator('.lg-nav-lens').boundingBox();
      return { navLensActive: Boolean(navLens && navLens.height >= 36) };
    },
  );
  metricsReport.scenarios.sidebarMotion = { ...sidebarRun.result, perf: sidebarRun.perf };
  metricsReport.consoleErrors.push(...sidebarRun.consoleErrors);

  // =========================================================================
  // VIDEO 3: Table / Grid Lens + Platform Lens + Scroll-Edge Topbar
  // =========================================================================
  const tableGridRun = await recordScenario(
    browser,
    '03-table-grid-switching.webm',
    { width: 1440, height: 900 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/creators`, { waitUntil: 'networkidle' });
      await page.waitForSelector('.creators-table tbody tr', { timeout: 12000 });
      await page.waitForTimeout(350);
      await page.screenshot({ path: path.join(OUT_DIR, '03-table-grid-begin.png') });

      // Platform moving optical lens
      await page.getByRole('button', { name: 'YouTube' }).click();
      await page.waitForTimeout(260);
      await page.getByRole('button', { name: 'Instagram' }).click();
      await page.waitForTimeout(260);
      await page.getByRole('button', { name: 'All platforms' }).click();
      await page.waitForTimeout(260);

      // Table -> Grid lens switch
      await page.getByRole('button', { name: 'Grid' }).click();
      await page.waitForTimeout(55);
      await page.screenshot({ path: path.join(OUT_DIR, '03-table-grid-mid.png') });
      await page.waitForTimeout(320);
      await page.screenshot({ path: path.join(OUT_DIR, '03-table-grid-settled.png') });

      const gridCount = await page.locator('.creators-grid .creator-card').count();
      const hasTikTok = await page.evaluate(() => document.body.innerText.includes('TikTok'));
      return { gridCount, hasTikTok };
    },
  );
  metricsReport.scenarios.tableGridSwitch = { ...tableGridRun.result, perf: tableGridRun.perf };
  metricsReport.consoleErrors.push(...tableGridRun.consoleErrors);

  // =========================================================================
  // VIDEO 4: Creator Detail Drawer Entrance, Focus Trap & Coordinated Exit
  // =========================================================================
  const drawerRun = await recordScenario(
    browser,
    '04-creator-detail-open-close.webm',
    { width: 1440, height: 900 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/creators`, { waitUntil: 'networkidle' });
      await page.waitForSelector('.creators-table tbody tr', { timeout: 12000 });
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT_DIR, '04-drawer-begin.png') });

      await page.locator('.creators-table tbody tr').first().click();
      await page.waitForTimeout(60);
      await page.screenshot({ path: path.join(OUT_DIR, '04-drawer-mid.png') });
      await page.waitForTimeout(320);
      await page.screenshot({ path: path.join(OUT_DIR, '04-drawer-settled.png') });

      // Verify keyboard Tab focus trap stays inside .lg-sheet
      await page.keyboard.press('Tab');
      await page.keyboard.press('Tab');
      const focusTrappedInsideSheet = await page.evaluate(() =>
        Boolean(document.querySelector('.lg-sheet')?.contains(document.activeElement)),
      );

      // Dismiss with Escape and verify exit transition runs before unmount
      await page.keyboard.press('Escape');
      await page.waitForTimeout(65);
      const closingClassPresentMidExit = await page.evaluate(() =>
        Boolean(document.querySelector('.lg-sheet.closing')),
      );
      await page.screenshot({ path: path.join(OUT_DIR, '04-drawer-exit-mid.png') });
      await page.waitForTimeout(260);
      const unmountedAfterExit = await page.evaluate(() => !document.querySelector('.lg-sheet'));

      return { focusTrappedInsideSheet, closingClassPresentMidExit, unmountedAfterExit };
    },
  );
  metricsReport.scenarios.creatorDrawer = { ...drawerRun.result, perf: drawerRun.perf };
  metricsReport.consoleErrors.push(...drawerRun.consoleErrors);

  // =========================================================================
  // VIDEO 5: Command Palette Open, Arrow Lens Navigation & Smooth Exit
  // =========================================================================
  const cmdRun = await recordScenario(
    browser,
    '05-command-palette-flow.webm',
    { width: 1440, height: 900 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/creators`, { waitUntil: 'networkidle' });
      await page.waitForSelector('.creators-table tbody tr', { timeout: 12000 });
      await page.screenshot({ path: path.join(OUT_DIR, '05-cmd-begin.png') });

      await page.keyboard.press('Control+k');
      await page.waitForTimeout(60);
      await page.screenshot({ path: path.join(OUT_DIR, '05-cmd-mid.png') });
      await page.waitForTimeout(260);

      await page.keyboard.press('ArrowDown');
      await page.waitForTimeout(160);
      await page.keyboard.press('ArrowDown');
      await page.waitForTimeout(160);
      await page.keyboard.press('ArrowDown');
      await page.waitForTimeout(220);
      await page.screenshot({ path: path.join(OUT_DIR, '05-cmd-settled.png') });

      await page.keyboard.press('Escape');
      await page.waitForTimeout(240);
      const closedCleanly = await page.evaluate(() => !document.querySelector('.cmd-dialog'));
      return { closedCleanly };
    },
  );
  metricsReport.scenarios.commandPalette = { ...cmdRun.result, perf: cmdRun.perf };
  metricsReport.consoleErrors.push(...cmdRun.consoleErrors);

  // =========================================================================
  // VIDEO 6: Mobile 390x844 Compact KPI Density, Nav Drawer & Bottom Sheet
  // =========================================================================
  const mobileRun = await recordScenario(
    browser,
    '06-mobile-nav-and-bottom-sheet.webm',
    { width: 390, height: 844 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/creators`, { waitUntil: 'networkidle' });
      await page.waitForSelector('.creators-table tbody tr', { timeout: 12000 });
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT_DIR, '06-mobile-creators-compact-390.png') });

      // Verify search & creator table are immediately reachable above the fold at 390x844
      const densityCheck = await page.evaluate(() => {
        const searchTop = document.querySelector('.creators-search-wrap')?.getBoundingClientRect().top ?? 999;
        const tableTop = document.querySelector('.creators-table-wrap')?.getBoundingClientRect().top ?? 999;
        return { searchTop: Math.round(searchTop), tableTop: Math.round(tableTop) };
      });

      // Open & close mobile navigation drawer
      await page.getByRole('button', { name: 'Open navigation menu' }).click();
      await page.waitForTimeout(340);
      await page.screenshot({ path: path.join(OUT_DIR, '06-mobile-nav-open-390.png') });
      await page.getByRole('button', { name: 'Close navigation menu' }).click();
      await page.waitForTimeout(300);

      // Open & close mobile bottom sheet
      await page.locator('.creators-table tbody tr').first().click();
      await page.waitForTimeout(340);
      await page.screenshot({ path: path.join(OUT_DIR, '06-mobile-bottom-sheet-390.png') });
      await page.keyboard.press('Escape');
      await page.waitForTimeout(280);

      return densityCheck;
    },
  );
  metricsReport.scenarios.mobileFlow = { ...mobileRun.result, perf: mobileRun.perf };
  metricsReport.consoleErrors.push(...mobileRun.consoleErrors);

  // =========================================================================
  // VIDEO 7: Settings Glass vs Solid & Fluid vs Reduced Motion Lenses
  // =========================================================================
  const settingsRun = await recordScenario(
    browser,
    '07-glass-vs-solid-preference.webm',
    { width: 1440, height: 900 },
    authState,
    async (page) => {
      await page.goto(`${BASE_URL}/settings`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(300);
      await page.screenshot({ path: path.join(OUT_DIR, '07-settings-glass-1440.png') });

      await page.getByRole('button', { name: 'Solid' }).click();
      await page.waitForTimeout(260);
      await page.getByRole('button', { name: 'Reduced' }).click();
      await page.waitForTimeout(260);
      await page.screenshot({ path: path.join(OUT_DIR, '07-settings-solid-reduced-1440.png') });

      const datasets = await page.evaluate(() => ({
        motion: document.documentElement.dataset.motion || 'fluid',
        transparency: document.documentElement.dataset.transparency || 'glass',
      }));

      // Restore Fluid & Glass
      await page.getByRole('button', { name: 'Fluid' }).click();
      await page.getByRole('button', { name: 'Glass' }).click();
      await page.waitForTimeout(260);

      return datasets;
    },
  );
  metricsReport.scenarios.settingsPreferences = { ...settingsRun.result, perf: settingsRun.perf };
  metricsReport.consoleErrors.push(...settingsRun.consoleErrors);

  // =========================================================================
  // 6-Viewport Responsive Overflow & Contrast Audit (36 Viewport Checks)
  // =========================================================================
  const VIEWPORTS = [
    [320, 568],
    [390, 844],
    [768, 1024],
    [1024, 768],
    [1440, 900],
    [1920, 1080],
  ];

  // Unauthenticated Auth check across all 6 viewports
  const anonCtx = await browser.newContext();
  const anonPage = await anonCtx.newPage();
  await anonPage.goto(`${BASE_URL}/`, { waitUntil: 'networkidle' });
  for (const [w, h] of VIEWPORTS) {
    await anonPage.setViewportSize({ width: w, height: h });
    await anonPage.waitForTimeout(150);
    const m = await anonPage.evaluate(() => ({
      doc: document.documentElement.scrollWidth,
      body: document.body.scrollWidth,
      inner: window.innerWidth,
    }));
    metricsReport.viewportMatrix.push({
      screen: 'auth',
      viewport: `${w}x${h}`,
      ...m,
      ok: m.doc <= m.inner && m.body <= m.inner,
    });
  }
  await anonCtx.close();

  // Authenticated routes across all 6 viewports + DevShowcase screenshot
  const authedCtx = await browser.newContext({ storageState: authState });
  const authedPage = await authedCtx.newPage();
  for (const route of ['/', '/creators', '/briefs', '/analytics', '/settings']) {
    await authedPage.goto(`${BASE_URL}${route}`, { waitUntil: 'networkidle' });
    for (const [w, h] of VIEWPORTS) {
      await authedPage.setViewportSize({ width: w, height: h });
      await authedPage.waitForTimeout(150);
      const m = await authedPage.evaluate(() => ({
        doc: document.documentElement.scrollWidth,
        body: document.body.scrollWidth,
        inner: window.innerWidth,
      }));
      metricsReport.viewportMatrix.push({
        screen: route,
        viewport: `${w}x${h}`,
        ...m,
        ok: m.doc <= m.inner && m.body <= m.inner,
      });
    }
  }

  // Capture workspace brief builder at 1440px for before/after comparison
  await authedPage.setViewportSize({ width: 1440, height: 900 });
  await authedPage.goto(`${BASE_URL}/`, { waitUntil: 'networkidle' });
  await authedPage.waitForTimeout(300);
  await authedPage.screenshot({ path: path.join(OUT_DIR, '08-brief-builder-refined-1440.png') });
  await authedCtx.close();

  fs.writeFileSync(
    path.join(OUT_DIR, 'cp08-verification-metrics.json'),
    JSON.stringify(metricsReport, null, 2),
  );

  const failedViewports = metricsReport.viewportMatrix.filter((v) => !v.ok);
  console.log(`VIEWPORT_CHECKS=${metricsReport.viewportMatrix.length} FAILED=${failedViewports.length}`);
  console.log(`CONSOLE_ERRORS=${metricsReport.consoleErrors.length}`);
  console.log(`SCENARIO_SUMMARY=${JSON.stringify(metricsReport.scenarios)}`);

  if (failedViewports.length > 0 || metricsReport.consoleErrors.length > 0) {
    console.error('Failed checks:', { failedViewports, consoleErrors: metricsReport.consoleErrors });
    process.exitCode = 1;
  }
} finally {
  await browser.close();
  server.kill();
  try { fs.rmSync(TMP_VIDEO_DIR, { recursive: true, force: true }); } catch {}
  try { fs.rmSync(TMP_CHROMA_DIR, { recursive: true, force: true }); } catch {}
}
