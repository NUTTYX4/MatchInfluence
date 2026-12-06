import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(new URL('../frontend-ui/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const { createServer } = await import(pathToFileURL(require.resolve('vite')).href);
const origin = 'http://127.0.0.1:5190';
const server = await createServer({
  root: fileURLToPath(new URL('../frontend-ui/', import.meta.url)),
  server: { host: '127.0.0.1', port: 5190, strictPort: true },
});
let browser;
try {
  await server.listen();
  browser = await chromium.launch({ channel: 'chrome' });
  const page = await browser.newPage();
  let creates = 0;
  await page.route('**/*', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (req.resourceType() !== 'fetch') return route.continue();
    if (url.pathname === '/auth/me') {
      return route.fulfill({ json: { id: 'fixture', email: 'fixture@example.test', is_email_verified: true } });
    }
    if (url.pathname === '/campaigns/analyze') {
      return route.fulfill({ json: {
        niche: 'Travel', audience: null, budget: null, target_reach: null,
        missing_fields: ['audience', 'budget', 'target_reach', 'currency'], suggestions: {}, is_complete: false, source: 'gemini',
      } });
    }
    if (url.pathname === '/campaigns') {
      if (req.method() === 'GET') return route.fulfill({ json: { items: [], total: 0 } });
      creates++;
      return route.fulfill({ status: 422, json: { detail: 'Fixture prevents writes' } });
    }
    return route.abort();
  });
  await page.goto(origin);
  const budget = page.locator('#brief-budget');
  const reach = page.locator('#brief-reach');
  const audience = page.locator('#brief-audience');
  await budget.waitFor();
  assert.equal(await budget.inputValue(), '', 'Initial budget must be blank');
  assert.equal(await reach.inputValue(), '', 'Initial target reach must be blank');
  const prompt = page.locator('#brief-prompt');
  const extract = page.getByRole('button', { name: 'Extract Structured Fields' });
  await prompt.fill('   ');
  assert(await extract.isDisabled(), 'Whitespace cannot be analyzed');
  await prompt.fill('Promote a domestic travel experience using travel and lifestyle creators.');
  await budget.fill('5000');
  await reach.fill('150000');
  await audience.fill('Audience from an older draft');
  await extract.click();
  await page.getByText('Gemini draft: 1 of 5 fields extracted').waitFor();
  assert.equal(await audience.inputValue(), '');
  assert.equal(await budget.inputValue(), '');
  assert.equal(await reach.inputValue(), '');
  await page.getByRole('button', { name: 'Create Brief & Find Creators' }).click();
  assert.equal(creates, 0, 'Incomplete draft cannot be submitted');
  await audience.fill('Domestic travelers');
  await budget.fill('25000');
  await reach.fill('50000');
  const confirmed = page.getByRole('checkbox');
  await confirmed.check();
  await budget.fill('30000');
  assert(!(await confirmed.isChecked()), 'An edit requires fresh confirmation');
  await page.locator('#brief-currency').selectOption('INR');
  await confirmed.check();
  await Promise.all([
    page.waitForResponse((response) => new URL(response.url()).pathname === '/campaigns' && response.request().method() === 'POST'),
    page.locator('.brief-panel form').evaluate((form) => {
      form.requestSubmit();
      form.requestSubmit();
    }),
  ]);
  await page.getByText('Fixture prevents writes', { exact: true }).waitFor();
  assert.equal(creates, 1, 'Only one save is submitted');
  await page.getByRole('button', { name: 'Reset Form' }).click();
  assert.equal(await budget.inputValue(), '');
  assert.equal(await reach.inputValue(), '');
  console.log('CP-10 incomplete brief fixture passed');
} finally {
  await browser?.close();
  await server.close();
}
