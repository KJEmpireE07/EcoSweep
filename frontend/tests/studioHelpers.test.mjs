import test from 'node:test';
import assert from 'node:assert/strict';

import {
  RESET_ENV_CONFIRM_MESSAGE,
  executeConfirmedLoadPreset,
  executeConfirmedReset,
  formatEnvironmentValidation,
  validatePresetName,
} from '../src/utils/studioHelpers.js';

test('executeConfirmedReset prevents POST /api/reset when confirmation is declined', async () => {
  let resetCalls = 0;
  let seenMessage = null;
  const out = await executeConfirmedReset({
    confirmFn: (msg) => {
      seenMessage = msg;
      return false;
    },
    resetFn: async () => {
      resetCalls += 1;
      return { ok: true };
    },
  });
  assert.equal(seenMessage, RESET_ENV_CONFIRM_MESSAGE);
  assert.equal(resetCalls, 0);
  assert.deepEqual(out, { cancelled: true, result: null });
});

test('executeConfirmedReset permits POST /api/reset when confirmation is accepted', async () => {
  let resetCalls = 0;
  const expected = { collection_points: [] };
  const out = await executeConfirmedReset({
    confirmFn: () => true,
    resetFn: async () => {
      resetCalls += 1;
      return expected;
    },
  });
  assert.equal(resetCalls, 1);
  assert.deepEqual(out, { cancelled: false, result: expected });
});

test('validatePresetName rejects empty or unsafe names and trims valid ones', () => {
  assert.equal(validatePresetName('   ').valid, false);
  assert.equal(validatePresetName('../escape').valid, false);
  assert.equal(validatePresetName('bad/name').valid, false);
  assert.equal(validatePresetName('bad\\name').valid, false);
  assert.equal(validatePresetName('a'.repeat(65)).valid, false);
  assert.equal(validatePresetName('bad@name').valid, false);

  const ok = validatePresetName('  Campus Rainy_01-A  ');
  assert.equal(ok.valid, true);
  assert.equal(ok.value, 'Campus Rainy_01-A');
  assert.equal(ok.error, null);
});

test('executeConfirmedLoadPreset prevents load when confirmation is declined and runs when accepted', async () => {
  let loadCalls = 0;
  let seenMessage = null;
  const declined = await executeConfirmedLoadPreset({
    presetName: 'Rainy Campus',
    confirmFn: (msg) => {
      seenMessage = msg;
      return false;
    },
    loadFn: async () => {
      loadCalls += 1;
      return { ok: true };
    },
  });
  assert.match(seenMessage, /Rainy Campus/);
  assert.match(seenMessage, /replaces the active campus environment/);
  assert.equal(loadCalls, 0);
  assert.deepEqual(declined, { cancelled: true, result: null });

  const accepted = await executeConfirmedLoadPreset({
    presetName: 'Rainy Campus',
    confirmFn: () => true,
    loadFn: async () => {
      loadCalls += 1;
      return { preset: { preset_id: 'rainy-campus' } };
    },
  });
  assert.equal(loadCalls, 1);
  assert.deepEqual(accepted, { cancelled: false, result: { preset: { preset_id: 'rainy-campus' } } });
});

test('formatEnvironmentValidation formats ready, warning, and not-ready reports clearly', () => {
  const ready = formatEnvironmentValidation({
    ready: true,
    summary: 'Environment is valid and ready for training and autonomous simulation.',
    errors: [],
    warnings: [],
    checks: {
      active_collection_points: 5,
      reachable_collection_points: 5,
      charging_station_reachable: true,
    },
  });
  assert.equal(ready.tone, 'ready');
  assert.equal(ready.badge, 'Ready');
  assert.equal(ready.reachabilityText, '5/5 bins reachable · Charger reachable');
  assert.deepEqual(ready.errors, []);

  const blocked = formatEnvironmentValidation({
    ready: false,
    summary: 'Environment is not ready: 1 issue(s) must be resolved before training or simulation.',
    errors: [{ code: 'unreachable_collection_point', message: 'Collection point "Admin" cannot be reached.' }],
    warnings: [{ code: 'blocked_pathways_present', message: '2 pathway(s) are marked blocked.' }],
    checks: {
      active_collection_points: 5,
      reachable_collection_points: 4,
      charging_station_reachable: true,
    },
  });
  assert.equal(blocked.tone, 'error');
  assert.equal(blocked.badge, 'Not ready');
  assert.equal(blocked.reachabilityText, '4/5 bins reachable · Charger reachable');
  assert.deepEqual(blocked.errors, ['Collection point "Admin" cannot be reached.']);
  assert.deepEqual(blocked.warnings, ['2 pathway(s) are marked blocked.']);
});
