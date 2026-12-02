export function extractEvaluatedPolicies(policies) {
  if (!Array.isArray(policies)) return [];
  return policies.filter(
    (p) => p && p.evaluation_metrics && typeof p.evaluation_metrics.completion_rate === 'number'
  );
}

export function checkRunComparability(policyA, policyB) {
  if (!policyA || !policyB) {
    return {
      comparable: false,
      sameEnvironment: false,
      reason: 'Select two policies to compare.',
    };
  }
  if (policyA.policy_id === policyB.policy_id) {
    return {
      comparable: false,
      sameEnvironment: true,
      reason: 'Select two different policies to compare.',
    };
  }
  if (!policyA.env_fingerprint || !policyB.env_fingerprint) {
    return {
      comparable: false,
      sameEnvironment: false,
      reason: 'Environment snapshot metadata is missing for one or both policies.',
    };
  }
  if (policyA.env_fingerprint !== policyB.env_fingerprint) {
    return {
      comparable: false,
      sameEnvironment: false,
      reason:
        'Different environment snapshots: these runs were trained on different campus configurations and are not directly comparable.',
    };
  }
  return {
    comparable: true,
    sameEnvironment: true,
    reason: 'Comparable: both policies were trained on the same campus environment snapshot.',
  };
}

export function buildChartPolyline(
  series,
  valueKey,
  { width = 520, height = 170, padX = 36, padY = 18, yMin = null, yMax = null } = {}
) {
  if (!Array.isArray(series) || series.length === 0) {
    return { points: '', minVal: 0, maxVal: 0, empty: true };
  }
  const values = series.map((pt) => Number(pt?.[valueKey] ?? 0));
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const minVal = yMin !== null ? yMin : rawMin;
  const maxVal = yMax !== null ? yMax : rawMax;
  const spanY = maxVal - minVal || 1;
  const plotW = Math.max(1, width - padX * 2);
  const plotH = Math.max(1, height - padY * 2);

  const coords = values.map((v, idx) => {
    const x =
      series.length === 1
        ? padX + plotW / 2
        : padX + (idx / (series.length - 1)) * plotW;
    const clamped = Math.max(minVal, Math.min(maxVal, v));
    const y = padY + plotH - ((clamped - minVal) / spanY) * plotH;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return {
    points: coords.join(' '),
    minVal,
    maxVal,
    empty: false,
  };
}

export function summarizeTrainingSeries(historyResp) {
  const series = Array.isArray(historyResp?.series) ? historyResp.series : [];
  if (series.length === 0) {
    return null;
  }
  const first = series[0];
  const last = series[series.length - 1];
  return {
    episodesCount: historyResp.episodes_count ?? 0,
    bucketSize: historyResp.bucket_size ?? 1,
    initialReward: first.avg_reward,
    finalReward: last.avg_reward,
    initialCompletionPct: Math.round((first.completion_rate ?? 0) * 100),
    finalCompletionPct: Math.round((last.completion_rate ?? 0) * 100),
    finalDepletionPct: Math.round((last.depletion_rate ?? 0) * 100),
  };
}
