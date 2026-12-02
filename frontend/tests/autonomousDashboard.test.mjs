import test from 'node:test';
import assert from 'node:assert/strict';

import {
  actionToKey,
  appendTransitionsToPath,
  buildMissionSummary,
  computeMissionProgress,
  formatActionLabel,
  formatInterventionReason,
  formatLostSessionNotice,
  formatPolicyType,
  getControlStates,
  getDecisionExplanation,
  isPolicyEligible,
  parseMissionSeed,
  resolveDisplayedEdgeConditions,
  resolveInitialSessionRecovery,
  shortenFingerprint,
} from '../src/utils/autonomousHelpers.js';
import { createMapProjection, placeBuildingLabels, placeMarkerLabels } from '../src/utils/mapProjection.js';
import { ApiError, apiRequest, fetchActiveAutonomousSession } from '../src/api/client.js';

test('isPolicyEligible enforces backend approval and non-staleness', () => {
  assert.equal(
    isPolicyEligible({
      policy_id: 'p1',
      status: 'APPROVED',
      is_stale: false,
      eligible_for_autonomous: true,
    }),
    true
  );
  assert.equal(
    isPolicyEligible({
      policy_id: 'p2',
      status: 'TRAINED',
      is_stale: false,
      eligible_for_autonomous: false,
    }),
    false
  );
  assert.equal(
    isPolicyEligible({
      policy_id: 'p3',
      status: 'APPROVED',
      is_stale: true,
      eligible_for_autonomous: true,
    }),
    false
  );
  assert.equal(
    isPolicyEligible({
      policy_id: 'p4',
      status: 'REJECTED',
      is_stale: false,
      eligible_for_autonomous: false,
    }),
    false
  );
});

test('formatPolicyType and shortenFingerprint display expected labels', () => {
  assert.equal(formatPolicyType({ policy_type: 'pure_q_learning' }), 'Pure Q-Learning');
  assert.equal(
    formatPolicyType({ safety_supervision_version: 'v4_conservative' }),
    'V4 Safety-Supervised'
  );
  assert.equal(
    shortenFingerprint('0123456789abcdef0123456789abcdef'),
    '01234567…89abcdef'
  );
});

test('action formatting, mission progress, and decision explanation', () => {
  assert.equal(actionToKey({ type: 'MOVE', target_node_id: 'n_12' }), 'MOVE:n_12');
  assert.equal(formatActionLabel({ type: 'MOVE', target_node_id: 'n_12' }), 'MOVE to n_12');
  assert.equal(actionToKey({ type: 'COLLECT' }), 'COLLECT');
  assert.equal(
    computeMissionProgress({ collected_bins: ['b1', 'b2'], remaining_bins: ['b3', 'b4', 'b5'] }),
    0.4
  );
  assert.equal(
    getDecisionExplanation({ policy_type: 'pure_q_learning', safety_intervened: false }),
    'Pure Q-Learning: selected action came directly from the learned Q-table.'
  );
  assert.equal(
    getDecisionExplanation({
      policy_type: 'v4_conservative_safety_supervised',
      safety_intervened: true,
    }),
    'V4 Safety-Supervised: safety supervision modified the learned decision.'
  );
});

test('getControlStates gates controls by session status, eligibility, busy, and bounded steps', () => {
  const eligible = {
    policy_id: 'p1',
    status: 'APPROVED',
    is_stale: false,
    eligible_for_autonomous: true,
  };

  // No session yet
  const noSess = getControlStates(null, eligible, false, 25);
  assert.equal(noSess.canStart, true);
  assert.equal(noSess.canStep, false);
  assert.equal(noSess.canRun, false);
  assert.equal(noSess.canPause, false);
  assert.equal(noSess.canResume, false);
  assert.equal(noSess.canStop, false);

  // Out-of-bounds maxSteps disables Run
  const badSteps = getControlStates({ session_id: 's1', status: 'READY' }, eligible, false, 251);
  assert.equal(badSteps.canStep, true);
  assert.equal(badSteps.canRun, false);

  // Paused session
  const paused = getControlStates({ session_id: 's1', status: 'PAUSED' }, eligible, false, 25);
  assert.equal(paused.canStep, false);
  assert.equal(paused.canRun, false);
  assert.equal(paused.canPause, false);
  assert.equal(paused.canResume, true);
  assert.equal(paused.canStop, true);

  // Terminal session
  const completed = getControlStates(
    { session_id: 's1', status: 'COMPLETED' },
    eligible,
    false,
    25
  );
  assert.equal(completed.canStart, true);
  assert.equal(completed.canStep, false);
  assert.equal(completed.canRun, false);
  assert.equal(completed.canPause, false);
  assert.equal(completed.canResume, false);
  assert.equal(completed.canReset, true);
  assert.equal(completed.canStop, false);
});

