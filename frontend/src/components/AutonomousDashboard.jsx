import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BatteryCharging,
  Bot,
  CheckCircle2,
  Cpu,
  Info,
  Leaf,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SkipForward,
  Square,
  Trash2,
  Zap,
} from 'lucide-react';
import {
  ApiError,
  fetchActiveAutonomousSession,
  fetchConfig,
  fetchGraph,
  fetchPolicies,
  getAutonomousSession,
  pauseAutonomousSession,
  resetAutonomousSession,
  resumeAutonomousSession,
  runAutonomousSession,
  startAutonomousSession,
  stepAutonomousSession,
  stopAutonomousSession,
} from '../api/client.js';
import {
  MAP_H as H,
  MAP_W as W,
  createMapProjection,
  edgeKey,
  placeBuildingLabels,
  placeMarkerLabels,
  ringsToSvgPath,
} from '../utils/mapProjection.js';
import { useMapViewport } from '../utils/useMapViewport.js';
import MapZoomControls from './MapZoomControls.jsx';
import {
  ACTIVE_STATUSES,
  TERMINAL_STATUSES,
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
} from '../utils/autonomousHelpers.js';

const POLL_INTERVAL_MS = 1500;
const LAST_SESSION_KEY = 'ecosweep_last_autonomous_session_id';

