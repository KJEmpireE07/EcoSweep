export const RESET_ENV_CONFIRM_MESSAGE =
  'Reset the campus environment to the default Layout B configuration? Any custom placements or pathway conditions will be replaced.';

export function validatePresetName(name) {
  const clean = typeof name === 'string' ? name.trim() : '';
  if (!clean) {
    return { valid: false, value: '', error: 'Enter a preset name first.' };
  }
  if (clean.length > 64) {
    return { valid: false, value: clean, error: 'Preset name must be 64 characters or fewer.' };
  }
  if (clean.includes('..') || clean.includes('/') || clean.includes('\\')) {
    return { valid: false, value: clean, error: 'Preset name cannot contain path separators or "..".' };
  }
  if (!/^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$/.test(clean)) {
    return {
      valid: false,
      value: clean,
      error: 'Preset name may only use letters, numbers, spaces, hyphens, and underscores.',
    };
  }
  return { valid: true, value: clean, error: null };
}

export async function executeConfirmedReset({
  confirmFn = (msg) =>
    typeof window !== 'undefined' && typeof window.confirm === 'function'
      ? window.confirm(msg)
      : false,
  resetFn,
  message = RESET_ENV_CONFIRM_MESSAGE,
} = {}) {
  if (!confirmFn(message)) {
    return { cancelled: true, result: null };
  }
  const result = await resetFn();
  return { cancelled: false, result };
}

export async function executeConfirmedLoadPreset({
  presetName,
  confirmFn = (msg) =>
    typeof window !== 'undefined' && typeof window.confirm === 'function'
      ? window.confirm(msg)
      : false,
  loadFn,
} = {}) {
  const label = presetName || 'this saved preset';
  const message = `Load environment preset "${label}"? This replaces the active campus environment and may mark previously trained policies stale.`;
  if (!confirmFn(message)) {
    return { cancelled: true, result: null };
  }
  const result = await loadFn();
  return { cancelled: false, result };
}

export function formatEnvironmentValidation(report) {
  if (!report || typeof report !== 'object') {
    return {
      tone: 'error',
      badge: 'Unavailable',
      summary: 'Validation report could not be read.',
      errors: [],
      warnings: [],
      reachabilityText: '',
    };
  }
  const ready = Boolean(report.ready);
  const errors = Array.isArray(report.errors) ? report.errors.map((e) => e?.message).filter(Boolean) : [];
  const warnings = Array.isArray(report.warnings) ? report.warnings.map((w) => w?.message).filter(Boolean) : [];
  const checks = report.checks || {};
  const reachableBins = Number.isFinite(checks.reachable_collection_points)
    ? checks.reachable_collection_points
    : 0;
  const totalBins = Number.isFinite(checks.active_collection_points)
    ? checks.active_collection_points
    : 0;
  const chargerText = checks.charging_station_reachable ? 'Charger reachable' : 'Charger unreachable';
  const reachabilityText = `${reachableBins}/${totalBins} bins reachable · ${chargerText}`;

  return {
    tone: ready ? (warnings.length > 0 ? 'warning' : 'ready') : 'error',
    badge: ready ? 'Ready' : 'Not ready',
    summary:
      report.summary ||
      (ready
        ? 'Environment is valid and ready for training and autonomous simulation.'
        : 'Environment has blocking issues that must be resolved.'),
    errors,
    warnings,
    reachabilityText,
  };
}
