import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  FlaskConical,
  Map as MapIcon,
  RefreshCw,
  SlidersHorizontal,
} from 'lucide-react';
import {
  fetchActiveAutonomousSession,
  fetchConfig,
  fetchGraph,
  fetchPolicies,
  fetchTrainingStatus,
  validateActiveEnvironment,
} from '../api/client.js';
import {
  MAP_H as H,
  MAP_W as W,
  createMapProjection,
  edgeKey,
  ringsToSvgPath,
} from '../utils/mapProjection.js';
import { deriveAgentReadiness, summarizeActiveEnvironment } from '../utils/homeHelpers.js';

export default function HomeOverview({ onNavigate }) {
  const [graph, setGraph] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [envValidation, setEnvValidation] = useState(null);
  const [policiesResp, setPoliciesResp] = useState(null);
  const [trainStatus, setTrainStatus] = useState(null);
  const [activeAutonomous, setActiveAutonomous] = useState(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState(null);

  async function loadOverview() {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [g, c, val, pol, tr, auto] = await Promise.all([
        fetchGraph(),
        fetchConfig(),
        validateActiveEnvironment().catch(() => null),
        fetchPolicies(),
        fetchTrainingStatus(),
        fetchActiveAutonomousSession().catch(() => null),
      ]);
      setGraph(g);
      setCfg(c);
      setEnvValidation(val);
      setPoliciesResp(pol);
      setTrainStatus(tr);
      setActiveAutonomous(auto);
    } catch (err) {
      setErrorMsg(err?.message || 'Could not load EcoSweep overview from backend.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadOverview();
  }, []);

  const projection = useMemo(() => createMapProjection(graph), [graph]);
  const nodeMap = useMemo(
    () => new Map((graph?.nodes || []).map((n) => [n.id, n])),
    [graph]
  );

  const envSummary = useMemo(
    () => summarizeActiveEnvironment(cfg, graph, envValidation),
    [cfg, graph, envValidation]
  );

  const readiness = useMemo(
    () =>
      deriveAgentReadiness({
        policiesResp,
        trainStatus,
        activeAutonomous,
        envValidation,
      }),
    [policiesResp, trainStatus, activeAutonomous, envValidation]
  );

  const activeSim = activeAutonomous?.active ? activeAutonomous.session : null;

  return (
    <div className="page home-page">
      <header className="topbar">
        <div className="header-left">
          <div className="brand">
            <div className="brand-mark">
              <MapIcon size={16} />
            </div>
            <div>
              <b>EcoSweep</b>
              <span>CAMPUS OPERATIONS OVERVIEW</span>
            </div>
          </div>
        </div>
        <div className="header-right">
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={loadOverview}
            disabled={loading}
          >
            <RefreshCw size={13} />
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </header>

      <main className="home-main">
        <section className="home-hero">
          <div>
            <span className="eyebrow">KIET CAMPUS · AUTONOMOUS WASTE COLLECTION</span>
            <h1>Campus waste collection, made autonomous.</h1>
            <p className="home-subtitle">
              Configure the campus map, train a tabular Q-learning agent, and run
              safety-supervised autonomous collection missions.
            </p>
          </div>
          <div className="home-hero-cta">
            <button
              type="button"
              className="btn-primary"
              onClick={() => onNavigate(readiness.nextStep.route)}
            >
              {readiness.nextStep.label}
              <ArrowRight size={15} />
            </button>
          </div>
        </section>

        {errorMsg && (
          <div className="error-banner" role="alert">
            <AlertCircle size={16} />
            <span>{errorMsg}</span>
            <button type="button" onClick={loadOverview}>
              Retry
            </button>
          </div>
        )}

        <section className="home-grid" aria-label="Environment and Agent Readiness">
          <article className="panel-card home-card">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 1 · ACTIVE ENVIRONMENT</span>
                <h2>Campus Environment</h2>
              </div>
              {envSummary.ready !== null && (
                <span
                  className={`validation-badge ${envSummary.ready ? 'ready' : 'error'}`}
                >
                  {envSummary.ready ? 'Ready' : 'Needs attention'}
                </span>
              )}
            </div>

            <div className="home-minimap-wrap">
              {graph && projection ? (
                <svg
                  className="home-minimap"
                  viewBox={`0 0 ${W} ${H}`}
                  aria-label="Campus environment mini-map"
                >
                  {(graph.buildings || []).map((b) =>
                    (b.polygons || []).map((rings, pIdx) => (
                      <path
                        key={`${b.id || b.name}-${pIdx}`}
                        d={ringsToSvgPath(rings, projection)}
                        className="minimap-building"
                      />
                    ))
                  )}
                  {(graph.edges || []).map((e) => {
                    const a = nodeMap.get(e.from);
                    const b = nodeMap.get(e.to);
                    if (!a || !b) return null;
                    const pa = projection(a);
                    const pb = projection(b);
                    const cond = cfg?.edge_conditions?.[edgeKey(e.from, e.to)] || 'normal';
                    return (
                      <line
                        key={`${e.from}-${e.to}`}
                        x1={pa.x}
                        y1={pa.y}
                        x2={pb.x}
                        y2={pb.y}
                        className={`minimap-edge ${cond}`}
                      />
                    );
                  })}
                  {(cfg?.collection_points || []).map((pt) => {
                    const n = nodeMap.get(pt.node_id);
                    if (!n) return null;
                    const p = projection(n);
                    return <circle key={pt.id} cx={p.x} cy={p.y} r={8} className="minimap-bin" />;
                  })}
                  {cfg?.charging_station?.node_id && nodeMap.get(cfg.charging_station.node_id) && (() => {
                    const n = nodeMap.get(cfg.charging_station.node_id);
                    const p = projection(n);
                    return <circle cx={p.x} cy={p.y} r={9} className="minimap-charger" />;
                  })()}
                </svg>
              ) : (
                <div className="home-minimap-empty">Loading campus map…</div>
              )}
            </div>

            <div className="home-stat-row">
              <div>
                <span>Bins</span>
                <b>{envSummary.binCount}</b>
              </div>
              <div>
                <span>Blocked paths</span>
                <b>{envSummary.blockedCount}</b>
              </div>
              <div>
                <span>Slippery paths</span>
                <b>{envSummary.slipperyCount}</b>
              </div>
              <div>
                <span>Graph nodes</span>
                <b>{envSummary.nodeCount}</b>
              </div>
            </div>

            <div className="home-card-footer">
              <span className="home-muted">
                {envSummary.validationSummary || 'Active campus configuration loaded.'}
              </span>
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => onNavigate('studio')}
              >
                <SlidersHorizontal size={13} />
                Edit
              </button>
            </div>
          </article>

          <article className="panel-card home-card">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">STEP 2 &amp; 3 · AGENT READINESS</span>
                <h2>Agent &amp; Mission Status</h2>
              </div>
              <span className={`readiness-pill tone-${readiness.tone}`}>
                {readiness.status}
              </span>
            </div>

            <p className="home-readiness-detail">{readiness.detail}</p>

            <div className="home-activity-box">
              <h3>Current Backend Activity</h3>
              <ul>
                <li>
                  <FlaskConical size={14} />
                  <span>
                    Training status:{' '}
                    <b>
                      {trainStatus?.active
                        ? `Active (${trainStatus?.active_job?.status || 'RUNNING'})`
                        : 'Idle'}
                    </b>
                  </span>
                </li>
                <li>
                  <Bot size={14} />
                  <span>
                    Autonomous session:{' '}
                    <b>
                      {activeSim
                        ? `${activeSim.status} · ${activeSim.bins_collected_count}/${activeSim.total_bins} bins`
                        : 'No active session'}
                    </b>
                  </span>
                </li>
                <li>
                  <CheckCircle2 size={14} />
                  <span>
                    Saved policies:{' '}
                    <b>{Array.isArray(policiesResp?.policies) ? policiesResp.policies.length : 0}</b>
                  </span>
                </li>
              </ul>
            </div>

            <div className="home-card-footer">
              <button
                type="button"
                className="btn-primary"
                onClick={() => onNavigate(readiness.nextStep.route)}
              >
                {readiness.nextStep.label}
                <ArrowRight size={14} />
              </button>
            </div>
          </article>
        </section>
      </main>
    </div>
  );
}