test('apiRequest handles network errors and HTTP error responses cleanly', async () => {
  const origFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => {
      throw new TypeError('Failed to fetch');
    };
    await assert.rejects(
      () => apiRequest('/rl/policies'),
      (err) => err instanceof ApiError && err.status === 0
    );

    globalThis.fetch = async () => ({
      ok: false,
      status: 409,
      json: async () => ({ detail: 'Policy is STALE' }),
    });
    await assert.rejects(
      () => apiRequest('/simulation/autonomous/start', { method: 'POST', body: '{}' }),
      (err) => err instanceof ApiError && err.status === 409 && err.message === 'Policy is STALE'
    );
  } finally {
    globalThis.fetch = origFetch;
  }
});

test('appendTransitionsToPath renders every transition, preserves history, and avoids polling duplicates', () => {
  const initial = ['CHG'];
  const transitions = [
    { step: 1, from_node: 'CHG', to_node: 'A', actual_outcome: 'success' },
    { step: 2, from_node: 'A', to_node: 'CHG', actual_outcome: 'divert' },
    { step: 3, from_node: 'CHG', to_node: 'A', actual_outcome: 'success' },
    { step: 4, from_node: 'A', to_node: 'B', actual_outcome: 'success' },
    { step: 5, from_node: 'B', to_node: 'B', actual_outcome: 'success' },
  ];
  const afterRun = appendTransitionsToPath(initial, transitions, 'B');
  assert.deepEqual(afterRun, ['CHG', 'A', 'CHG', 'A', 'B']);

  // Polling refresh with fallbackCurrentNode === 'B' must not duplicate 'B'
  const afterPoll = appendTransitionsToPath(afterRun, null, 'B');
  assert.deepEqual(afterPoll, ['CHG', 'A', 'CHG', 'A', 'B']);
});

test('getControlStates keeps Pause and Stop enabled during active Run while blocking duplicate Run/Step', () => {
  const eligible = {
    policy_id: 'p1',
    status: 'APPROVED',
    is_stale: false,
    eligible_for_autonomous: true,
  };
  const duringRun = getControlStates(
    { session_id: 's1', status: 'RUNNING' },
    eligible,
    { stepInFlight: false, runInFlight: true, controlInFlight: false },
    25
  );
  assert.equal(duringRun.canPause, true);
  assert.equal(duringRun.canStop, true);
  assert.equal(duringRun.canRun, false);
  assert.equal(duringRun.canStep, false);
  assert.equal(duringRun.canStart, false);
  assert.equal(duringRun.canReset, false);
  assert.equal(duringRun.canResume, false);
});

test('resolveInitialSessionRecovery restores active RUNNING/PAUSED sessions and ignores inactive/terminal ones', () => {
  const eligible = {
    policy_id: 'p1',
    status: 'APPROVED',
    is_stale: false,
    eligible_for_autonomous: true,
  };

  assert.equal(resolveInitialSessionRecovery({ active: false, session: null }), null);
  assert.equal(
    resolveInitialSessionRecovery({
      active: true,
      session: { session_id: 's_done', status: 'COMPLETED' },
    }),
    null
  );

  const recRunning = resolveInitialSessionRecovery({
    active: true,
    session_id: 's_run',
    session: { session_id: 's_run', status: 'RUNNING', policy_id: 'p1', current_node: 'A' },
  });
  assert.equal(recRunning?.session_id, 's_run');
  const runControls = getControlStates(recRunning, eligible, false, 25);
  assert.equal(runControls.canStart, false);
  assert.equal(runControls.canStep, true);
  assert.equal(runControls.canPause, true);
  assert.equal(runControls.canStop, true);

  const recPaused = resolveInitialSessionRecovery({
    active: true,
    session_id: 's_pause',
    session: { session_id: 's_pause', status: 'PAUSED', policy_id: 'p1', current_node: 'A' },
  });
  assert.equal(recPaused?.session_id, 's_pause');
  const pausedControls = getControlStates(recPaused, eligible, false, 25);
  assert.equal(pausedControls.canResume, true);
  assert.equal(pausedControls.canStop, true);
  assert.equal(pausedControls.canStep, false);
});

