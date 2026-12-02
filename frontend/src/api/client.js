export const API_BASE = 'http://127.0.0.1:8000/api';

export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(API_BASE + path, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    });
  } catch (err) {
    throw new ApiError(
      'Backend unavailable. Ensure the FastAPI server is running on http://127.0.0.1:8000.',
      0,
      err?.message || null
    );
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    if (!response.ok) {
      throw new ApiError(`Request failed with status ${response.status}`, response.status);
    }
    throw new ApiError('Invalid JSON response received from backend.', response.status);
  }

  if (!response.ok) {
    const detail = data?.detail || `Request failed with status ${response.status}`;
    throw new ApiError(detail, response.status, detail);
  }

  return data;
}

export function fetchGraph() {
  return apiRequest('/graph');
}

export function fetchConfig() {
  return apiRequest('/config');
}

export function fetchPolicies() {
  return apiRequest('/rl/policies');
}

export function startAutonomousSession(policyId, seed = 42) {
  return apiRequest('/simulation/autonomous/start', {
    method: 'POST',
    body: JSON.stringify({ policy_id: policyId, seed }),
  });
}

export function stepAutonomousSession(sessionId) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/step`, {
    method: 'POST',
  });
}

export function runAutonomousSession(sessionId, maxSteps = 25) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/run`, {
    method: 'POST',
    body: JSON.stringify({ max_steps: maxSteps }),
  });
}

export function pauseAutonomousSession(sessionId) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/pause`, {
    method: 'POST',
  });
}

export function resumeAutonomousSession(sessionId) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/resume`, {
    method: 'POST',
  });
}

export function stopAutonomousSession(sessionId) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/stop`, {
    method: 'POST',
  });
}

export function resetAutonomousSession(sessionId, seed = null) {
  const payload = seed === null || seed === undefined ? {} : { seed };
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}/reset`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getAutonomousSession(sessionId) {
  return apiRequest(`/simulation/autonomous/${encodeURIComponent(sessionId)}`);
}

export function fetchActiveAutonomousSession() {
  return apiRequest('/simulation/autonomous/active');
}

export function startTraining(params) {
  return apiRequest('/rl/train', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export function fetchTrainingStatus() {
  return apiRequest('/rl/train/status');
}

export function fetchTrainingJob(jobId) {
  return apiRequest(`/rl/train/${encodeURIComponent(jobId)}`);
}

export function cancelTrainingJob(jobId) {
  return apiRequest(`/rl/train/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
  });
}

export function startEvaluation(policyId, episodes = 100, seedStart = 10000) {
  return apiRequest('/rl/evaluate', {
    method: 'POST',
    body: JSON.stringify({
      policy_id: policyId,
      episodes,
      seed_start: seedStart,
    }),
  });
}

export function fetchEvaluationStatus() {
  return apiRequest('/rl/evaluate/status');
}

export function fetchEvaluationJob(evalJobId) {
  return apiRequest(`/rl/evaluate/${encodeURIComponent(evalJobId)}`);
}

export function fetchPolicyEvaluations(policyId) {
  return apiRequest(`/rl/policies/${encodeURIComponent(policyId)}/evaluations`);
}

export function fetchPolicyLatestEvaluationReport(policyId) {
  return apiRequest(`/rl/policies/${encodeURIComponent(policyId)}/evaluations/latest/report`);
}

export function approvePolicy(policyId) {
  return apiRequest(`/rl/policies/${encodeURIComponent(policyId)}/approve`, {
    method: 'POST',
  });
}

export function rejectPolicy(policyId, reason = null) {
  const payload = reason && String(reason).trim() ? { reason: String(reason).trim() } : {};
  return apiRequest(`/rl/policies/${encodeURIComponent(policyId)}/reject`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchEnvironmentPresets() {
  return apiRequest('/environments');
}

export function saveEnvironmentPreset(name, overwrite = false) {
  return apiRequest('/environments/save-as', {
    method: 'POST',
    body: JSON.stringify({ name, overwrite }),
  });
}

export function loadEnvironmentPreset(presetId) {
  return apiRequest('/environments/load', {
    method: 'POST',
    body: JSON.stringify({ preset_id: presetId }),
  });
}

export function validateActiveEnvironment() {
  return apiRequest('/environments/validate');
}

export function fetchPolicyTrainingHistory(policyId) {
  return apiRequest(`/rl/policies/${encodeURIComponent(policyId)}/training-history`);
}
