import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FlaskConical,
  Leaf,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Square,
  XCircle,
} from 'lucide-react';
import {
  ApiError,
  approvePolicy,
  cancelTrainingJob,
  fetchConfig,
  fetchEvaluationStatus,
  fetchGraph,
  fetchPolicies,
  fetchPolicyLatestEvaluationReport,
  fetchTrainingStatus,
  rejectPolicy,
  startEvaluation,
  startTraining,
} from '../api/client.js';
import {
  formatPolicyType,
  isPolicyEligible,
  shortenFingerprint,
} from '../utils/autonomousHelpers.js';
import {
  ACCEPTANCE_CRITERIA,
  ACTIVE_EVAL_JOB_STATUSES,
  ACTIVE_TRAINING_JOB_STATUSES,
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
} from '../utils/labHelpers.js';

const POLL_INTERVAL_MS = 1500;

export default function TrainingEvalLab({ navTabs }) {
  const [graph, setGraph] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [policiesData, setPoliciesData] = useState({
    active_env_fingerprint: null,
    policies: [],
  });
  const [selectedPolicyId, setSelectedPolicyId] = useState('');
  const selectedPolicyIdRef = useRef('');
  const selectPolicyId = useCallback((id) => {
    selectedPolicyIdRef.current = id;
    setSelectedPolicyId(id);
  }, []);

  const [trainForm, setTrainForm] = useState(DEFAULT_TRAINING_PARAMS);
  const [evalForm, setEvalForm] = useState(DEFAULT_EVAL_PARAMS);
  const [trainingJob, setTrainingJob] = useState(null);
  const [evalJob, setEvalJob] = useState(null);
  const [evalReport, setEvalReport] = useState(null);
  const [evalReportError, setEvalReportError] = useState(null);
  const [loadingReport, setLoadingReport] = useState(false);

  const [confirmAction, setConfirmAction] = useState(null); // null | 'approve' | 'reject'
  const [rejectReason, setRejectReason] = useState('');
  const [showFullFp, setShowFullFp] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);

  const [connected, setConnected] = useState(true);
  const [loadingInit, setLoadingInit] = useState(true);
  const [mutating, setMutating] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [recoveryNotice, setRecoveryNotice] = useState(null);
  const [statusMsg, setStatusMsg] = useState('Loading Training & Evaluation Lab…');

  const trainPollInFlightRef = useRef(false);
  const evalPollInFlightRef = useRef(false);

  const loadComparisonReport = useCallback(async (policy) => {
    if (
      !policy ||
      (!policy.latest_result_dir &&
        policy.evaluation_status !== 'completed' &&
        policy.evaluation_status !== 'passed')
    ) {
      setEvalReport(null);
      setEvalReportError(null);
      return;
    }
    setLoadingReport(true);
    setEvalReportError(null);
    try {
      const report = await fetchPolicyLatestEvaluationReport(policy.policy_id);
      if (selectedPolicyIdRef.current === policy.policy_id) {
        setEvalReport(report);
      }
    } catch (err) {
      if (selectedPolicyIdRef.current === policy.policy_id) {
        setEvalReport(null);
        setEvalReportError(err.message || 'Evaluation comparison report unavailable.');
      }
    } finally {
      setLoadingReport(false);
    }
  }, []);

  const refreshPolicies = useCallback(
    async (preferredPolicyId = null) => {
      const pRes = await fetchPolicies();
      setPoliciesData(pRes);
      const list = pRes.policies || [];
      const targetId = preferredPolicyId || selectedPolicyIdRef.current;
      let nextId = '';
      if (targetId && list.some((p) => p.policy_id === targetId)) {
        nextId = targetId;
      } else {
        const preferred =
          list.find((p) => p.status === 'TRAINED' && !p.is_stale) ||
          list.find((p) => isPolicyEligible(p)) ||
          list[list.length - 1];
        nextId = preferred?.policy_id || '';
      }
      selectPolicyId(nextId);
      const nextPolicy = list.find((p) => p.policy_id === nextId) || null;
      await loadComparisonReport(nextPolicy);
      return pRes;
    },
    [loadComparisonReport, selectPolicyId]
  );

  const loadInitialData = useCallback(async () => {
    setLoadingInit(true);
    try {
      const [g, c, pRes, trainRes, evalRes] = await Promise.all([
        fetchGraph(),
        fetchConfig(),
        fetchPolicies(),
        fetchTrainingStatus(),
        fetchEvaluationStatus(),
      ]);
      setGraph(g);
      setCfg(c);
      setPoliciesData(pRes);
      setTrainingJob(trainRes?.job || null);
      setTrainForm((prev) => resolveRecoveredTrainingForm(trainRes?.job, prev));
      setEvalJob(evalRes?.job || null);
      setConnected(true);
      setErrorMsg(null);
      const interruptedMsg = buildInterruptedJobsNotice(trainRes, evalRes);
      setRecoveryNotice(interruptedMsg);

      const list = pRes.policies || [];
      const current = selectedPolicyIdRef.current;
      let nextId = '';
      if (evalRes?.job?.policy_id && list.some((p) => p.policy_id === evalRes.job.policy_id)) {
        nextId = evalRes.job.policy_id;
      } else if (
        trainRes?.job?.policy_id &&
        list.some((p) => p.policy_id === trainRes.job.policy_id)
      ) {
        nextId = trainRes.job.policy_id;
      } else if (current && list.some((p) => p.policy_id === current)) {
        nextId = current;
      } else {
        const preferred =
          list.find((p) => isPolicyEligible(p)) ||
          list.find((p) => p.status === 'TRAINED' && !p.is_stale) ||
          list[0];
        nextId = preferred?.policy_id || '';
      }
      selectPolicyId(nextId);
      const nextPolicy = list.find((p) => p.policy_id === nextId) || null;
      await loadComparisonReport(nextPolicy);

      if (trainRes?.job && ACTIVE_TRAINING_JOB_STATUSES.has(trainRes.job.status)) {
        setStatusMsg(
          `Recovered active training job ${trainRes.job.job_id} (${formatTrainingStatusLabel(
            trainRes.job.status
          )}).`
        );
      } else if (evalRes?.job && ACTIVE_EVAL_JOB_STATUSES.has(evalRes.job.status)) {
        setStatusMsg(
          `Recovered active evaluation job ${evalRes.job.evaluation_job_id} (${evalRes.job.status}).`
        );
      } else if (interruptedMsg) {
        setStatusMsg(interruptedMsg);
      } else {
        setStatusMsg('Training & Evaluation Lab ready.');
      }
    } catch (err) {
      setConnected(err instanceof ApiError ? err.status !== 0 : false);
      const msg = err.message || 'Failed to load Training & Evaluation Lab data.';
      setErrorMsg(msg);
      setStatusMsg(msg);
    } finally {
      setLoadingInit(false);
    }
  }, [loadComparisonReport, selectPolicyId]);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  const isTrainingActive = Boolean(
    trainingJob && ACTIVE_TRAINING_JOB_STATUSES.has(trainingJob.status)
  );
  const isEvalActive = Boolean(evalJob && ACTIVE_EVAL_JOB_STATUSES.has(evalJob.status));

  // Poll active training job
  useEffect(() => {
    if (!isTrainingActive) return undefined;
    let cancelled = false;
    const id = setInterval(async () => {
      if (trainPollInFlightRef.current) return;
      trainPollInFlightRef.current = true;
      try {
        const res = await fetchTrainingStatus();
        if (cancelled) return;
        setConnected(true);
        const nextJob = res?.job || null;
        setTrainingJob(nextJob);
        if (nextJob && !ACTIVE_TRAINING_JOB_STATUSES.has(nextJob.status)) {
          setStatusMsg(
            `Training job ${nextJob.job_id} finished: ${formatTrainingStatusLabel(
              nextJob.status
            )}.`
          );
          await refreshPolicies(nextJob.policy_id);
        }
      } catch (err) {
        if (!cancelled) {
          setConnected(err instanceof ApiError ? err.status !== 0 : false);
          setErrorMsg(err.message || 'Training status poll failed.');
        }
      } finally {
        trainPollInFlightRef.current = false;
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [isTrainingActive, refreshPolicies]);

  // Poll active evaluation job
  useEffect(() => {
    if (!isEvalActive) return undefined;
    let cancelled = false;
    const id = setInterval(async () => {
      if (evalPollInFlightRef.current) return;
      evalPollInFlightRef.current = true;
      try {
        const res = await fetchEvaluationStatus();
        if (cancelled) return;
        setConnected(true);
        const nextJob = res?.job || null;
        setEvalJob(nextJob);
        if (nextJob && !ACTIVE_EVAL_JOB_STATUSES.has(nextJob.status)) {
          setStatusMsg(
            `Evaluation job ${nextJob.evaluation_job_id} finished: ${nextJob.status}.`
          );
          await refreshPolicies(nextJob.policy_id);
        }
      } catch (err) {
        if (!cancelled) {
          setConnected(err instanceof ApiError ? err.status !== 0 : false);
          setErrorMsg(err.message || 'Evaluation status poll failed.');
        }
      } finally {
        evalPollInFlightRef.current = false;
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [isEvalActive, refreshPolicies]);

  const policies = policiesData.policies || [];
  const selectedPolicy = useMemo(
    () => policies.find((p) => p.policy_id === selectedPolicyId) || null,
    [policies, selectedPolicyId]
  );

  const governance = useMemo(
    () => getPolicyGovernanceState(selectedPolicy, isEvalActive),
    [selectedPolicy, isEvalActive]
  );

  const trainValidation = useMemo(() => validateTrainingParams(trainForm), [trainForm]);
  const evalValidation = useMemo(() => validateEvalParams(evalForm), [evalForm]);

  const cumulativeRates = useMemo(() => computeCumulativeRates(trainingJob), [trainingJob]);
  const jobStoredCfg = useMemo(
    () => formatStoredTrainingConfig(trainingJob?.training_config),
    [trainingJob]
  );
  const policyStoredCfg = useMemo(
    () => formatStoredTrainingConfig(selectedPolicy?.training_config),
    [selectedPolicy]
  );

  async function handleSelectPolicy(policy) {
    selectPolicyId(policy.policy_id);
    setConfirmAction(null);
    setRejectReason('');
    await loadComparisonReport(policy);
  }

  async function handleStartTraining(e) {
    e.preventDefault();
    if (!trainValidation.valid || isTrainingActive || mutating) return;
    setMutating(true);
    setErrorMsg(null);
    try {
      const job = await startTraining(trainValidation.parsed);
      setTrainingJob(job);
      setStatusMsg(
        `Started training job ${job.job_id} for policy ${job.policy_id} (${job.total_episodes} episodes).`
      );
      await refreshPolicies(job.policy_id);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to start training.');
    } finally {
      setMutating(false);
    }
  }

  async function handleCancelTraining() {
    if (!trainingJob?.job_id || mutating) return;
    setMutating(true);
    setErrorMsg(null);
    try {
      const updated = await cancelTrainingJob(trainingJob.job_id);
      setTrainingJob(updated);
      setStatusMsg(
        updated.status === 'CANCELLED'
          ? `Training job ${updated.job_id} cancelled.`
          : `Cancellation requested for ${updated.job_id}; waiting for current episode to finish.`
      );
    } catch (err) {
      setErrorMsg(err.message || 'Failed to cancel training.');
    } finally {
      setMutating(false);
    }
  }

  async function handleStartEvaluation(e) {
    e.preventDefault();
    if (!selectedPolicy || !governance.canEvaluate || !evalValidation.valid || mutating) return;
    setMutating(true);
    setErrorMsg(null);
    setConfirmAction(null);
    try {
      const job = await startEvaluation(
        selectedPolicy.policy_id,
        evalValidation.parsed.episodes,
        evalValidation.parsed.seed_start
      );
      setEvalJob(job);
      setStatusMsg(
        `Started independent evaluation ${job.evaluation_job_id} for ${selectedPolicy.policy_id}.`
      );
      await refreshPolicies(selectedPolicy.policy_id);
    } catch (err) {
      setErrorMsg(err.message || 'Failed to start evaluation.');
    } finally {
      setMutating(false);
    }
  }

  async function handleConfirmGovernance() {
    if (!selectedPolicy || !confirmAction || mutating) return;
    setMutating(true);
    setErrorMsg(null);
    try {
      if (confirmAction === 'approve') {
        const updated = await approvePolicy(selectedPolicy.policy_id);
        setStatusMsg(
          `Policy ${updated.policy_id} approved. It is now selectable in Autonomous Mission.`
        );
      } else if (confirmAction === 'reject') {
        const updated = await rejectPolicy(selectedPolicy.policy_id, rejectReason);
        setStatusMsg(`Policy ${updated.policy_id} permanently rejected.`);
      }
      setConfirmAction(null);
      setRejectReason('');
      await refreshPolicies(selectedPolicy.policy_id);
    } catch (err) {
      setErrorMsg(err.message || `Failed to ${confirmAction} policy.`);
    } finally {
      setMutating(false);
    }
  }

  const activeFp = policiesData.active_env_fingerprint;
  const trainRollingWin = trainingJob?.training_config?.rolling_window || 100;
  const trainSummary = trainingJob?.result_summary || null;

  const qMetrics = evalReport?.q_learning || selectedPolicy?.evaluation_metrics || null;
  const bMetrics = evalReport?.baseline || null;
  const cmpMetrics = evalReport?.comparison || null;
  const evalCfg = evalReport?.config || null;

  const headerStatusText = isTrainingActive
    ? `TRAINING · ${formatTrainingStatusLabel(trainingJob?.status).toUpperCase()}`
    : isEvalActive
    ? `EVALUATING · ${evalJob?.status}`
    : 'LAB IDLE';

  return (
    <div className="app">
      <header>
        <div className="brand-group">
          <div className="brand">
            <div className="brand-mark">
              <Leaf size={18} />
            </div>
            <div>
              <b>EcoSweep</b>
              <span>TRAINING &amp; EVALUATION LAB</span>
            </div>
          </div>
          {navTabs}
        </div>
        <div className="header-right">
          <span className="status-pill">
            <span className={`live-dot ${connected ? '' : 'offline'}`} />
            {connected ? 'BACKEND CONNECTED' : 'BACKEND UNAVAILABLE'}
          </span>
          <span
            className={`session-badge ${
              isTrainingActive || isEvalActive ? 'status-running' : 'status-none'
            }`}
          >
            {headerStatusText}
          </span>
        </div>
      </header>

      <main>
        <section className="intro">
          <div>
            <div className="eyebrow">CAMPUS ROBOTICS / PHASE 2-A · RL LIFECYCLE &amp; GOVERNANCE</div>
            <h1>Training &amp; Evaluation Lab</h1>
            <p>
              Configure Q-learning training runs, monitor in-sample progress, run independent
              paired-seed evaluations against the rule-based baseline, and perform manual
              policy approval.
            </p>
          </div>
          <div className="mission-meta-pills">
            <div className="meta-pill">
              <span>ENVIRONMENT SNAPSHOT</span>
              <b>
                {graph ? `${graph.nodes?.length || 0} nodes` : '—'} ·{' '}
                {cfg ? `${cfg.collection_points?.length || 0} bins` : '—'}
              </b>
            </div>
            <div className="meta-pill">
              <span>COMPATIBILITY ID</span>
              <b title={activeFp || ''}>
                {showFullFp ? activeFp || '—' : shortenFingerprint(activeFp)}
              </b>
              {activeFp && (
                <button
                  type="button"
                  className="fp-toggle"
                  onClick={() => setShowFullFp((v) => !v)}
                >
                  {showFullFp ? 'Hide' : 'Full'}
                </button>
              )}
            </div>
          </div>
        </section>

        {errorMsg && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} />
            <span>{errorMsg}</span>
            <button type="button" onClick={loadInitialData}>
              Retry
            </button>
          </div>
        )}

        {recoveryNotice && (
          <div className="lab-inline-alert warn" role="status">
            {recoveryNotice}
          </div>
        )}

        <div className="lab-status-bar" aria-live="polite">
          <span>{loadingInit ? 'Loading lab state…' : statusMsg}</span>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={loadInitialData}
            disabled={loadingInit || mutating}
          >
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>

        {/* Band 1: Training Configuration + Training Monitor */}
        <section className="lab-grid" aria-label="Q-Learning Training">
          {/* A. Training Configuration */}
          <div className="panel-card">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 1 · TRAINING CONFIGURATION</span>
                <h2>Q-Learning Parameters</h2>
              </div>
              <FlaskConical size={18} className="icon-forest" />
            </div>
            <p className="panel-note">
              The agent learns by trying actions and improving its decisions over many practice
              runs on a snapshot of the active campus environment.
            </p>

            <form onSubmit={handleStartTraining} className="lab-form-grid">
              <label className="lab-field lab-field-full">
                <span>Episodes (1–100,000)</span>
                <input
                  type="number"
                  min={1}
                  max={100000}
                  step={1}
                  value={trainForm.episodes}
                  onChange={(e) => setTrainForm({ ...trainForm, episodes: e.target.value })}
                  disabled={isTrainingActive || mutating}
                />
              </label>

              <div className="lab-advanced-toggle-row">
                <button
                  type="button"
                  className="lab-advanced-toggle"
                  aria-expanded={showAdvanced}
                  onClick={() => setShowAdvanced((v) => !v)}
                >
                  <span>{showAdvanced ? 'Hide Advanced Settings' : 'Advanced Settings'}</span>
                  <small>
                    α={trainForm.alpha}, γ={trainForm.gamma}, ε={trainForm.initial_epsilon}→
                    {trainForm.min_epsilon}, seed={trainForm.seed}
                  </small>
                </button>
              </div>

              {showAdvanced && (
                <>
                  <label className="lab-field">
                    <span>Learning Rate α (0–1]</span>
                    <input
                      type="number"
                      min={0.0001}
                      max={1}
                      step="any"
                      value={trainForm.alpha}
                      onChange={(e) => setTrainForm({ ...trainForm, alpha: e.target.value })}
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Discount Factor γ [0–1]</span>
                    <input
                      type="number"
                      min={0}
                      max={1}
                      step={0.01}
                      value={trainForm.gamma}
                      onChange={(e) => setTrainForm({ ...trainForm, gamma: e.target.value })}
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Initial Epsilon [0–1]</span>
                    <input
                      type="number"
                      min={0}
                      max={1}
                      step={0.05}
                      value={trainForm.initial_epsilon}
                      onChange={(e) =>
                        setTrainForm({ ...trainForm, initial_epsilon: e.target.value })
                      }
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Min Epsilon [0–initial]</span>
                    <input
                      type="number"
                      min={0}
                      max={1}
                      step={0.01}
                      value={trainForm.min_epsilon}
                      onChange={(e) => setTrainForm({ ...trainForm, min_epsilon: e.target.value })}
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Decay Episodes (1–episodes)</span>
                    <input
                      type="number"
                      min={1}
                      step={1}
                      value={trainForm.decay_episodes}
                      onChange={(e) =>
                        setTrainForm({ ...trainForm, decay_episodes: e.target.value })
                      }
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Checkpoint Interval (&gt;=1)</span>
                    <input
                      type="number"
                      min={1}
                      step={1}
                      value={trainForm.checkpoint_interval}
                      onChange={(e) =>
                        setTrainForm({ ...trainForm, checkpoint_interval: e.target.value })
                      }
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Rolling Window (&gt;=1)</span>
                    <input
                      type="number"
                      min={1}
                      step={1}
                      value={trainForm.rolling_window}
                      onChange={(e) =>
                        setTrainForm({ ...trainForm, rolling_window: e.target.value })
                      }
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Random Seed</span>
                    <input
                      type="number"
                      step={1}
                      value={trainForm.seed}
                      onChange={(e) => setTrainForm({ ...trainForm, seed: e.target.value })}
                      disabled={isTrainingActive || mutating}
                    />
                  </label>
                </>
              )}

              {!trainValidation.valid && (
                <div className="lab-validation-list" role="alert">
                  {trainValidation.errors.map((err) => (
                    <div key={err}>{err}</div>
                  ))}
                </div>
              )}

              <div className="lab-form-actions">
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={!trainValidation.valid || isTrainingActive || mutating}
                >
                  <Play size={14} />
                  {isTrainingActive ? 'Training Active…' : 'Start Training'}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setTrainForm(DEFAULT_TRAINING_PARAMS)}
                  disabled={isTrainingActive || mutating}
                >
                  Reset Defaults
                </button>
              </div>
            </form>
          </div>

          {/* B. Training Monitor */}
          <div className="panel-card" aria-live="polite">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 2 · IN-SAMPLE TRAINING MONITOR</span>
                <h2>Training Job Progress</h2>
              </div>
              <span
                className={`policy-status-tag status-${(
                  trainingJob?.status || 'IDLE'
                ).toLowerCase()}`}
              >
                {formatTrainingStatusLabel(trainingJob?.status)}
              </span>
            </div>
            <p className="panel-note">
              In-sample learning metrics only (exploratory ε-greedy). Never treat training metrics
              as independent evaluation.
            </p>

            {!trainingJob ? (
              <div className="empty-note">
                No training job in memory. Configure parameters on the left and click{' '}
                <b>Start Training</b>.
              </div>
            ) : (
              <div className="lab-monitor-body">
                <div className="lab-kv-strip">
                  <div>
                    <span>JOB ID</span>
                    <b>{trainingJob.job_id}</b>
                  </div>
                  <div>
                    <span>POLICY ID</span>
                    <b>{trainingJob.policy_id}</b>
                  </div>
                  <div>
                    <span>EPISODES</span>
                    <b>
                      {trainingJob.current_episode} / {trainingJob.total_episodes}
                    </b>
                  </div>
                </div>

                <div className="lab-stored-config" aria-label="Submitted training configuration">
                  <div className="lab-stored-config-title">
                    Submitted Training Configuration (Stored Job Metadata)
                  </div>
                  {jobStoredCfg.available ? (
                    <div className="lab-stored-config-grid">
                      {jobStoredCfg.items.map((item) => (
                        <div key={item.label}>
                          <span>{item.label}</span>
                          <b>{item.value}</b>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="lab-hint">Stored training configuration unavailable.</div>
                  )}
                </div>

                <div className="lab-progress-wrap">
                  <div className="lab-progress-bar">
                    <div
                      className="lab-progress-fill"
                      style={{
                        width: `${Math.min(100, Math.max(0, trainingJob.progress_percentage || 0))}%`,
                      }}
                    />
                  </div>
                  <span className="lab-progress-pct">
                    {Number(trainingJob.progress_percentage || 0).toFixed(1)}%
                  </span>
                </div>

                <div className="lab-metrics-split">
                  <div className="lab-metric-group">
                    <h4>Rolling / Current (Window = {trainRollingWin})</h4>
                    <div className="lab-metric-row">
                      <span>Current Epsilon (ε)</span>
                      <b>{formatMetricValue(trainingJob.current_epsilon)}</b>
                    </div>
                    <div className="lab-metric-row">
                      <span>Recent Rolling Avg Reward</span>
                      <b>{formatMetricValue(trainingJob.recent_rolling_reward)}</b>
                    </div>
                    {trainSummary && (
                      <>
                        <div className="lab-metric-row">
                          <span>Final Rolling Completion</span>
                          <b>
                            {formatMetricValue(
                              trainSummary[`final_rolling_completion_rate_${trainRollingWin}`],
                              'pct'
                            )}
                          </b>
                        </div>
                        <div className="lab-metric-row">
                          <span>Final Rolling Depletion</span>
                          <b>
                            {formatMetricValue(
                              trainSummary[
                                `final_rolling_battery_depletion_rate_${trainRollingWin}`
                              ],
                              'pct'
                            )}
                          </b>
                        </div>
                        <div className="lab-metric-row">
                          <span>Q-Table Entries</span>
                          <b>{formatMetricValue(trainSummary.q_table_size, 'int')}</b>
                        </div>
                      </>
                    )}
                  </div>

                  <div className="lab-metric-group">
                    <h4>Cumulative (Episodes 1..{trainingJob.current_episode || 0})</h4>
                    <div className="lab-metric-row">
                      <span>Completed Episodes</span>
                      <b>{formatMetricValue(trainingJob.completed_episodes_count, 'int')}</b>
                    </div>
                    <div className="lab-metric-row">
                      <span>Cumulative Completion Rate</span>
                      <b>{formatMetricValue(cumulativeRates.cumulativeCompletionRate, 'pct')}</b>
                    </div>
                    <div className="lab-metric-row">
                      <span>Battery Depletions</span>
                      <b>{formatMetricValue(trainingJob.battery_depleted_count, 'int')}</b>
                    </div>
                    <div className="lab-metric-row">
                      <span>Cumulative Depletion Rate</span>
                      <b>{formatMetricValue(cumulativeRates.cumulativeDepletionRate, 'pct')}</b>
                    </div>
                  </div>
                </div>

                {trainingJob.status === 'CANCEL_REQUESTED' && (
                  <div className="lab-inline-alert warn">
                    Cancellation requested — waiting for the current episode to complete before
                    stopping.
                  </div>
                )}
                {trainingJob.status === 'CANCELLED' && (
                  <div className="lab-inline-alert warn">
                    Training cancelled by user. No final checkpoint was promoted to TRAINED.
                  </div>
                )}
                {trainingJob.status === 'FAILED' && trainingJob.error_message && (
                  <div className="lab-inline-alert error">
                    Training failed: {trainingJob.error_message}
                  </div>
                )}

                <div className="lab-form-actions">
                  {(trainingJob.status === 'QUEUED' || trainingJob.status === 'RUNNING') && (
                    <button
                      type="button"
                      className="btn-danger"
                      onClick={handleCancelTraining}
                      disabled={mutating}
                    >
                      <Square size={14} />
                      Cancel Training
                    </button>
                  )}
                  {trainingJob.status === 'CANCEL_REQUESTED' && (
                    <button type="button" className="btn-secondary" disabled>
                      Cancellation Requested…
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Band 2: Policy Registry + Independent Evaluation vs Governance */}
        <section className="lab-grid" aria-label="Independent Evaluation and Policy Governance">
          {/* C. Policy Registry & Independent Evaluation */}
          <div className="panel-card">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 3 · INDEPENDENT PAIRED-SEED EVALUATION</span>
                <h2>Policy Registry &amp; Baseline Comparison</h2>
              </div>
            </div>

            <div className="lab-policy-selector">
              <div className="lab-subhead">
                <span>Registered Policies ({policies.length})</span>
                <span className="lab-hint">Select a policy to inspect or evaluate</span>
              </div>
              {policies.length === 0 ? (
                <div className="empty-note">
                  No policies registered yet. Complete a training job to register a policy.
                </div>
              ) : (
                <div className="policy-list">
                  {policies.map((p) => {
                    const eff = p.effective_status || (p.is_stale ? 'STALE' : p.status);
                    const isSelected = p.policy_id === selectedPolicyId;
                    return (
                      <button
                        key={p.policy_id}
                        type="button"
                        className={`policy-item ${isSelected ? 'selected' : ''} ${
                          p.is_stale ? 'stale' : ''
                        }`}
                        onClick={() => handleSelectPolicy(p)}
                      >
                        <div className="policy-item-top">
                          <b>{p.policy_id}</b>
                          <span className={`policy-status-tag status-${eff.toLowerCase()}`}>
                            {eff}
                          </span>
                        </div>
                        <div className="policy-item-meta">
                          <span>{formatPolicyType(p)}</span>
                          <span>Eval: {p.evaluation_status || 'not_evaluated'}</span>
                          <span>FP: {shortenFingerprint(p.env_fingerprint)}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Evaluation Launcher */}
            {selectedPolicy && (
              <form onSubmit={handleStartEvaluation} className="lab-eval-launcher">
                <div className="lab-subhead">
                  <span>Run Independent Evaluation (ε = 0.0, Frozen Q-Table)</span>
                </div>
                <div className="lab-eval-inputs">
                  <label className="lab-field">
                    <span>Eval Episodes (1–2,000)</span>
                    <input
                      type="number"
                      min={1}
                      max={2000}
                      step={1}
                      value={evalForm.episodes}
                      onChange={(e) => setEvalForm({ ...evalForm, episodes: e.target.value })}
                      disabled={!governance.canEvaluate || mutating}
                    />
                  </label>
                  <label className="lab-field">
                    <span>Paired Seed Start</span>
                    <input
                      type="number"
                      step={1}
                      value={evalForm.seed_start}
                      onChange={(e) => setEvalForm({ ...evalForm, seed_start: e.target.value })}
                      disabled={!governance.canEvaluate || mutating}
                    />
                  </label>
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={!governance.canEvaluate || !evalValidation.valid || mutating}
                  >
                    <Play size={14} />
                    {isEvalActive ? 'Evaluating…' : 'Run Evaluation'}
                  </button>
                </div>
                {!evalValidation.valid && (
                  <div className="lab-validation-list" role="alert">
                    {evalValidation.errors.map((err) => (
                      <div key={err}>{err}</div>
                    ))}
                  </div>
                )}
              </form>
            )}

            {/* Active Evaluation Progress */}
            {evalJob && (
              <div className="lab-eval-job-box" aria-live="polite">
                <div className="lab-subhead">
                  <span>
                    Latest Evaluation Job: <code>{evalJob.evaluation_job_id}</code>
                  </span>
                  <span className={`policy-status-tag status-${evalJob.status.toLowerCase()}`}>
                    {evalJob.status}
                  </span>
                </div>
                <div className="lab-progress-wrap">
                  <div className="lab-progress-bar">
                    <div
                      className="lab-progress-fill"
                      style={{
                        width: `${Math.min(100, Math.max(0, evalJob.progress_percentage || 0))}%`,
                      }}
                    />
                  </div>
                  <span className="lab-progress-pct">
                    {evalJob.current_episode} / {evalJob.total_episodes} (
                    {Number(evalJob.progress_percentage || 0).toFixed(0)}%)
                  </span>
                </div>
                {evalJob.status === 'FAILED' && evalJob.error_message && (
                  <div className="lab-inline-alert error">{evalJob.error_message}</div>
                )}
              </div>
            )}

            {/* Q-Learning vs Baseline Comparison Table */}
            <div className="lab-comparison-wrap">
              <div className="lab-subhead">
                <span>Q-Learning vs Rule-Based Baseline</span>
                {evalCfg?.eval_episodes ? (
                  <span className="lab-seed-badge">
                    {evalCfg.eval_episodes} paired seeds ({evalCfg.eval_seed_start}..
                    {Number(evalCfg.eval_seed_start) + Number(evalCfg.eval_episodes) - 1})
                  </span>
                ) : qMetrics?.episodes ? (
                  <span className="lab-seed-badge">{qMetrics.episodes} evaluation episodes</span>
                ) : null}
              </div>

              {loadingReport ? (
                <div className="empty-note">Loading comparison report…</div>
              ) : !qMetrics ? (
                <div className="empty-note">
                  No independent evaluation metrics recorded for the selected policy yet.
                </div>
              ) : (
                <>
                  {evalReportError && (
                    <div className="lab-inline-alert warn">
                      Baseline comparison report unavailable ({evalReportError}). Showing
                      registry Q-learning metrics only.
                    </div>
                  )}
                  <div className="table-scroll">
                    <table className="qtable lab-cmp-table">
                      <thead>
                        <tr>
                          <th>Metric</th>
                          <th className="num">Q-Learning</th>
                          <th className="num">Baseline</th>
                          <th className="num">Delta (Q − B)</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td>Completion Rate</td>
                          <td className="num">{formatMetricValue(qMetrics.completion_rate, 'pct')}</td>
                          <td className="num">{formatMetricValue(bMetrics?.completion_rate, 'pct')}</td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.completion_rate_delta, 'delta_pct')}
                          </td>
                        </tr>
                        <tr>
                          <td>Battery Depletion Rate</td>
                          <td className="num">
                            {formatMetricValue(qMetrics.battery_depletion_rate, 'pct')}
                          </td>
                          <td className="num">
                            {formatMetricValue(bMetrics?.battery_depletion_rate, 'pct')}
                          </td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.battery_depletion_rate_delta, 'delta_pct')}
                          </td>
                        </tr>
                        <tr>
                          <td>Max-Step Failures</td>
                          <td className="num">
                            {formatMetricValue(
                              qMetrics.failure_reason_breakdown?.max_steps_reached ?? 0,
                              'int'
                            )}
                          </td>
                          <td className="num">
                            {bMetrics
                              ? formatMetricValue(
                                  bMetrics.failure_reason_breakdown?.max_steps_reached ?? 0,
                                  'int'
                                )
                              : 'N/A'}
                          </td>
                          <td className="num">
                            {bMetrics
                              ? formatMetricValue(
                                  (qMetrics.failure_reason_breakdown?.max_steps_reached ?? 0) -
                                    (bMetrics.failure_reason_breakdown?.max_steps_reached ?? 0),
                                  'int'
                                )
                              : 'N/A'}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Bins Collected</td>
                          <td className="num">
                            {formatMetricValue(qMetrics.avg_bins_collected, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(bMetrics?.avg_bins_collected, 'num2')}
                          </td>
                          <td className="num">
                            {qMetrics.avg_bins_collected != null &&
                            bMetrics?.avg_bins_collected != null
                              ? formatMetricValue(
                                  qMetrics.avg_bins_collected - bMetrics.avg_bins_collected,
                                  'delta2'
                                )
                              : 'N/A'}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Reward</td>
                          <td className="num">{formatMetricValue(qMetrics.avg_reward, 'num2')}</td>
                          <td className="num">{formatMetricValue(bMetrics?.avg_reward, 'num2')}</td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.avg_reward_delta, 'delta2')}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Steps</td>
                          <td className="num">{formatMetricValue(qMetrics.avg_steps, 'num2')}</td>
                          <td className="num">{formatMetricValue(bMetrics?.avg_steps, 'num2')}</td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.avg_steps_delta, 'delta2')}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Distance (m)</td>
                          <td className="num">{formatMetricValue(qMetrics.avg_distance_m, 'num2')}</td>
                          <td className="num">
                            {formatMetricValue(bMetrics?.avg_distance_m, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.avg_distance_m_delta, 'delta2')}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Final Battery (%)</td>
                          <td className="num">
                            {formatMetricValue(qMetrics.avg_final_battery, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(bMetrics?.avg_final_battery, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.avg_final_battery_delta, 'delta2')}
                          </td>
                        </tr>
                        <tr>
                          <td>Avg Charging Actions</td>
                          <td className="num">
                            {formatMetricValue(qMetrics.avg_charging_actions, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(bMetrics?.avg_charging_actions, 'num2')}
                          </td>
                          <td className="num">
                            {formatMetricValue(cmpMetrics?.avg_charging_actions_delta, 'delta2')}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          </div>

          {/* D. Policy Governance & Autonomous Integration */}
          <div className="panel-card">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 4 · MANUAL GOVERNANCE GATE</span>
                <h2>Integrity, Criteria &amp; Approval</h2>
              </div>
              {selectedPolicy?.status === 'APPROVED' && !selectedPolicy?.is_stale ? (
                <ShieldCheck size={18} className="icon-forest" />
              ) : (
                <ShieldAlert size={18} className="icon-orange" />
              )}
            </div>

            {!selectedPolicy ? (
              <div className="empty-note">
                Select a policy from the registry to inspect checkpoint integrity, acceptance
                criteria, and approval controls.
              </div>
            ) : (
              <div className="lab-governance-body">
                <div className="lab-kv-strip">
                  <div>
                    <span>POLICY ID</span>
                    <b>{selectedPolicy.policy_id}</b>
                  </div>
                  <div>
                    <span>LIFECYCLE STATUS</span>
                    <b className={`status-text-${governance.effectiveStatus.toLowerCase()}`}>
                      {governance.effectiveStatus}
                      {selectedPolicy.status === 'APPROVED' && !selectedPolicy.is_stale
                        ? ' (Read-Only Reference)'
                        : ''}
                    </b>
                  </div>
                  <div>
                    <span>POLICY TYPE</span>
                    <b>{formatPolicyType(selectedPolicy)}</b>
                  </div>
                </div>

                <div className="lab-integrity-box">
                  <div className="lab-metric-row">
                    <span>Policy Fingerprint</span>
                    <code title={selectedPolicy.env_fingerprint}>
                      {shortenFingerprint(selectedPolicy.env_fingerprint)}
                    </code>
                  </div>
                  <div className="lab-metric-row">
                    <span>Environment Match</span>
                    <b className={governance.isStale ? 'text-warn' : 'text-ok'}>
                      {governance.isStale ? 'MISMATCH (STALE)' : 'MATCHES ACTIVE ENV'}
                    </b>
                  </div>
                  <div className="lab-metric-row">
                    <span>Evaluated Checkpoint SHA-256</span>
                    <code title={selectedPolicy.evaluated_checkpoint_sha256 || ''}>
                      {selectedPolicy.evaluated_checkpoint_sha256
                        ? shortenFingerprint(selectedPolicy.evaluated_checkpoint_sha256)
                        : 'Not evaluated'}
                    </code>
                  </div>
                  <div className="lab-metric-row">
                    <span>State / Safety Schema</span>
                    <code>
                      {selectedPolicy.state_schema_version} /{' '}
                      {selectedPolicy.safety_supervision_version}
                    </code>
                  </div>
                </div>

                <div className="lab-stored-config" aria-label="Policy stored training configuration">
                  <div className="lab-stored-config-title">
                    Stored Policy Training Config (Read-Only Metadata)
                  </div>
                  {policyStoredCfg.available ? (
                    <div className="lab-stored-config-grid">
                      {policyStoredCfg.items.map((item) => (
                        <div key={item.label}>
                          <span>{item.label}</span>
                          <b>{item.value}</b>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="lab-hint">Stored policy training configuration unavailable.</div>
                  )}
                </div>

                {/* Acceptance Criteria */}
                <div className="lab-criteria-box">
                  <h4>Evaluation Acceptance Criteria</h4>
                  <div className="lab-criteria-item">
                    <span>
                      Completion Rate &gt;={' '}
                      {(ACCEPTANCE_CRITERIA.min_completion_rate * 100).toFixed(0)}%
                    </span>
                    <b>
                      {qMetrics ? formatMetricValue(qMetrics.completion_rate, 'pct') : 'N/A'}{' '}
                      {qMetrics &&
                        (qMetrics.completion_rate >= ACCEPTANCE_CRITERIA.min_completion_rate ? (
                          <CheckCircle2 size={14} className="icon-ok" />
                        ) : (
                          <XCircle size={14} className="icon-warn" />
                        ))}
                    </b>
                  </div>
                  <div className="lab-criteria-item">
                    <span>
                      Battery Depletion &lt;={' '}
                      {(ACCEPTANCE_CRITERIA.max_battery_depletion_rate * 100).toFixed(0)}%
                    </span>
                    <b>
                      {qMetrics
                        ? formatMetricValue(qMetrics.battery_depletion_rate, 'pct')
                        : 'N/A'}{' '}
                      {qMetrics &&
                        (qMetrics.battery_depletion_rate <=
                        ACCEPTANCE_CRITERIA.max_battery_depletion_rate ? (
                          <CheckCircle2 size={14} className="icon-ok" />
                        ) : (
                          <XCircle size={14} className="icon-warn" />
                        ))}
                    </b>
                  </div>
                  {Array.isArray(selectedPolicy.criteria_failures) &&
                    selectedPolicy.criteria_failures.length > 0 && (
                      <div className="lab-inline-alert error">
                        {selectedPolicy.criteria_failures.map((f) => (
                          <div key={f}>{f}</div>
                        ))}
                      </div>
                    )}
                </div>

                {/* Explanation */}
                <div
                  className={`lab-inline-alert ${
                    governance.isStale ||
                    selectedPolicy.status === 'REJECTED' ||
                    selectedPolicy.status === 'FAILED'
                      ? 'warn'
                      : 'info'
                  }`}
                >
                  {governance.ineligibilityReason}
                </div>

                {/* Manual Governance Buttons + Confirmation */}
                <div className="lab-form-actions">
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={!governance.canApprove || mutating}
                    onClick={() => setConfirmAction('approve')}
                  >
                    <ShieldCheck size={14} />
                    Approve Policy
                  </button>
                  <button
                    type="button"
                    className="btn-danger"
                    disabled={!governance.canReject || mutating}
                    onClick={() => setConfirmAction('reject')}
                  >
                    <XCircle size={14} />
                    Reject Policy
                  </button>
                </div>

                {confirmAction && (
                  <div className="lab-confirm-box" role="region" aria-label="Confirm governance action">
                    <p>
                      {confirmAction === 'approve'
                        ? `Confirm manual approval of ${selectedPolicy.policy_id}? Approved policies become selectable in Autonomous Mission.`
                        : `Confirm permanent rejection of ${selectedPolicy.policy_id}? Rejected policies cannot be approved later.`}
                    </p>
                    {confirmAction === 'reject' && (
                      <label className="lab-field">
                        <span>Rejection Reason (optional)</span>
                        <input
                          type="text"
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                          placeholder="e.g., High battery depletion on slippery paths"
                        />
                      </label>
                    )}
                    <div className="lab-form-actions">
                      <button
                        type="button"
                        className={confirmAction === 'approve' ? 'btn-primary' : 'btn-danger'}
                        onClick={handleConfirmGovernance}
                        disabled={mutating}
                      >
                        {confirmAction === 'approve' ? 'Confirm Approve' : 'Confirm Reject'}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => {
                          setConfirmAction(null);
                          setRejectReason('');
                        }}
                        disabled={mutating}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                <div className="lab-autonomous-note">
                  <div>
                    <b>Autonomous Mission Integration</b>
                    <p>
                      Only policies that are <code>APPROVED</code> and match the active environment
                      fingerprint become selectable in Autonomous Mission. Approving a policy does
                      not automatically replace an active or currently selected autonomous policy.
                    </p>
                  </div>
                  <a href="#/autonomous" className="btn-secondary btn-compact">
                    Open Autonomous Mission
                    <ArrowRight size={13} />
                  </a>
                </div>
              </div>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