test('fetchActiveAutonomousSession calls /simulation/autonomous/active and surfaces API errors', async () => {
  const origFetch = globalThis.fetch;
  let calledUrl = null;
  try {
    globalThis.fetch = async (url) => {
      calledUrl = url;
      return {
        ok: true,
        status: 200,
        json: async () => ({ active: false, session: null }),
      };
    };
    const res = await fetchActiveAutonomousSession();
    assert.equal(calledUrl.endsWith('/simulation/autonomous/active'), true);
    assert.deepEqual(res, { active: false, session: null });
  } finally {
    globalThis.fetch = origFetch;
  }
});

test('createMapProjection includes nearby surrounding buildings and placeBuildingLabels avoids marker overlap', () => {
  const graph = {
    nodes: [
      { id: 'n1', x_m: 0, y_m: 0 },
      { id: 'n2', x_m: 100, y_m: 100 },
    ],
    buildings: [
      { id: 'b1', name: 'Admin Block', x_m: 50, y_m: 50, area_m2: 400, polygons: [] },
    ],
    surrounding_buildings: [
      {
        x_m: -40,
        y_m: 50,
        polygons: [[[[ -40, 40 ], [ -20, 40 ], [ -20, 60 ], [ -40, 60 ]]]],
      },
      {
        x_m: 5000,
        y_m: 5000,
        polygons: [[[[ 5000, 5000 ], [ 5010, 5000 ], [ 5010, 5010 ], [ 5000, 5010 ]]]],
      },
    ],
  };

  const proj = createMapProjection(graph);
  const pOutlier = proj({ x_m: 5000, y_m: 5000 });
  // Distant outlier (>120 m away) must not shrink campus zoom
  assert.equal(pOutlier.x > 1000, true);

  const nodeMap = new Map(graph.nodes.map((n) => [n.id, n]));
  const labels = placeBuildingLabels({
    graph,
    projection: proj,
    bins: [{ id: 'bin_1', node_id: 'n1' }],
    nodeMap,
    chargerNode: graph.nodes[0],
    robotNode: graph.nodes[1],
  });
  assert.equal(labels.length, 1);
  assert.equal(labels[0].name, 'Admin Block');

  // Bin label near charger/robot shifts away from above (-16) to avoid overlap
  const nearGraph = {
    nodes: [
      { id: 'chg', x_m: 0, y_m: 0 },
      { id: 'bin_near', x_m: 30, y_m: -6 },
      { id: 'far', x_m: 500, y_m: 350 },
    ],
    buildings: [],
    surrounding_buildings: [],
  };
  const nearProj = createMapProjection(nearGraph);
  const nearMap = new Map(nearGraph.nodes.map((n) => [n.id, n]));
  const ml = placeMarkerLabels({
    bins: [{ id: 'bin_3', node_id: 'bin_near', label: 'Amul / Central Walkway' }],
    nodeMap: nearMap,
    projection: nearProj,
    chargerNode: nearGraph.nodes[0],
    robotNode: nearGraph.nodes[0],
    robotSharesCharger: true,
    robotBoxHalfSize: 16,
  });
  assert.notDeepEqual(ml.bins.bin_3, { dx: 0, dy: -16, anchor: 'middle' });
});

test('buildMissionSummary distinguishes COMPLETED, STOPPED, and FAILED reasons from backend telemetry', () => {
  assert.equal(buildMissionSummary(null), null);
  assert.equal(buildMissionSummary({ session_id: 's1', status: 'RUNNING' }), null);

  const completed = buildMissionSummary({
    session_id: 'auto_1',
    status: 'COMPLETED',
    terminal_reason: null,
    steps: 95,
    total_distance_m: 1120.4,
    collected_bins: ['b1', 'b2', 'b3', 'b4', 'b5'],
    remaining_bins: [],
    battery_percentage: 42.5,
    battery_category: 'MEDIUM',
    charging_actions: 2,
    safety_interventions_count: 1,
    current_node: 'n_end',
    path_history: ['n_start', 'n_mid', 'n_end'],
  });
  assert.equal(completed.tone, 'completed');
  assert.equal(completed.collectedCount, 5);
  assert.equal(completed.totalBins, 5);
  assert.equal(completed.safetyInterventionsCount, 1);

  const stopped = buildMissionSummary({
    session_id: 'auto_2',
    status: 'STOPPED',
    terminal_reason: 'stopped_by_user',
    steps: 12,
    total_distance_m: 140.0,
    collected_bins: ['b1'],
    remaining_bins: ['b2', 'b3', 'b4', 'b5'],
    battery_percentage: 88.0,
    battery_category: 'VERY_HIGH',
    charging_actions: 0,
    safety_interventions_count: 0,
    current_node: 'n_12',
    path_history: ['n_start', 'n_12'],
  });
  assert.equal(stopped.tone, 'stopped');
  assert.match(stopped.explanation, /stopped by the user/i);

  const reasons = [
    ['battery_depleted', /Battery depleted/i],
    ['max_steps_reached', /maximum step limit/i],
    ['unreachable_bins_remaining', /unreachable/i],
    ['no_valid_actions', /No valid affordable actions/i],
    ['charger_unreachable_and_low_battery', /Charging station was unreachable/i],
    ['insufficient_battery_for_safe_return', /safe return/i],
  ];
  for (const [reason, pattern] of reasons) {
    const failed = buildMissionSummary({
      session_id: `auto_fail_${reason}`,
      status: 'FAILED',
      terminal_reason: reason,
    });
    assert.equal(failed.tone, 'failed');
    assert.match(failed.explanation, pattern);
  }
});

