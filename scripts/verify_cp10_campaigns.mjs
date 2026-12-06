import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const require = createRequire(new URL('../frontend-ui/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const base = 'http://localhost:8000';
const email = process.env.CP10_QA_EMAIL || 'matchinfluence0@gmail.com';
const run = process.env.CP10_RUN_ID || 'cp10-acceptance-v1';
const out = process.env.CP10_EVIDENCE_DIR || 'docs/evidence/cp10-local-acceptance/campaigns';
const allowInference = process.env.CP10_LIVE_INFERENCE === '1';
const cp11Audit = process.env.CP11_LIVE_AUDIT === '1';
const recheck = cp11Audit || process.env.CP10_RECHECK === '1';
const chartEvidenceOnly = process.env.CP10_CHART_EVIDENCE_ONLY === '1';
const viewports = [[320,568], [390,844], [768,1024], [1024,768], [1440,900], [1920,1080]];
const cases = [
  ['Consumer Electronics', 'We are launching affordable wireless headphones in India. We need technology, gadget and student-focused creators on YouTube and Instagram. Our budget is INR 50,000 and target reach is 100,000. Prioritize relevant audiences and cost-effective creators.', 'Students and budget gadget buyers in India', 50000, 100000, 'required', ['youtube','instagram'], 'India'],
  ['Fashion and Lifestyle', 'We are launching an affordable streetwear collection for college students and young professionals. Prefer Instagram fashion and lifestyle creators. Our campaign budget is INR 30,000 and we want to reach approximately 75,000 people.', 'College students and young professionals', 30000, 75000, 'preferred', ['instagram'], ''],
  ['Food and Restaurants', 'We are opening a café in Bengaluru. Find relevant food, lifestyle and local discovery creators. We have a budget of INR 20,000 and want to reach 40,000 potential customers. Consider Instagram and YouTube.', 'Potential café customers', 20000, 40000, 'required', ['instagram','youtube'], 'Bengaluru'],
  ['Education and Technology', 'We are promoting a coding and online learning platform for students and programming beginners. Prefer YouTube education and technology creators. Our budget is INR 100,000 and target reach is 200,000.', 'Students and programming beginners', 100000, 200000, 'preferred', ['youtube'], ''],
  ['Travel and Lifestyle', 'We want to promote a domestic travel experience using relevant travel and lifestyle creators.', 'Domestic travelers and families', 25000, 60000, 'any', [], ''],
];
assert(/^[a-z0-9-]{1,32}$/.test(run), 'Use a stable alphanumeric run ID');
await mkdir(out, { recursive: true });
const summaryFile = join(out, 'results.json');
let previous = [];
try { previous = JSON.parse(await readFile(summaryFile, 'utf8')); }
catch (error) { if (error.code !== 'ENOENT') throw error; }
if (cp11Audit && previous.length === 0) {
  const baseline = JSON.parse(await readFile(new URL('../docs/evidence/cp10-local-acceptance/campaigns/results.json', import.meta.url), 'utf8'));
  previous = baseline.map(({ run, marker, campaign_id, confirmed, original_brief, provider }) => ({
    run, marker, campaign_id, confirmed, original_brief, cp10_provider: provider,
  }));
}
const evidence = previous.filter((record) => record.run === run);
const save = () => writeFile(summaryFile, JSON.stringify(evidence, null, 2) + '\n');
const browser = await chromium.launch({ channel: 'chrome', headless: false });
let stage = 'login';
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  const profileRedaction = '.lg-avatar-btn { visibility: hidden !important; }';
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.name));
  const capture = async (name) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.screenshot({ path: join(out, name + '.png'), style: profileRedaction });
  };
  const api = async (path) => {
    const response = await context.request.get(base + path);
    assert(response.ok(), path);
    return response.json();
  };
  const expectResponse = (method, path) => page.waitForResponse((r) =>
    r.url() === base + path && r.request().method() === method, { timeout: 45_000 });
  async function checkMatch(response, id) {
    assert.equal(response.status(), 200);
    assert.equal((await response.request().postDataJSON()).campaign_id, id);
    const body = await response.json();
    assert(body.matches_found >= 1);
    assert.equal(body.matches_found, body.results.length);
    assert(body.results.every((item) => item.composite_score >= 0 && item.composite_score <= 100));
    assert(body.results.every((item) => item.cpe === null && item.budget_fit === null && !item.pricing_available));
    return body;
  }
  async function viewportCheck(screen) {
    const checks = [];
    for (const [width, height] of viewports) {
      await page.setViewportSize({ width, height });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      checks.push({ screen, width, height, overflow });
      assert(overflow <= 1, `${screen} horizontal overflow at ${width}`);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    return checks;
  }
  await page.goto(base);
  const login = page.waitForResponse((response) =>
    response.url() === base + '/auth/login' && response.request().method() === 'POST' && response.ok(),
    { timeout: 300_000 });
  if (process.env.QA_APP_PASSWORD) {
    await page.locator('input[type=email]').fill(email);
    await page.locator('input[type=password]').fill(process.env.QA_APP_PASSWORD);
    await page.locator('.auth-form').getByRole('button', { name: /^Sign in$/i }).click();
  } else console.log('Sign into the QA account in the opened Chrome window.');
  assert.equal((await login).status(), 200);
  const profile = await api('/auth/me');
  assert.equal(profile.email.toLowerCase(), email.toLowerCase());
  assert.equal(profile.is_email_verified, true);

  if (chartEvidenceOnly) {
    assert.equal(evidence.filter((record) => record.passed).length, cases.length);
    await page.goto(`${base}/analytics`);
    for (const [index, record] of evidence.entries()) {
      stage = `${index + 1} rendered charts`;
      await page.getByLabel('Select campaign for analytics').selectOption(record.campaign_id);
      const runData = await api(`/campaigns/${record.campaign_id}/analytics`);
      const instagram = record.rematch.platforms.instagram ?? 0;
      const youtube = record.rematch.platforms.youtube ?? 0;
      await page.getByText(`Instagram: ${instagram} · YouTube: ${youtube}`, { exact: false }).waitFor();
      await page.waitForFunction((expected) => {
        const surfaces = Array.from(document.querySelectorAll('.analytics-chart-frame .recharts-surface'));
        const points = document.querySelectorAll('.recharts-scatter-symbol');
        const bars = document.querySelectorAll('.recharts-bar-rectangle .recharts-rectangle');
        return surfaces.length === 2 && surfaces.every((surface) => surface.getBoundingClientRect().width > 0)
          && points.length === expected && Array.from(bars).some((bar) => bar.getBoundingClientRect().height > 1);
      }, runData.history_logs.length);
      record.analytics.charts_rendered = true;
      if (index === 0) await capture('01-analytics-after');
    }
    await save();
    console.log('Rendered charts verified for all five saved campaigns.');
  }

  for (const [index, [niche, prompt, audience, budget, reach, mode, platforms, location]] of cases.entries()) {
    if (chartEvidenceOnly) break;
    const marker = `[QA ${run} ${index + 1}]`;
    stage = `${index + 1} campaign setup`;
    let record = evidence.find((item) => item.marker === marker);
    if (!record) {
      record = { run, marker, original_brief: prompt, confirmed: { niche, audience, budget, target_reach: reach, currency: 'INR', mode, platforms, location } };
      evidence.push(record);
    }
    if (record.passed && !recheck) continue;
    const { items } = await api('/campaigns?limit=100');
    let campaign = items.find((item) => item.brief_text?.includes(marker));
    let matched;
    if (cp11Audit) assert(campaign, 'CP-11 requires the existing QA campaign marker');
    if (!campaign) {
      await page.goto(base);
      await page.locator('#brief-prompt').fill(prompt);
      if (!record.provider && allowInference) {
        stage = `${index + 1} app inference`;
        const response = expectResponse('POST', '/campaigns/analyze');
        await page.getByRole('button', { name: 'Extract Structured Fields' }).click();
        const received = await response;
        assert.equal(received.status(), 200);
        const draft = await received.json();
        record.provider = { source: draft.source, reason: draft.reason, fields: {
          niche: draft.niche, audience: draft.audience, budget: draft.budget, target_reach: draft.target_reach,
          currency: draft.currency, missing_fields: draft.missing_fields,
          audience_suggested: Boolean(draft.suggestions?.audience?.length),
        } };
        await save();
        if (index === 4) {
          assert(draft.budget == null && draft.target_reach == null && draft.currency == null && draft.audience == null);
          assert.equal(await page.locator('#brief-budget').inputValue(), '');
        }
      }
      stage = `${index + 1} create`;
      await page.locator('#brief-prompt').fill(`${prompt}\n\n${marker}`);
      await page.locator('#brief-niche').fill(niche);
      await page.locator('#brief-audience').fill(audience);
      await page.locator('#brief-budget').fill(String(budget));
      await page.locator('#brief-reach').fill(String(reach));
      await page.locator('#brief-currency').selectOption('INR');
      await page.locator('#brief-platform-mode').selectOption(mode);
      for (const platform of platforms) {
        await page.getByLabel(platform === 'youtube' ? 'YouTube' : 'Instagram', { exact: true }).check();
      }
      await page.locator('#brief-location').fill(location);
      await page.locator('.brief-confirm-box input').check();
      const creation = expectResponse('POST', '/campaigns');
      const match = expectResponse('POST', '/match');
      await page.getByRole('button', { name: 'Create Brief & Find Creators' }).click();
      const saved = await creation;
      assert.equal(saved.status(), 201);
      campaign = await saved.json();
      record.campaign_id = campaign.id;
      await save();
      matched = await checkMatch(await match, campaign.id);
    }
    const id = campaign.id;
    record.campaign_id = id;
    assert.equal(campaign.currency, 'INR');
    if (mode === 'required' && matched) assert(matched.results.every((row) => platforms.includes(row.platform.toLowerCase())));
    if (matched) {
      record.initial_match = { id: matched.match_run_id, results: matched.matches_found };
      if (index === 0) {
        stage = 'creator detail';
        await page.locator('.creators-table tbody tr').first().click();
        await page.locator('.lg-sheet').waitFor();
        await page.keyboard.press('Escape');
        await page.locator('.lg-sheet').waitFor({ state: 'detached' });
        record.viewports = await viewportCheck('discovery');
        await capture('01-discovery');
      }
    }
    stage = `${index + 1} saved edit`;
    await page.goto(`${base}/briefs/${id}/edit`);
    await page.locator('#brief-niche').waitFor();
    await page.waitForFunction((name) => document.querySelector('#brief-niche')?.value === name, niche);
    const revision = (await api(`/campaigns/${id}`)).revision;
    const increase = budget + (cp11Audit ? 3000 : recheck ? 2000 : 1000);
    await page.locator('#brief-budget').fill(String(increase));
    await page.locator('.brief-confirm-box input').check();
    const edit = expectResponse('PUT', `/campaigns/${id}`);
    const rematch = expectResponse('POST', '/match');
    const started = Date.now();
    await page.getByRole('button', { name: 'Save Changes & Rematch' }).click();
    const updated = await edit;
    assert.equal(updated.status(), 200);
    const saved = await updated.json();
    assert.equal(saved.id, id);
    assert.equal(saved.budget, increase);
    assert.equal(saved.revision, revision + Number(campaign.budget !== increase));
    const fresh = await checkMatch(await rematch, id);
    if (mode === 'required') assert(fresh.results.every((row) => platforms.includes(row.platform.toLowerCase())));
    assert.equal((await api(`/campaigns/${id}`)).budget, increase);
    record.edit = { budget: increase, revision: saved.revision, same_id: true };
    record.rematch = {
      id: fresh.match_run_id, results: fresh.results.length, save_and_rematch_ms: Date.now() - started,
      platforms: Object.fromEntries([...new Set(fresh.results.map((row) => row.platform))].map((p) => [p, fresh.results.filter((r) => r.platform === p).length])),
      coverage: { pricing: 0, engagement: fresh.results.filter((row) => row.engagement_available).length },
      examples: fresh.results.slice(0, 2).map((row) => ({ creator: row.username, score: row.composite_score, platform: row.platform })),
    };
    if (cp11Audit) {
      record.provider = { source: 'not_called', reason: 'Reuse of a confirmed CP-10 brief' };
      record.rematch.creators = fresh.results.map(({ influencer_id, platform, composite_score, semantic_score, explanation_source }) => ({ influencer_id, platform, composite_score, semantic_score, explanation_source }));
      assert(fresh.results.every((row) => row.explanation_source === 'deterministic' && !row.engagement_available));
    }
    if (index === 0 && recheck) {
      stage = 'populated discovery controls';
      await page.waitForURL('**/creators**');
      await page.getByRole('searchbox', { name: 'Search creators', exact: true }).last().fill('cp10-no-such-handle');
      await page.getByRole('button', { name: 'Reset Filters' }).click();
      if (cp11Audit) {
        await page.getByLabel('Filter by budget status').selectOption('fit');
        await page.getByText('No creators match the current filters').waitFor();
        await page.getByRole('button', { name: 'Reset Filters' }).click();
        await page.getByLabel('Sort creators').selectOption('followers');
        await page.getByLabel('Sort creators').selectOption('fit');
        const button = page.locator('.creators-table tbody tr').first().getByRole('button', { name: 'Shortlist', exact: true });
        await button.click();
        const saved = page.locator('.creators-table tbody tr').first().getByRole('button', { name: 'Shortlisted', exact: true });
        assert.equal(await saved.getAttribute('aria-pressed'), 'true');
        await saved.click();
      }
      await page.getByRole('button', { name: 'Grid', exact: true }).click();
      await page.locator('.creator-card').first().waitFor();
      await page.getByRole('button', { name: 'Table', exact: true }).click();
      await page.locator('.creators-table tbody tr').first().waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      if (cp11Audit) {
        await page.locator('.creator-detail-button').first().focus();
        await page.keyboard.press('Enter');
      } else await page.locator('.creators-table tbody tr').first().click();
      await page.locator('.lg-sheet').waitFor();
      if (cp11Audit) {
        await page.getByRole('heading', { name: 'Why this creator matched' }).waitFor();
        await page.keyboard.press('Tab');
        assert(await page.evaluate(() => document.querySelector('.lg-sheet').contains(document.activeElement)));
      }
      await page.screenshot({ path: join(out, '01-mobile-detail.png'), style: profileRedaction });
      await page.keyboard.press('Escape');
      await page.locator('.lg-sheet').waitFor({ state: 'detached' });
      if (cp11Audit) {
        assert(await page.evaluate(() => document.activeElement?.classList.contains('creator-detail-button')));
        await capture('01-discovery-final');
      }
      record.viewports = await viewportCheck('discovery final');
    }
    stage = `${index + 1} analytics and CSV`;
    const analytics = await api(`/campaigns/${id}/analytics`);
    assert.equal(analytics.latest_match_run_id, fresh.match_run_id);
    assert.equal(analytics.history_logs.length, fresh.matches_found);
    assert.equal(analytics.currency, 'INR');
    assert(analytics.history_logs.every((row) => row.cpe === null));
    await page.goto(base + '/analytics');
    const selector = page.getByLabel('Select campaign for analytics');
    await selector.waitFor();
    await selector.selectOption(id);
    await page.getByRole('button', { name: 'Export CSV' }).waitFor();
    await page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).find((b) => b.textContent.includes('Export CSV'))?.disabled);
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export CSV' }).click();
    const file = await download;
    const csv = await readFile(await file.path(), 'utf8');
    assert(file.suggestedFilename().includes(id.slice(0, 8)));
    assert(csv.includes('CPE Currency'));
    assert.equal(csv.split('\r\n').length, fresh.matches_found + 1);
    assert(fresh.results.every((row) => csv.includes(row.username)));
    record.analytics = { rows: analytics.history_logs.length, csv_rows: csv.split('\r\n').length - 1, blank_cpe: true };
    if (recheck) {
      const coverage = await page.getByLabel('Creator data coverage').textContent();
      const instagram = fresh.results.filter((r) => r.platform.toLowerCase() === 'instagram').length;
      const youtube = fresh.results.length - instagram;
      assert(coverage.includes(`Instagram: ${instagram}`) && coverage.includes(`YouTube: ${youtube}`));
      assert(coverage.includes('0/' + fresh.results.length + ' with known pricing'));
      if (cp11Audit) {
        const bands = [[0, 40], [40, 60], [60, 80], [80, 101]];
        const counts = bands.map(([min, max]) => analytics.history_logs.filter((row) => row.composite_score >= min && row.composite_score < max).length);
        const labels = await page.getByLabel('Match score distribution counts').locator('strong').allTextContents();
        assert.deepEqual(labels.map(Number), counts);
        const canvases = page.locator('.analytics-chart-frame .recharts-surface');
        assert((await canvases.count()) >= 2);
        assert(await canvases.evaluateAll((nodes) => nodes.every((node) => node.getBoundingClientRect().width > 0)));
        await page.getByLabel('Filter match log').fill('cp11-no-such-creator');
        await page.getByText('No matching log entries found.').waitFor();
        assert(await page.getByRole('button', { name: 'Export CSV' }).isDisabled());
        await page.getByLabel('Filter match log').clear();
        record.analytics.score_bands = counts;
      }
      await page.getByText('Match run history', { exact: true }).click();
      assert(analytics.match_runs.length >= 2);
      record.analytics.coverage_verified = true;
    }
    if (index === 0) {
      record.viewports.push(...await viewportCheck('analytics'));
      if (cp11Audit) await page.locator('.analytics-chart-frame .recharts-bar-rectangle').first().waitFor();
      await capture(recheck ? '01-analytics-after' : '01-analytics');
      await page.goto(`${base}/briefs/${id}/edit`);
      await page.waitForFunction((value) => document.querySelector('#brief-budget')?.value === value, String(increase));
      record.viewports.push(...await viewportCheck('campaign edit'));
      await capture(recheck ? '01-edit-after' : '01-edit');
    }
    assert.equal(errors.length, 0, 'Browser JavaScript exceptions');
    record.passed = true;
    await save();
    console.log(`Campaign ${index + 1} saved, edited, rematched and exported; inference: ${record.provider?.source ?? 'not called'}`);
  }
} catch (error) {
  console.error(stage, error.name, error.message.split('\n')[0].slice(0, 120));
  await save();
  process.exitCode = 1;
} finally {
  await browser.close();
}
