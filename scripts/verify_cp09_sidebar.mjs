import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(new URL('../frontend-ui/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const { createServer } = await import(pathToFileURL(require.resolve('vite')).href);
const server = await createServer({
  root: fileURLToPath(new URL('../frontend-ui/', import.meta.url)),
  server: { host: '127.0.0.1', port: 5189, strictPort: true },
});
const evidence = process.env.CP09_EVIDENCE_DIR;
if (evidence) await mkdir(evidence, { recursive: true });
let browser;
let decorativeBars = 0;

try {
  await server.listen();
  browser = await chromium.launch({ channel: 'chrome' });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    ...(process.env.CP09_RECORD_VIDEO && evidence ? { recordVideo: { dir: evidence, size: { width: 960, height: 600 } } } : {}),
  });
  await context.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== 'http://127.0.0.1:5189') return route.abort();
    if (request.resourceType() !== 'fetch') return route.continue();
    if (url.pathname === '/auth/me') {
      return route.fulfill({ json: { id: 'fixture', name: 'Layout Tester', email: 'layout@example.test' } });
    }
    if (url.pathname === '/campaigns') return route.fulfill({ json: { items: [], total: 0 } });
    return route.abort();
  });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.name));
  await page.goto('http://127.0.0.1:5189/settings');
  await page.locator('.lg-nav-lens').waitFor();
  await page.evaluate(() => document.fonts.ready.then(() => true));

  async function check(state) {
    await page.waitForFunction(() => {
      const active = document.querySelector('.lg-nav-link[aria-current="page"]');
      const lens = document.querySelector('.lg-nav-lens');
      if (!active || !lens) return false;
      const a = active.getBoundingClientRect();
      const b = lens.getBoundingClientRect();
      return a.width > 0 && ['x', 'y', 'width', 'height'].every((key) => Math.abs(a[key] - b[key]) < 1.1);
    });
    const content = await page.locator('.lg-nav-lens').evaluate((el) => getComputedStyle(el, '::before').content);
    decorativeBars += Number(content !== 'none' && content !== 'normal');
    if (evidence) await page.screenshot({ path: `${evidence}/${state}.png`, animations: 'disabled' });
    console.log(`${state}: aligned, active route preserved, indicator=${content}`);
  }

  await check('expanded');
  const intermediateFrames = await page.evaluate(async () => {
    const lens = document.querySelector('.lg-nav-lens');
    const target = document.querySelector('.lg-nav-link[data-route-key="/briefs"]');
    const initial = lens.getBoundingClientRect().top;
    const destination = target.getBoundingClientRect().top;
    target.click();
    let frames = 0;
    for (let i = 0; i < 32; i += 1) {
      await new Promise(requestAnimationFrame);
      const y = lens.getBoundingClientRect().top;
      if (y > Math.min(initial, destination) + 1 && y < Math.max(initial, destination) - 1) frames += 1;
      if (frames && Math.abs(y - destination) < 1) break;
    }
    return frames;
  });
  console.log('route transition intermediate frames:', intermediateFrames);
  await page.locator('.lg-nav-link[data-route-key="/settings"]').click();
  await page.getByRole('button', { name: 'Collapse sidebar' }).click();
  await check('collapsed');
  await page.getByRole('button', { name: 'Expand sidebar' }).click();
  const settings = page.locator('.lg-nav-link[data-route-key="/settings"]');
  await settings.focus();
  await page.keyboard.press('Tab');
  await page.keyboard.press('Shift+Tab');
  assert(await settings.evaluate((el) => el.matches(':focus-visible')), 'active route receives keyboard focus');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Open navigation menu' }).click();
  await check('mobile');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.lg-sidebar.mobile-open').count(), 0);
  for (const [width, height] of [[320, 568], [390, 844], [768, 1024], [1024, 768], [1440, 900], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert(overflow <= 1, `settings overflow at ${width} × ${height}`);
  }
  const motion = page.getByRole('group', { name: 'Motion preference' });
  await motion.getByRole('button', { name: 'Reduced' }).click();
  assert.equal(await page.locator('html').getAttribute('data-motion'), 'reduced');
  const transparency = page.getByRole('group', { name: 'Transparency preference' });
  await transparency.getByRole('button', { name: 'Solid' }).click();
  assert.equal(await page.locator('html').getAttribute('data-transparency'), 'reduced');
  console.log('settings: six viewport checks, reduced motion and solid materials passed');
  assert.equal(errors.length, 0, 'page exceptions');
  assert.deepEqual({ decorativeBars, interpolated: intermediateFrames > 0 }, { decorativeBars: 0, interpolated: true });
  const video = page.video();
  await context.close();
  if (video) {
    await video.saveAs(`${evidence}/sidebar-switching.webm`);
    await video.delete();
  }
} finally {
  await browser?.close();
  await server.close();
}
