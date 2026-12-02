export const DEFAULT_TRAINING_PARAMS = {
  episodes: 8000,
  alpha: 0.1,
  gamma: 0.98,
  initial_epsilon: 1.0,
  min_epsilon: 0.05,
  decay_episodes: 6400,
  checkpoint_interval: 100,
  rolling_window: 100,
  seed: 42,
};

export const DEFAULT_EVAL_PARAMS = {
  episodes: 100,
  seed_start: 10000,
};

export const ACCEPTANCE_CRITERIA = {
  min_completion_rate: 0.75,
  max_battery_depletion_rate: 0.2,
};

export const ACTIVE_TRAINING_JOB_STATUSES = new Set([
  'QUEUED',
  'RUNNING',
  'CANCEL_REQUESTED',
]);

export const ACTIVE_EVAL_JOB_STATUSES = new Set(['QUEUED', 'RUNNING']);

export function validateTrainingParams(raw) {
  const errors = [];
  const episodes = Number(raw?.episodes);
  const alpha = Number(raw?.alpha);
  const gamma = Number(raw?.gamma);
  const initial_epsilon = Number(raw?.initial_epsilon);
  const min_epsilon = Number(raw?.min_epsilon);
  const decay_episodes = Number(raw?.decay_episodes);
  const checkpoint_interval = Number(raw?.checkpoint_interval);
  const rolling_window = Number(raw?.rolling_window);
  const seed = Number(raw?.seed);

  if (!Number.isInteger(episodes) || episodes < 1 || episodes > 100000) {
    errors.push('Episodes must be an integer between 1 and 100,000.');
  }
  if (!Number.isFinite(alpha) || alpha <= 0 || alpha > 1) {
    errors.push('Learning rate (alpha) must be in (0, 1].');
  }
  if (!Number.isFinite(gamma) || gamma < 0 || gamma > 1) {
    errors.push('Discount factor (gamma) must be in [0, 1].');
  }
  if (!Number.isFinite(initial_epsilon) || initial_epsilon < 0 || initial_epsilon > 1) {
    errors.push('Initial epsilon must be in [0, 1].');
  }
  if (!Number.isFinite(min_epsilon) || min_epsilon < 0 || min_epsilon > 1) {
    errors.push('Min epsilon must be in [0, 1].');
  } else if (Number.isFinite(initial_epsilon) && min_epsilon > initial_epsilon) {
    errors.push('Min epsilon must be <= initial epsilon.');
  }
  if (!Number.isInteger(decay_episodes) || decay_episodes < 1) {
    errors.push('Decay episodes must be an integer >= 1.');
  } else if (Number.isInteger(episodes) && decay_episodes > episodes) {
    errors.push('Decay episodes must be <= total episodes.');
  }
  if (!Number.isInteger(checkpoint_interval) || checkpoint_interval < 1) {
    errors.push('Checkpoint interval must be an integer >= 1.');
  }
  if (!Number.isInteger(rolling_window) || rolling_window < 1) {
    errors.push('Rolling window must be an integer >= 1.');
  }
  if (!Number.isInteger(seed)) {
    errors.push('Random seed must be an integer.');
  }

  return {
    valid: errors.length === 0,
    errors,
    parsed: {
      episodes,
      alpha,
      gamma,
      initial_epsilon,
      min_epsilon,
      decay_episodes,
      checkpoint_interval,
      rolling_window,
      seed,
    },
  };
}

export function validateEvalParams(raw) {
  const errors = [];
  const episodes = Number(raw?.episodes);
  const seed_start = Number(raw?.seed_start);

  if (!Number.isInteger(episodes) || episodes < 1 || episodes > 2000) {
    errors.push('Evaluation episodes must be an integer between 1 and 2,000.');
  }
  if (!Number.isInteger(seed_start)) {
    errors.push('Evaluation seed start must be an integer.');
  }

  return {
    valid: errors.length === 0,
    errors,
    parsed: { episodes, seed_start },
  };
}

