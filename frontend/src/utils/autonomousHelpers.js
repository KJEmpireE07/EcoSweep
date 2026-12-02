export const TERMINAL_STATUSES = new Set(['COMPLETED', 'FAILED', 'STOPPED']);
export const ACTIVE_STATUSES = new Set(['READY', 'RUNNING', 'PAUSED']);

export function isPolicyEligible(policy) {
  if (!policy) return false;
  return (
    policy.eligible_for_autonomous === true &&
    policy.status === 'APPROVED' &&
    !policy.is_stale
  );
}

export function formatPolicyType(policyOrVersion) {
  const raw =
    typeof policyOrVersion === 'string'
      ? policyOrVersion
      : policyOrVersion?.policy_type || policyOrVersion?.safety_supervision_version || '';
  if (raw === 'pure_q_learning' || raw === 'none') {
    return 'Pure Q-Learning';
  }
  if (raw === 'v4_conservative_safety_supervised' || raw === 'v4_conservative') {
    return 'V4 Safety-Supervised';
  }
  if (raw === 'v3_safety_supervised' || raw === 'v3_aggressive') {
    return 'V3 Safety-Supervised';
  }
  return raw || 'Unknown';
}

export function shortenFingerprint(fp) {
  if (!fp || typeof fp !== 'string') return '—';
  if (fp.length <= 16) return fp;
  return `${fp.slice(0, 8)}…${fp.slice(-8)}`;
}

export function actionToKey(actionObj) {
  if (!actionObj || !actionObj.type) return '';
  if (actionObj.type === 'MOVE' && actionObj.target_node_id) {
    return `MOVE:${actionObj.target_node_id}`;
  }
  return actionObj.type;
}

export function formatActionLabel(actionObj) {
  if (!actionObj || !actionObj.type) return '—';
  if (actionObj.type === 'MOVE' && actionObj.target_node_id) {
    return `MOVE to ${actionObj.target_node_id}`;
  }
  return actionObj.type;
}

export function computeMissionProgress(telemetry) {
  if (!telemetry) return 0;
  const collected = Array.isArray(telemetry.collected_bins)
    ? telemetry.collected_bins.length
    : 0;
  const remaining = Array.isArray(telemetry.remaining_bins)
    ? telemetry.remaining_bins.length
    : 0;
  const total = collected + remaining;
  if (total <= 0) return 0;
  return collected / total;
}

export function formatInterventionReason(reason) {
  if (!reason) return '—';
  if (reason === 'return_safety_guard') {
    return 'Return safety guard (prioritized returning toward the charger)';
  }
  if (reason === 'loop_breaker') {
    return '2-node loop breaker (avoided repeating a 2-node oscillation)';
  }
  if (reason === 'return_safety_guard+loop_breaker') {
    return 'Return safety guard & 2-node loop breaker';
  }
  return String(reason);
}

export function getDecisionExplanation(decision, telemetry = null) {
  if (!decision) return '';
  const applied = formatActionLabel(decision.selected_action);
  const raw = formatActionLabel(decision.raw_selected_action);
  const actType = decision.selected_action?.type;
  const batPct =
    typeof telemetry?.battery === 'number' ? `${telemetry.battery.toFixed(1)}% battery` : null;
  const stateBatCat = Array.isArray(decision.state_key) ? decision.state_key[1] : null;
  const batText = batPct || (stateBatCat ? `${stateBatCat} battery` : null);

  let activity = '';
  if (actType === 'MOVE' && decision.selected_action?.target_node_id) {
    activity = `Navigating toward ${decision.selected_action.target_node_id}`;
  } else if (actType === 'COLLECT') {
    activity = 'Collecting waste at the current bin';
  } else if (actType === 'CHARGE') {
    activity = 'Recharging at the charging station';
  } else if (actType) {
    activity = `Selected ${applied}`;
  }
  const context = batText ? ` (${batText})` : '';
  const lead = activity ? `${activity}${context}. ` : '';

  if (decision.policy_type === 'pure_q_learning') {
    return `${lead}Pure Q-Learning: selected action came directly from the learned Q-table.`;
  }
  if (decision.safety_intervened) {
    if (!decision.intervention_reason && !actType) {
      return 'V4 Safety-Supervised: safety supervision modified the learned decision.';
    }
    const reasonText = formatInterventionReason(decision.intervention_reason);
    const overrideDetail =
      decision.raw_selected_action && raw !== applied
        ? ` Proposed ${raw}, applied ${applied}.`
        : '';
    return `${lead}V4 safety supervision overrode the Q-table choice via ${reasonText}.${overrideDetail}`;
  }
  return `${lead}V4 safety supervision checked valid actions and kept the learned Q-table decision.`;
}

export function appendTransitionsToPath(prevPath, transitions, fallbackCurrentNode = null) {
  const next = Array.isArray(prevPath) ? [...prevPath] : [];
  if (Array.isArray(transitions) && transitions.length > 0) {
    for (const t of transitions) {
      if (!t) continue;
      if (t.from_node && (next.length === 0 || next[next.length - 1] !== t.from_node)) {
        next.push(t.from_node);
      }
      if (t.to_node && (next.length === 0 || next[next.length - 1] !== t.to_node)) {
        next.push(t.to_node);
      }
    }
    return next;
  }
  if (fallbackCurrentNode && (next.length === 0 || next[next.length - 1] !== fallbackCurrentNode)) {
    next.push(fallbackCurrentNode);
  }
  return next;
}

