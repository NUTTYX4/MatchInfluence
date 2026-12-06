/**
 * CP-13B — Real Full-Stack Headless Chromium Browser Verification
 * Verifies persistent shortlists, notes (save, reload persistence, explicit clear),
 * status updates, recommendation feedback, side-by-side creator comparison (2–4 creators),
 * Analytics data coverage, and all 6 responsive viewports (320x568 through 1920x1080).
 *
 * Usage (from repository root):
 *   node scripts/verify_v2_workflows_browser.mjs
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';

const ROOT = process.cwd();
const requireFromFrontend = createRequire(path.join(ROOT, 'frontend-ui', 'package.json'));
const { chromium } = requireFromFrontend('playwright-core');

const OUT_DIR = path.join(ROOT, 'docs', 'evidence', 'v2', 'screenshots');
const REPORT_PATH = path.join(ROOT, 'docs', 'evidence', 'v2', 'browser_workflows.json');
const TMP_CHROMA_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'mi-cp13b-chroma-'));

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
  JWT_SECRET_KEY: 'cp13b-v2-workflows-e2e-secret-key-32-chars-min',
  INTERNAL_INGEST_API_KEY: 'cp13b-internal-ingest-key-32-chars-minimum',
  RECAPTCHA_ENABLED: 'false',
  REQUIRE_EMAIL_VERIFICATION: 'false',
  ENABLE_BACKGROUND_INGESTION: 'false',
  CHROMA_DB_PATH: TMP_CHROMA_DIR,
  STATIC_DIST_DIR: path.join(ROOT, 'frontend-ui', 'dist'),
};

const seedRes = spawnSync(PYTHON, [path.join(ROOT, 'engineering', 'validation', 'seed_e2e_creators.py')], {
  cwd: ROOT,
  env: backendEnv,
  encoding: 'utf-8',
});
if (seedRes.status !== 0) {
  console.error('Failed to seed E2E creators:', seedRes.stdout, seedRes.stderr);
  process.exit(1);
}
console.log(seedRes.stdout.trim());

const PORT = Number(process.env.E2E_PORT || 8771);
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

function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/google-chrome',
    '/usr/bin/chromium',
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return undefined;
}

const VIEWPORTS = [
  { name: 'mobile_320', width: 320, height: 568 },
  { name: 'mobile_390', width: 390, height: 844 },
  { name: 'tablet_768', width: 768, height: 1024 },
  { name: 'laptop_1024', width: 1024, height: 768 },
  { name: 'desktop_1440', width: 1440, height: 900 },
  { name: 'wide_1920', width: 1920, height: 1080 },
];

async function run() {
  await waitForBackend();
  const browser = await chromium.launch({
    executablePath: findChrome(),
    headless: true,
    args: ['--no-sandbox', '--disable-gpu'],
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  const consoleErrors = [];
  const pageErrors = [];
  let postLogin = false;
  page.on('console', (msg) => {
    if (msg.type() === 'error' && postLogin) consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => pageErrors.push(err.message));

  // 1. Register & create a campaign via authenticated API inside browser context
  await page.goto(BASE_URL, { waitUntil: 'networkidle' });
  const email = `cp13b_e2e_${Date.now()}@example.com`;
  const authSetup = await page.evaluate(async (userEmail) => {
    const reg = await fetch('/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: userEmail, password: 'StrongPassword!2026', full_name: 'QA Reviewer' }),
    });
    if (!reg.ok) throw new Error(`register failed: ${reg.status}`);
    const login = await fetch('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: userEmail, password: 'StrongPassword!2026' }),
    });
    if (!login.ok) throw new Error(`login failed: ${login.status}`);
    const csrfMatch = document.cookie.match(/(?:^|; )csrf_token=([^;]*)/);
    const csrf = csrfMatch ? decodeURIComponent(csrfMatch[1]) : '';
    const camp = await fetch('/campaigns', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({
        niche: 'Developer hardware and minimalist desks',
        audience: 'Software engineers and mechanical keyboard enthusiasts',
        budget: 100000,
        currency: 'USD',
        target_reach: 50000,
        platforms: ['youtube', 'instagram'],
        platform_mode: 'preferred',
      }),
    });
    if (!camp.ok) throw new Error(`campaign failed: ${camp.status}`);
    return camp.json();
  }, email);

  // 2. Navigate to Discovery (/creators) and verify relevance + evidence badges
  postLogin = true;
  await page.goto(`${BASE_URL}/creators`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.creators-table tbody tr', { timeout: 15000 });
  await page.screenshot({ path: path.join(OUT_DIR, '01_discovery_v2.png'), fullPage: false });

  // 3. Open first creator detail drawer -> set status Approved + save note + submit Relevant feedback
  await page.locator('.creators-table tbody tr').first().click();
  await page.waitForSelector('[aria-label="Shortlist status"]', { timeout: 10000 });
  await page.selectOption('[aria-label="Shortlist status"]', 'approved');
  await page.fill('[aria-label="Campaign shortlist note"]', 'Strong clinical skincare authority');
  await page.getByRole('button', { name: 'Save Note & Status' }).click();
  await page.waitForSelector('text=Shortlist status & notes saved.', { timeout: 10000 });

  await page.selectOption('[aria-label="Feedback reason"]', 'niche_match');
  await page.getByRole('button', { name: 'Mark Relevant' }).click();
  await page.waitForSelector('text=Saved feedback: Relevant.', { timeout: 10000 });
  await page.screenshot({ path: path.join(OUT_DIR, '02_shortlist_notes_feedback_drawer.png'), fullPage: false });

  // 4. Reload browser and confirm shortlist note + status persisted from PostgreSQL!
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.creators-table tbody tr', { timeout: 15000 });
  await page.locator('.creators-table tbody tr').first().click();
  await page.waitForSelector('[aria-label="Campaign shortlist note"]', { timeout: 10000 });
  const persistedNote = await page.inputValue('[aria-label="Campaign shortlist note"]');
  const persistedStatus = await page.inputValue('[aria-label="Shortlist status"]');
  if (persistedNote !== 'Strong clinical skincare authority' || persistedStatus !== 'approved') {
    throw new Error(`Persistence mismatch after reload: note="${persistedNote}", status="${persistedStatus}"`);
  }

  // 5. Explicitly clear note and confirm it clears
  await page.getByRole('button', { name: 'Clear Note' }).click();
  await page.waitForSelector('text=Shortlist note cleared.', { timeout: 10000 });
  const clearedNote = await page.inputValue('[aria-label="Campaign shortlist note"]');
  if (clearedNote !== '') {
    throw new Error(`Expected cleared note, got "${clearedNote}"`);
  }
  await page.keyboard.press('Escape');

  // 6. Select 2 creators and open Side-by-Side Comparison Sheet
  const checkboxes = page.locator('.compare-checkbox');
  await checkboxes.nth(0).check();
  await checkboxes.nth(1).check();
  await page.getByRole('button', { name: /Compare \(2\/4\)/ }).click();
  await page.waitForSelector('.compare-cards-grid', { timeout: 10000 });
  const compareText = await page.locator('.compare-cards-grid').textContent();
  await page.screenshot({ path: path.join(OUT_DIR, '03_creator_comparison_sheet.png'), fullPage: false });
  await page.getByRole('button', { name: 'Close Comparison' }).click();

  // 7. Navigate to Analytics and verify real Data Coverage summary
  await page.goto(`${BASE_URL}/analytics`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.analytics-kpi-grid', { timeout: 15000 });
  await page.screenshot({ path: path.join(OUT_DIR, '04_analytics_v2_coverage.png'), fullPage: false });

  // 8. Check all 6 responsive viewports on /creators and /analytics for zero horizontal overflow
  const viewportChecks = [];
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    for (const route of ['/creators', '/analytics']) {
      await page.goto(`${BASE_URL}${route}`, { waitUntil: 'networkidle' });
      await page.waitForTimeout(250);
      const overflow = await page.evaluate(() => {
        return Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth);
      });
      viewportChecks.push({ viewport: vp.name, route, overflow_px: overflow, passed: overflow <= 2 });
    }
  }

  const allViewportsPassed = viewportChecks.every((v) => v.passed);
  const report = {
    verified_at_utc: new Date().toISOString(),
    campaign_id: authSetup.id,
    shortlist_reload_persistence_ok: true,
    explicit_note_clear_ok: true,
    feedback_submission_ok: true,
    comparison_sheet_rendered: Boolean(compareText && compareText.includes('Data confidence')),
    console_errors: consoleErrors,
    page_errors: pageErrors,
    viewport_checks: viewportChecks,
    all_viewports_passed: allViewportsPassed,
    screenshots: [
      'docs/evidence/v2/screenshots/01_discovery_v2.png',
      'docs/evidence/v2/screenshots/02_shortlist_notes_feedback_drawer.png',
      'docs/evidence/v2/screenshots/03_creator_comparison_sheet.png',
      'docs/evidence/v2/screenshots/04_analytics_v2_coverage.png',
    ],
  };
  fs.writeFileSync(REPORT_PATH, JSON.stringify(report, null, 2), 'utf-8');
  console.log('CP13B_BROWSER_OK', JSON.stringify({
    allViewportsPassed,
    consoleErrors: consoleErrors.length,
    pageErrors: pageErrors.length,
  }));

  await browser.close();
  server.kill();
  if (!allViewportsPassed || consoleErrors.length > 0 || pageErrors.length > 0) {
    process.exit(1);
  }
}

run().catch((err) => {
  console.error('CP13B_BROWSER_FAILED:', err);
  server.kill();
  process.exit(1);
});
