/* Regression cases added to the real browser UI suite after its initial flow. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

module.exports = async function editingCases(page, checks) {
  const { schematicImageSource } = await import(pathToFileURL(path.resolve(__dirname, '../src/schematic.js')).href);
  const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('power-design-mobile-projects-v1') || '[]'));
  async function openTool(id) {
    await page.locator('[data-view="tools"]').click();
    await page.locator(`[data-module="${id}"]`).click();
  }
  async function save(name) {
    await page.locator('#save-project').click();
    await page.locator('#project-name').fill(name);
    await page.locator('#confirm-save').click();
    await page.locator('#save-dialog').waitFor({ state: 'hidden' });
  }
  async function run() {
    await page.locator('#run-calculation').click();
    await page.waitForFunction(() => document.querySelector('#run-progress').textContent.includes('本机计算完成'));
  }
  async function reopen(name) {
    await page.locator('[data-view="projects"]').click();
    await page.locator('.project-card').filter({ hasText: name }).getByRole('button', { name: '打开', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('#run-progress').textContent.includes('本机计算完成'));
  }

  await page.locator('[data-view="tools"]').click();
  await page.locator('#licenses > summary').click();
  await page.waitForFunction(() => document.querySelector('#license-select').options.length > 1);
  await page.locator('#license-search').fill('GPL');
  const license = await page.locator('#license-select option').nth(1).getAttribute('value');
  await page.locator('#license-select').selectOption(license);
  await page.waitForFunction(() => document.querySelector('#license-text').textContent.includes('GNU GENERAL PUBLIC LICENSE'));
  checks.push('bundled GPL license text readable without external navigation');

  const hostileSvg = '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(1)</script><foreignObject><div>HTML</div></foreignObject><image href="https://example.invalid/pixel"/><path d="M0 0L10 10" stroke="red" onclick="alert(1)"/><text x="2" y="12">Q1 中文</text></svg>';
  const safeSource = await page.evaluate(schematicImageSource, hostileSvg);
  const safeSvg = Buffer.from(safeSource.split(',')[1], 'base64').toString('utf8');
  assert(!/script|foreignObject|onload|onclick|href=|example\.invalid/.test(safeSvg));
  assert(safeSvg.includes('Q1 中文'));
  checks.push('schematic sanitizer removes executable HTML and external resources');

  // A runtime modulation mode is not the PSD CCM/DCM mode selector.
  await openTool('engineering-runtime');
  await page.locator('#example-select').selectOption('engineering.runtime.fm');
  assert.equal(await page.locator('input[data-key="mode"]').inputValue(), 'linear_fm');
  assert.equal(await page.locator('#topology-select').count(), 0);
  await run();
  assert.equal(JSON.parse(await page.locator('#request-json').inputValue()).config.mode, 'linear_fm');
  await save('UI 调频模式回归');
  checks.push('non-PSD linear_fm preserved in form and calculation');

  const before = await saved();
  // The global CLI picker may change tool ownership from the card that opened it.
  await openTool('powerstage');
  await page.locator('#cli-tab').click();
  await page.locator('#cli-command').selectOption('power-control-tools');
  await page.locator('#cli-args').fill('s2z --kind pi --fs 40000 --kp 1 --ti 0.01');
  await save('UI 跨模块 CLI 回归');
  let projects = await saved();
  const cliProject = projects.find((project) => project.name === 'UI 跨模块 CLI 回归');
  assert.equal(cliProject.module, 'control');
  assert.equal(cliProject.request.command, 'power-control-tools');
  before.forEach((project) => assert(projects.some((item) => item.id === project.id), 'Existing project was overwritten'));
  await reopen('UI 跨模块 CLI 回归');
  assert((await page.locator('#workspace-title').textContent()).includes('数字控制'));
  checks.push('cross-module CLI saved and reopened under correct tool');

  await openTool('powerstage');
  await page.locator('#json-tab').click();
  const request = { action: 'toolbox.calculate', tool: 'G04', inputs: { start_voltage_v: 400, end_voltage_v: 300, input_power_w: 100, hold_time_s: .02 } };
  await page.locator('#request-json').fill(JSON.stringify(request));
  await save('UI 跨模块 JSON 回归');
  projects = await saved();
  const jsonProject = projects.find((project) => project.name === 'UI 跨模块 JSON 回归');
  assert.equal(jsonProject.module, 'toolbox');
  assert.deepEqual(jsonProject.request, request);
  await page.reload();
  await page.locator('#runtime-status.ready').waitFor();
  await reopen('UI 跨模块 JSON 回归');
  assert.equal(await page.locator('#workspace-title').textContent(), '工程计算器');
  assert.equal(JSON.parse(await page.locator('#request-json').inputValue()).tool, 'G04');
  await reopen('UI 调频模式回归');
  assert.equal(await page.locator('input[data-key="mode"]').inputValue(), 'linear_fm');
  checks.push('cross-module JSON reload/reopen and modulation project preserved');

  // Native desktop JSON float/int distinctions must survive browser import,
  // storage, reopen and result export without bypassing suggestion validation.
  async function importDesktop(source, name) {
    await page.locator('[data-view="projects"]').click();
    await page.locator('#project-file').setInputFiles({ name: `${name}.json`, mimeType: 'application/json', buffer: fs.readFileSync(path.resolve(__dirname, '../../examples/power_stage_design', source)) });
    await page.locator('.project-card').filter({ hasText: name }).waitFor();
    await reopen(name);
  }
  await importDesktop('buck-loop.json', 'UI 桌面浮点类型 T01');
  await page.locator('.schematic-card > summary').click();
  await page.waitForFunction(() => document.querySelector('.schematic-image')?.naturalWidth > 0);
  assert((await page.locator('.schematic-image').getAttribute('src')).startsWith('data:image/svg+xml;base64,'));
  checks.push('core schematic displays as a self-contained inert SVG image');
  await page.locator('#export-result').click();
  const buckExport = JSON.parse(await page.evaluate(() => exportCaptures.at(-1)));
  assert.equal(buckExport.result.summary.design_id, '3999e680cbe7f7dc5c19');
  assert.equal(await page.locator('#form-editor').getByText('_mobile_numeric_types', { exact: false }).count(), 0);
  checks.push('desktop T01 exported identity preserved across JSON transport');

  await importDesktop('half-bridge-dcm-suggestion.json', 'UI 桌面建议记录 T15');
  let suggestionRequest = JSON.parse(await page.locator('#request-json').inputValue());
  assert.equal(suggestionRequest.project.parameter_suggestion.source_design_id, '755f7b09ccb3179d7d2d');
  assert.equal(suggestionRequest.project.parameter_suggestion.result_design_id, 'e94f227a6f4ecdd9c3b1');
  assert(suggestionRequest.project._mobile_numeric_types || suggestionRequest._mobile_numeric_types);
  await save('UI 桌面建议记录 T15');
  await page.reload();
  await page.locator('#runtime-status.ready').waitFor();
  await reopen('UI 桌面建议记录 T15');
  await page.locator('#export-result').click();
  const suggestionExport = JSON.parse(await page.evaluate(() => exportCaptures.at(-1)));
  assert.equal(suggestionExport.result.summary.design_id, 'e94f227a6f4ecdd9c3b1');
  assert.equal(suggestionExport.request.project.parameter_suggestion.source_design_id, '755f7b09ccb3179d7d2d');
  assert.equal(await page.locator('#form-editor').getByText('_mobile_numeric_types', { exact: false }).count(), 0);
  checks.push('desktop suggestion project import/save/reload preserves typed identity and provenance');
};
