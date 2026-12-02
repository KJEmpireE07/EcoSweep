# EcoSweep — Product Roadmap

> **Note**: EcoSweep is a campus waste-collection robot simulation platform on the provisional KIET pedestrian graph. It is not a physical robot deployment and does not use live GPS, computer vision, or physical sensors.

## Current Baseline (2026-11-30)
- **Environment**: KIET Campus Layout B (`117` nodes, `121` edges, `1` active component, `29` buildings), fingerprint `9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f`.
- **Approved Policy**: `pol_20261129_212634_9bf97bdd_1cfe` (`V4 Safety-Supervised`, `83%` eval completion, `13%` eval depletion).
- **Implemented Surfaces**: Environment Studio (`#/studio`), Training & Evaluation Lab (`#/lab`), Autonomous Mission Dashboard (`#/autonomous`), and 36 FastAPI endpoints.

---

## Phase 1 — Correctness, Reliability & Documentation (**COMPLETE**)
- **P1-A — Configuration Reliability**: Implemented `_CONFIG_LOCK` (`threading.RLock`), atomic temp-file + `os.replace` writes in `config_store.py`, full read-modify-validate-save `update_config(mutator)` transaction, `validate_config()` in `PUT /api/edge-condition`, and `backend/tests/test_phase1_config_api.py`.
- **P1-B — Mission Telemetry Persistence**: Added `path_history` (deduplicated consecutive nodes), cumulative `safety_interventions_count`, and per-batch `batch_safety_interventions_count` in `autonomous_controller.py`, plus full `path_history` recovery and cumulative count display in `AutonomousDashboard.jsx`.
- **P1-C — Shared Map Projection**: Unified `createMapProjection` (including `±120 m` `surrounding_buildings` bounds) and `placeBuildingLabels` in `mapProjection.js`; removed dead `computeBuildingLabels` and component duplication in `EnvironmentStudio.jsx` and `AutonomousDashboard.jsx`.
- **P1-D — README Alignment**: Updated `README.md` to match the full EcoSweep architecture, 35 API endpoints, test commands, single-process locking, and in-memory session limitations.
- **Phase 1.1 — Targeted UI Polish Pass (complete)**: Fixed stale-state policy toast in `AutonomousDashboard.jsx`, eliminated horizontal overflow in the Eligible Policies card (`style.css`), and added shared `placeMarkerLabels(...)` collision avoidance in `mapProjection.js` for `#/studio` and `#/autonomous`.

---

## Phase 2 — Usability, In-App RL Workflow & Simulation Visualization (In Progress)
- **P2-A — Training & Evaluation Lab (`#/lab`) — COMPLETE**: Implemented in-app UI for `POST /api/rl/train` (with `CANCEL_REQUESTED` vs `CANCELLED` status, `step="any"` alpha input, and stored `training_config` transparency in Training Monitor & Policy Governance), `POST /api/rl/evaluate`, paired-seed Q-learning vs baseline comparison via read-only `GET /api/rl/policies/{policy_id}/evaluations/latest/report`, and manual `approve` / `reject` governance gate with read-only protection for `pol_20261129_212634_9bf97bdd_1cfe`.
- **P2-B — Interactive Map Zoom/Pan & Post-Mission Summary — COMPLETE**: Implemented shared SVG `viewBox` zoom (`1.0x..5.0x`), cursor-centered wheel zoom, clamped drag-pan with `> 5px` click disambiguation, `+` / `−` / `Reset` controls on `#/studio` and `#/autonomous`, and a dismissible/reopenable Post-Mission Summary card with `sessionStorage`-assisted terminal session recovery.
- **P2-C — Enhanced V4 Explainability**: Expose `raw_selected_action` alongside V4 `selected_action` in `last_decision` when `safety_intervened === true`.

---

## Phase 3 — Analytics, Polish & Accessibility (Planned)
- **P3-A — Analytics & Reports (`#/analytics`)**: Read-only endpoints and charts visualizing `training_history.json` (rolling reward, completion, depletion) and `evaluation_results.json` (Q-learning vs baseline).
- **P3-B — Educational Tooltips & Component DOM Tests**: Optional contextual help for Q-learning/V4 terms and React DOM/component test coverage.
