# Technical Audit

> **Scope**: Read-only Phase 0 discovery against `EcoSweep_Project_Governance/` frozen requirements and current repository source code (verified 2026-12-01).

---

## 1. Confirmed Defects & Gaps (Prioritized)

### D-01 (`P1 — High`): Unconfirmed Immediate Persistence & Unconfirmed `Reset environment` in `#/studio`
- **Evidence**: `frontend/src/components/EnvironmentStudio.jsx` (`L103-161`, `L430-442`). Every node/edge click in editing modes immediately mutates `backend/data/simulation_sites.json` via `POST /api/collection-points`, `PUT /api/charging-station`, `PUT /api/config`, or `PUT /api/edge-condition`. Clicking `Reset environment` immediately calls `POST /api/reset` with no confirmation dialog.
- **Governance Violation**: `PRODUCT_REQUIREMENTS.md` requires *"validate and reset with confirmation"*; `USER_EXPERIENCE_AND_DASHBOARD.md` requires *"Confirm destructive reset/delete"*.
- **Risk**: An accidental click or reset immediately changes `env_fingerprint` and invalidates `pol_20261129_212634_9bf97bdd_1cfe` (`STALE`).

### D-02 (`P2 — Medium`): `README.md` Documentation Drift
- **Evidence**: `README.md` (`L3-113`) omits `#/lab` (`Training & Eval Lab`), documents `35` routes instead of `36` (missing `GET /api/rl/policies/{policy_id}/evaluations/latest/report`), lists only `autonomousDashboard.test.mjs` under frontend tests (omitting `labHelpers.test.mjs` and `mapViewport.test.mjs`), and line 112 still claims training/evaluation/approval have no frontend UI.
- **Governance Violation**: `ROADMAP_AND_TASK_REGISTER.md` Phase 1 acceptance: *"docs match actual product"*.

### D-03 (`P2 — Medium`): `#/autonomous` Map Renders Live Disk `edge_conditions` Instead of Session Snapshot
- **Evidence**: `frontend/src/components/AutonomousDashboard.jsx` (`L468`) sets `const edgeConditions = cfg?.edge_conditions || {};` from `GET /api/config`, while `AutonomousSimulationManager.start_session()` (`autonomous_controller.py:151-198`) runs on an isolated deep-copied `config_snapshot`.
- **Governance Violation**: `PRODUCT_REQUIREMENTS.md` & `TECHNICAL_AND_AGENT_DESIGN.md`: *"Map and simulation must use the same environment snapshot."*

### D-04 (`P2 — Medium`): Navigation & Missing `Home` / `Results` Destinations
- **Evidence**: `frontend/src/main.jsx` (`L8-62`) implements 3 hash routes (`#/studio`, `#/lab`, `#/autonomous`) with a horizontal header nav bar. Frozen `PRODUCT_REQUIREMENTS.md` & `USER_EXPERIENCE_AND_DASHBOARD.md` specify 5 destinations (`Home`, `Environment`, `Train Agent`, `Simulation`, `Results`) with a persistent desktop sidebar / mobile drawer, plain-language readiness on `Home`, and separated `Training` vs `Missions` vs `Compare Runs` charts on `Results`.
- **Note**: `PRODUCT_REQUIREMENTS.md` explicitly states: *"Reuse existing screens/components where sensible. Do not rewrite the frontend solely to rename routes."*

### D-05 (`P2 — Medium`): Single-Environment File & Missing Plain-Language Reachability Validation
- **Evidence**: `backend/environment/config_store.py` persists only a single `backend/data/simulation_sites.json`. `EnvironmentStudio.jsx` has no `Save As` / `Load` named environment selector and no plain-language warning when blocked edges disconnect a bin or charger (`CampusEnvironment` only detects unreachable bins at runtime in `baseline_journey.py`).
- **Governance Violation**: `PRODUCT_REQUIREMENTS.md`: *"User can create/edit/save/load environments... Validation explains missing/invalid placements, obstacles overlapping objects, unreachable locations, disconnected map and other unusable configurations in plain language."*

### D-06 (`P2 — Medium`): `#/lab` Exposes All 9 Hyperparameters Upfront & Leads with Raw Hashes
- **Evidence**: `frontend/src/components/TrainingEvalLab.jsx` (`L512-624`) renders all 9 numeric inputs (`episodes`, `alpha`, `gamma`, `initial_epsilon`, `min_epsilon`, `decay_episodes`, `checkpoint_interval`, `rolling_window`, `seed`) in one flat grid, and displays `env_fingerprint` prominently in the intro pill.
- **Governance Violation**: `USER_EXPERIENCE_AND_DASHBOARD.md`: *"Keep primary settings simple; put learning rate, discount factor and exploration settings under Advanced with explanations."* `TECHNICAL_AND_AGENT_DESIGN.md`: *"Display friendly names in UI; keep hashes internal."*

### D-07 (`P2 — Medium`): V4 Safety Intervention Telemetry Omits `raw_selected_action` & Reason
- **Evidence**: `backend/reinforcement_learning/autonomous_controller.py` (`L345-353`) exposes `'safety_intervened': intervened` (`bool`), but does not record the raw Q-table `proposed_action` or the specific intervention reason (`RETURN_AT_RISK` guard vs 6-step loop-breaker). Also, `apply_return_safety_guard()` (`state_encoder.py:181-200`) does not enforce `CHARGE` at `charger_node`, leaving poorly trained policies free to walk away uncharged.
- **Governance Violation**: `TECHNICAL_AND_AGENT_DESIGN.md`: *"If safety logic changes an action, record proposed action, applied action and reason."*

### D-08 (`P3 — Low`): `seed = 0` Coerced to `42` in `AutonomousDashboard.jsx`
- **Evidence**: `frontend/src/components/AutonomousDashboard.jsx` (`L488`, `L549`) uses `Number(seed) || 42`, turning valid seed `0` into `42`.

### D-09 (`P3 — Low`): In-Memory Job & Mission State Lost on Backend Restart
- **Evidence**: `TrainingJobManager`, `EvaluationJobManager`, and `AutonomousSimulationManager` store active/completed job & session dicts in memory. `TrainingEvalLab` and `AutonomousDashboard` handle `404` gracefully, but completed mission history is not persisted to disk (`Results` Phase 5).

---

## 2. What Already Works Well (Reuse — Do Not Rebuild)
- **Core Simulation (`backend/environment/campus_env.py`)**: Deterministic seeded stochastic transitions (`80/10/10` normal, `55/30/15` slippery), distance-based battery, finite bin quantities, no repeat collection, clean terminal reasons.
- **Q-Learning & Evaluation (`backend/reinforcement_learning/`)**: Genuine Bellman updates (`QLearningAgent`), 4-tuple state encoding, `RewardCalculator` with anti-exploit `EpisodeRewardTracker`, `CheckpointManager` with validation, paired-seed `EvaluationEngine`, `env_fingerprint.py`, and `PolicyRegistry` with SHA-256 integrity.
- **Config Locking (`config_store.py`)**: `_CONFIG_LOCK` (`RLock`) + atomic `os.replace` writes.
- **Interactive Maps (`mapProjection.js`, `mapViewport.js`, `useMapViewport.js`)**: Uniform metric projection, collision-aware building & marker labels, `viewBox` zoom/pan/reset, and `> 5px` drag-click disambiguation.
- **Autonomous Execution (`autonomous_controller.py`, `AutonomousDashboard.jsx`)**: Isolated snapshots, interruptible `Run(1..250)`, `last_decision` Q-value inspector, `path_history`, `safety_interventions_count`, session recovery, and Post-Mission Summary.