export function resolveInitialSessionRecovery(activeResp) {
  if (!activeResp || activeResp.active !== true || !activeResp.session) {
    return null;
  }
  const sess = activeResp.session;
  if (!sess.session_id || !ACTIVE_STATUSES.has(sess.status)) {
    return null;
  }
  return sess;
}

export function buildMissionSummary(session) {
  if (!session || !TERMINAL_STATUSES.has(session.status)) {
    return null;
  }
  const status = session.status;
  const reason = session.terminal_reason || null;

  let headline = 'Mission Completed';
  let tone = 'completed';
  let explanation = 'All assigned collection points were collected.';

  if (status === 'STOPPED') {
    headline = 'Mission Stopped';
    tone = 'stopped';
    explanation = 'Mission was stopped by the user before completion.';
  } else if (status === 'FAILED') {
    headline = 'Mission Failed';
    tone = 'failed';
    if (reason === 'battery_depleted') {
      explanation = 'Battery depleted before the robot could reach the charging station.';
    } else if (reason === 'max_steps_reached') {
      explanation = 'Reached the maximum step limit before completing all collections.';
    } else if (reason === 'unreachable_bins_remaining') {
      explanation = 'Remaining collection points were unreachable due to blocked pathways.';
    } else if (reason === 'no_valid_actions') {
      explanation = 'No valid affordable actions remained from the current node.';
    } else if (reason === 'charger_unreachable_and_low_battery') {
      explanation = 'Charging station was unreachable with low battery.';
    } else if (reason === 'insufficient_battery_for_safe_return') {
      explanation = 'Insufficient battery for a safe return to the charging station.';
    } else if (reason) {
      explanation = `Terminated (${reason}).`;
    } else {
      explanation = 'Mission failed to complete.';
    }
  }

  const hasBins =
    Array.isArray(session.collected_bins) && Array.isArray(session.remaining_bins);

  return {
    sessionId: session.session_id || '—',
    status,
    tone,
    headline,
    explanation,
    terminalReason: reason,
    steps: session.steps ?? null,
    totalDistanceM: session.total_distance_m ?? null,
    collectedCount: hasBins ? session.collected_bins.length : null,
    totalBins: hasBins
      ? session.collected_bins.length + session.remaining_bins.length
      : null,
    batteryPercentage: session.battery_percentage ?? null,
    batteryCategory: session.battery_category || null,
    chargingActions: session.charging_actions ?? null,
    safetyInterventionsCount: session.safety_interventions_count ?? null,
    finalLocation: session.current_node || session.robot_position || null,
    pathHistory: Array.isArray(session.path_history) ? session.path_history : [],
  };
}

export function parseMissionSeed(rawSeed, fallback = 42) {
  if (rawSeed === '' || rawSeed === null || rawSeed === undefined) {
    return fallback;
  }
  const num = Number(rawSeed);
  if (!Number.isFinite(num)) {
    return fallback;
  }
  return Math.trunc(num);
}

export function resolveDisplayedEdgeConditions(session, cfg) {
  if (session && session.edge_conditions && typeof session.edge_conditions === 'object') {
    return session.edge_conditions;
  }
  return cfg?.edge_conditions || {};
}

export function formatLostSessionNotice(sessionId) {
  if (!sessionId) {
    return 'Previous autonomous session could not be recovered; the backend may have restarted. Start a new mission.';
  }
  return `Previous autonomous session ${sessionId} could not be recovered; the backend may have restarted. Start a new mission.`;
}

export function getControlStates(session, selectedPolicy, requestState, maxSteps = 25) {
  const status = session?.status || null;
  const hasSession = Boolean(session?.session_id);
  const isActive = Boolean(status && ACTIVE_STATUSES.has(status));
  const isTerminal = Boolean(status && TERMINAL_STATUSES.has(status));
  const validSteps = Number.isInteger(maxSteps) && maxSteps >= 1 && maxSteps <= 250;

  const isLegacyBusy = typeof requestState === 'boolean' ? requestState : false;
  const stepInFlight = isLegacyBusy || Boolean(requestState?.stepInFlight);
  const runInFlight = isLegacyBusy || Boolean(requestState?.runInFlight);
  const controlInFlight = isLegacyBusy || Boolean(requestState?.controlInFlight);
  const anyMutating = stepInFlight || runInFlight || controlInFlight;

  return {
    canStart: !anyMutating && !isActive && isPolicyEligible(selectedPolicy),
    canStep: !anyMutating && hasSession && (status === 'READY' || status === 'RUNNING'),
    canRun: !anyMutating && hasSession && validSteps && (status === 'READY' || status === 'RUNNING'),
    // Pause & Stop remain enabled while /run is executing, as long as no control or step/start/reset is in flight.
    canPause: !controlInFlight && !stepInFlight && hasSession && (status === 'READY' || status === 'RUNNING'),
    canResume: !anyMutating && hasSession && status === 'PAUSED',
    canReset: !anyMutating && hasSession,
    canStop: !controlInFlight && !stepInFlight && hasSession && isActive && !isTerminal,
  };
}
