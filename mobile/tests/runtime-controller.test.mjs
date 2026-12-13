import test from 'node:test';
import assert from 'node:assert/strict';
import { createRuntimeController } from '../src/runtime-controller.js';

class WorkerDouble {
  constructor({ automatic = true } = {}) { this.sent = []; this.stopped = false; this.automatic = automatic; }
  postMessage(message) {
    if (this.throwNext) { this.throwNext = false; throw new DOMException('cannot clone request', 'DataCloneError'); }
    this.sent.push(message);
    if (this.automatic && ['init', 'catalog'].includes(message.action)) {
      queueMicrotask(() => this.onmessage?.({ data: { id: message.id, ok: true, result: { modules: [{ id: 'test' }] } } }));
    }
  }
  terminate() { this.stopped = true; }
  reply(message, result) { this.onmessage?.({ data: { id: message.id, ok: true, result } }); }
}
function fixture(options = {}) {
  const workers = [], failures = [], progress = [];
  const controller = createRuntimeController({
    createWorker: () => { const worker = new WorkerDouble(options); workers.push(worker); return worker; },
    onFailure: error => failures.push(error.message), onProgress: message => progress.push(message),
  });
  return { controller, workers, failures, progress };
}

test('Worker constructor failure is reported and a later start succeeds', async () => {
  let attempts = 0; const failures = [];
  const controller = createRuntimeController({ createWorker: () => {
    if (!attempts++) throw new DOMException('Worker is blocked', 'SecurityError');
    return new WorkerDouble();
  }, onFailure: error => failures.push(error.message) });
  await assert.rejects(controller.start(), /Worker is blocked/);
  assert.deepEqual(failures, ['Worker is blocked']);
  await assert.rejects(controller.call('calculate'), /尚未启动/);
  assert.deepEqual(await controller.start(), { modules: [{ id: 'test' }] });
  controller.stop();
});

test('a fatal error rejects all work and stale events cannot affect the replacement', async () => {
  const f = fixture(); await f.controller.start();
  const old = f.workers[0], lateMessage = old.onmessage, lateError = old.onerror;
  const first = assert.rejects(f.controller.call('calculate'), /renderer worker stopped/);
  const second = assert.rejects(f.controller.call('files.list'), /renderer worker stopped/);
  let prevented = false;
  old.onerror({ message: 'renderer worker stopped', preventDefault() { prevented = true; } });
  await Promise.all([first, second]);
  assert.equal(prevented, true); assert.equal(old.stopped, true);
  assert.deepEqual(f.failures, ['renderer worker stopped']);
  await f.controller.start();
  const replacement = f.workers[1];
  let settled = false;
  const pending = f.controller.call('calculate').then(result => { settled = true; return result; });
  const request = replacement.sent.at(-1);
  lateMessage({ data: { id: request.id, ok: true, result: 'stale result' } });
  lateMessage({ data: { type: 'progress', message: 'stale progress' } });
  lateError({ message: 'late failure' });
  await Promise.resolve();
  assert.equal(settled, false); assert.deepEqual(f.progress, []);
  assert.deepEqual(f.failures, ['renderer worker stopped']);
  replacement.reply(request, 'fresh result');
  assert.equal((await pending).result, 'fresh result');
  f.controller.stop();
});

test('overlapping starts reject the old startup without failing the current one', async () => {
  const f = fixture({ automatic: false });
  const oldStart = assert.rejects(f.controller.start(), /重新启动/);
  const old = f.workers[0], lateMessage = old.onmessage;
  const newStart = f.controller.start();
  const current = f.workers[1];
  lateMessage({ data: { id: current.sent[0].id, ok: true, result: {} } });
  assert.equal(current.sent.length, 1);
  current.reply(current.sent[0], {});
  await Promise.resolve();
  current.reply(current.sent.at(-1), { modules: [] });
  assert.deepEqual(await newStart, { modules: [] }); await oldStart;
  assert.deepEqual(f.failures, []); assert.equal(old.stopped, true);
  f.controller.stop();
});

test('model errors and uncloneable requests do not kill a healthy worker', async () => {
  const f = fixture(); await f.controller.start(); const worker = f.workers[0];
  worker.throwNext = true;
  await assert.rejects(f.controller.call('calculate', { bad: () => {} }), /cannot clone/);
  const invalid = assert.rejects(f.controller.call('calculate'), error => error.detail.error.type === 'ModelDomainError');
  worker.onmessage({ data: { id: worker.sent.at(-1).id, ok: false, error: { type: 'ModelDomainError', message: 'outside CCM' } } });
  await invalid;
  const valid = f.controller.call('calculate'); worker.reply(worker.sent.at(-1), 42);
  assert.equal((await valid).result, 42); assert.equal(worker.stopped, false); assert.deepEqual(f.failures, []);
  f.controller.stop();
});

test('message deserialization failures expose recovery; explicit stop only cancels', async () => {
  const f = fixture(); await f.controller.start();
  const error = assert.rejects(f.controller.call('files.read'), /无法读取/);
  f.workers[0].onmessageerror(); await error;
  assert.equal(f.failures.length, 1);
  await f.controller.start();
  const cancelled = assert.rejects(f.controller.call('calculate'), /用户停止/);
  f.controller.stop('用户停止'); await cancelled;
  assert.equal(f.failures.length, 1);
});

for (const stage of ['init', 'catalog']) {
  test(`a fatal error during ${stage} startup rejects once and can retry`, async () => {
    const f = fixture({ automatic: false });
    const starting = assert.rejects(f.controller.start(), /startup worker stopped/);
    const worker = f.workers[0];
    if (stage === 'catalog') { worker.reply(worker.sent[0], {}); await Promise.resolve(); }
    assert.equal(worker.sent.at(-1).action, stage);
    worker.onerror({ message: 'startup worker stopped' });
    await starting;
    assert.deepEqual(f.failures, ['startup worker stopped']);
    assert.equal(worker.stopped, true);
    const retry = f.controller.start();
    const next = f.workers[1];
    next.reply(next.sent[0], {}); await Promise.resolve();
    next.reply(next.sent.at(-1), { modules: [] });
    assert.deepEqual(await retry, { modules: [] });
    f.controller.stop();
  });
}
