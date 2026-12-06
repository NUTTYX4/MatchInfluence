import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';

const require = createRequire(new URL('../frontend-ui/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const base = 'http://127.0.0.1:8888';
const out = process.env.CP11_CONTROL_EVIDENCE || join(tmpdir(), 'mi-cp11-controls');
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ channel: 'chrome' });
const checks = [];
const viewportChecks = [];
let stage = 'setup';

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.name));
  async function verifyViewports(screen) {
    for (const [width, height] of [[320, 568], [390, 844], [768, 1024], [1024, 768], [1440, 900], [1920, 1080]]) {
      await page.setViewportSize({ width, height });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      if (overflow > 1) {
        const element = await page.evaluate(() => Array.from(document.querySelectorAll('main *')).find((node) =>
          !(node instanceof SVGElement) && !node.closest('.briefs-table-wrap, .creators-table-wrap')
          && node.getBoundingClientRect().right > innerWidth + 1)?.className);
        const sizes = await page.locator('.analytics-chart-frame, .recharts-wrapper, .recharts-tooltip-wrapper').evaluateAll(
          (nodes) => nodes.map((node) => [node.className, node.getBoundingClientRect().width, node.getBoundingClientRect().right, getComputedStyle(node).maxInlineSize]));
        assert.fail(screen + ' overflow of ' + overflow + 'px at ' + width + ' in ' + element + ' ' + JSON.stringify(sizes));
      }
      viewportChecks.push({ screen, width, height, overflow });
    }
    await page.setViewportSize({ width: 1440, height: 900 });
  }
  const qa = { email: 'controls-' + randomUUID() + '@example.test', password: 'FixtureControls11!' };
  const config = await context.request.get(base + '/auth/config');
  assert(config.ok(), 'Isolated FastAPI control app on port 8888 is required');
  const registered = await context.request.post(base + '/auth/register', { data: qa });
  assert.equal(registered.status(), 201);

  stage = 'frontend sign in';
  await page.goto(base);
  await page.locator('input[type=email]').fill(qa.email);
  await page.locator('input[type=password]').fill(qa.password);
  await page.locator('.auth-form').getByRole('button', { name: /^Sign in$/i }).click();
  await page.locator('#brief-prompt').waitFor();

  stage = 'campaign form';
  await page.locator('#brief-prompt').fill('Find desktop hardware and mechanical keyboard creators for software developers.');
  await page.locator('#brief-niche').fill('Developer hardware & ergonomic keyboards');
  await page.locator('#brief-audience').fill('Software engineers and product designers');
  await page.locator('#brief-budget').fill('4500');
  await page.locator('#brief-reach').fill('60000');
  await page.locator('#brief-currency').selectOption('USD');
  const submit = page.getByRole('button', { name: 'Create Brief & Find Creators' });
  await submit.click();
  await page.getByText(/Please confirm the campaign parameters/).waitFor();
  await page.locator('.brief-confirm-box input').check();
  await submit.click();
  await page.waitForURL('**/creators');
  await page.locator('.creators-table tbody tr').first().waitFor();
  checks.push('campaign explicit confirmation and creation', 'creator recommendations');

  stage = 'navigation and quick search';
  const sidebar = page.getByRole('button', { name: 'Collapse sidebar' });
  await sidebar.click();
  await page.getByRole('button', { name: 'Expand sidebar' }).click();
  await page.getByRole('button', { name: 'Open command palette' }).click();
  await page.locator('.cmd-dialog').waitFor();
  await page.keyboard.press('Escape');
  await page.locator('.cmd-dialog').waitFor({ state: 'detached' });
  stage = 'quick search URL and filter';
  const quick = page.getByRole('searchbox', { name: 'Quick search creators' });
  await quick.fill('cp11-no-such-creator');
  await quick.press('Enter');
  await page.waitForURL((url) => url.pathname === '/creators' && url.searchParams.get('q') === 'cp11-no-such-creator');
  await page.getByText('No creators match the current filters').waitFor();
  stage = 'quick search reset';
  await page.getByRole('button', { name: 'Reset Filters' }).click();
  assert(!new URL(page.url()).searchParams.has('q'));
  await page.locator('.creators-table tbody tr').first().waitFor();
  checks.push('sidebar collapse and expansion', 'command palette Escape', 'quick search and reset');

  stage = 'matching failure, loading and retry';
  await page.route('**/match', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.fulfill({ status: 503, json: { detail: 'Temporary matching failure.' } });
  }, { times: 1 });
  const refresh = page.getByRole('button', { name: 'Refresh Matches' });
  await refresh.click();
  await page.locator('.creators-page .lg-skeleton').first().waitFor();
  await page.getByText('Temporary matching failure.').waitFor();
  const retried = page.waitForResponse((response) => response.url() === base + '/match' && response.ok());
  await page.getByRole('button', { name: 'Retry' }).click();
  const realMatches = await (await retried).json();
  await page.locator('.creators-table tbody tr').first().waitFor();
  checks.push('controlled matching service failure', 'loading state', 'retry against isolated FastAPI');

  stage = 'shortlist and mobile detail';
  const row = page.locator('.creators-table tbody tr').first();
  await row.getByRole('button', { name: 'Shortlist', exact: true }).click();
  stage = 'shortlist persistence after reload';
  await page.reload();
  await page.locator('.creators-table tbody tr').first().getByRole('button', { name: 'Shortlisted', exact: true }).waitFor();
  await page.locator('.creators-table tbody tr').first().getByRole('button', { name: 'Shortlisted', exact: true }).click();
  await page.getByRole('button', { name: 'YouTube', exact: true }).click();
  await page.getByRole('button', { name: 'Instagram', exact: true }).click();
  await page.getByRole('button', { name: 'All platforms', exact: true }).click();
  await page.getByRole('button', { name: 'Grid', exact: true }).click();
  await page.locator('.creator-card').first().waitFor();
  await page.getByRole('button', { name: 'Table', exact: true }).click();
  await verifyViewports('discovery');
  stage = 'mobile keyboard detail';
  await page.setViewportSize({ width: 390, height: 844 });
  const creator = page.locator('.creator-detail-button').first();
  await creator.focus();
  await page.keyboard.press('Enter');
  await page.locator('.lg-sheet').waitFor();
  await page.getByRole('heading', { name: 'Why this creator matched' }).waitFor();
  stage = 'mobile sheet focus trap';
  await page.waitForFunction(() => document.querySelector('.lg-sheet')?.contains(document.activeElement));
  await page.keyboard.press('Shift+Tab');
  assert(await page.evaluate(() => document.querySelector('.lg-sheet').contains(document.activeElement)), 'Tab focus stayed inside the sheet');
  const contrastTargets = await page.locator('.lg-sheet-head h2, .lg-sheet-body .text-muted, .lg-sheet-foot .text-muted').evaluateAll((nodes) =>
    nodes.filter((node) => node.getBoundingClientRect().bottom < innerHeight).slice(0, 6).map((node) => {
      const rect = node.getBoundingClientRect();
      const panel = node.closest('.lg-sheet-head, .lg-sheet-body, .lg-sheet-foot');
      const panelBox = panel.getBoundingClientRect();
      return { surface: panel.className, color: getComputedStyle(node).color, x: Math.round(panelBox.left + 12), y: Math.round(rect.top + rect.height / 2) };
    }));
  await page.screenshot({ path: join(out, 'mobile-sheet.png'), animations: 'disabled', style: '.lg-avatar-btn{visibility:hidden!important}' });
  stage = 'mobile sheet focus restoration';
  await page.keyboard.press('Escape');
  await page.locator('.lg-sheet').waitFor({ state: 'detached' });
  assert(await creator.evaluate((button) => button === document.activeElement), 'Focus returned to the creator button');
  checks.push('shortlist persisted through reload and removed', 'platform filters', 'Grid and Table', 'mobile detail keyboard, focus trap and restoration');

  stage = 'budget, sort and pagination';
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByLabel('Filter by budget status').selectOption('fit');
  await page.getByText('No creators match the current filters').waitFor();
  await page.getByRole('button', { name: 'Reset Filters' }).click();
  await page.getByLabel('Sort creators').selectOption('followers');
  const mostFollowed = [...realMatches.results].sort((a, b) => b.follower_count - a.follower_count)[0];
  assert((await page.locator('.creator-detail-button').first().textContent()).includes(mostFollowed.username));
  await page.getByLabel('Sort creators').selectOption('fit');
  const expandedResults = Array.from({ length: 18 }, (_, index) => ({
    ...realMatches.results[index % realMatches.results.length],
    influencer_id: randomUUID(), username: 'page_fixture_' + (index + 1), rank: index + 1,
  }));
  await page.route(base + '/match', (route) => route.fulfill({
    json: { ...realMatches, matches_found: expandedResults.length, results: expandedResults },
  }), { times: 1 });
  await refresh.click();
  await page.getByText(/Page 1 of/).waitFor();
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.getByText(/Page 2 of/).waitFor();
  await page.getByRole('button', { name: 'Previous', exact: true }).click();
  await page.getByText(/Page 1 of/).waitFor();
  checks.push('budget filter, follower sorting and synthetic pagination');

  stage = 'analytics controls and CSV';
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('link', { name: 'Analytics', exact: true }).click();
  const selector = page.getByLabel('Select campaign for analytics');
  await selector.waitFor();
  const id = await selector.inputValue();
  const report = await context.request.get(base + '/campaigns/' + id + '/analytics');
  assert.equal(report.status(), 200);
  const analytics = await report.json();
  await page.getByLabel('Match score distribution counts').waitFor();
  assert.equal((await page.getByLabel('Match score distribution counts').locator('strong').allTextContents()).map(Number).reduce((a, b) => a + b, 0), analytics.history_logs.length);
  await page.locator('.recharts-bar-rectangle path').first().hover();
  await page.locator('.recharts-tooltip-wrapper').filter({ hasText: 'Creators' }).first().waitFor();
  await page.getByText('Match run history', { exact: true }).click();
  await page.getByLabel('Filter match log').fill('cp11-no-such-creator');
  await page.getByText('No matching log entries found.').waitFor();
  const exportCsv = page.getByRole('button', { name: 'Export CSV', exact: true });
  assert(await exportCsv.isDisabled());
  await page.getByLabel('Filter match log').clear();
  const download = page.waitForEvent('download');
  await exportCsv.click();
  const file = await download;
  assert(file.suggestedFilename().includes(id.slice(0, 8)));
  const lines = (await readFile(await file.path(), 'utf8')).split('\r\n');
  assert.equal(lines.length - 1, analytics.history_logs.length);
  for (const [index, row] of analytics.history_logs.entries()) {
    const fields = [
      row.rank, "'@" + row.username.replace('@', ''), row.platform,
      row.composite_score.toFixed(1), row.semantic_score.toFixed(1), row.authenticity_score?.toFixed(1) ?? '',
      row.cpe?.toFixed(4) ?? '', row.cpe == null ? '' : analytics.currency, row.created_at ?? '',
    ];
    assert.equal(lines[index + 1], fields.map((field) => '"' + field + '"').join(','));
  }
  await verifyViewports('analytics');
  await page.screenshot({ path: join(out, 'analytics.png'), animations: 'disabled', style: '.lg-avatar-btn{visibility:hidden!important}' });
  checks.push('analytics counts, chart tooltip, history, search and CSV export');
  const observedPoints = analytics.fit_authenticity_map.map((point, index) => ({
    ...point, x_authenticity: 40 + 15 * index,
  }));
  await page.route(base + '/campaigns/' + id + '/analytics', (route) => route.fulfill({
    json: { ...analytics, fit_authenticity_map: observedPoints },
  }), { times: 1 });
  await page.reload();
  await page.locator('.recharts-scatter-symbol path').first().hover();
  await page.locator('.analytics-chart-tooltip').getByText('Profile signal 40/100').waitFor();
  await page.locator('.analytics-comparison').screenshot({ path: join(out, 'scatter-fixture.png'), animations: 'disabled' });
  checks.push('creator scatter tooltip with synthetic profile signals');

  stage = 'profile and preferences';
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('link', { name: 'Settings', exact: true }).click();
  await page.getByLabel('Full Name').fill('Fixture profile');
  await page.getByLabel('Company or Agency').fill('Fixture studio');
  await page.locator('input[type=file]').setInputFiles({
    name: 'too-large.png', mimeType: 'image/png', buffer: Buffer.alloc(512 * 1024 + 1),
  });
  await page.getByText('Avatar image must be smaller than 512 KB.').waitFor();
  await page.getByRole('button', { name: 'Save Profile' }).click();
  await page.getByText('Profile saved.').waitFor();
  await page.reload();
  assert.equal(await page.getByLabel('Full Name').inputValue(), 'Fixture profile');
  await page.getByRole('button', { name: 'Reduced', exact: true }).click();
  await page.getByRole('button', { name: 'Solid', exact: true }).click();
  const youtube = page.getByRole('button', { name: 'YouTube', exact: true });
  await youtube.click();
  assert.equal(await youtube.getAttribute('aria-pressed'), 'false');
  await youtube.click();
  await page.reload();
  assert.equal(await page.locator('html').getAttribute('data-motion'), 'reduced');
  assert.equal(await page.locator('html').getAttribute('data-transparency'), 'reduced');
  checks.push('profile save and persistence', 'avatar size validation', 'reduced motion and solid preferences', 'platform preference toggle');

  stage = 'sign out';
  await page.getByRole('button', { name: 'Sign Out of This Device' }).click();
  await page.locator('.auth-form').getByRole('button', { name: /^Sign in$/i }).waitFor();
  const anonymous = await context.request.get(base + '/auth/me');
  assert.equal(anonymous.status(), 401);
  assert.equal(errors.length, 0);
  checks.push('sign out and anonymous profile rejection');
  await writeFile(join(out, 'controls-isolated.json'), JSON.stringify({ checks, viewportChecks, contrastTargets, consoleErrors: errors }, null, 2) + '\n');
  console.log('Isolated browser control audit passed: ' + checks.length + ' groups.');
} catch (error) {
  console.error(stage + ': ' + error.message.split('\n')[0]);
  process.exitCode = 1;
} finally {
  await browser.close();
}
