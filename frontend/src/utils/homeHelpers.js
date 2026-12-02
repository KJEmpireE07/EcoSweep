export function parseHashRoute(hash) {
  const h = String(hash || '').toLowerCase();
  if (h.startsWith('#/studio')) return 'studio';
  if (h.startsWith('#/lab')) return 'lab';
  if (h.startsWith('#/autonomous')) return 'autonomous';
  if (h.startsWith('#/results')) return 'results';
  return 'home';
}

export function routeToHash(route) {
  if (route === 'studio') return '#/studio';
  if (route === 'lab') return '#/lab';
  if (route === 'autonomous') return '#/autonomous';
  if (route === 'results') return '#/results';
  return '#/home';
}

export function summarizeActiveEnvironment(cfg, graph, validation = null) {
  const bins = Array.isArray(cfg?.collection_points) ? cfg.collection_points : [];
  const edgeConds = cfg?.edge_conditions && typeof cfg.edge_conditions === 'object' ? cfg.edge_conditions : {};
  const blockedCount = Object.values(edgeConds).filter((v) => v === 'blocked').length;
  const slipperyCount = Object.values(edgeConds).filter((v) => v === 'slippery').length;
  const nodeCount = Array.isArray(graph?.nodes) ? graph.nodes.length : 0;
  const edgeCount = Array.isArray(graph?.edges) ? graph.edges.length : 0;

  return {
    binCount: bins.length,
    blockedCount,
    slipperyCount,
    nodeCount,
    edgeCount,
    ready: validation ? Boolean(validation.ready) : null,
    validationSummary: validation?.summary || null,
  };
}

export function deriveAgentReadiness({
  policiesResp = null,
  trainStatus = null,
  activeAutonomous = null,
  envValidation = null,
} = {}) {
  const policies = Array.isArray(policiesResp?.policies) ? policiesResp.policies : [];
  const activeJob = trainStatus?.active_job || (trainStatus?.active ? trainStatus : null);
  const envNotReady = envValidation && envValidation.ready === false;

  if (activeJob && (activeJob.status === 'RUNNING' || activeJob.status === 'CANCEL_REQUESTED')) {
    const done = activeJob.episodes_completed ?? 0;
    const total = activeJob.total_episodes ?? 0;
    return {
      status: 'Training',
      tone: 'training',
      detail: `Training in progress (${done} / ${total} episodes completed).`,
      policyId: activeJob.policy_id || null,
      nextStep: { label: 'View Training Progress', route: 'lab' },
    };
  }

  const eligible = policies.find((p) => p.eligible_for_autonomous);
  if (eligible) {
    const hasActiveSim = Boolean(activeAutonomous?.active && activeAutonomous?.session?.session_id);
    const completion =
      typeof eligible.evaluation_metrics?.completion_rate === 'number'
        ? `${Math.round(eligible.evaluation_metrics.completion_rate * 100)}% eval completion`
        : null;
    const detail = completion
      ? `Approved policy ready for the active environment (${completion}).`
      : 'Approved policy ready for the active campus environment.';
    return {
      status: 'Ready',
      tone: 'ready',
      detail,
      policyId: eligible.policy_id,
      nextStep: envNotReady
        ? { label: 'Fix Environment Issues', route: 'studio' }
        : hasActiveSim
        ? { label: 'Resume Simulation', route: 'autonomous' }
        : { label: 'Go to Simulation', route: 'autonomous' },
    };
  }

  const staleApproved = policies.find((p) => p.status === 'APPROVED' && p.is_stale);
  if (staleApproved) {
    return {
      status: 'Needs retraining',
      tone: 'warning',
      detail:
        'The active campus environment changed since the last approved policy was trained.',
      policyId: staleApproved.policy_id,
      nextStep: envNotReady
        ? { label: 'Fix Environment Issues', route: 'studio' }
        : { label: 'Train Agent', route: 'lab' },
    };
  }

  const pendingTrained = policies.find((p) => p.status === 'TRAINED' && !p.is_stale);
  if (pendingTrained) {
    return {
      status: 'Needs evaluation / approval',
      tone: 'warning',
      detail: 'A trained policy matches this environment and is awaiting evaluation or approval.',
      policyId: pendingTrained.policy_id,
      nextStep: envNotReady
        ? { label: 'Fix Environment Issues', route: 'studio' }
        : { label: 'Review in Train Agent', route: 'lab' },
    };
  }

  return {
    status: 'Not trained',
    tone: 'idle',
    detail: 'No compatible trained policy exists for the current campus environment yet.',
    policyId: null,
    nextStep: envNotReady
      ? { label: 'Fix Environment Issues', route: 'studio' }
      : { label: 'Train Agent', route: 'lab' },
  };
}
