import React, { useEffect, useMemo, useState } from 'react';
import {
  MapPin,
  Trash2,
  Zap,
  Construction,
  AlertTriangle,
  RotateCcw,
  Save,
  MousePointer2,
  Leaf,
  Route,
  Info,
  Bot,
  FolderOpen,
  ShieldCheck,
} from 'lucide-react';
import {
  apiRequest,
  fetchConfig,
  fetchEnvironmentPresets,
  fetchGraph,
  loadEnvironmentPreset,
  saveEnvironmentPreset,
  validateActiveEnvironment,
} from '../api/client.js';
import {
  MAP_W as W,
  MAP_H as H,
  createMapProjection,
  edgeKey,
  placeBuildingLabels,
  placeMarkerLabels,
  ringsToSvgPath,
} from '../utils/mapProjection.js';
import { useMapViewport } from '../utils/useMapViewport.js';
import {
  executeConfirmedLoadPreset,
  executeConfirmedReset,
  formatEnvironmentValidation,
  validatePresetName,
} from '../utils/studioHelpers.js';
import MapZoomControls from './MapZoomControls.jsx';

export default function EnvironmentStudio({ navTabs }) {
  const [graph, setGraph] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [mode, setMode] = useState('select');
  const [msg, setMsg] = useState('Loading campus navigation graph…');
  const [busy, setBusy] = useState(false);
  const [hoveredNodeId, setHoveredNodeId] = useState(null);
  const [hoveredEdgeKey, setHoveredEdgeKey] = useState(null);
  const [presets, setPresets] = useState([]);
  const [presetsLoading, setPresetsLoading] = useState(false);
  const [presetName, setPresetName] = useState('');
  const [selectedPresetId, setSelectedPresetId] = useState('');
  const [presetFeedback, setPresetFeedback] = useState(null);
  const [validationReport, setValidationReport] = useState(null);
  const [validationLoading, setValidationLoading] = useState(false);
  const [validationError, setValidationError] = useState(null);
  const mapViewport = useMapViewport(W, H);

  function syncPresetsList(list, preferredId = null) {
    const items = Array.isArray(list) ? list : [];
    setPresets(items);
    if (preferredId && items.some((p) => p.preset_id === preferredId)) {
      setSelectedPresetId(preferredId);
    } else if (items.length === 0) {
      setSelectedPresetId('');
    } else if (!items.some((p) => p.preset_id === selectedPresetId)) {
      setSelectedPresetId(items[0].preset_id);
    }
  }

  async function refreshPresets() {
    setPresetsLoading(true);
    try {
      const res = await fetchEnvironmentPresets();
      syncPresetsList(res?.presets);
    } catch (e) {
      setPresetFeedback({ type: 'error', text: e.message || 'Could not load saved presets.' });
    } finally {
      setPresetsLoading(false);
    }
  }

  async function refreshValidation() {
    setValidationLoading(true);
    setValidationError(null);
    try {
      const report = await validateActiveEnvironment();
      setValidationReport(report);
    } catch (e) {
      setValidationError(e?.message || 'Could not validate active environment.');
    } finally {
      setValidationLoading(false);
    }
  }

  async function refresh() {
    const [g, c] = await Promise.all([fetchGraph(), fetchConfig()]);
    setGraph(g);
    setCfg(c);
    setMsg('Environment loaded. Select a tool to edit the campus map.');
  }

  useEffect(() => {
    refresh().catch((e) => setMsg(e.message));
    refreshPresets();
    refreshValidation();
  }, []);

  const nodeMap = useMemo(
    () => new Map((graph?.nodes || []).map((n) => [n.id, n])),
    [graph]
  );

  const projection = useMemo(() => createMapProjection(graph), [graph]);

  async function act(fn, success) {
    setBusy(true);
    try {
      const next = await fn();
      if (next?.collection_points) setCfg(next);
      else await refresh();
      setMsg(success);
      refreshValidation();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  const binNodeIds = useMemo(
    () => new Set((cfg?.collection_points || []).map((b) => b.node_id)),
    [cfg]
  );

  const selectedPreset = useMemo(
    () => presets.find((p) => p.preset_id === selectedPresetId) || null,
    [presets, selectedPresetId]
  );

  const formattedValidation = useMemo(
    () => (validationReport ? formatEnvironmentValidation(validationReport) : null),
    [validationReport]
  );

  async function handleSavePreset(e) {
    e.preventDefault();
    const check = validatePresetName(presetName);
    if (!check.valid) {
      setPresetFeedback({ type: 'error', text: check.error });
      return;
    }
    setBusy(true);
    setPresetFeedback(null);
    try {
      let res;
      try {
        res = await saveEnvironmentPreset(check.value, false);
      } catch (err) {
        if (err?.status === 409) {
          const ok =
            typeof window !== 'undefined' &&
            typeof window.confirm === 'function' &&
            window.confirm(
              `Preset "${check.value}" already exists. Overwrite it with the current active environment?`
            );
          if (!ok) {
            setPresetFeedback({ type: 'info', text: 'Preset save cancelled; existing preset kept.' });
            return;
          }
          res = await saveEnvironmentPreset(check.value, true);
        } else {
          throw err;
        }
      }
      syncPresetsList(res?.presets, res?.preset?.preset_id);
      setPresetName('');
      const savedName = res?.preset?.name || check.value;
      setPresetFeedback({ type: 'success', text: `Saved preset "${savedName}".` });
      setMsg(`Saved environment preset "${savedName}".`);
    } catch (err) {
      setPresetFeedback({ type: 'error', text: err?.message || 'Failed to save environment preset.' });
    } finally {
      setBusy(false);
    }
  }

  async function handleLoadPreset() {
    if (!selectedPreset) return;
    setPresetFeedback(null);
    try {
      const outcome = await executeConfirmedLoadPreset({
        presetName: selectedPreset.name,
        loadFn: async () => {
          setBusy(true);
          try {
            const res = await loadEnvironmentPreset(selectedPreset.preset_id);
            if (res?.config?.collection_points) setCfg(res.config);
            else await refresh();
            syncPresetsList(res?.presets, res?.preset?.preset_id);
            return res;
          } finally {
            setBusy(false);
          }
        },
      });
      if (outcome.cancelled) {
        setPresetFeedback({ type: 'info', text: 'Preset load cancelled; active environment unchanged.' });
        return;
      }
      const loadedName = outcome.result?.preset?.name || selectedPreset.name;
      setPresetFeedback({ type: 'success', text: `Loaded preset "${loadedName}".` });
      setMsg(`Loaded preset "${loadedName}" into active environment.`);
      refreshValidation();
    } catch (err) {
      setPresetFeedback({ type: 'error', text: err?.message || 'Failed to load environment preset.' });
    }
  }

  const isNodeTool = mode === 'bin' || mode === 'charger' || mode === 'start';
  const isEdgeTool = mode === 'block' || mode === 'slippery' || mode === 'normal';

  function isValidNodeTarget(nodeId) {
    if (!isNodeTool) return false;
    if (mode === 'bin' && binNodeIds.has(nodeId)) return false;
    return true;
  }

  function isValidEdgeTarget(condition) {
    if (mode === 'block' || mode === 'slippery') return true;
    if (mode === 'normal') return condition === 'blocked' || condition === 'slippery';
    return false;
  }

  function handleNodeClick(e, n) {
    e.stopPropagation();
    if (busy) return;
    if (mode === 'select') {
      setMsg(`Node ${n.id} (${n.degree > 2 ? 'junction' : 'waypoint'})`);
      return;
    }
    if (mode === 'bin') {
      if (binNodeIds.has(n.id)) {
        setMsg('A collection point already exists at this node.');
        return;
      }
      act(
        () =>
          apiRequest('/collection-points', {
            method: 'POST',
            body: JSON.stringify({ node_id: n.id }),
          }),
        `Collection point added at ${n.id}.`
      );
    } else if (mode === 'charger') {
      act(
        () =>
          apiRequest('/charging-station', {
            method: 'PUT',
            body: JSON.stringify({ node_id: n.id }),
          }),
        `Charging station moved to ${n.id}.`
      );
    } else if (mode === 'start') {
      act(async () => {
        const c = { ...cfg, robot_start_node: n.id };
        return apiRequest('/config', {
          method: 'PUT',
          body: JSON.stringify(c),
        });
      }, `Robot starting position set to ${n.id}.`);
    }
  }

  function handleEdgeClick(e, edge, condition) {
    e.stopPropagation();
    if (busy) return;
    if (mode === 'select') {
      setMsg(`Pathway ${edge.from} — ${edge.to} (${edge.length_m} m, ${condition})`);
      return;
    }
    if (!isEdgeTool) return;
    if (mode === 'normal' && condition === 'normal') {
      setMsg('Select a blocked or slippery pathway segment to restore.');
      return;
    }
    const nextCondition =
      mode === 'block' ? 'blocked' : mode === 'slippery' ? 'slippery' : 'normal';
    act(
      () =>
        apiRequest('/edge-condition', {
          method: 'PUT',
          body: JSON.stringify({
            from_node: edge.from,
            to_node: edge.to,
            condition: nextCondition,
          }),
        }),
      nextCondition === 'normal'
        ? 'Pathway restored to normal.'
        : nextCondition === 'blocked'
        ? 'Pathway marked as blocked.'
        : 'Pathway marked as slippery.'
    );
  }

  const bins = cfg?.collection_points || [];
  const chargerNode = nodeMap.get(cfg?.charging_station?.node_id);
  const startNode = nodeMap.get(cfg?.robot_start_node);
  const robotSharesCharger =
    chargerNode && startNode && chargerNode.id === startNode.id;

  const placedLabels = useMemo(
    () =>
      placeBuildingLabels({
        graph,
        projection,
        bins,
        nodeMap,
        chargerNode,
        robotNode: startNode,
        robotSharesCharger,
        robotBoxHalfSize: 15,
      }),
    [graph, projection, bins, nodeMap, chargerNode, startNode, robotSharesCharger]
  );

  const markerLabels = useMemo(
    () =>
      placeMarkerLabels({
        bins,
        nodeMap,
        projection,
        chargerNode,
        robotNode: startNode,
        robotSharesCharger,
        robotBoxHalfSize: 15,
      }),
    [bins, nodeMap, projection, chargerNode, startNode, robotSharesCharger]
  );

  if (!graph || !cfg || !projection) {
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
                <span>ENVIRONMENT STUDIO</span>
              </div>
            </div>
            {navTabs}
          </div>
          <div className="header-right">
            <span className="status-pill">
              <span className="live-dot offline" />
              CONNECTING
            </span>
          </div>
        </header>
        <div className="loading">
          <div className="brand-mark">
            <Leaf size={20} />
          </div>
          <h2>EcoSweep Environment Studio</h2>
          <p>{msg}</p>
          <button onClick={() => refresh()}>Retry connection</button>
          <small>Start the FastAPI server first, then refresh.</small>
        </div>
      </div>
    );
  }

  const edgeConditions = cfg.edge_conditions || {};
  const blocked = Object.values(edgeConditions).filter((x) => x === 'blocked').length;
  const slippery = Object.values(edgeConditions).filter((x) => x === 'slippery').length;

  const tools = [
    { id: 'select', label: 'Select', Icon: MousePointer2, hint: 'Inspect nodes and pathways' },
    { id: 'bin', label: 'Collection point', Icon: Trash2, hint: 'Click a pathway node to add' },
    { id: 'charger', label: 'Charging station', Icon: Zap, hint: 'Click a pathway node to move' },
    { id: 'start', label: 'Robot start', Icon: MapPin, hint: 'Click a pathway node to place' },
    { id: 'block', label: 'Block pathway', Icon: Construction, hint: 'Click a pathway segment' },
    { id: 'slippery', label: 'Slippery path', Icon: AlertTriangle, hint: 'Click a pathway segment' },
    { id: 'normal', label: 'Restore pathway', Icon: Route, hint: 'Click a modified segment' },
  ];

  const activeTool = tools.find((t) => t.id === mode) || tools[0];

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
              <span>ENVIRONMENT STUDIO</span>
            </div>
          </div>
          {navTabs}
        </div>
        <div className="header-right">
          <span className="status-pill">
            <span className="live-dot" />
            LOCAL SIMULATION
          </span>
          <button
            className="save"
            disabled={busy}
            onClick={() =>
              act(
                () =>
                  apiRequest('/config', {
                    method: 'PUT',
                    body: JSON.stringify(cfg),
                  }),
                'Environment configuration saved.'
              )
            }
          >
            <Save size={15} />
            Save setup
          </button>
        </div>
      </header>

      <main>
        <section className="intro">
          <div>
            <div className="eyebrow">CAMPUS ROBOTICS / PHASE 1 · SETUP</div>
            <h1>Shape the campus environment.</h1>
            <p>
              Configure waste collection destinations, charging infrastructure, robot starting
              node, and simulated pathway conditions on the KIET pedestrian network.
            </p>
          </div>
          <div className="mode-chip">
            <span />
            ENVIRONMENT EDITOR
          </div>
        </section>

        <section className="stats">
          <div>
            <span>WALKABLE NETWORK</span>
            <b>
              {graph.nodes.length} <small>nodes</small> · {graph.edges.length}{' '}
              <small>segments</small>
            </b>
          </div>
          <div>
            <span>COLLECTION POINTS</span>
            <b>
              {bins.length.toString().padStart(2, '0')} <small>/ editable</small>
            </b>
          </div>
          <div>
            <span>CHARGING STATION</span>
            <b>
              01 <small>active</small>
            </b>
          </div>
          <div>
            <span>PATHWAY CONDITIONS</span>
            <b>
              {blocked} <small>blocked</small> · {slippery} <small>slippery</small>
            </b>
          </div>
        </section>

        <div className="workspace">
          <aside className="panel tools-panel">
            <div className="panel-head">
              <div>
                <span className="eyebrow">ENVIRONMENT TOOLS</span>
                <h3>Configure map</h3>
              </div>
              <span className="step">01</span>
            </div>
            <p className="muted">
              Choose a tool below, then click a valid target on the campus map.
            </p>

            <div className="tool-list" role="radiogroup" aria-label="Map editing tools">
              {tools.map(({ id, label, Icon }) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={mode === id}
                  className={'tool ' + (mode === id ? 'active' : '')}
                  onClick={() => {
                    setMode(id);
                    setHoveredNodeId(null);
                    setHoveredEdgeKey(null);
                    setMsg(
                      id === 'select'
                        ? 'Select mode active. Hover or click map elements to inspect.'
                        : `${label} tool active. ${
                            tools.find((t) => t.id === id)?.hint
                          }.`
                    );
                  }}
                >
                  <Icon size={16} />
                  <span>{label}</span>
                  {mode === id && <i aria-hidden="true" />}
                </button>
              ))}
            </div>

            <div className="divider" />

            <div className="panel-head small-head">
              <h3>Collection destinations</h3>
              <span className="count">{bins.length}</span>
            </div>

            <div className="site-list">
              {bins.map((b) => (
                <div className="site" key={b.id}>
                  <span className="site-icon orange">
                    <Trash2 size={14} />
                  </span>
                  <div>
                    <b>{b.label}</b>
                    <small>{b.node_id}</small>
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove ${b.label}`}
                    title="Remove collection point"
                    disabled={busy || bins.length <= 1}
                    onClick={() =>
                      act(
                        () =>
                          apiRequest('/collection-points/' + b.id, {
                            method: 'DELETE',
                          }),
                        `${b.label} removed.`
                      )
                    }
                  >
                    ×
                  </button>
                </div>
              ))}
            </div>

            <div className="site charger-site">
              <span className="site-icon green">
                <Zap size={14} />
              </span>
              <div>
                <b>Charging station</b>
                <small>{cfg.charging_station?.node_id}</small>
              </div>
            </div>

            <div className="site robot-site">
              <span className="site-icon slate">
                <Bot size={14} />
              </span>
              <div>
                <b>Robot start</b>
                <small>{cfg.robot_start_node}</small>
              </div>
            </div>

            <div className="divider" />

            <div className="preset-panel">
              <div className="panel-head small-head">
                <h3>Saved presets</h3>
                <span className="count">{presets.length}</span>
              </div>
              <form className="preset-save-row" onSubmit={handleSavePreset}>
                <input
                  type="text"
                  className="preset-input"
                  value={presetName}
                  onChange={(e) => setPresetName(e.target.value)}
                  placeholder="Preset name (e.g. Rainy Campus)"
                  aria-label="Environment preset name"
                  maxLength={64}
                  disabled={busy}
                />
                <button type="submit" className="preset-btn" disabled={busy}>
                  <Save size={13} />
                  Save As
                </button>
              </form>

              {presetsLoading ? (
                <p className="preset-empty">Loading saved presets…</p>
              ) : presets.length === 0 ? (
                <p className="preset-empty">No saved presets yet.</p>
              ) : (
                <div className="preset-load-block">
                  <div className="preset-load-row">
                    <select
                      className="preset-select"
                      value={selectedPresetId}
                      onChange={(e) => setSelectedPresetId(e.target.value)}
                      aria-label="Select saved environment preset"
                      disabled={busy}
                    >
                      {presets.map((p) => (
                        <option key={p.preset_id} value={p.preset_id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="preset-btn secondary"
                      onClick={handleLoadPreset}
                      disabled={busy || !selectedPresetId}
                    >
                      <FolderOpen size={13} />
                      Load
                    </button>
                  </div>
                  {selectedPreset && (
                    <div className="preset-meta">
                      <span>{selectedPreset.collection_point_count} bins</span>
                      <span>{selectedPreset.blocked_edge_count} blocked</span>
                      <span>{selectedPreset.slippery_edge_count} slippery</span>
                    </div>
                  )}
                </div>
              )}

              {presetFeedback && (
                <p className={`preset-feedback ${presetFeedback.type}`} role="status">
                  {presetFeedback.text}
                </p>
              )}
            </div>

            <div className="divider" />

            <div className="validation-panel">
              <div className="panel-head small-head">
                <h3>Environment check</h3>
                {formattedValidation && (
                  <span className={`validation-badge ${formattedValidation.tone}`}>
                    {formattedValidation.badge}
                  </span>
                )}
              </div>
              <button
                type="button"
                className="preset-btn secondary validation-trigger"
                onClick={refreshValidation}
                disabled={busy || validationLoading}
              >
                <ShieldCheck size={14} />
                {validationLoading ? 'Validating…' : 'Validate environment'}
              </button>

              {validationError && (
                <p className="preset-feedback error" role="status">
                  {validationError}
                </p>
              )}

              {formattedValidation && !validationError && (
                <div className={`validation-box ${formattedValidation.tone}`} role="status">
                  <p className="validation-summary">{formattedValidation.summary}</p>
                  {formattedValidation.reachabilityText && (
                    <p className="validation-reachability">{formattedValidation.reachabilityText}</p>
                  )}
                  {formattedValidation.errors.length > 0 && (
                    <ul className="validation-list error">
                      {formattedValidation.errors.map((errText, idx) => (
                        <li key={idx}>{errText}</li>
                      ))}
                    </ul>
                  )}
                  {formattedValidation.warnings.length > 0 && (
                    <ul className="validation-list warning">
                      {formattedValidation.warnings.map((warnText, idx) => (
                        <li key={idx}>{warnText}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            <div className="divider" />

            <button
              type="button"
              className="reset"
              disabled={busy}
              onClick={() =>
                executeConfirmedReset({
                  resetFn: () =>
                    act(
                      () => apiRequest('/reset', { method: 'POST' }),
                      'Default environment setup restored.'
                    ),
                })
              }
            >
              <RotateCcw size={14} />
              Reset environment
            </button>
          </aside>

          <section className="map-panel">
            <div className="map-toolbar">
              <div>
                <span className="eyebrow">KIET CAMPUS · PROVISIONAL OSM NETWORK</span>
                <h3>Navigation map</h3>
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
                  <activeTool.Icon size={14} />
                  <span>{activeTool.hint}</span>
                </div>
              </div>
            </div>

            <div className="map-wrap">
              <svg
                viewBox={mapViewport.viewBox}
                className={mapViewport.isPanning ? 'is-panning' : ''}
                {...mapViewport.svgProps}
                role="img"
                aria-label="Interactive KIET campus navigation graph"
              >
                <defs>
                  <pattern
                    id="grid"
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
                <rect x={-W} y={-H} width={W * 3} height={H * 3} fill="url(#grid)" />

                <g className="surrounding-buildings-layer" pointerEvents="none">
                  {(graph.surrounding_buildings || []).map((b, idx) => (
                    <g key={`ctx-bld-${idx}`}>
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
                    <g key={`bld-${idx}`}>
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
                      key={`lbl-${idx}`}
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
                    const validTarget = isValidEdgeTarget(condition);
                    const isHovered = hoveredEdgeKey === key && validTarget;

                    const strokeColor =
                      condition === 'blocked'
                        ? '#c83e37'
                        : condition === 'slippery'
                        ? '#c9971c'
                        : '#8b9b92';
                    const strokeWidth =
                      condition === 'blocked'
                        ? 3.6
                        : condition === 'slippery'
                        ? 3.4
                        : 2.3;
                    const dashArray =
                      condition === 'blocked'
                        ? '7 4'
                        : condition === 'slippery'
                        ? '3 3'
                        : undefined;

                    return (
                      <g
                        key={key || i}
                        style={{ cursor: validTarget ? 'pointer' : 'default' }}
                        onMouseEnter={() => {
                          if (validTarget) setHoveredEdgeKey(key);
                        }}
                        onMouseLeave={() => {
                          if (hoveredEdgeKey === key) setHoveredEdgeKey(null);
                        }}
                        onClick={(ev) => handleEdgeClick(ev, e, condition)}
                      >
                        <line
                          x1={p.x}
                          y1={p.y}
                          x2={q.x}
                          y2={q.y}
                          stroke="transparent"
                          strokeWidth="14"
                        />
                        {isHovered && (
                          <line
                            x1={p.x}
                            y1={p.y}
                            x2={q.x}
                            y2={q.y}
                            stroke="#1f4d3a"
                            strokeOpacity="0.28"
                            strokeWidth="8"
                            strokeLinecap="round"
                          />
                        )}
                        <line
                          x1={p.x}
                          y1={p.y}
                          x2={q.x}
                          y2={q.y}
                          stroke={strokeColor}
                          strokeWidth={strokeWidth}
                          strokeDasharray={dashArray}
                          strokeLinecap="round"
                        />
                      </g>
                    );
                  })}
                </g>

                <g className="nodes-layer">
                  {graph.nodes.map((n) => {
                    const p = projection(n);
                    const validTarget = isValidNodeTarget(n.id);
                    const isHovered = hoveredNodeId === n.id && validTarget;
                    const r = n.degree > 2 ? 3.8 : 2.8;

                    return (
                      <g
                        key={n.id}
                        style={{ cursor: validTarget ? 'pointer' : 'default' }}
                        onMouseEnter={() => {
                          if (validTarget) setHoveredNodeId(n.id);
                        }}
                        onMouseLeave={() => {
                          if (hoveredNodeId === n.id) setHoveredNodeId(null);
                        }}
                        onClick={(ev) => handleNodeClick(ev, n)}
                      >
                        <circle cx={p.x} cy={p.y} r="10" fill="transparent" />
                        {isHovered && (
                          <circle
                            cx={p.x}
                            cy={p.y}
                            r="9"
                            fill="#1f4d3a"
                            fillOpacity="0.14"
                            stroke="#1f4d3a"
                            strokeWidth="1.5"
                          />
                        )}
                        <circle
                          cx={p.x}
                          cy={p.y}
                          r={r}
                          fill={n.degree > 2 ? '#2b6cb0' : '#4a84bf'}
                          stroke="#fdfcf9"
                          strokeWidth="1.1"
                        />
                      </g>
                    );
                  })}
                </g>

                <g className="markers-layer" pointerEvents="none">
                  {bins.map((b) => {
                    const n = nodeMap.get(b.node_id);
                    if (!n) return null;
                    const p = projection(n);
                    return (
                      <g key={b.id} transform={`translate(${p.x},${p.y})`}>
                        <circle
                          r="12"
                          fill="#d97724"
                          stroke="#fdfcf9"
                          strokeWidth="2"
                        />
                        <path
                          d="M-4.5 -2.5 H4.5 M-3.5 -2.5 L-2.8 4.5 H2.8 L3.5 -2.5 M-1.8 -4.5 H1.8"
                          fill="none"
                          stroke="#ffffff"
                          strokeWidth="1.4"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                        <text
                          x={markerLabels.bins[b.id]?.dx ?? 0}
                          y={markerLabels.bins[b.id]?.dy ?? -16}
                          textAnchor={markerLabels.bins[b.id]?.anchor ?? 'middle'}
                          className="marker-label"
                        >
                          {b.label}
                        </text>
                      </g>
                    );
                  })}

                  {chargerNode && (() => {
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

                  {startNode && (() => {
                    const p = projection(startNode);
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
                            r="12"
                            fill="#1f2d2e"
                            stroke="#fdfcf9"
                            strokeWidth="2"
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

              <div className="map-legend">
                <span>
                  <i className="swatch building" /> Building
                </span>
                <span>
                  <i className="swatch walkway" /> Walkway
                </span>
                <span>
                  <i className="dot blue" /> Node
                </span>
                <span>
                  <i className="dot orange" /> Collection
                </span>
                <span>
                  <i className="swatch green" /> Charging
                </span>
                <span>
                  <i className="dot robot" /> Robot start
                </span>
                <span>
                  <i className="swatch red" /> Blocked
                </span>
                <span>
                  <i className="swatch yellow" /> Slippery
                </span>
              </div>
            </div>

            <div className="map-footer">
              <span>
                <Info size={14} /> Map positions are provisional demo suggestions. Verify
                against campus reality.
              </span>
              <span>
                Active simulation graph: {graph.components.length} connected component
                {graph.source_graph_meta?.connected_components
                  ? ` (source OSM graph: ${graph.source_graph_meta.connected_components} components)`
                  : ''}
              </span>
            </div>
          </section>
        </div>

        <section className="bottom-note">
          <div className="note-icon">
            <Info size={16} />
          </div>
          <div>
            <b>Before the first simulation</b>
            <p>
              The five collection markers and charging station are initial demo placements
              on the largest connected component. Buildings are non-traversable footprints
              from OpenStreetMap. Use the tools to reposition sites or configure path
              conditions before training.
            </p>
          </div>
        </section>

        <div className="toast" aria-live="polite">
          {busy && <span className="spinner" />}
          {msg}
        </div>
      </main>

      <footer>
        <span>
          ECOSWEEP <b>·</b> CAMPUS WASTE-COLLECTION SIMULATION
        </span>
        <span>ENVIRONMENT CONFIGURATION · PHASE 1</span>
      </footer>
    </div>
  );
}
