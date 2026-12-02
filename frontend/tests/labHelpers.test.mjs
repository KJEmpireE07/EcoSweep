import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

import {
  DEFAULT_EVAL_PARAMS,
  DEFAULT_TRAINING_PARAMS,
  buildInterruptedJobsNotice,
  computeCumulativeRates,
  formatMetricValue,
  formatStoredTrainingConfig,
  formatTrainingStatusLabel,
  getPolicyGovernanceState,
  resolveRecoveredTrainingForm,
  validateEvalParams,
  validateTrainingParams,
} from '../src/utils/labHelpers.js';
import {
  apiRequest,
  approvePolicy,
  cancelTrainingJob,
  fetchPolicyLatestEvaluationReport,
  rejectPolicy,
  startEvaluation,
  startTraining,
} from '../src/api/client.js';

test('validateTrainingParams accepts backend defaults and enforces cross-field constraints', () => {
  const ok = validateTrainingParams(DEFAULT_TRAINING_PARAMS);
  assert.equal(ok.valid, true);
  assert.equal(ok.errors.length, 0);

  const badEps = validateTrainingParams({
    ...DEFAULT_TRAINING_PARAMS,
    initial_epsilon: 0.2,
    min_epsilon: 0.5,
    decay_episodes: 9000,
  });
  assert.equal(badEps.valid, false);
  assert.ok(badEps.errors.some((e) => e.includes('Min epsilon')));
  assert.ok(badEps.errors.some((e) => e.includes('Decay episodes')));
});

test('validateEvalParams enforces backend episode and seed bounds', () => {
  assert.equal(validateEvalParams(DEFAULT_EVAL_PARAMS).valid, true);
  assert.equal(validateEvalParams({ episodes: 0, seed_start: 10000 }).valid, false);
  assert.equal(validateEvalParams({ episodes: 2001, seed_start: 10000 }).valid, false);
});

test('formatTrainingStatusLabel distinguishes CANCEL_REQUESTED from CANCELLED', () => {
  assert.equal(formatTrainingStatusLabel('CANCEL_REQUESTED'), 'Cancellation Requested');
  assert.equal(formatTrainingStatusLabel('CANCELLED'), 'Cancelled');
  assert.notEqual(
    formatTrainingStatusLabel('CANCEL_REQUESTED'),
    formatTrainingStatusLabel('CANCELLED')
  );
});

test('computeCumulativeRates returns null at 0 episodes and exact ratios afterwards', () => {
  const zero = computeCumulativeRates({ current_episode: 0, completed_episodes_count: 0, battery_depleted_count: 0 });
  assert.equal(zero.cumulativeCompletionRate, null);
  assert.equal(zero.cumulativeDepletionRate, null);

  const mid = computeCumulativeRates({ current_episode: 100, completed_episodes_count: 75, battery_depleted_count: 10 });
  assert.equal(mid.cumulativeCompletionRate, 0.75);
  assert.equal(mid.cumulativeDepletionRate, 0.1);
});

test('getPolicyGovernanceState enforces staleness, evaluation, and approval rules', () => {
  const stale = getPolicyGovernanceState({
    policy_id: 'p1',
    status: 'TRAINED',
    is_stale: true,
    evaluation_status: 'completed',
    criteria_passed: true,
  });
  assert.equal(stale.effectiveStatus, 'STALE');
  assert.equal(stale.canEvaluate, false);
  assert.equal(stale.canApprove, false);

  const ready = getPolicyGovernanceState({
    policy_id: 'p2',
    status: 'TRAINED',
    is_stale: false,
    evaluation_status: 'completed',
    criteria_passed: true,
  });
  assert.equal(ready.canEvaluate, true);
  assert.equal(ready.canApprove, true);
  assert.equal(ready.canReject, true);

  const approved = getPolicyGovernanceState({
    policy_id: 'pol_20261129_212634_9bf97bdd_1cfe',
    status: 'APPROVED',
    is_stale: false,
    evaluation_status: 'completed',
    criteria_passed: true,
  });
  assert.equal(approved.canEvaluate, false);
  assert.equal(approved.canApprove, false);
});

test('formatMetricValue never fabricates missing values', () => {
  assert.equal(formatMetricValue(null, 'pct'), 'N/A');
  assert.equal(formatMetricValue(undefined, 'num2'), 'N/A');
  assert.equal(formatMetricValue(0.83, 'pct'), '83.0%');
  assert.equal(formatMetricValue(0.12, 'delta_pct'), '+12.0%');
});

