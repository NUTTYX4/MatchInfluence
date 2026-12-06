import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { performance } from 'node:perf_hooks';

const require = createRequire(new URL('../frontend-ui/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const origin = 'http://localhost:8000';
const qaEmail = process.env.CP10_QA_EMAIL || 'matchinfluence0@gmail.com';
const qaPassword = process.env.QA_APP_PASSWORD;
const evidence = process.env.CP10_EVIDENCE_DIR;
const results = [];

const browser = await chromium.launch({ channel: 'chrome', headless: false });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  async function probe(path, expected, options = {}) {
    const start = performance.now();
    const response = await context.request.fetch(origin + path, { ...options, maxRedirects: 0 });
    results.push({ method: options.method || 'GET', path, status: response.status(), ms: Math.round(performance.now() - start) });
    assert.equal(response.status(), expected, path);
    return response;
  }
  async function signIn(first) {
    if (!qaPassword) {
      console.log(first ? 'Sign in in the opened Chrome window. Select Remember Me.' : 'Sign in again in Chrome.');
    }
    const login = page.waitForResponse((r) => r.url() === origin + '/auth/login' && r.request().method() === 'POST' && r.ok(), { timeout: 180_000 });
    if (qaPassword) {
      await page.locator('input[type=email]').fill(qaEmail);
      await page.locator('input[type=password]').fill(qaPassword);
      if (first) await page.getByLabel('Remember me', { exact: false }).check();
      await page.getByRole('button', { name: /^Sign in$/i }).click();
    }
    assert.equal((await login).status(), 200);
    results.push({ method: 'POST', path: '/auth/login', status: 200 });
  }

  await page.goto(origin);
  await signIn(true);
  const cookie = async (name) => (await context.cookies(origin + '/auth/refresh')).find((entry) => entry.name === name);
  assert((await cookie('refresh_token'))?.expires > Date.now() / 1000 + 86400 * 8, 'Remember Me lifetime');
  const profile = await (await probe('/auth/me', 200)).json();
  assert.equal(profile.email.toLowerCase(), qaEmail.toLowerCase());
  assert.equal(profile.is_email_verified, true);
  await page.reload();
  await page.goto(origin + '/settings');
  const workEmail = page.getByLabel('Work Email');
  await workEmail.waitFor({ timeout: 15_000 });
  assert.equal((await workEmail.inputValue()).toLowerCase(), qaEmail.toLowerCase());
  results.push({ check: 'Browser reload, protected Settings and verified QA profile', passed: true });
  await probe('/auth/refresh', 403, { method: 'POST' });
  const old = await cookie('refresh_token');
  await probe('/auth/refresh', 200, { method: 'POST', headers: { 'X-CSRF-Token': (await cookie('csrf_token')).value } });
  assert((await cookie('refresh_token'))?.value !== old.value, 'Refresh cookie rotation');
  await probe('/campaigns?limit=1', 200);
  const creators = await (await probe('/influencers?limit=1', 200)).json();
  assert(Number.isInteger(creators.total) && creators.total > 0);
  results.push({ check: 'Existing creator dataset returned', total: creators.total });
  await probe('/influencers?platform=unsupported', 422);
  await probe('/campaigns?limit=0', 422);
  await probe('/auth/logout', 200, { method: 'POST', headers: { 'X-CSRF-Token': (await cookie('csrf_token')).value } });
  await probe('/auth/me', 401);
  await page.goto(origin);
  console.log('Session checks passed. Now submit one wrong password in Chrome, then sign in with the correct password.');
  const invalid = await page.waitForResponse((r) => r.url() === origin + '/auth/login' && r.request().method() === 'POST' && !r.ok(), { timeout: 180_000 });
  assert.equal(invalid.status(), 401, 'Incorrect password');
  results.push({ method: 'POST', path: '/auth/login', status: 401 });
  await signIn(false);
  await probe('/auth/me', 200);
  console.log('CP-10A QA session acceptance passed.');
} catch (error) {
  results.push({ failure: error.name });
  console.error('CP-10A browser acceptance stopped:', error.name);
  process.exitCode = 1;
} finally {
  await browser.close();
  if (evidence) {
    await mkdir(evidence, { recursive: true });
    await writeFile(join(evidence, 'session.json'), JSON.stringify(results, null, 2) + '\n');
  }
}
