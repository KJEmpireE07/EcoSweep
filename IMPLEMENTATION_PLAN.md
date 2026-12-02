# Implementation Plan

> **Objective**: Align the working EcoSweep platform with the frozen `EcoSweep_Project_Governance/` specification across Phases 1–6 by reusing existing backend engines and React views rather than rewriting them.

---

## Architecture Mapping (Current → Target)

| Target Destination (`USER_EXPERIENCE_AND_DASHBOARD.md`) | Current Implementation | Migration Strategy |
|---|---|---|
| **Home** | *(Missing)* | Add lightweight `HomeOverview.jsx` (`#/home` / `#/`) showing active environment mini-map/summary, agent readiness (`Ready` / `Needs retraining` / `Training` / `Not trained` in plain language), one clear "Next step" CTA, and latest mission summary. |
| **Environment** | `EnvironmentStudio.jsx` (`#/studio`) | Reuse `EnvironmentStudio.jsx` + `mapViewport.js`. Add `Reset` confirmation, named environment `Save As` / `Load` presets, and plain-language connectivity/reachability validation. |
| **Train Agent** | `TrainingEvalLab.jsx` (`#/lab`) | Reuse `TrainingEvalLab.jsx`. Keep primary settings simple (environment + episodes/preset) and collapse `α`, `γ`, `ε` schedule, seed, and checkpoint interval under an **Advanced** toggle with plain explanations. |
| **Simulation** | `AutonomousDashboard.jsx` (`#/autonomous`) | Reuse `AutonomousDashboard.jsx`. Expose snapshot `edge_conditions` and `raw_selected_action` + intervention reason; label "What is the robot doing?" plainly from actual state. |
| **Results** | *(Partial: `#/lab` summary + `#/autonomous` Post-Mission Summary)* | Add `ResultsDashboard.jsx` (`#/results`) with separated **Training**, **Missions**, and **Compare Runs** tabs backed by read-only endpoints over `training_history.json`, `evaluation_results.json`, and persisted mission records. |

*Note*: Existing hash routes (`#/studio`, `#/lab`, `#/autonomous`) can remain supported alongside sidebar navigation so no existing links or tests break.

---

## Phased Plan (Aligned to `ROADMAP_AND_TASK_REGISTER.md`)

### Phase 1 — Stabilize & Simplify
1. Add `window.confirm` before `Reset environment` in `EnvironmentStudio.jsx` (`D-01`).
2. Fix `Number(seed) || 42` in `AutonomousDashboard.jsx` so `seed = 0` is preserved (`D-08`).
3. Include `edge_conditions` in `AutonomousSimulationManager._build_telemetry()` (or `current_state`) and render snapshot `edge_conditions` in `AutonomousDashboard.jsx` when a session is active (`D-03`).
4. Update `README.md` to match the 36 API routes, `#/lab`, and all 3 frontend test files (`D-02`).
5. Initialize root `KNOWN_ISSUES.md` and `CHANGELOG.md` from `EcoSweep_Project_Governance/` templates.

### Phase 2 — Environment Builder
1. Add named environment preset storage (e.g., `backend/data/environments/*.json`) with `GET /api/environments`, `POST /api/environments/save-as`, and `POST /api/environments/load` (while keeping `simulation_sites.json` as the active environment).
2. Add `GET /api/config/validate` (or enrich `GET /api/config`) computing graph reachability from `robot_start_node` to `charging_station` and every `collection_point`, returning plain-language warnings for disconnected/unreachable placements.

### Phase 3 — Q-Learning & Reward Quality
1. Publish a plain-language reward table in documentation matching `RewardConfig` (`reward_calculator.py`).
2. Run controlled fixed-seed evaluations across Layout B and obstacle layouts (only with explicit approval), documenting Q-table updates, charging behaviour, and obstacle avoidance honestly.

### Phase 4 — Autonomous Simulation & Explainability
1. Expose `raw_selected_action` and `intervention_reason` (`return_safety_guard` vs `loop_breaker`) in `last_decision` when `safety_intervened === true` (`D-07`).
2. Update `AutonomousDashboard.jsx` AI Decision Inspector to show proposed vs. applied action and plain-language "What is the robot doing?" explanation.

### Phase 5 — Home, Results Dashboard & Unified Sidebar Navigation
1. Add persistent desktop sidebar / mobile drawer (`Home`, `Environment`, `Train Agent`, `Simulation`, `Results`) in `main.jsx` + `style.css` preserving `#f6f4ee` / `#1f4d3a` / `#1e2728` / `#d97724`.
2. Build `HomeOverview.jsx` with readiness status, mini-map, single Next Step CTA, and recent activity.
3. Build `ResultsDashboard.jsx` with read-only backend endpoints for `training_history.json` curves, `evaluation_results.json` comparisons, and persisted mission summaries.
4. Simplify `TrainingEvalLab.jsx` by collapsing advanced hyperparameters under an **Advanced** disclosure (`D-06`).

### Phase 6 — Exhibition Hardening
1. Full backend/frontend test pass, production build, `1440×900` & `768×900` responsive/accessibility audit, startup verification, and demo script verification.

---

## Proposed First Implementation Task (Awaiting Approval)

### `PHASE1-01` — Stabilize Reset Confirmation, Snapshot Edge Consistency, Seed `0` Fix & Docs Sync
- **Scope**:
  1. Require confirmation before `Reset environment` in `EnvironmentStudio.jsx`.
  2. Include `edge_conditions` in `AutonomousSimulationManager._build_telemetry()` and prefer `session.edge_conditions` in `AutonomousDashboard.jsx` when a session is active.
  3. Fix `Number(seed) || 42` in `AutonomousDashboard.jsx` so `seed = 0` works.
  4. Sync `README.md` with `#/lab`, 36 API routes, and all 3 frontend test files; create `KNOWN_ISSUES.md` and `CHANGELOG.md` from governance templates.
- **Files Likely to Change**:
  - `backend/reinforcement_learning/autonomous_controller.py` (additive `edge_conditions` field in `_build_telemetry`)
  - `backend/tests/test_phase_c1_autonomous.py`
  - `frontend/src/components/EnvironmentStudio.jsx`
  - `frontend/src/components/AutonomousDashboard.jsx`
  - `frontend/tests/autonomousDashboard.test.mjs`
  - `README.md`, `KNOWN_ISSUES.md` (new), `CHANGELOG.md` (new)
- **Risks & Mitigations**:
  - *Risk*: Additive field in `_build_telemetry` could affect strict dict equality tests if any exist. *Mitigation*: Check `test_phase_c1_autonomous.py` and run full `unittest` suite.
  - *Protected Data*: `simulation_sites.json`, `navigation_graph.json`, `registry.json`, and all checkpoints remain untouched.
- **Acceptance Criteria**:
  1. Clicking `Reset environment` in `#/studio` prompts for confirmation and cancels cleanly if declined.
  2. Active autonomous sessions return `edge_conditions` from their immutable snapshot, and `#/autonomous` renders `session.edge_conditions` when a session is active.
  3. Entering `seed = 0` in `#/autonomous` sends `seed: 0` rather than `42`.
  4. `README.md` accurately lists all 3 routes, 36 API endpoints, and 3 frontend test files.
  5. Full backend tests, full frontend tests, `vite build`, and browser checks at `1440×900` & `768×900` pass with `0` console errors.
