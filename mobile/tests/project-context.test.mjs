import test from 'node:test';
import assert from 'node:assert/strict';
import { moduleForRequest, isPowerStageInput } from '../src/project-context.js';

const catalog = { modules: [
  { id: 'powerstage', actions: ['powerstage.calculate'], cli: { command: 'power-stage-design' } },
  { id: 'llc', actions: ['llc.analyze', 'cli'], cli: { command: 'llc-design' } },
  { id: 'control', actions: ['cli'], cli: { command: 'power-control-tools' } },
  { id: 'pfc', actions: ['ttpl.analyze', 'cli'], cli: { command: 'pfc-design' }, examples: [{ request: { action: 'cli', command: 'pfc-control-lab' } }] },
  { id: 'toolbox', actions: ['toolbox.calculate'] },
] };

test('project module follows the exact CLI command, including secondary lab commands', () => {
  assert.equal(moduleForRequest(catalog, { action: 'cli', command: 'power-control-tools' }, 'powerstage').id, 'control');
  assert.equal(moduleForRequest(catalog, { action: 'cli', command: 'pfc-control-lab' }, 'llc').id, 'pfc');
  assert.equal(moduleForRequest(catalog, { action: 'cli', command: 'unknown' }, 'powerstage'), undefined);
});

test('JSON action controls ownership, so unrelated open cards cannot mislabel saved projects', () => {
  assert.equal(moduleForRequest(catalog, { action: 'toolbox.calculate' }, 'powerstage').id, 'toolbox');
  assert.equal(moduleForRequest(catalog, { action: 'llc.analyze' }, 'powerstage').id, 'llc');
});

test('linear_fm remains a runtime mode instead of becoming a PSD CCM/DCM selector', () => {
  assert.equal(isPowerStageInput({ mode: 'linear_fm' }), false);
  assert.equal(isPowerStageInput({ topology: 'T22', mode: 'CCM' }), true);
  assert.equal(isPowerStageInput({ topology: 'full_bridge', mode: 'linear_fm' }), false);
});
