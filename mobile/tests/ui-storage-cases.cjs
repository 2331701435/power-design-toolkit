/* Real UI storage regressions. All injected data belongs to this isolated test. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const KEY = 'power-design-mobile-projects-v1';
const RECOVERY_PREFIX = `${KEY}-recovery:`;

module.exports = async function storageCases(page, checks) {
  const original = await page.evaluate(() => ({
    local: Object.entries(localStorage),
    session: Object.entries(sessionStorage),
  }));
  const originalProjects = JSON.parse(original.local.find(([key]) => key === KEY)?.[1] || '[]');
  const validProject = originalProjects.find((project) => project.schema_version === 1 && project.request?.action);
  assert(validProject, 'The earlier UI save/reopen flow must provide a valid project fixture');
  const validRaw = JSON.stringify([validProject]);
  const desktopProject = fs.readFileSync(path.resolve(__dirname, '../../examples/power_stage_design/buck-loop.json'));

  async function raw() { return page.evaluate((key) => localStorage.getItem(key), KEY); }
  async function setRaw(value) {
    await page.evaluate(({key, value}) => localStorage.setItem(key, value), {key: KEY, value});
  }
  async function clearToast() {
    await page.evaluate(() => { document.querySelector('#toast').textContent = ''; });
  }
  async function waitToast(text) {
    await page.waitForFunction((expected) => document.querySelector('#toast').textContent.includes(expected), text, {timeout: 10000});
  }
  async function showProjects() {
    // A real route transition rerenders storage; clicking the active hash alone does not.
    await page.locator('[data-view="tools"]').click();
    await page.locator('#tools-view').waitFor({state: 'visible'});
    await page.locator('[data-view="projects"]').click();
    await page.locator('#projects-view').waitFor({state: 'visible'});
  }
  async function openWorkspace() {
    await page.locator('[data-view="tools"]').click();
    await page.locator('[data-module="powerstage"]').click();
    await page.locator('#workspace-view').waitFor({state: 'visible'});
    await page.locator('#example-select').selectOption('psd-synchronous-buck-synthetic');
    assert.equal(await page.locator('#example-select').inputValue(), 'psd-synchronous-buck-synthetic');
  }
  async function importFile(name, buffer) {
    await clearToast();
    await page.locator('#project-file').setInputFiles({name, mimeType: 'application/json', buffer});
  }
  async function captureExport(button) {
    const count = await page.evaluate(() => window.exportCaptures.length);
    await button.click();
    await page.waitForFunction((previous) => window.exportCaptures.length === previous + 1, count, {timeout: 10000});
    // This verifies the actual Blob payload, not OS download/file delivery.
    return page.evaluate(() => window.exportCaptures.at(-1));
  }
  async function confirmClick(button, accept) {
    const dialogPromise = page.waitForEvent('dialog', {timeout: 10000});
    const click = button.click();
    const dialog = await dialogPromise;
    assert.equal(dialog.type(), 'confirm');
    if (accept) await dialog.accept(); else await dialog.dismiss();
    await click;
  }
  async function backupEntries() {
    return page.evaluate((prefix) => Object.entries(localStorage).filter(([key]) => key.startsWith(prefix)), RECOVERY_PREFIX);
  }
  async function restoreQuotaStub() {
    await page.evaluate(() => {
      if (window.__pdtStorageTestSetItem) {
        Storage.prototype.setItem = window.__pdtStorageTestSetItem;
        delete window.__pdtStorageTestSetItem;
      }
    });
  }

  try {
    // Preserve unrelated preferences while isolating recovery records for this test.
    await page.evaluate((prefix) => {
      for (const key of Object.keys(localStorage)) if (key.startsWith(prefix)) localStorage.removeItem(key);
    }, RECOVERY_PREFIX);

    const damagedCases = [
      ['malformed JSON', '{broken 中文'],
      ['non-array future envelope', JSON.stringify({schema_version: 2, projects: [validProject]})],
      ['malformed list record', '[null]'],
    ];
    for (const [name, damagedRaw] of damagedCases) {
      await setRaw(damagedRaw);
      await showProjects();
      await page.locator('.storage-error[role="alert"]').waitFor({state: 'visible'});
      if (name === 'malformed JSON') {
        const size = await page.evaluate(() => ({viewport: innerWidth, body: document.documentElement.scrollWidth}));
        assert(size.body <= size.viewport + 1, `Recovery layout overflows: ${JSON.stringify(size)}`);
        await page.screenshot({path: path.resolve(__dirname, '../../../mobile-evidence/storage-recovery-360.png')});
      }
      assert.equal(await page.locator('#project-list .empty-state').count(), 0, 'Unreadable storage must not look empty');
      assert.equal(await page.locator('#project-list').getByRole('button', {name: '删除', exact: true}).count(), 0);
      assert.equal(await captureExport(page.getByRole('button', {name: '导出原始项目数据', exact: true})), damagedRaw);

      await importFile('UI-storage-import-must-not-overwrite.json', desktopProject);
      await waitToast('原始数据已保留');
      assert.equal(await raw(), damagedRaw, `${name}: import overwrote unreadable data`);

      await openWorkspace();
      await clearToast();
      await page.locator('#save-project').click();
      await waitToast('原始数据已保留');
      assert(await page.locator('#save-dialog').isHidden());
      assert.equal(await raw(), damagedRaw, `${name}: save overwrote unreadable data`);
      checks.push(`UI storage ${name}: raw export and save/import refusal preserve bytes`);
    }

    // The card is intentionally stale: the list changes after rendering but before delete.
    await setRaw(validRaw);
    await showProjects();
    const deleteButton = page.locator('.project-card').filter({hasText: validProject.name})
      .getByRole('button', {name: '删除', exact: true});
    await deleteButton.waitFor({state: 'visible'});
    const changedRaw = '{corrupted after rendering';
    await setRaw(changedRaw);
    await clearToast();
    await confirmClick(deleteButton, true);
    await waitToast('原始数据已保留');
    assert.equal(await raw(), changedRaw);
    checks.push('UI stale project delete refuses unreadable storage without unhandled error');

    const recoveryRaw = '{原始损坏数据 retained exactly';
    await setRaw(recoveryRaw);
    await showProjects();
    const recoverButton = page.getByRole('button', {name: '备份并重建列表', exact: true});
    await confirmClick(recoverButton, false);
    assert.equal(await raw(), recoveryRaw);
    assert.deepEqual(await backupEntries(), []);
    checks.push('UI cancel recovery preserves original data and creates no backup');

    await confirmClick(recoverButton, true);
    await page.waitForFunction((key) => localStorage.getItem(key) === '[]', KEY, {timeout: 10000});
    await page.locator('.recovery-backup').waitFor({state: 'visible'});
    let backups = await backupEntries();
    assert.equal(backups.length, 1);
    assert.equal(JSON.parse(backups[0][1]).raw, recoveryRaw);
    assert.equal(await captureExport(page.getByRole('button', {name: '导出恢复备份', exact: true})), recoveryRaw);
    await page.reload();
    await page.locator('#runtime-status.ready').waitFor();
    await showProjects();
    assert.equal(await raw(), '[]');
    assert.deepEqual(await backupEntries(), backups, 'Recovery backup must survive an app reload');
    assert.equal(await captureExport(page.getByRole('button', {name: '导出恢复备份', exact: true})), recoveryRaw);
    await openWorkspace();
    await page.locator('#save-project').click();
    await page.locator('#project-name').fill('UI 恢复后保存');
    await page.locator('#confirm-save').click();
    await page.locator('#save-dialog').waitFor({state: 'hidden'});
    assert(JSON.parse(await raw()).some((item) => item.name === 'UI 恢复后保存'));
    assert.deepEqual(await backupEntries(), backups, 'Saving a new project must retain the recovery archive');
    checks.push('UI confirmed recovery retains exact backup across reload/export and permits new saves');

    await setRaw(validRaw);
    await openWorkspace();
    await page.locator('#save-project').click();
    await page.locator('#project-name').fill('UI 模拟配额失败');
    await clearToast();
    await page.evaluate((key) => {
      window.__pdtStorageTestSetItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function(name, value) {
        if (this === localStorage && name === key) throw new DOMException('Synthetic test quota', 'QuotaExceededError');
        return window.__pdtStorageTestSetItem.call(this, name, value);
      };
    }, KEY);
    try {
      await page.locator('#confirm-save').click();
      await waitToast('存储空间不足');
      assert(await page.locator('#save-dialog').isVisible());
      assert.equal(await raw(), validRaw, 'Quota failure must preserve the previous readable list');
    } finally {
      await restoreQuotaStub();
      await page.locator('#save-dialog button[value="cancel"]').click();
      await page.locator('#save-dialog').waitFor({state: 'hidden'});
    }
    checks.push('UI storage quota failure preserves existing project bytes and keeps save dialog open');

    await showProjects();
    for (const [name, document, expected] of [
      ['future-version', {...validProject, schema_version: 2, action: 'powerstage.calculate', inputs: {topology: 'T01'}}, '不支持此手机版项目版本'],
      ['unknown-schema', {...validProject, schema: 'future/new-project', action: 'catalog'}, '无法识别项目 schema'],
    ]) {
      await importFile(`UI-${name}.json`, Buffer.from(JSON.stringify(document)));
      await waitToast(expected);
      assert.equal(await raw(), validRaw, 'Recognized unsupported envelope must not fall through to a bare request');
      checks.push(`UI ${name} with top-level action is rejected without changing stored projects`);
    }
  } finally {
    await restoreQuotaStub();
    await page.evaluate((snapshot) => {
      for (const [storage, entries] of [[localStorage, snapshot.local], [sessionStorage, snapshot.session]]) {
        storage.clear();
        for (const [key, value] of entries) storage.setItem(key, value);
      }
      document.querySelector('#save-dialog')?.close();
    }, original);
    const restored = await page.evaluate(() => ({local: Object.entries(localStorage), session: Object.entries(sessionStorage)}));
    const sorted = (entries) => [...entries].sort(([a], [b]) => a.localeCompare(b));
    assert.deepEqual(sorted(restored.local), sorted(original.local), 'All original localStorage keys must be restored');
    assert.deepEqual(sorted(restored.session), sorted(original.session), 'All original sessionStorage keys must be restored');
    await showProjects();
  }
};