export function formatTrainingStatusLabel(status) {
  switch (status) {
    case 'QUEUED':
      return 'Queued';
    case 'RUNNING':
      return 'Running';
    case 'CANCEL_REQUESTED':
      return 'Cancellation Requested';
    case 'CANCELLED':
      return 'Cancelled';
    case 'COMPLETED':
      return 'Completed';
    case 'FAILED':
      return 'Failed';
    default:
      return 'Idle';
  }
}

export function computeCumulativeRates(job) {
  if (!job || !Number.isFinite(job.current_episode) || job.current_episode <= 0) {
    return {
      cumulativeCompletionRate: null,
      cumulativeDepletionRate: null,
    };
  }
  const completed = Number(job.completed_episodes_count ?? 0);
  const depleted = Number(job.battery_depleted_count ?? 0);
  return {
    cumulativeCompletionRate: completed / job.current_episode,
    cumulativeDepletionRate: depleted / job.current_episode,
  };
}

export function getPolicyGovernanceState(policy, evalActive = false) {
  if (!policy) {
    return {
      effectiveStatus: 'NONE',
      isStale: false,
      canEvaluate: false,
      canApprove: false,
      canReject: false,
      ineligibilityReason: 'Select a policy from the registry to inspect evaluation and governance status.',
    };
  }

  const isStale = Boolean(policy.is_stale);
  const effectiveStatus = policy.effective_status || (isStale ? 'STALE' : policy.status);
  const status = policy.status;
  const hasCompletedEval =
    policy.evaluation_status === 'completed' || policy.evaluation_status === 'passed';
  const criteriaPassed = policy.criteria_passed === true;

  const canEvaluate = !evalActive && !isStale && status === 'TRAINED';
  const canApprove =
    !evalActive && !isStale && status === 'TRAINED' && hasCompletedEval && criteriaPassed;
  const canReject =
    !evalActive && status !== 'TRAINING' && status !== 'EVALUATING' && status !== 'REJECTED';

  let ineligibilityReason = '';
  if (isStale || effectiveStatus === 'STALE') {
    ineligibilityReason =
      'Environment fingerprint mismatch: the campus environment changed since this policy was trained. It cannot be evaluated, approved, or used for autonomous missions.';
  } else if (status === 'APPROVED') {
    ineligibilityReason =
      'Approved and eligible for the Autonomous Mission Dashboard (read-only reference).';
  } else if (status === 'REJECTED') {
    ineligibilityReason = policy.rejection_reason
      ? `Rejected (${policy.rejection_reason}). Rejection is permanent; train a new policy instead.`
      : 'Rejected. Rejection is permanent; train a new policy instead.';
  } else if (status === 'TRAINING') {
    ineligibilityReason = 'Training is currently in progress.';
  } else if (status === 'EVALUATING') {
    ineligibilityReason = 'Independent evaluation is currently in progress.';
  } else if (status === 'FAILED') {
    ineligibilityReason =
      policy.training_status === 'interrupted_by_restart'
        ? 'Training was interrupted before completion (backend may have restarted); this policy is marked FAILED and is ineligible.'
        : 'Training or evaluation failed/cancelled; this policy is ineligible.';
  } else if (status === 'TRAINED' && policy.evaluation_status === 'interrupted_by_restart') {
    ineligibilityReason =
      'Previous evaluation was interrupted before completion (backend may have restarted). Policy remains TRAINED and can be re-evaluated.';
  } else if (status === 'TRAINED' && !hasCompletedEval) {
    ineligibilityReason =
      'Trained, but independent paired-seed evaluation has not been run yet.';
  } else if (status === 'TRAINED' && policy.criteria_passed === false) {
    ineligibilityReason =
      'Independent evaluation did not meet acceptance criteria; approval is blocked.';
  } else if (status === 'TRAINED' && criteriaPassed) {
    ineligibilityReason =
      'Passed independent evaluation criteria. Ready for manual Approve or Reject decision.';
  }

  return {
    effectiveStatus,
    isStale,
    canEvaluate,
    canApprove,
    canReject,
    ineligibilityReason,
  };
}

