import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildChartPolyline,
  checkRunComparability,
  extractEvaluatedPolicies,
  summarizeTrainingSeries,
} from '../src/utils/resultsHelpers.js';

test('checkRunComparability enforces matching env_fingerprint and distinct policies', () => {
  const p1 = { policy_id: 'pol_a', env_fingerprint: 'fp_1' };
  const p2 = { policy_id: 'pol_b', env_fingerprint: 'fp_1' };
  const p3 = { policy_id: 'pol_c', env_fingerprint: 'fp_2' };

  assert.equal(checkRunComparability(p1, p2).comparable, true);
  assert.equal(checkRunComparability(p1, p1).comparable, false);

  const mismatch = checkRunComparability(p1, p3);
  assert.equal(mismatch.comparable, false);
  assert.equal(mismatch.sameEnvironment, false);
  assert.match(mismatch.reason, /Different environment snapshots/);
});

test('buildChartPolyline and summarizeTrainingSeries handle populated and empty series', () => {
  const emptyPoly = buildChartPolyline([], 'avg_reward');
  assert.equal(emptyPoly.empty, true);
  assert.equal(summarizeTrainingSeries({ series: [] }), null);

  const history = {
    episodes_count: 200,
    bucket_size: 100,
    series: [
      { episode_start: 1, episode_end: 100, avg_reward: -25.5, completion_rate: 0.2, depletion_rate: 0.4 },
      { episode_start: 101, episode_end: 200, avg_reward: 18.0, completion_rate: 0.85, depletion_rate: 0.05 },
    ],
  };
  const poly = buildChartPolyline(history.series, 'avg_reward');
  assert.equal(poly.empty, false);
  assert.equal(poly.minVal, -25.5);
  assert.equal(poly.maxVal, 18.0);
  assert.ok(poly.points.includes(' '));

  const summary = summarizeTrainingSeries(history);
  assert.equal(summary.episodesCount, 200);
  assert.equal(summary.initialReward, -25.5);
  assert.equal(summary.finalReward, 18.0);
  assert.equal(summary.initialCompletionPct, 20);
  assert.equal(summary.finalCompletionPct, 85);
  assert.equal(summary.finalDepletionPct, 5);
});

test('extractEvaluatedPolicies filters only policies with real evaluation_metrics', () => {
  const out = extractEvaluatedPolicies([
    { policy_id: 'p1', evaluation_metrics: null },
    { policy_id: 'p2', evaluation_metrics: { completion_rate: 0.83 } },
  ]);
  assert.equal(out.length, 1);
  assert.equal(out[0].policy_id, 'p2');
});
