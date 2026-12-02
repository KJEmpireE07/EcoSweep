import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  BarChart3,
  Bot,
  CheckCircle2,
  FlaskConical,
  GitCompare,
  RefreshCw,
} from 'lucide-react';
import {
  fetchActiveAutonomousSession,
  fetchPolicies,
  fetchPolicyLatestEvaluationReport,
  fetchPolicyTrainingHistory,
} from '../api/client.js';
import { formatMetricValue } from '../utils/labHelpers.js';
import { shortenFingerprint } from '../utils/autonomousHelpers.js';
import {
  buildChartPolyline,
  checkRunComparability,
  extractEvaluatedPolicies,
  summarizeTrainingSeries,
} from '../utils/resultsHelpers.js';

function MetricChart({ title, unit, explanation, series, valueKey, stroke, yMin = null, yMax = null }) {
  const W = 520;
  const H = 170;
  const chart = useMemo(
    () => buildChartPolyline(series, valueKey, { width: W, height: H, yMin, yMax }),
    [series, valueKey, yMin, yMax]
  );

  return (
    <article className="panel-card results-chart-card">
      <div className="panel-head">
        <div>
          <span className="panel-kicker">{unit}</span>
          <h3>{title}</h3>
        </div>
      </div>
      <p className="panel-note">{explanation}</p>
      {chart.empty ? (
        <div className="results-empty-chart">No episode history recorded for this policy.</div>
      ) : (
        <div className="results-svg-wrap">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="results-svg"
            role="img"
            aria-label={`${title} (${unit})`}
          >
            <line x1="36" y1="18" x2="36" y2={H - 18} className="chart-axis" />
            <line x1="36" y1={H - 18} x2={W - 36} y2={H - 18} className="chart-axis" />
            <text x="6" y="24" className="chart-label">
              {Number(chart.maxVal).toFixed(1)}
            </text>
            <text x="6" y={H - 18} className="chart-label">
              {Number(chart.minVal).toFixed(1)}
            </text>
            <polyline
              fill="none"
              stroke={stroke}
              strokeWidth="2.4"
              strokeLinejoin="round"
              strokeLinecap="round"
              points={chart.points}
            />
          </svg>
          <div className="results-axis-caption">
            <span>Episode {series[0]?.episode_start ?? 1}</span>
            <span>Episode {series[series.length - 1]?.episode_end ?? series.length}</span>
          </div>
        </div>
      )}
    </article>
  );
}