test('Phase 2-A client wrappers call expected RL endpoints', async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, method: init?.method || 'GET', body: init?.body });
    return {
      ok: true,
      status: 200,
      json: async () => ({ ok: true }),
    };
  };
  try {
    await startTraining(DEFAULT_TRAINING_PARAMS);
    await cancelTrainingJob('job_1');
    await startEvaluation('pol_1', 50, 20000);
    await fetchPolicyLatestEvaluationReport('pol_1');
    await approvePolicy('pol_1');
    await rejectPolicy('pol_1', 'low completion');

    assert.equal(calls.length, 6);
    assert.ok(calls[0].url.endsWith('/rl/train') && calls[0].method === 'POST');
    assert.ok(calls[1].url.endsWith('/rl/train/job_1/cancel') && calls[1].method === 'POST');
    assert.ok(calls[2].url.endsWith('/rl/evaluate') && calls[2].method === 'POST');
    assert.ok(calls[3].url.endsWith('/rl/policies/pol_1/evaluations/latest/report'));
    assert.ok(calls[4].url.endsWith('/rl/policies/pol_1/approve') && calls[4].method === 'POST');
    assert.ok(calls[5].url.endsWith('/rl/policies/pol_1/reject') && calls[5].method === 'POST');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('validateTrainingParams supports arbitrary alpha decimals and enforces (0, 1] bounds', () => {
  for (const alpha of [0.1, 0.15, 0.005, 1.0]) {
    assert.equal(validateTrainingParams({ ...DEFAULT_TRAINING_PARAMS, alpha }).valid, true);
  }
  for (const alpha of [0, -0.05, 1.01, NaN]) {
    assert.equal(validateTrainingParams({ ...DEFAULT_TRAINING_PARAMS, alpha }).valid, false);
  }
});

test('formatStoredTrainingConfig displays exact metadata and never substitutes defaults', () => {
  assert.deepEqual(formatStoredTrainingConfig(null), { available: false, items: [] });
  assert.deepEqual(formatStoredTrainingConfig({}), { available: false, items: [] });

  const full = formatStoredTrainingConfig({
    episodes: 8000,
    alpha: 0.1501,
    gamma: 0.98,
    initial_epsilon: 0.1,
    min_epsilon: 0.05,
    decay_episodes: 6400,
    seed: 42,
  });
  assert.equal(full.available, true);
  assert.deepEqual(full.items, [
    { label: 'Episodes', value: '8000' },
    { label: 'Alpha (α)', value: '0.1501' },
    { label: 'Gamma (γ)', value: '0.98' },
    { label: 'Epsilon (ε)', value: '0.1 → 0.05' },
    { label: 'Decay Episodes', value: '6400' },
    { label: 'Seed', value: '42' },
  ]);

  const partial = formatStoredTrainingConfig({ alpha: 0.25 });
  assert.equal(partial.available, true);
  assert.equal(partial.items[0].value, 'N/A'); // episodes not substituted with 8000
  assert.equal(partial.items[1].value, '0.25');
  assert.equal(partial.items[3].value, 'N/A'); // epsilon not substituted with 1.0 -> 0.05
});

test('resolveRecoveredTrainingForm hydrates only for active jobs and preserves defaults for completed jobs', () => {
  const active = resolveRecoveredTrainingForm(
    {
      status: 'RUNNING',
      training_config: { episodes: 5000, alpha: 0.15, initial_epsilon: 0.5 },
    },
    DEFAULT_TRAINING_PARAMS
  );
  assert.equal(active.episodes, 5000);
  assert.equal(active.alpha, 0.15);
  assert.equal(active.initial_epsilon, 0.5);

  const completed = resolveRecoveredTrainingForm(
    {
      status: 'COMPLETED',
      training_config: { episodes: 5000, alpha: 0.15, initial_epsilon: 0.5 },
    },
    DEFAULT_TRAINING_PARAMS
  );
  assert.deepEqual(completed, DEFAULT_TRAINING_PARAMS);
});

test('getPolicyGovernanceState and buildInterruptedJobsNotice handle interrupted_by_restart honestly', () => {
  const intrTrain = getPolicyGovernanceState({
    policy_id: 'p_t',
    status: 'FAILED',
    training_status: 'interrupted_by_restart',
    is_stale: false,
  });
  assert.equal(intrTrain.canApprove, false);
  assert.match(intrTrain.ineligibilityReason, /interrupted before completion/i);

  const intrEval = getPolicyGovernanceState({
    policy_id: 'p_e',
    status: 'TRAINED',
    evaluation_status: 'interrupted_by_restart',
    is_stale: false,
  });
  assert.equal(intrEval.canEvaluate, true);
  assert.equal(intrEval.canApprove, false);
  assert.match(intrEval.ineligibilityReason, /re-evaluated/i);

  const notice = buildInterruptedJobsNotice(
    { interrupted_policies: [{ policy_id: 'p_t' }] },
    { interrupted_policies: [{ policy_id: 'p_e' }] }
  );
  assert.match(notice, /p_t/);
  assert.match(notice, /p_e/);
  assert.equal(buildInterruptedJobsNotice({ interrupted_policies: [] }, { interrupted_policies: [] }), null);
});

test('Lab alert CSS retains safe long-token wrapping rules (D-10 regression)', () => {
  const cssPath = path.resolve(import.meta.dirname, '../src/style.css');
  const css = fs.readFileSync(cssPath, 'utf-8');
  const inlineAlertMatch = css.match(/\.lab-inline-alert\s*\{[^}]*\}/);
  assert.ok(inlineAlertMatch, 'Expected .lab-inline-alert CSS rule');
  assert.match(inlineAlertMatch[0], /overflow-wrap:\s*anywhere/);
  assert.match(inlineAlertMatch[0], /min-width:\s*0/);

  const errorBannerSpanMatch = css.match(/\.error-banner span\s*\{[^}]*\}/);
  assert.ok(errorBannerSpanMatch, 'Expected .error-banner span CSS rule');
  assert.match(errorBannerSpanMatch[0], /overflow-wrap:\s*anywhere/);
  assert.match(errorBannerSpanMatch[0], /min-width:\s*0/);
});