export default function AutonomousDashboard({ navTabs }) {
  const mapViewport = useMapViewport(W, H);
  const [summaryDismissed, setSummaryDismissed] = useState(false);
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
  const [session, setSession] = useState(null);
  const [pathNodes, setPathNodes] = useState([]);
  const [seed, setSeed] = useState(42);
  const [maxSteps, setMaxSteps] = useState(25);
  const [showFullFp, setShowFullFp] = useState(false);

  const [connected, setConnected] = useState(true);
  const [stepInFlight, setStepInFlight] = useState(false);
  const [runInFlight, setRunInFlight] = useState(false);
  const [controlInFlight, setControlInFlight] = useState(false);
  const [autoStepping, setAutoStepping] = useState(false);
  const [loadingInit, setLoadingInit] = useState(true);
  const [errorMsg, setErrorMsg] = useState(null);
  const [statusMsg, setStatusMsg] = useState('Select an approved policy to begin.');

  const stepInFlightRef = useRef(false);
  const runInFlightRef = useRef(false);
  const controlInFlightRef = useRef(false);
  const interruptedDuringRunRef = useRef(false);
  const sessionEpochRef = useRef(0);
  const anyBusy = stepInFlight || runInFlight || controlInFlight;

  const loadInitialData = useCallback(async () => {
    setLoadingInit(true);
    const loadEpoch = sessionEpochRef.current;
    try {
      const [g, c, pRes, activeRes] = await Promise.all([
        fetchGraph(),
        fetchConfig(),
        fetchPolicies(),
        fetchActiveAutonomousSession(),
      ]);
      setGraph(g);
      setCfg(c);
      setPoliciesData(pRes);
      setConnected(true);
      setErrorMsg(null);

      let recovered = resolveInitialSessionRecovery(activeRes);
      let lostSessionId = null;
      if (!recovered && typeof window !== 'undefined' && window.sessionStorage) {
        const savedSessionId = window.sessionStorage.getItem(LAST_SESSION_KEY);
        if (savedSessionId) {
          try {
            const prevSess = await getAutonomousSession(savedSessionId);
            if (prevSess?.session_id) {
              recovered = prevSess;
            }
          } catch (recErr) {
            if (recErr instanceof ApiError && recErr.status === 404) {
              window.sessionStorage.removeItem(LAST_SESSION_KEY);
              lostSessionId = savedSessionId;
            }
          }
        }
      }
      const eligible = (pRes.policies || []).filter(isPolicyEligible);
      const currentSelected = selectedPolicyIdRef.current;
      let nextSelectedId = '';
      if (recovered?.policy_id && eligible.some((p) => p.policy_id === recovered.policy_id)) {
        nextSelectedId = recovered.policy_id;
      } else if (currentSelected && eligible.some((p) => p.policy_id === currentSelected)) {
        nextSelectedId = currentSelected;
      } else {
        nextSelectedId = eligible[0]?.policy_id || '';
      }
      selectPolicyId(nextSelectedId);

      if (recovered && loadEpoch === sessionEpochRef.current) {
        sessionEpochRef.current += 1;
        setSession(recovered);
        setPathNodes(
          Array.isArray(recovered.path_history) && recovered.path_history.length > 0
            ? recovered.path_history
            : recovered.current_node
            ? [recovered.current_node]
            : []
        );
        setStatusMsg(
          TERMINAL_STATUSES.has(recovered.status)
            ? `Recovered completed/terminal session ${recovered.session_id} (${recovered.status}).`
            : `Recovered active session ${recovered.session_id} (${recovered.status}).`
        );
      } else if (loadEpoch === sessionEpochRef.current) {
        setStatusMsg(
          lostSessionId
            ? formatLostSessionNotice(lostSessionId)
            : nextSelectedId
            ? `Policy ${nextSelectedId} selected and ready to start.`
            : 'No approved eligible policy available.'
        );
      }
    } catch (err) {
      setConnected(err instanceof ApiError ? err.status !== 0 : false);
      const errText = err.message || 'Failed to load environment and policies.';
      setErrorMsg(errText);
      setStatusMsg(errText);
    } finally {
      setLoadingInit(false);
    }
  }, [selectPolicyId]);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  const refreshPoliciesOnly = useCallback(async ({ preserveStatusMsg = false } = {}) => {
    try {
      const pRes = await fetchPolicies();
      setPoliciesData(pRes);
      setConnected(true);
      if (!preserveStatusMsg) {
        setErrorMsg(null);
      }
      const eligible = (pRes.policies || []).filter(isPolicyEligible);
      const currentSelected = selectedPolicyIdRef.current;
      const nextSelectedId =
        currentSelected && eligible.some((p) => p.policy_id === currentSelected)
          ? currentSelected
          : eligible[0]?.policy_id || '';
      selectPolicyId(nextSelectedId);
      if (!preserveStatusMsg) {
        setStatusMsg(
          nextSelectedId
            ? `Policy ${nextSelectedId} selected and ready to start.`
            : 'No approved eligible policy available.'
        );
      }
    } catch (err) {
      setConnected(err instanceof ApiError ? err.status !== 0 : false);
      const errText = err.message || 'Failed to refresh policies.';
      setErrorMsg(errText);
      if (!preserveStatusMsg) {
        setStatusMsg(errText);
      }
    }
  }, [selectPolicyId]);

  // Poll active session conservatively; stop on terminal, 404, or unmount.
  useEffect(() => {
    const sid = session?.session_id;
    const st = session?.status;
    if (!sid || !st || !ACTIVE_STATUSES.has(st)) {
      return undefined;
    }

    const timer = setInterval(async () => {
      if (stepInFlightRef.current || runInFlightRef.current || controlInFlightRef.current) return;
      const pollEpoch = sessionEpochRef.current;
      try {
        const latest = await getAutonomousSession(sid);
        if (pollEpoch !== sessionEpochRef.current) return;
        setConnected(true);
        setSession(latest);
        if (latest.current_node) {
          setPathNodes((prev) => appendTransitionsToPath(prev, null, latest.current_node));
        }
      } catch (err) {
        if (pollEpoch !== sessionEpochRef.current) return;
        if (err instanceof ApiError && err.status === 404) {
          setErrorMsg(
            'Autonomous session expired or server restarted. Start a new mission.'
          );
          setSession((prev) =>
            prev ? { ...prev, status: 'STOPPED', terminal_reason: 'session_expired' } : null
          );
        } else if (err instanceof ApiError && err.status === 0) {
          setConnected(false);
          setErrorMsg(err.message);
        }
      }
    }, POLL_INTERVAL_MS);

    return () => clearInterval(timer);
  }, [session?.session_id, session?.status]);

  async function runMutatingAction(fn, { kind = 'step', onSuccess, resetPath = false } = {}) {
    if (stepInFlightRef.current || runInFlightRef.current || controlInFlightRef.current) return;
    sessionEpochRef.current += 1;
    if (kind === 'run') {
      runInFlightRef.current = true;
      interruptedDuringRunRef.current = false;
      setRunInFlight(true);
    } else {
      stepInFlightRef.current = true;
      setStepInFlight(true);
    }
    setErrorMsg(null);
    try {
      const next = await fn();
      setConnected(true);
      if (resetPath) {
        setPathNodes(next?.current_node ? [next.current_node] : []);
      } else {
        setPathNodes((prev) =>
          appendTransitionsToPath(prev, next?.transitions, next?.current_node)
        );
      }

      if (kind === 'run' && interruptedDuringRunRef.current && next?.session_id) {
        try {
          const latest = await getAutonomousSession(next.session_id);
          setSession(latest);
          setPathNodes((prev) => appendTransitionsToPath(prev, null, latest?.current_node));
          if (onSuccess) onSuccess(latest, next);
          return;
        } catch {
          // Fall back to next from /run if refresh fails
        }
      }
      setSession(next);
      if (onSuccess) onSuccess(next, next);
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        setConnected(false);
      }
      if (err instanceof ApiError && err.status === 404) {
        const msg404 = 'Session or policy not found (server may have restarted).';
        setErrorMsg(msg404);
        setStatusMsg(msg404);
        setSession((prev) =>
          prev ? { ...prev, status: 'STOPPED', terminal_reason: 'not_found' } : null
        );
      } else {
        const errText = err.message || 'Autonomous control request failed.';
        setErrorMsg(errText);
        setStatusMsg(errText);
      }
      await refreshPoliciesOnly({ preserveStatusMsg: true });
    } finally {
      if (kind === 'run') {
        runInFlightRef.current = false;
        interruptedDuringRunRef.current = false;
        setRunInFlight(false);
      } else {
        stepInFlightRef.current = false;
        setStepInFlight(false);
      }
    }
  }

  async function runControlAction(fn, { sid, actionName, onSuccess } = {}) {
    if (controlInFlightRef.current || stepInFlightRef.current) return;
    sessionEpochRef.current += 1;
    if (runInFlightRef.current) {
      interruptedDuringRunRef.current = true;
    }
    controlInFlightRef.current = true;
    setControlInFlight(true);
    setErrorMsg(null);
    try {
      const next = await fn();
      setConnected(true);
      let authoritative = next;
      if (next?.session_id) {
        try {
          authoritative = await getAutonomousSession(next.session_id);
        } catch {
          authoritative = next;
        }
      }
      setSession(authoritative);
      setPathNodes((prev) => appendTransitionsToPath(prev, null, authoritative?.current_node));
      if (onSuccess) onSuccess(authoritative);
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        setConnected(false);
        setErrorMsg(err.message);
      } else if (err instanceof ApiError && err.status === 409 && sid) {
        // Race: /run may have finished or transitioned just before Pause/Stop was processed.
        try {
          const latest = await getAutonomousSession(sid);
          setSession(latest);
          setPathNodes((prev) => appendTransitionsToPath(prev, null, latest?.current_node));
          setStatusMsg(
            `Session reached ${latest.status} before ${actionName} was processed.`
          );
        } catch {
          setErrorMsg(err.message || `${actionName} conflict.`);
        }
      } else if (err instanceof ApiError && err.status === 404) {
        setErrorMsg('Session not found (server may have restarted).');
        setSession((prev) =>
          prev ? { ...prev, status: 'STOPPED', terminal_reason: 'not_found' } : null
        );
      } else {
        setErrorMsg(err.message || `${actionName} failed.`);
      }
    } finally {
      controlInFlightRef.current = false;
      setControlInFlight(false);
    }
  }

  const policies = policiesData.policies || [];
  const eligiblePolicies = useMemo(
    () => policies.filter(isPolicyEligible),
    [policies]
  );
  const selectedPolicy = useMemo(
    () => policies.find((p) => p.policy_id === selectedPolicyId) || null,
    [policies, selectedPolicyId]
  );

  const controls = getControlStates(
    session,
    selectedPolicy,
    { stepInFlight, runInFlight, controlInFlight },
    Number(maxSteps)
  );

  const nodeMap = useMemo(
    () => new Map((graph?.nodes || []).map((n) => [n.id, n])),
    [graph]
  );
  const projection = useMemo(() => createMapProjection(graph), [graph]);

  const activeBins = session?.current_state?.bins || cfg?.collection_points || [];
  const chargerNodeId =
    session?.current_state?.charger?.node_id || cfg?.charging_station?.node_id;
  const chargerNode = nodeMap.get(chargerNodeId);
  const robotNodeId = session?.current_node || cfg?.robot_start_node;
  const robotNode = nodeMap.get(robotNodeId);
  const robotSharesCharger =
    chargerNode && robotNode && chargerNode.id === robotNode.id;

  const placedLabels = useMemo(
    () =>
      placeBuildingLabels({
        graph,
        projection,
        bins: activeBins,
        nodeMap,
        chargerNode,
        robotNode,
        robotSharesCharger,
        robotBoxHalfSize: 16,
      }),
    [graph, projection, activeBins, nodeMap, chargerNode, robotNode, robotSharesCharger]
  );

  const markerLabels = useMemo(
    () =>
      placeMarkerLabels({
        bins: activeBins,
        nodeMap,
        projection,
        chargerNode,
        robotNode,
        robotSharesCharger,
        robotBoxHalfSize: 16,
      }),
    [activeBins, nodeMap, projection, chargerNode, robotNode, robotSharesCharger]
  );

  const traversedPolylinePoints = useMemo(() => {
    if (!projection || pathNodes.length < 2) return '';
    return pathNodes
      .map((id) => nodeMap.get(id))
      .filter(Boolean)
      .map((n) => {
        const p = projection(n);
        return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
      })
      .join(' ');
  }, [pathNodes, nodeMap, projection]);

  const activeFingerprint =
    session?.env_fingerprint ||
    selectedPolicy?.env_fingerprint ||
    policiesData.active_env_fingerprint;

  const displayedPolicyId = session?.policy_id || selectedPolicy?.policy_id || 'None selected';
  const displayedPolicyType = session
    ? formatPolicyType(session)
    : selectedPolicy
    ? formatPolicyType(selectedPolicy)
    : '—';
  const backendApproved = Boolean(
    session || (selectedPolicy && isPolicyEligible(selectedPolicy))
  );

  const batteryPct = session?.battery_percentage ?? 100;
  const batteryCat = session?.battery_category || 'VERY_HIGH';
  const collectedCount = session?.collected_bins?.length ?? 0;
  const totalBins =
    (session?.collected_bins?.length ?? 0) + (session?.remaining_bins?.length ?? 0) ||
    activeBins.length;
  const missionProgressPct = Math.round(computeMissionProgress(session) * 100);
  const lastDecision = session?.last_decision || null;
  const selectedActionKey = actionToKey(lastDecision?.selected_action);

  const edgeConditions = resolveDisplayedEdgeConditions(session, cfg);
  const missionSummary = useMemo(() => buildMissionSummary(session), [session]);

  useEffect(() => {
    if (session?.session_id && typeof window !== 'undefined' && window.sessionStorage) {
      window.sessionStorage.setItem(LAST_SESSION_KEY, session.session_id);
    }
    if (session && !TERMINAL_STATUSES.has(session.status)) {
      setSummaryDismissed(false);
    }
    if (!session || TERMINAL_STATUSES.has(session.status) || session.status === 'PAUSED') {
      setAutoStepping(false);
    }
  }, [session?.session_id, session?.status]);

  useEffect(() => {
    if (!autoStepping || !session?.session_id) return undefined;
    if (TERMINAL_STATUSES.has(session.status) || session.status === 'PAUSED') {
      setAutoStepping(false);
      return undefined;
    }
    if (stepInFlight || runInFlight || controlInFlight) return undefined;

    const timer = setTimeout(() => {
      runMutatingAction(() => stepAutonomousSession(session.session_id), {
        kind: 'step',
        onSuccess: (next) => {
          setStatusMsg(
            TERMINAL_STATUSES.has(next.status)
              ? `Mission ${next.status.toLowerCase()} at ${next.current_node} (${next.steps} steps).`
              : `Step ${next.steps} executed at ${next.current_node} (${next.last_outcome || 'ok'}).`
          );
          if (TERMINAL_STATUSES.has(next.status) || next.status === 'PAUSED') {
            setAutoStepping(false);
          }
        },
        onError: () => setAutoStepping(false),
      });
    }, 350);

    return () => clearTimeout(timer);
  }, [
    autoStepping,
    session?.session_id,
    session?.status,
    session?.steps,
    stepInFlight,
    runInFlight,
    controlInFlight,
  ]);

  function handleStart() {
    if (!selectedPolicy || !isPolicyEligible(selectedPolicy)) {
      const msg = 'Select an approved eligible policy before starting a mission.';
      setErrorMsg(msg);
      setStatusMsg(msg);
      return;
    }
    runMutatingAction(
      () => startAutonomousSession(selectedPolicy.policy_id, parseMissionSeed(seed)),
      {
        kind: 'step',
        resetPath: true,
        onSuccess: (next) => {
          setAutoStepping(true);
          setStatusMsg(`Autonomous session ${next.session_id} started — agent running automatically.`);
        },
      }
    );
  }

  function handleStep() {
    if (!session?.session_id) return;
    runMutatingAction(() => stepAutonomousSession(session.session_id), {
      kind: 'step',
      onSuccess: (next) =>
        setStatusMsg(
          `Step ${next.steps} executed at ${next.current_node} (${next.last_outcome || 'ok'}).`
        ),
    });
  }

  function handleRun() {
    if (!session?.session_id) return;
    const bounded = Math.max(1, Math.min(250, Number(maxSteps) || 25));
    setMaxSteps(bounded);
    setStatusMsg(`Running up to ${bounded} autonomous step(s)…`);
    runMutatingAction(() => runAutonomousSession(session.session_id, bounded), {
      kind: 'run',
      onSuccess: (latest, runResp) =>
        setStatusMsg(
          `Ran ${runResp?.steps_executed ?? runResp?.steps_executed_in_batch ?? 0} step(s). Status: ${latest.status}.`
        ),
    });
  }

  function handlePause() {
    if (!session?.session_id) return;
    setAutoStepping(false);
    if (session.status === 'READY') {
      setStatusMsg('Auto-run paused before first step.');
      return;
    }
    runControlAction(() => pauseAutonomousSession(session.session_id), {
      sid: session.session_id,
      actionName: 'pause',
      onSuccess: () => setStatusMsg('Autonomous mission paused.'),
    });
  }

  function handleResume() {
    if (!session?.session_id) return;
    runControlAction(() => resumeAutonomousSession(session.session_id), {
      sid: session.session_id,
      actionName: 'resume',
      onSuccess: () => {
        setAutoStepping(true);
        setStatusMsg('Autonomous mission resumed — agent running automatically.');
      },
    });
  }

  function handleReset() {
    if (!session?.session_id) return;
    setAutoStepping(false);
    if (
      ACTIVE_STATUSES.has(session.status) &&
      !window.confirm('Reset the active autonomous mission to its initial snapshot state?')
    ) {
      return;
    }
    runMutatingAction(() => resetAutonomousSession(session.session_id, parseMissionSeed(seed)), {
      kind: 'step',
      resetPath: true,
      onSuccess: () => setStatusMsg('Session reset to initial snapshot state.'),
    });
  }

  function handleStop() {
    if (!session?.session_id) return;
    setAutoStepping(false);
    if (
      ACTIVE_STATUSES.has(session.status) &&
      !window.confirm('Stop the active autonomous mission? This ends the current session.')
    ) {
      return;
    }
    runControlAction(() => stopAutonomousSession(session.session_id), {
      sid: session.session_id,
      actionName: 'stop',
      onSuccess: () => setStatusMsg('Autonomous mission stopped.'),
    });
  }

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
              <span>AUTONOMOUS MISSION</span>
            </div>
          </div>
          {navTabs}
        </div>
        <div className="header-right">
          <span className="status-pill">
            <span className={`live-dot ${connected ? '' : 'offline'}`} />
            {connected ? 'BACKEND CONNECTED' : 'BACKEND UNAVAILABLE'}
          </span>
          <span className={`session-badge status-${(session?.status || 'NONE').toLowerCase()}`}>
            {session?.status || 'NO ACTIVE SESSION'}
          </span>
        </div>
      </header>

      <main>
        <section className="intro">
          <div>
            <div className="eyebrow">CAMPUS ROBOTICS / PHASE C2 · AUTONOMOUS EXECUTION</div>
            <h1>Autonomous Mission Dashboard</h1>
            <p>
              Real-time Q-learning control on the KIET campus graph. Every position, battery
              reading, and action Q-value is streamed directly from the Python backend.
            </p>
          </div>
          <div className="mission-meta-pills">
            <div className="meta-pill">
              <span>POLICY</span>
              <b>{displayedPolicyId}</b>
              {backendApproved && (
                <em className="approved-tag">
                  <ShieldCheck size={12} /> APPROVED
                </em>
              )}
            </div>
            <div className="meta-pill">
              <span>POLICY TYPE</span>
              <b>{displayedPolicyType}</b>
            </div>
            <div className="meta-pill">
              <span>ENV FINGERPRINT</span>
              <b title={activeFingerprint || ''}>
                {showFullFp ? activeFingerprint || '—' : shortenFingerprint(activeFingerprint)}
              </b>
              {activeFingerprint && (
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

        {missionSummary &&
          (summaryDismissed ? (
            <div className="summary-collapsed-bar">
              <span>
                Mission <b>{missionSummary.sessionId}</b> ended ({missionSummary.status}).
              </span>
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => setSummaryDismissed(false)}
              >
                Reopen Mission Summary
              </button>
            </div>
          ) : (
            <section
              className={`mission-summary-card tone-${missionSummary.tone}`}
              aria-label="Post-Mission Summary"
            >
              <div className="summary-head">
                <div>
                  <span className="eyebrow">POST-MISSION SUMMARY · {missionSummary.sessionId}</span>
                  <h2>{missionSummary.headline}</h2>
                  <p>{missionSummary.explanation}</p>
                </div>
                <div className="summary-actions">
                  <span className={`session-badge status-${missionSummary.status.toLowerCase()}`}>
                    {missionSummary.status}
                  </span>
                  <button
                    type="button"
                    className="btn-outline btn-compact"
                    onClick={handleReset}
                    disabled={!controls.canReset}
                  >
                    <RotateCcw size={13} />
                    Reset Mission
                  </button>
                  <button
                    type="button"
                    className="btn-secondary btn-compact"
                    onClick={() => setSummaryDismissed(true)}
                  >
                    Dismiss Summary
                  </button>
                </div>
              </div>
              <div className="summary-metrics-grid">
                <div>
                  <span>BINS COLLECTED</span>
                  <b>
                    {missionSummary.collectedCount !== null && missionSummary.totalBins !== null
                      ? `${missionSummary.collectedCount} / ${missionSummary.totalBins}`
                      : 'N/A'}
                  </b>
                </div>
                <div>
                  <span>STEPS EXECUTED</span>
                  <b>{missionSummary.steps ?? 'N/A'}</b>
                </div>
                <div>
                  <span>DISTANCE TRAVELLED</span>
                  <b>
                    {missionSummary.totalDistanceM !== null
                      ? `${Number(missionSummary.totalDistanceM).toFixed(1)} m`
                      : 'N/A'}
                  </b>
                </div>
                <div>
                  <span>FINAL BATTERY</span>
                  <b>
                    {missionSummary.batteryPercentage !== null
                      ? `${Number(missionSummary.batteryPercentage).toFixed(1)}%${
                          missionSummary.batteryCategory
                            ? ` (${missionSummary.batteryCategory})`
                            : ''
                        }`
                      : 'N/A'}
                  </b>
                </div>
                <div>
                  <span>CHARGING ACTIONS</span>
                  <b>{missionSummary.chargingActions ?? 'N/A'}</b>
                </div>
                <div>
                  <span>SAFETY INTERVENTIONS</span>
                  <b>{missionSummary.safetyInterventionsCount ?? 'N/A'}</b>
                </div>
                <div>
                  <span>FINAL LOCATION</span>
                  <b>{missionSummary.finalLocation || 'N/A'}</b>
                </div>
                <div>
                  <span>PATH NODES VISITED</span>
                  <b>{missionSummary.pathHistory.length || 'N/A'}</b>
                </div>
              </div>
            </section>
          ))}

        {/* Section C: Live Robot Telemetry Strip */}
        <section className="telemetry-grid" aria-label="Live Robot Telemetry">
          <div className="tele-card">
            <span className="tele-label">BATTERY</span>
            <div className="tele-value-row">
              <b>{batteryPct.toFixed(1)}%</b>
              <span className={`cat-pill cat-${batteryCat.toLowerCase()}`}>{batteryCat}</span>
            </div>
            <div className="progress-track">
              <div
                className={`progress-fill ${batteryPct < 25 ? 'warn' : ''}`}
                style={{ width: `${Math.max(0, Math.min(100, batteryPct))}%` }}
              />
            </div>
          </div>

          <div className="tele-card">
            <span className="tele-label">CURRENT NODE</span>
            <b className="mono-val">{robotNodeId || '—'}</b>
            <small>
              {session?.last_outcome
                ? `Last outcome: ${session.last_outcome}`
                : 'Awaiting step'}
            </small>
          </div>

          <div className="tele-card">
            <span className="tele-label">COLLECTION PROGRESS</span>
            <div className="tele-value-row">
              <b>
                {collectedCount} / {totalBins}
              </b>
              <span className="mono-val">{missionProgressPct}%</span>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${missionProgressPct}%` }} />
            </div>
          </div>

          <div className="tele-card">
            <span className="tele-label">DISTANCE &amp; STEPS</span>
            <b>
              {(session?.total_distance_m ?? 0).toFixed(1)} <small>m</small>
            </b>
            <small>
              {session?.steps ?? 0} steps · {session?.charging_actions ?? 0} charge(s)
            </small>
          </div>

          <div className="tele-card">
            <span className="tele-label">MISSION STATUS</span>
            <b>{session?.status || 'IDLE'}</b>
            <small>
              {session?.terminal_reason
                ? `Reason: ${session.terminal_reason}`
                : `Remaining bins: ${session?.remaining_bins?.length ?? activeBins.length}`}
            </small>
          </div>
        </section>

        <div className="c2-workspace">
          {/* Left Column: Policy Selection & Mission Controls */}
          <aside className="c2-sidebar">
            <section className="panel">
              <div className="panel-head">
                <div>
                  <span className="eyebrow">POLICY REGISTRY</span>
                  <h3>Eligible Policies</h3>
                </div>
                <button
                  type="button"
                  className="icon-btn"
                  title="Refresh policies"
                  onClick={refreshPoliciesOnly}
                  disabled={anyBusy}
                >
                  <RefreshCw size={14} />
                </button>
              </div>

              {loadingInit ? (
                <p className="muted">Loading policies from backend…</p>
              ) : policies.length === 0 || eligiblePolicies.length === 0 ? (
                <div className="empty-state">
                  <AlertCircle size={18} />
                  <div>
                    <b>No approved eligible policy available</b>
                    <p>
                      A policy must be trained, evaluated against acceptance criteria, and
                      manually approved for the active environment before autonomous
                      simulation can start.
                    </p>
                  </div>
                </div>
              ) : null}

              {policies.length > 0 && (
                <div className="policy-list" role="radiogroup" aria-label="Registered policies">
                  {policies.map((p) => {
                    const eligible = isPolicyEligible(p);
                    const isSelected = selectedPolicyId === p.policy_id;
                    const compRate = p.evaluation_metrics?.completion_rate;
                    const depRate = p.evaluation_metrics?.battery_depletion_rate;
                    return (
                      <button
                        key={p.policy_id}
                        type="button"
                        disabled={!eligible || Boolean(session && ACTIVE_STATUSES.has(session.status))}
                        className={`policy-item ${isSelected ? 'selected' : ''} ${
                          !eligible ? 'ineligible' : ''
                        }`}
                        onClick={() => {
                          selectPolicyId(p.policy_id);
                          setStatusMsg(`Policy ${p.policy_id} selected and ready to start.`);
                        }}
                      >
                        <div className="policy-item-top">
                          <b className="mono-val">{p.policy_id}</b>
                          <span
                            className={`policy-status-tag ${
                              eligible ? 'eligible' : 'blocked'
                            }`}
                          >
                            {p.is_stale ? 'STALE' : p.status}
                          </span>
                        </div>
                        <div className="policy-item-meta">
                          <span>{formatPolicyType(p)}</span>
                          <span>
                            {p.training_config?.episodes
                              ? `${p.training_config.episodes} ep`
                              : '—'}
                          </span>
                        </div>
                        <div className="policy-item-metrics">
                          <span>
                            Eval:{' '}
                            {compRate !== undefined
                              ? `${(compRate * 100).toFixed(0)}% comp`
                              : p.evaluation_status || 'not evaluated'}
                          </span>
                          {depRate !== undefined && (
                            <span>{(depRate * 100).toFixed(0)}% dep</span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="panel">
              <div className="panel-head">
                <div>
                  <span className="eyebrow">EXECUTION CONTROLS</span>
                  <h3>Mission Controls</h3>
                </div>
                <Activity size={16} />
              </div>

              <div className="control-inputs">
                <label>
                  <span>Seed</span>
                  <input
                    type="number"
                    value={seed}
                    onChange={(e) => setSeed(e.target.value)}
                    disabled={anyBusy || Boolean(session && ACTIVE_STATUSES.has(session.status))}
                  />
                </label>
                <label>
                  <span>Run steps (1–250)</span>
                  <input
                    type="number"
                    min={1}
                    max={250}
                    value={maxSteps}
                    onChange={(e) => setMaxSteps(Number(e.target.value))}
                    disabled={anyBusy}
                  />
                </label>
              </div>

              <div className="control-buttons">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={!controls.canStart}
                  onClick={handleStart}
                >
                  <Play size={14} /> Start Mission
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={!controls.canStep}
                  onClick={handleStep}
                >
                  <SkipForward size={14} /> Execute One Step
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={!controls.canRun}
                  onClick={handleRun}
                >
                  <Zap size={14} /> Run ({Math.max(1, Math.min(250, Number(maxSteps) || 25))})
                </button>
                <div className="btn-row-2">
                  <button
                    type="button"
                    className="btn-outline"
                    disabled={!controls.canPause}
                    onClick={handlePause}
                  >
                    <Pause size={14} /> Pause
                  </button>
                  <button
                    type="button"
                    className="btn-outline"
                    disabled={!controls.canResume}
                    onClick={handleResume}
                  >
                    <Play size={14} /> Resume
                  </button>
                </div>
                <div className="btn-row-2">
                  <button
                    type="button"
                    className="btn-outline"
                    disabled={!controls.canReset}
                    onClick={handleReset}
                  >
                    <RotateCcw size={14} /> Reset
                  </button>
                  <button
                    type="button"
                    className="btn-danger"
                    disabled={!controls.canStop}
                    onClick={handleStop}
                  >
                    <Square size={14} /> Stop
                  </button>
                </div>
              </div>
            </section>
          </aside>

          {/* Center Column: Campus Map / Simulation View */}
          <section className="map-panel">
            <div className="map-toolbar">
              <div>
                <span className="eyebrow">KIET CAMPUS · AUTONOMOUS NAVIGATION</span>
                <h3>Live Simulation Map</h3>
              </div>
              <div className="map-toolbar-right">
                <MapZoomControls
                  zoomLevel={mapViewport.zoomLevel}
                  canZoomIn={mapViewport.canZoomIn}
                  canZoomOut={mapViewport.canZoomOut}
                  onZoomIn={mapViewport.zoomIn}
                  onZoomOut={mapViewport.zoomOut}
                  onReset={mapViewport.resetView}
                />
                <div className="map-hint">
                  <Bot size={14} />
                  <span>
                    {session
                      ? `Node ${session.current_node} · Outcome: ${
                          session.last_outcome || 'ready'
                        }`
                      : 'Waiting for mission start'}
                  </span>
                </div>
              </div>
            </div>

            {!graph || !projection ? (
              <div className="loading">
                <p>Loading campus map…</p>
              </div>
            ) : (
              <div className="map-wrap">
                <svg
                  viewBox={mapViewport.viewBox}
                  className={mapViewport.isPanning ? 'is-panning' : ''}
                  {...mapViewport.svgProps}
                  role="img"
                  aria-label="Autonomous simulation campus map"
                >
                  <defs>
                    <pattern
                      id="c2-grid"
                      width="40"
                      height="40"
                      patternUnits="userSpaceOnUse"
                    >
                      <path
                        d="M 40 0 L 0 0 0 40"
                        fill="none"
                        stroke="#ebe8df"
                        strokeWidth="1"
                      />
                    </pattern>
                  </defs>
                  <rect x={-W} y={-H} width={W * 3} height={H * 3} fill="#f7f5ef" />
                  <rect x={-W} y={-H} width={W * 3} height={H * 3} fill="url(#c2-grid)" />

                  <g className="surrounding-buildings-layer" pointerEvents="none">
                    {(graph.surrounding_buildings || []).map((b, idx) => (
                      <g key={`c2-ctx-${idx}`}>
                        {(b.polygons || []).map((rings, pIdx) => (
                          <path
                            key={pIdx}
                            d={ringsToSvgPath(rings, projection)}
                            fill="#eceae2"
                            stroke="#d2cfc5"
                            strokeWidth="0.9"
                            fillRule="evenodd"
                          />
                        ))}
                      </g>
                    ))}
                  </g>

                  <g className="buildings-layer" pointerEvents="none">
                    {(graph.buildings || []).map((b, idx) => (
                      <g key={`c2-bld-${idx}`}>
                        {(b.polygons || []).map((rings, pIdx) => (
                          <path
                            key={pIdx}
                            d={ringsToSvgPath(rings, projection)}
                            fill="#dcdad0"
                            stroke="#aba89b"
                            strokeWidth="1.15"
                            fillRule="evenodd"
                          />
                        ))}
                      </g>
                    ))}
                    {placedLabels.map((lbl, idx) => (
                      <text
                        key={`c2-lbl-${idx}`}
                        x={lbl.x}
                        y={lbl.y - ((lbl.lines.length - 1) * 9.5) / 2}
                        textAnchor="middle"
                        dominantBaseline="central"
                        className="landmark"
                      >
                        {lbl.lines.map((line, lIdx) => (
                          <tspan key={lIdx} x={lbl.x} dy={lIdx === 0 ? 0 : 9.5}>
                            {line}
                          </tspan>
                        ))}
                      </text>
                    ))}
                  </g>

                  <g className="edges-layer">
                    {graph.edges.map((e, i) => {
                      const a = nodeMap.get(e.from);
                      const b = nodeMap.get(e.to);
                      if (!a || !b) return null;
                      const p = projection(a);
                      const q = projection(b);
                      const key = edgeKey(e.from, e.to);
                      const condition = edgeConditions[key] || e.surface || 'normal';
                      const strokeColor =
                        condition === 'blocked'
                          ? '#c83e37'
                          : condition === 'slippery'
                          ? '#c9971c'
                          : '#8b9b92';
                      return (
                        <line
                          key={key || i}
                          x1={p.x}
                          y1={p.y}
                          x2={q.x}
                          y2={q.y}
                          stroke={strokeColor}
                          strokeWidth={condition === 'normal' ? 2.2 : 3.4}
                          strokeDasharray={
                            condition === 'blocked'
                              ? '7 4'
                              : condition === 'slippery'
                              ? '3 3'
                              : undefined
                          }
                          strokeLinecap="round"
                        />
                      );
                    })}
                  </g>

                  {/* Actual traversed path from backend node transitions */}
                  {traversedPolylinePoints && (
                    <polyline
                      points={traversedPolylinePoints}
                      fill="none"
                      stroke="#1f4d3a"
                      strokeWidth="4"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeOpacity="0.82"
                    />
                  )}

                  <g className="nodes-layer">
                    {graph.nodes.map((n) => {
                      const p = projection(n);
                      const isCurrent = n.id === robotNodeId;
                      return (
                        <circle
                          key={n.id}
                          cx={p.x}
                          cy={p.y}
                          r={isCurrent ? 5.2 : n.degree > 2 ? 3.5 : 2.6}
                          fill={isCurrent ? '#1f4d3a' : '#4a84bf'}
                          stroke="#fdfcf9"
                          strokeWidth="1.1"
                        />
                      );
                    })}
                  </g>

                  <g className="markers-layer" pointerEvents="none">
                    {activeBins.map((b) => {
                      const n = nodeMap.get(b.node_id);
                      if (!n) return null;
                      const p = projection(n);
                      const isCollected = b.status === 'collected';
                      return (
                        <g key={b.id} transform={`translate(${p.x},${p.y})`}>
                          <circle
                            r="12"
                            fill={isCollected ? '#1f6f4a' : '#d97724'}
                            stroke="#fdfcf9"
                            strokeWidth="2"
                            opacity={isCollected ? 0.9 : 1}
                          />
                          {isCollected ? (
                            <path
                              d="M-4 0.5 L-1.2 3.5 L4.5 -3"
                              fill="none"
                              stroke="#ffffff"
                              strokeWidth="2"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          ) : (
                            <path
                              d="M-4.5 -2.5 H4.5 M-3.5 -2.5 L-2.8 4.5 H2.8 L3.5 -2.5 M-1.8 -4.5 H1.8"
                              fill="none"
                              stroke="#ffffff"
                              strokeWidth="1.4"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          )}
                          <text
                            x={markerLabels.bins[b.id]?.dx ?? 0}
                            y={markerLabels.bins[b.id]?.dy ?? -16}
                            textAnchor={markerLabels.bins[b.id]?.anchor ?? 'middle'}
                            className="marker-label"
                          >
                            {b.label || b.id}
                            {isCollected ? ' ✓' : ''}
                          </text>
                        </g>
                      );
                    })}

                    {chargerNode &&
                      (() => {
                        const p = projection(chargerNode);
                        return (
                          <g transform={`translate(${p.x},${p.y})`}>
                            <rect
                              x="-12"
                              y="-12"
                              width="24"
                              height="24"
                              rx="6"
                              fill="#1f6f4a"
                              stroke="#fdfcf9"
                              strokeWidth="2"
                            />
                            <path
                              d="M1 -6.5 L-4.5 1 H0 L-1 6.5 L4.5 -1 H0 Z"
                              fill="#ffffff"
                            />
                            <text y="-17" textAnchor="middle" className="marker-label">
                              CHARGER
                            </text>
                          </g>
                        );
                      })()}

                    {robotNode &&
                      (() => {
                        const p = projection(robotNode);
                        const dx = robotSharesCharger ? 18 : 0;
                        const dy = robotSharesCharger ? 14 : 0;
                        return (
                          <g transform={`translate(${p.x},${p.y})`}>
                            {robotSharesCharger && (
                              <line
                                x1="0"
                                y1="0"
                                x2={dx}
                                y2={dy}
                                stroke="#1f2d2e"
                                strokeWidth="1.5"
                                strokeDasharray="2 2"
                              />
                            )}
                            <g transform={`translate(${dx},${dy})`}>
                              <circle
                                r="17"
                                fill="none"
                                stroke="#1f4d3a"
                                strokeWidth="2"
                                strokeOpacity="0.4"
                              />
                              <circle
                                r="12.5"
                                fill="#1f2d2e"
                                stroke="#fdfcf9"
                                strokeWidth="2.2"
                              />
                              <line
                                x1="0"
                                y1="-4"
                                x2="0"
                                y2="-7"
                                stroke="#9cd3b4"
                                strokeWidth="1.4"
                                strokeLinecap="round"
                              />
                              <circle cx="0" cy="-7.5" r="1.2" fill="#9cd3b4" />
                              <rect
                                x="-5.5"
                                y="-3.5"
                                width="11"
                                height="7.5"
                                rx="2.5"
                                fill="#ffffff"
                              />
                              <circle cx="-2.2" cy="0" r="1.1" fill="#1f2d2e" />
                              <circle cx="2.2" cy="0" r="1.1" fill="#1f2d2e" />
                            </g>
                          </g>
                        );
                      })()}
                  </g>
                </svg>
              </div>
            )}

            <div className="map-legend">
              <span>
                <i className="dot orange" /> Pending bin
              </span>
              <span>
                <i className="swatch green" /> Collected / Charger
              </span>
              <span>
                <i className="dot robot" /> Robot
              </span>
              <span>
                <i className="swatch path-line" /> Traversed path
              </span>
              <span>
                <i className="swatch red" /> Blocked
              </span>
              <span>
                <i className="swatch yellow" /> Slippery
              </span>
            </div>

            <div className="map-footer">
              <span>
                <Info size={14} /> All positions and paths reflect actual backend
                simulation transitions.
              </span>
              <span>
                Traversed nodes: {pathNodes.length}
                {session?.session_id ? ` · Session: ${session.session_id}` : ''}
              </span>
            </div>
          </section>

          {/* Right Column: AI Decision Inspector */}
          <aside className="panel inspector-panel">
            <div className="panel-head">
              <div>
                <span className="eyebrow">Q-LEARNING INSPECTOR</span>
                <h3>AI Decision Inspector</h3>
              </div>
              <Cpu size={16} />
            </div>

            {!lastDecision ? (
              <div className="empty-state">
                <Bot size={18} />
                <div>
                  <b>No decision recorded yet</b>
                  <p>
                    Start a mission and execute a step or run batch to inspect the
                    encoded state, Q-values, and selected action.
                  </p>
                </div>
              </div>
            ) : (
              <div className="inspector-body">
                <div className="state-box">
                  <span className="tele-label">ENCODED STATE</span>
                  <div className="state-chips">
                    {(lastDecision.state_key || []).map((part, idx) => (
                      <span key={idx} className="state-chip">
                        {String(part)}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="decision-facts">
                  <div>
                    <span>Epsilon</span>
                    <b className="mono-val">{Number(lastDecision.epsilon ?? 0).toFixed(1)}</b>
                  </div>
                  <div>
                    <span>Safety Intervened</span>
                    <b className={lastDecision.safety_intervened ? 'warn-text' : ''}>
                      {lastDecision.safety_intervened ? 'Yes' : 'No'} (
                      {session?.safety_interventions_count ?? 0} total)
                    </b>
                  </div>
                  <div>
                    <span>Outcome</span>
                    <b className="mono-val">{session?.last_outcome || '—'}</b>
                  </div>
                </div>

                <div className="explanation-box">
                  <CheckCircle2 size={15} />
                  <span>{getDecisionExplanation(lastDecision, session)}</span>
                </div>

                {lastDecision.safety_intervened && (
                  <div className="intervention-detail" role="status">
                    <div>
                      <span>Proposed (Q-table)</span>
                      <b className="mono-val">
                        {formatActionLabel(lastDecision.raw_selected_action)}
                      </b>
                    </div>
                    <div>
                      <span>Applied (Safety)</span>
                      <b className="mono-val">
                        {formatActionLabel(lastDecision.selected_action)}
                      </b>
                    </div>
                    <div>
                      <span>Reason</span>
                      <b>{formatInterventionReason(lastDecision.intervention_reason)}</b>
                    </div>
                  </div>
                )}

                <div className="qtable-wrap">
                  <table className="qtable">
                    <thead>
                      <tr>
                        <th>Action</th>
                        <th className="num">Q-value</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(lastDecision.valid_actions || []).map((actObj) => {
                        const key = actionToKey(actObj);
                        const isSel = key === selectedActionKey;
                        const qVal = lastDecision.q_values?.[key];
                        return (
                          <tr key={key} className={isSel ? 'selected-row' : ''}>
                            <td className="mono-val">{formatActionLabel(actObj)}</td>
                            <td className="num mono-val">
                              {typeof qVal === 'number' ? qVal.toFixed(3) : '—'}
                            </td>
                            <td>
                              <span
                                className={`action-status ${
                                  isSel ? 'selected' : 'alternative'
                                }`}
                              >
                                {isSel ? 'Selected' : 'Alternative'}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="divider" />

            <div className="bins-summary">
              <div className="panel-head small-head">
                <h3>Collection Status</h3>
                <span className="count">
                  {collectedCount}/{totalBins}
                </span>
              </div>
              <div className="bin-chips">
                {activeBins.map((b) => (
                  <span
                    key={b.id}
                    className={`bin-chip ${
                      b.status === 'collected' ? 'collected' : 'pending'
                    }`}
                  >
                    {b.status === 'collected' ? (
                      <CheckCircle2 size={12} />
                    ) : (
                      <Trash2 size={12} />
                    )}
                    {b.label || b.id}
                  </span>
                ))}
              </div>
            </div>
          </aside>
        </div>

        <div className="toast" aria-live="polite">
          {anyBusy && <span className="spinner" />}
          {statusMsg}
        </div>
      </main>

      <footer>
        <span>
          ECOSWEEP <b>·</b> AUTONOMOUS MISSION DASHBOARD
        </span>
        <span>PHASE C2 · BACKEND-DRIVEN Q-LEARNING SIMULATION</span>
      </footer>
    </div>
  );
}