export function formatMetricValue(val, kind = 'num2') {
  if (val === null || val === undefined || typeof val === 'boolean') return 'N/A';
  const num = Number(val);
  if (!Number.isFinite(num)) return 'N/A';

  if (kind === 'pct') return `${(num * 100).toFixed(1)}%`;
  if (kind === 'delta_pct') {
    const pct = (num * 100).toFixed(1);
    return `${num > 0 ? '+' : ''}${pct}%`;
  }
  if (kind === 'int') return String(Math.round(num));
  if (kind === 'delta2') {
    return `${num > 0 ? '+' : ''}${num.toFixed(2)}`;
  }
  return num.toFixed(2);
}

const TRAINING_CONFIG_KEYS = [
  'episodes',
  'alpha',
  'gamma',
  'initial_epsilon',
  'min_epsilon',
  'decay_episodes',
  'checkpoint_interval',
  'rolling_window',
  'seed',
];

function formatCfgScalar(val) {
  if (val === null || val === undefined || typeof val === 'boolean') return 'N/A';
  const num = Number(val);
  return Number.isFinite(num) ? String(val) : 'N/A';
}

export function formatStoredTrainingConfig(cfg) {
  if (!cfg || typeof cfg !== 'object' || Array.isArray(cfg)) {
    return { available: false, items: [] };
  }
  const hasAny = TRAINING_CONFIG_KEYS.some((k) => cfg[k] !== undefined && cfg[k] !== null);
  if (!hasAny) {
    return { available: false, items: [] };
  }
  const initEps = formatCfgScalar(cfg.initial_epsilon);
  const minEps = formatCfgScalar(cfg.min_epsilon);
  return {
    available: true,
    items: [
      { label: 'Episodes', value: formatCfgScalar(cfg.episodes) },
      { label: 'Alpha (α)', value: formatCfgScalar(cfg.alpha) },
      { label: 'Gamma (γ)', value: formatCfgScalar(cfg.gamma) },
      {
        label: 'Epsilon (ε)',
        value: initEps === 'N/A' && minEps === 'N/A' ? 'N/A' : `${initEps} → ${minEps}`,
      },
      { label: 'Decay Episodes', value: formatCfgScalar(cfg.decay_episodes) },
      { label: 'Seed', value: formatCfgScalar(cfg.seed) },
    ],
  };
}

export function resolveRecoveredTrainingForm(trainJob, currentForm) {
  if (
    !trainJob ||
    !ACTIVE_TRAINING_JOB_STATUSES.has(trainJob.status) ||
    !trainJob.training_config ||
    typeof trainJob.training_config !== 'object'
  ) {
    return currentForm;
  }
  const next = { ...currentForm };
  for (const key of TRAINING_CONFIG_KEYS) {
    if (trainJob.training_config[key] !== undefined && trainJob.training_config[key] !== null) {
      next[key] = trainJob.training_config[key];
    }
  }
  return next;
}

export function buildInterruptedJobsNotice(trainStatusRes, evalStatusRes) {
  const trainList = Array.isArray(trainStatusRes?.interrupted_policies)
    ? trainStatusRes.interrupted_policies
    : [];
  const evalList = Array.isArray(evalStatusRes?.interrupted_policies)
    ? evalStatusRes.interrupted_policies
    : [];
  const parts = [];
  if (trainList.length > 0) {
    parts.push(
      `Interrupted training reconciled to FAILED: ${trainList.map((p) => p.policy_id).join(', ')}.`
    );
  }
  if (evalList.length > 0) {
    parts.push(
      `Interrupted evaluation restored to TRAINED for re-evaluation: ${evalList
        .map((p) => p.policy_id)
        .join(', ')}.`
    );
  }
  return parts.length > 0 ? parts.join(' ') : null;
}