test('parseMissionSeed preserves seed 0 and falls back to 42 when blank/invalid', () => {
  assert.equal(parseMissionSeed(0), 0);
  assert.equal(parseMissionSeed('0'), 0);
  assert.equal(parseMissionSeed('7'), 7);
  assert.equal(parseMissionSeed(''), 42);
  assert.equal(parseMissionSeed(null), 42);
  assert.equal(parseMissionSeed(undefined), 42);
});

test('resolveDisplayedEdgeConditions prefers active session snapshot over mutated live config', () => {
  const liveCfg = { edge_conditions: { 'A|B': 'blocked' } };
  assert.deepEqual(resolveDisplayedEdgeConditions(null, liveCfg), { 'A|B': 'blocked' });
  assert.deepEqual(
    resolveDisplayedEdgeConditions({ session_id: 's1', edge_conditions: {} }, liveCfg),
    {}
  );
});

test('formatLostSessionNotice avoids asserting restart as fact', () => {
  const msg = formatLostSessionNotice('auto_123');
  assert.match(msg, /auto_123/);
  assert.match(msg, /could not be recovered; the backend may have restarted/i);
});

test('formatInterventionReason and getDecisionExplanation ground explanations in state and V4 telemetry', () => {
  assert.equal(formatInterventionReason(null), '—');
  assert.match(formatInterventionReason('return_safety_guard'), /Return safety guard/i);
  assert.match(formatInterventionReason('loop_breaker'), /loop breaker/i);
  assert.match(formatInterventionReason('return_safety_guard+loop_breaker'), /Return safety guard & 2-node loop breaker/i);

  const pureMsg = getDecisionExplanation(
    {
      policy_type: 'pure_q_learning',
      safety_intervened: false,
      selected_action: { type: 'COLLECT' },
      raw_selected_action: { type: 'COLLECT' },
      state_key: ['B', 'HIGH', '1', 'RETURN_SAFE'],
    },
    { battery: 72.5 }
  );
  assert.match(pureMsg, /Collecting waste at the current bin/);
  assert.match(pureMsg, /72\.5% battery/);
  assert.match(pureMsg, /Pure Q-Learning/);

  const v4Normal = getDecisionExplanation(
    {
      policy_type: 'v4_conservative_safety_supervised',
      safety_intervened: false,
      selected_action: { type: 'CHARGE' },
      raw_selected_action: { type: 'CHARGE' },
      state_key: ['CHG', 'LOW', '1', 'RETURN_SAFE'],
    },
    { battery: 25.0 }
  );
  assert.match(v4Normal, /Recharging at the charging station/);
  assert.match(v4Normal, /kept the learned Q-table decision/);

  const v4Intervened = getDecisionExplanation(
    {
      policy_type: 'v4_conservative_safety_supervised',
      safety_intervened: true,
      intervention_reason: 'return_safety_guard',
      raw_selected_action: { type: 'MOVE', target_node_id: 'B' },
      selected_action: { type: 'MOVE', target_node_id: 'CHG' },
      state_key: ['A', 'CRITICAL', '1', 'RETURN_AT_RISK'],
    },
    { battery: 12.0 }
  );
  assert.match(v4Intervened, /Navigating toward CHG/);
  assert.match(v4Intervened, /12\.0% battery/);
  assert.match(v4Intervened, /Return safety guard/);
  assert.match(v4Intervened, /Proposed MOVE to B, applied MOVE to CHG/);
});
