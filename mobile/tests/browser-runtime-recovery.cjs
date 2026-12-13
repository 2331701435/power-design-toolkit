/* Exercise the real UI entry with a controllable Worker double.
 * This proves browser recovery behavior, not WASM numerical or native Android qualification.
 */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  let server;
  let origin = process.env.MOBILE_TEST_URL;
  if (!origin) {
    const { createServer } = await import('vite');
    server = await createServer({ root: path.resolve(__dirname, '..'), logLevel: 'error', server: { host: '127.0.0.1', port: 0 } });
    await server.listen();
    origin = server.resolvedUrls.local[0];
  }
  let browser;
  try {
    browser = await chromium.launch({ headless: true, executablePath: process.env.MOBILE_BROWSER_BIN, args: ['--no-sandbox'] });
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
    await context.route('**/*', route => new URL(route.request().url()).origin === new URL(origin).origin ? route.continue() : route.abort());
    await context.addInitScript(() => {
      const key = 'power-design-mobile-projects-v1';
      const request = { action: 'powerstage.calculate', inputs: { topology: 'T01', vin_v: 12, vout_v: 5, iout_a: 3, fsw_hz: 100000, inductance_h: .000047 } };
      localStorage.setItem(key, JSON.stringify([{ schema: 'power-design-toolkit/mobile-project', schema_version: 1, id: 'saved-project', name: '保留项目', module: 'powerstage', saved_at: '2026-12-13T00:00:00.000Z', request }]));
      const catalog = { modules: [{ id: 'powerstage', title: '功率级', description: 'Worker 生命周期测试入口', actions: ['powerstage.calculate', 'cli'], cli: { command: 'power-stage-design' }, examples: [{ id: 'test-buck', title: '公开输入测试', request }] }] };
      window.workerTest = { constructorFailures: 1, hold: false, workers: [], lateMessage: null, lateError: null, storage: localStorage.getItem(key) };
      window.Worker = class {
        constructor() {
          if (workerTest.constructorFailures > 0) { workerTest.constructorFailures--; throw new DOMException('fixture constructor blocked', 'SecurityError'); }
          this.requests = []; this.terminated = false; workerTest.workers.push(this);
        }
        postMessage(message) {
          this.requests.push(message);
          if (workerTest.hold && !['init', 'catalog'].includes(message.action)) return;
          queueMicrotask(() => this.complete(message));
        }
        complete(message) {
          if (this.terminated) return;
          const result = message.action === 'catalog' ? catalog : message.action === 'init' ? { offline: true } : { summary: { topology_id: 'T01', mode: 'CCM', duty: 5 / 12, metrics: { output_power_w: 15 } } };
          this.onmessage?.({ data: { id: message.id, ok: true, result, warnings: [], files: [] } });
        }
        terminate() { this.terminated = true; }
      };
      window.failWorker = () => {
        const worker = workerTest.workers.at(-1);
        workerTest.lateMessage = worker.onmessage; workerTest.lateError = worker.onerror;
        worker.onerror({ message: 'fixture runtime stopped', preventDefault() {} });
      };
    });
    const page = await context.newPage(), pageErrors = [], checks = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    page.setDefaultTimeout(10000);
    const ready = () => page.locator('#runtime-status.ready').waitFor();
    const retry = async () => { await page.locator('#retry-runtime').click(); await ready(); };
    const run = async () => { await page.locator('#run-calculation').click(); await page.waitForFunction(() => document.querySelector('#run-progress').textContent.includes('本机计算完成')); };
    const unchangedStorage = async () => assert.equal(await page.evaluate(() => localStorage.getItem('power-design-mobile-projects-v1')), await page.evaluate(() => workerTest.storage));

    await page.goto(origin);
    await page.locator('#runtime-status.failed').waitFor();
    assert.equal(await page.locator('#boot-panel').isVisible(), true);
    assert.equal(await page.locator('#boot-panel .spinner').isHidden(), true);
    assert.match(await page.locator('#boot-message').textContent(), /constructor blocked/);
    await unchangedStorage(); checks.push('constructor failure shows retry and preserves projects');

    await retry();
    await page.locator('[data-module="powerstage"]').click();
    await page.locator('#json-tab').click();
    const edited = JSON.parse(await page.locator('#request-json').inputValue()); edited.inputs.iout_a = 4;
    await page.locator('#request-json').fill(JSON.stringify(edited, null, 2));
    await page.evaluate(() => { workerTest.hold = true; });
    await page.locator('#run-calculation').click();
    await page.locator('#cancel-calculation').waitFor({ state: 'visible' });
    const draft = await page.locator('#request-json').inputValue();
    await page.evaluate(() => failWorker());
    await page.locator('#runtime-status.failed').waitFor();
    assert.equal(await page.locator('#boot-panel').isVisible(), true);
    assert.equal(await page.locator('#workspace-view').isVisible(), true);
    assert.equal(await page.locator('#cancel-calculation').isHidden(), true);
    assert.equal(await page.locator('#run-calculation').isEnabled(), true);
    assert.equal(await page.locator('#request-json').inputValue(), draft);
    await unchangedStorage(); checks.push('ready worker failure clears busy and exposes recovery in workspace');

    await retry();
    assert.equal(await page.locator('#request-json').inputValue(), draft);
    await page.locator('#run-calculation').click();
    await page.evaluate(() => {
      const worker = workerTest.workers.at(-1), current = worker.requests.at(-1);
      workerTest.lateMessage({ data: { id: current.id, ok: true, result: { summary: { topology_id: 'STALE' } } } });
      workerTest.lateMessage({ data: { type: 'progress', message: 'STALE PROGRESS' } });
      workerTest.lateError({ message: 'STALE ERROR' });
    });
    assert.equal(await page.locator('#runtime-status.ready').isVisible(), true);
    assert.equal(await page.locator('#cancel-calculation').isVisible(), true);
    assert.doesNotMatch(await page.locator('#run-progress').textContent(), /STALE/);
    await page.evaluate(() => { const w = workerTest.workers.at(-1); w.complete(w.requests.at(-1)); });
    await page.waitForFunction(() => document.querySelector('#run-progress').textContent.includes('本机计算完成'));
    assert.doesNotMatch(await page.locator('#result-content').textContent(), /STALE/);
    checks.push('old events cannot corrupt replacement; same edited request calculates after retry');

    await page.locator('#cli-tab').click();
    const cliDraft = "--draft 'unfinished input";
    await page.locator('#cli-args').fill(cliDraft);
    await page.evaluate(() => failWorker()); await retry();
    assert.equal(await page.locator('#cli-args').inputValue(), cliDraft);
    await unchangedStorage(); checks.push('retry preserves unparsed CLI draft');

    await page.locator('#cli-args').fill('--help');
    await page.locator('#run-calculation').click();
    await page.locator('#cancel-calculation').click();
    await ready();
    assert.equal(await page.locator('#cancel-calculation').isHidden(), true);
    assert.equal(await page.locator('#cli-args').inputValue(), '--help');
    await page.evaluate(() => { workerTest.hold = false; }); await run();
    await unchangedStorage(); checks.push('existing stop/restart flow remains usable');
    assert.deepEqual(pageErrors, []);
    console.log(JSON.stringify({ status: 'passed', evidence: 'Real app UI with Worker fault double; not WASM or native Android qualification', checks, pageErrors }, null, 2));
  } finally {
    await browser?.close(); await server?.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