export default function ResultsDashboard() {
  const [tab, setTab] = useState('training'); // 'training' | 'missions' | 'compare'
  const [policiesData, setPoliciesData] = useState({ active_env_fingerprint: null, policies: [] });
  const [activeAuto, setActiveAuto] = useState(null);
  const [selectedPolicyId, setSelectedPolicyId] = useState('');
  const [trainingHistory, setTrainingHistory] = useState(null);
  const [historyError, setHistoryError] = useState(null);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [missionReport, setMissionReport] = useState(null);

  const [compareA, setCompareA] = useState('');
  const [compareB, setCompareB] = useState('');
  const [loadingInit, setLoadingInit] = useState(true);
  const [errorMsg, setErrorMsg] = useState(null);

  async function loadAll() {
    setLoadingInit(true);
    setErrorMsg(null);
    try {
      const [polResp, autoResp] = await Promise.all([
        fetchPolicies(),
        fetchActiveAutonomousSession().catch(() => null),
      ]);
      const list = Array.isArray(polResp?.policies) ? polResp.policies : [];
      setPoliciesData(polResp || { active_env_fingerprint: null, policies: [] });
      setActiveAuto(autoResp);

      if (list.length > 0) {
        const preferred =
          list.find((p) => p.eligible_for_autonomous) ||
          list.find((p) => p.evaluation_metrics) ||
          list[0];
        setSelectedPolicyId((cur) =>
          cur && list.some((p) => p.policy_id === cur) ? cur : preferred.policy_id
        );
        const evalList = extractEvaluatedPolicies(list);
        if (evalList.length >= 2) {
          setCompareA((cur) => cur || evalList[0].policy_id);
          setCompareB((cur) => cur || evalList[1].policy_id);
        } else if (list.length >= 2) {
          setCompareA((cur) => cur || list[0].policy_id);
          setCompareB((cur) => cur || list[1].policy_id);
        } else {
          setCompareA(list[0].policy_id);
          setCompareB(list[0].policy_id);
        }
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Could not load results from backend.');
    } finally {
      setLoadingInit(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (!selectedPolicyId) {
      setTrainingHistory(null);
      setMissionReport(null);
      return;
    }
    let cancelled = false;
    setLoadingHistory(true);
    setHistoryError(null);
    fetchPolicyTrainingHistory(selectedPolicyId)
      .then((res) => {
        if (!cancelled) setTrainingHistory(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setTrainingHistory(null);
          setHistoryError(err?.message || 'Training history unavailable for this policy.');
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingHistory(false);
      });

    fetchPolicyLatestEvaluationReport(selectedPolicyId)
      .then((rep) => {
        if (!cancelled) setMissionReport(rep);
      })
      .catch(() => {
        if (!cancelled) setMissionReport(null);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedPolicyId]);

  const policies = policiesData.policies || [];
  const evaluatedPolicies = useMemo(() => extractEvaluatedPolicies(policies), [policies]);
  const trainingSummary = useMemo(() => summarizeTrainingSeries(trainingHistory), [trainingHistory]);

  const policyA = useMemo(
    () => policies.find((p) => p.policy_id === compareA) || null,
    [policies, compareA]
  );
  const policyB = useMemo(
    () => policies.find((p) => p.policy_id === compareB) || null,
    [policies, compareB]
  );
  const comparability = useMemo(
    () => checkRunComparability(policyA, policyB),
    [policyA, policyB]
  );

  const activeSession = activeAuto?.active ? activeAuto.session : null;

  return (
    <div className="page">
      <header className="topbar">
        <div className="header-left">
          <div className="brand">
            <div className="brand-mark">
              <BarChart3 size={16} />
            </div>
            <div>
              <b>EcoSweep</b>
              <span>RESULTS &amp; ANALYTICS</span>
            </div>
          </div>
        </div>
        <div className="header-right">
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={loadAll}
            disabled={loadingInit}
          >
            <RefreshCw size={13} />
            {loadingInit ? 'Loading…' : 'Refresh'}
          </button>
        </div>
      </header>

      <main className="home-main">
        <section className="home-hero">
          <div>
            <span className="eyebrow">PHASE 5 · PERSISTED TRAINING, MISSIONS &amp; COMPARISONS</span>
            <h1>Results Dashboard</h1>
            <p className="home-subtitle">
              Inspect persisted Q-learning training curves, recorded evaluation mission metrics,
              and environment-verified run comparisons.
            </p>
          </div>
          <div className="results-tabs" role="tablist" aria-label="Results sections">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'training'}
              className={`results-tab ${tab === 'training' ? 'active' : ''}`}
              onClick={() => setTab('training')}
            >
              <FlaskConical size={14} />
              Training
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'missions'}
              className={`results-tab ${tab === 'missions' ? 'active' : ''}`}
              onClick={() => setTab('missions')}
            >
              <Bot size={14} />
              Missions
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'compare'}
              className={`results-tab ${tab === 'compare' ? 'active' : ''}`}
              onClick={() => setTab('compare')}
            >
              <GitCompare size={14} />
              Compare Runs
            </button>
          </div>
        </section>

        {errorMsg && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} />
            <span>{errorMsg}</span>
            <button type="button" onClick={loadAll}>
              Retry
            </button>
          </div>
        )}

        {tab === 'training' && (
          <section className="results-section" aria-label="Training Results">
            <div className="panel-card results-toolbar-card">
              <label className="results-select-field">
                <span>Policy Run</span>
                <select
                  value={selectedPolicyId}
                  onChange={(e) => setSelectedPolicyId(e.target.value)}
                  disabled={policies.length === 0}
                >
                  {policies.length === 0 && <option value="">No saved policies</option>}
                  {policies.map((p) => (
                    <option key={p.policy_id} value={p.policy_id}>
                      {p.policy_id} ({p.status})
                    </option>
                  ))}
                </select>
              </label>

              {trainingSummary && (
                <div className="results-kpi-strip">
                  <div>
                    <span>Episodes</span>
                    <b>{trainingSummary.episodesCount}</b>
                  </div>
                  <div>
                    <span>Bucket Size</span>
                    <b>{trainingSummary.bucketSize} ep</b>
                  </div>
                  <div>
                    <span>Reward (First → Last)</span>
                    <b>
                      {trainingSummary.initialReward} → {trainingSummary.finalReward}
                    </b>
                  </div>
                  <div>
                    <span>Completion (First → Last)</span>
                    <b>
                      {trainingSummary.initialCompletionPct}% →{' '}
                      {trainingSummary.finalCompletionPct}%
                    </b>
                  </div>
                </div>
              )}
            </div>

            {historyError && (
              <div className="lab-inline-alert warn" role="status">
                {historyError}
              </div>
            )}

            {loadingHistory ? (
              <div className="panel-card">Loading training history…</div>
            ) : (
              trainingHistory && (
                <div className="results-charts-grid">
                  <MetricChart
                    title="Episode Reward Trend"
                    unit="SCALAR REWARD / EPISODE BUCKET"
                    explanation="Average total episode reward per bucket. Higher values reflect more bin collections and fewer penalties."
                    series={trainingHistory.series}
                    valueKey="avg_reward"
                    stroke="#1f4d3a"
                  />
                  <MetricChart
                    title="Mission Completion Rate"
                    unit="FRACTION COMPLETED (0.0 – 1.0)"
                    explanation="Share of episodes in each bucket where all active campus bins were collected."
                    series={trainingHistory.series}
                    valueKey="completion_rate"
                    stroke="#1f4d3a"
                    yMin={0}
                    yMax={1}
                  />
                  <MetricChart
                    title="Battery Depletion Rate"
                    unit="FRACTION DEPLETED (0.0 – 1.0)"
                    explanation="Share of episodes in each bucket ending in BATTERY_DEPLETED before mission completion."
                    series={trainingHistory.series}
                    valueKey="depletion_rate"
                    stroke="#d97724"
                    yMin={0}
                    yMax={1}
                  />
                </div>
              )
            )}
          </section>
        )}

        {tab === 'missions' && (
          <section className="results-section" aria-label="Mission Results">
            {activeSession && (
              <article className="panel-card">
                <div className="panel-head">
                  <div>
                    <span className="panel-kicker">LIVE / RECENT AUTONOMOUS SESSION</span>
                    <h2>Session {activeSession.session_id}</h2>
                  </div>
                  <span className="validation-badge ready">{activeSession.status}</span>
                </div>
                <div className="results-kpi-strip">
                  <div>
                    <span>Bins Collected</span>
                    <b>
                      {activeSession.bins_collected_count}/{activeSession.total_bins}
                    </b>
                  </div>
                  <div>
                    <span>Steps</span>
                    <b>{activeSession.step_count}</b>
                  </div>
                  <div>
                    <span>Battery</span>
                    <b>{Number(activeSession.battery ?? 0).toFixed(1)}%</b>
                  </div>
                  <div>
                    <span>Safety Interventions</span>
                    <b>{activeSession.safety_interventions_count ?? 0}</b>
                  </div>
                </div>
              </article>
            )}

            <article className="panel-card">
              <div className="panel-head">
                <div>
                  <span className="panel-kicker">INDEPENDENT EVALUATION MISSIONS</span>
                  <h2>Evaluated Policy Mission Summary</h2>
                </div>
              </div>
              {evaluatedPolicies.length === 0 ? (
                <p className="panel-note">No evaluated mission reports recorded yet.</p>
              ) : (
                <div className="qtable-wrap">
                  <table className="qtable">
                    <thead>
                      <tr>
                        <th>Policy ID</th>
                        <th>Status</th>
                        <th className="num">Completion</th>
                        <th className="num">Depletion</th>
                        <th className="num">Avg Steps</th>
                        <th className="num">Avg Distance (m)</th>
                        <th>Environment</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evaluatedPolicies.map((p) => (
                        <tr key={p.policy_id}>
                          <td className="mono-val">{p.policy_id}</td>
                          <td>{p.status}</td>
                          <td className="num mono-val">
                            {formatMetricValue(p.evaluation_metrics?.completion_rate, 'pct')}
                          </td>
                          <td className="num mono-val">
                            {formatMetricValue(p.evaluation_metrics?.battery_depletion_rate, 'pct')}
                          </td>
                          <td className="num mono-val">
                            {formatMetricValue(p.evaluation_metrics?.avg_steps, 'num', 1)}
                          </td>
                          <td className="num mono-val">
                            {formatMetricValue(p.evaluation_metrics?.avg_distance_m, 'num', 1)}
                          </td>
                          <td className="mono-val">{shortenFingerprint(p.env_fingerprint)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {missionReport?.q_learning && (
                <p className="panel-note">
                  Selected policy ({selectedPolicyId}) latest report: {missionReport.q_learning.episodes}{' '}
                  paired episodes vs. baseline (completion{' '}
                  {formatMetricValue(missionReport.q_learning.completion_rate, 'pct')} vs.{' '}
                  {formatMetricValue(missionReport.baseline?.completion_rate, 'pct')}).
                </p>
              )}
            </article>
          </section>
        )}

        {tab === 'compare' && (
          <section className="results-section" aria-label="Compare Runs">
            <article className="panel-card">
              <div className="panel-head">
                <div>
                  <span className="panel-kicker">COMPARABILITY CHECK</span>
                  <h2>Compare Two Policy Runs</h2>
                </div>
              </div>

              <div className="results-compare-selectors">
                <label className="results-select-field">
                  <span>Run A</span>
                  <select value={compareA} onChange={(e) => setCompareA(e.target.value)}>
                    {policies.map((p) => (
                      <option key={p.policy_id} value={p.policy_id}>
                        {p.policy_id} ({shortenFingerprint(p.env_fingerprint)})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="results-select-field">
                  <span>Run B</span>
                  <select value={compareB} onChange={(e) => setCompareB(e.target.value)}>
                    {policies.map((p) => (
                      <option key={p.policy_id} value={p.policy_id}>
                        {p.policy_id} ({shortenFingerprint(p.env_fingerprint)})
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div
                className={`lab-inline-alert ${comparability.comparable ? 'ok' : 'warn'}`}
                role="status"
              >
                {comparability.comparable ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
                <span>{comparability.reason}</span>
              </div>

              {policyA && policyB && (
                <div className="qtable-wrap">
                  <table className="qtable">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        <th>Run A ({policyA.policy_id})</th>
                        <th>Run B ({policyB.policy_id})</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Status</td>
                        <td>{policyA.status}</td>
                        <td>{policyB.status}</td>
                      </tr>
                      <tr>
                        <td>Environment Snapshot</td>
                        <td className="mono-val">{shortenFingerprint(policyA.env_fingerprint)}</td>
                        <td className="mono-val">{shortenFingerprint(policyB.env_fingerprint)}</td>
                      </tr>
                      <tr>
                        <td>Completion Rate</td>
                        <td className="mono-val">
                          {formatMetricValue(policyA.evaluation_metrics?.completion_rate, 'pct')}
                        </td>
                        <td className="mono-val">
                          {formatMetricValue(policyB.evaluation_metrics?.completion_rate, 'pct')}
                        </td>
                      </tr>
                      <tr>
                        <td>Battery Depletion Rate</td>
                        <td className="mono-val">
                          {formatMetricValue(
                            policyA.evaluation_metrics?.battery_depletion_rate,
                            'pct'
                          )}
                        </td>
                        <td className="mono-val">
                          {formatMetricValue(
                            policyB.evaluation_metrics?.battery_depletion_rate,
                            'pct'
                          )}
                        </td>
                      </tr>
                      <tr>
                        <td>Avg Reward</td>
                        <td className="mono-val">
                          {formatMetricValue(policyA.evaluation_metrics?.avg_reward, 'num', 2)}
                        </td>
                        <td className="mono-val">
                          {formatMetricValue(policyB.evaluation_metrics?.avg_reward, 'num', 2)}
                        </td>
                      </tr>
                      <tr>
                        <td>Avg Steps</td>
                        <td className="mono-val">
                          {formatMetricValue(policyA.evaluation_metrics?.avg_steps, 'num', 1)}
                        </td>
                        <td className="mono-val">
                          {formatMetricValue(policyB.evaluation_metrics?.avg_steps, 'num', 1)}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              )}
            </article>
          </section>
        )}
      </main>
    </div>
  );
}
