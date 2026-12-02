import test from 'node:test';
import assert from 'node:assert/strict';

import {
  deriveAgentReadiness,
  parseHashRoute,
  routeToHash,
  summarizeActiveEnvironment,
} from '../src/utils/homeHelpers.js';

test('parseHashRoute and routeToHash support all 5 destinations and default to home', () => {
  assert.equal(parseHashRoute(''), 'home');
  assert.equal(parseHashRoute('#/'), 'home');
  assert.equal(parseHashRoute('#/home'), 'home');
  assert.equal(parseHashRoute('#/studio'), 'studio');
  assert.equal(parseHashRoute('#/lab'), 'lab');
  assert.equal(parseHashRoute('#/autonomous'), 'autonomous');
  assert.equal(parseHashRoute('#/results'), 'results');

  assert.equal(routeToHash('home'), '#/home');
  assert.equal(routeToHash('studio'), '#/studio');
  assert.equal(routeToHash('lab'), '#/lab');
  assert.equal(routeToHash('autonomous'), '#/autonomous');
  assert.equal(routeToHash('results'), '#/results');
});

test('deriveAgentReadiness handles Training, Ready, Needs retraining, and Not trained honestly', () => {
  const training = deriveAgentReadiness({
    trainStatus: {
      active: true,
      active_job: { status: 'RUNNING', episodes_completed: 200, total_episodes: 1000, policy_id: 'p1' },
    },
  });
  assert.equal(training.status, 'Training');
  assert.equal(training.nextStep.route, 'lab');

  const ready = deriveAgentReadiness({
    policiesResp: {
      policies: [
        {
          policy_id: 'pol_1',
          status: 'APPROVED',
          is_stale: false,
          eligible_for_autonomous: true,
          evaluation_metrics: { completion_rate: 0.83 },
        },
      ],
    },
    envValidation: { ready: true },
  });
  assert.equal(ready.status, 'Ready');
  assert.equal(ready.nextStep.route, 'autonomous');
  assert.match(ready.detail, /83% eval completion/);

  const needsRetrain = deriveAgentReadiness({
    policiesResp: {
      policies: [{ policy_id: 'pol_old', status: 'APPROVED', is_stale: true, eligible_for_autonomous: false }],
    },
    envValidation: { ready: true },
  });
  assert.equal(needsRetrain.status, 'Needs retraining');
  assert.equal(needsRetrain.nextStep.route, 'lab');

  const notTrained = deriveAgentReadiness({
    policiesResp: { policies: [] },
    envValidation: { ready: false },
  });
  assert.equal(notTrained.status, 'Not trained');
  assert.equal(notTrained.nextStep.route, 'studio');
});

test('summarizeActiveEnvironment counts bins, blocked edges, and slippery edges', () => {
  const summary = summarizeActiveEnvironment(
    {
      collection_points: [{ id: 'b1' }, { id: 'b2' }],
      edge_conditions: { 'A|B': 'blocked', 'B|C': 'slippery', 'C|D': 'normal' },
    },
    { nodes: [{ id: 'A' }, { id: 'B' }], edges: [{ from: 'A', to: 'B' }] },
    { ready: true, summary: 'Ready' }
  );
  assert.equal(summary.binCount, 2);
  assert.equal(summary.blockedCount, 1);
  assert.equal(summary.slipperyCount, 1);
  assert.equal(summary.nodeCount, 2);
  assert.equal(summary.ready, true);
});
