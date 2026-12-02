# EcoSweep — Independent Review Log (`CODEX_REVIEW_LOG.md`)

> Maintained by the Independent Technical Reviewer and Project Coordinator. Historical records must never be overwritten; append new review entries chronologically.

---

## Review: `PHASE3-01` — Reward Specification and Q-Learning Evidence
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Reward documentation parity**: `README.md` (`Reward Specification & Q-Learning Guide`) matches `RewardConfig` in `backend/reinforcement_learning/reward_calculator.py` (`+20.0` bin, `+30.0` final bin, `-1.0` move, `-3.0` fail/divert, `+5.0` low-battery charger arrival `< 30%`, `+4.0 / +2.0 / 0.0 / 0.0 / -3.0` charge by battery category, `-50.0` depletion, `-30.0` max-steps/incomplete) and `EpisodeRewardTracker` one-time rules.
2. **State & action schemas**: Accurately documents 4-tuple `(current_node_id, battery_category, remaining_bins_mask, return_feasibility)`, 6-tier `battery_category`, `1.25x` Dijkstra `return_feasibility`, and `get_valid_agent_actions` (`state_encoder.py`).
3. **Honest obstacle handling**: `README.md` explicitly states that blocked edges are excluded by safety action masking (and excluded from stochastic slip diversion), not learned through collisions.
4. **Q-learning evidence (`backend/tests/test_phase3_01_q_evidence.py`)**:
   - `test_q_values_change_after_valid_learning_transition_and_training_run`: Proves exact Bellman update (`0.0 -> 4.25` for `alpha=0.25, gamma=0.9, r=-1.0, max_next=20.0`) and non-zero Q-table population via `TrainingEngine`.
   - `test_blocked_and_invalid_actions_are_excluded_by_safety_masking`: Proves blocked edges, `COLLECT`, and `CHARGE` are masked when invalid.
   - `test_terminal_rewards_and_penalties_applied_honestly_and_only_once`: Proves final bin bonus (`+50.0`) and `BATTERY_DEPLETED` (`-50.0`) apply at most once per episode.
   - `test_autonomous_mission_uses_q_table_without_updating_or_mutating_checkpoint`: Proves `AutonomousSimulationManager.run_session` leaves `agent.Q_table` and checkpoint SHA-256 unchanged.
5. **Data & algorithm preservation**:
   - Synthetic graphs/configs and `tempfile.TemporaryDirectory()` used in `test_phase3_01_q_evidence.py`.
   - Protected hashes verified unchanged:
     - `backend/data/simulation_sites.json`: `A077E1B5DA334695862362167F314D3601CE7744A984E68162E7443C8541CC09`
     - `backend/data/navigation_graph.json`: `38B92E1CDEB85651E659E889D84993503110B2ACD111D7C5E640507BE8BE9718`
     - `backend/models/policies/registry.json`: `C2DEB3930FE5F3F1050B8C733EBCC66B0F3A5046E314715260DDDAFB1F6BA1B7`
     - `backend/models/policies/pol_20261129_212634_9bf97bdd_1cfe/q_table_final.json`: `9D940506F569B7C9A429CB220E6CF8BE5015CC436C2E6CB95B6C3C8D0C4445E8`

### Independently Reproduced Checks
- **Backend tests**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **99 / 99 PASS** (`11.717s`).
- **Frontend tests**: `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` → **36 / 36 PASS** (`359.96ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`1.47s`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live browser checks were not re-executed during this read-only review (no frontend code was modified in `PHASE3-01`; `CHANGELOG.md` and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `1440×900` & `768×900` pass).
- Note: `PHASE2-02` remains marked pending independent reviewer acceptance in `ROADMAP_AND_TASK_REGISTER.md` (not part of this review request).

---

## Review: `PHASE3-02` — Controlled Fixed-Seed Evaluation & Charging/Obstacle Behaviour Evidence
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Isolated fixed-seed evaluation & reproducibility (`backend/tests/test_phase3_02_eval_evidence.py`)**:
   - `test_controlled_fixed_seed_layout_b_evaluation_and_reproducibility`: Evaluates a temporary copy of `pol_20261129_212634_9bf97bdd_1cfe` across 20 paired seeds (`10000..10019`) on an isolated `deepcopy` of Layout B twice (`save_reports=False`), proving identical `q_learning`, `baseline`, `comparison`, and `episodes` outputs, completion `>= 0.75`, depletion `<= 0.20`, and unchanged protected file hashes.
   - `test_blocked_edges_never_traversed_under_stochastic_diversion_and_paired_eval_reproducible`: Proves blocked edges are excluded by safety action masking and never entered even when stochastic diversion is forced (`divert=0.7, stay=0.3`), plus `EvaluationEngine` paired-seed reproducibility (`20000..20004`) on a synthetic obstacle layout.
   - `test_charging_increases_battery_only_at_charger_and_depletion_terminates`: Proves `charge()` raises `ValueError` away from the charger, increases battery by `+25.0%/step` capped at `100.0%` at the charger, and terminates with `BATTERY_DEPLETED` at `0.0%` battery on depletion.
2. **Documentation parity & honesty (`README.md` Section 6)**:
   - All reported 100-episode paired-seed (`10000..10099`) `1cfe` vs. baseline metrics match `backend/results/policy_evaluations/pol_20261129_212634_9bf97bdd_1cfe/eval_20261130_062357_b04151/comparison_summary.txt` verbatim (`83.00%` vs. `100.00%` completion, `13.00%` vs. `0.00%` depletion, `-15.280` vs. `16.170` avg reward, `111.98` vs. `91.57` avg steps, `1330.12` vs. `1018.26` m avg distance, `48.89%` vs. `34.56%` avg final battery, `2.43` vs. `0.81` avg charging actions, `13` `battery_depleted` + `4` `max_steps_reached`).
   - Honestly documents that `1cfe` trails the rule-based baseline and aspirational `REWARD_AND_EVALUATION_SPEC.md` targets (`>= 90%` completion, `<= 5%` depletion), and that blocked-edge avoidance is enforced by safety action masking.
3. **Protected data & algorithm preservation**:
   - `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), and `1cfe/q_table_final.json` (`9D940506...`) verified unchanged.

### Independently Reproduced Checks
- **Targeted tests**: `.\.venv\Scripts\python.exe -m unittest backend.tests.test_phase3_02_eval_evidence -v` → **3 / 3 PASS** (`4.668s`).
- **Full backend suite**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **102 / 102 PASS** (`17.726s`).
- **Full frontend suite**: `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` → **36 / 36 PASS** (`396.63ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`758ms`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live browser checks were not re-executed during this read-only review (no frontend code was modified in `PHASE3-02`; `CHANGELOG.md` and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `1440×900` & `768×900` pass).

---

## Review: `PHASE4-01` — V4 Safety Intervention Telemetry & Autonomous Decision Explainability (`D-07`)
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Backend V4 intervention telemetry (`backend/reinforcement_learning/autonomous_controller.py`)**:
   - `_select_action()` returns `(chosen, intervened, q_values, raw_choice, reason)` without altering V4 action-selection logic.
   - `_step_unlocked()` exposes `raw_selected_action` and `intervention_reason` (`None` when not intervened; `'return_safety_guard'`, `'loop_breaker'`, or `'return_safety_guard+loop_breaker'` when intervened) in `last_decision`.
2. **Frontend explainability & inspector (`autonomousHelpers.js`, `AutonomousDashboard.jsx`, `style.css`)**:
   - `formatInterventionReason(reason)` and `getDecisionExplanation(decision, telemetry)` ground explanations in `selected_action`, battery tier/context, `raw_selected_action`, and `intervention_reason`.
   - `AutonomousDashboard.jsx` renders `.intervention-detail` (`Proposed (Q-table)`, `Applied (Safety)`, `Reason`) when `lastDecision.safety_intervened === true`.
   - *Non-blocking note*: `getDecisionExplanation` checks `telemetry?.battery` while `_build_telemetry` exposes `battery_percentage`, so it falls back to `decision.state_key[1]` (discrete battery tier), which remains accurate and grounded in backend state.
3. **Tests & governance docs**:
   - `backend/tests/test_phase4_01_explainability.py`: 3 isolated tests pass (`none`, `return_safety_guard`, `loop_breaker`).
   - `frontend/tests/autonomousDashboard.test.mjs`: unit tests for `formatInterventionReason` and `getDecisionExplanation` pass.
   - `KNOWN_ISSUES.md` marks `D-07` closed (pending acceptance); `ROADMAP_AND_TASK_REGISTER.md` marks `PHASE3-02` accepted and records `PHASE4-01`.
4. **Protected data preservation**:
   - `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), and `1cfe/q_table_final.json` (`9D940506...`) verified unchanged.

### Independently Reproduced Checks
- **Targeted tests**: `.\.venv\Scripts\python.exe -m unittest backend.tests.test_phase4_01_explainability -v` → **3 / 3 PASS** (`0.241s`).
- **Full backend suite**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **105 / 105 PASS** (`15.588s`).
- **Full frontend suite**: `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` → **37 / 37 PASS** (`337.03ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`676ms`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live browser checks were not re-executed during this read-only review (`CHANGELOG.md` and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `1440×900` & `768×900` pass with `0` console errors, `50/50` requests, and `0` overflow).

---

## Review: `PHASE5-01` — Unified Sidebar Navigation, Home Overview & Train Agent Advanced Disclosure (`D-06`, partial `D-04`)
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Unified 5-destination navigation (`frontend/src/main.jsx`, `frontend/src/utils/homeHelpers.js`, `frontend/src/components/ResultsPlaceholder.jsx`)**:
   - Persistent desktop sidebar and mobile menu button/drawer (`aria-expanded`, `aria-label`, `aria-current="page"`) switch cleanly across `Home` (`#/home` / default `#/`), `Environment` (`#/studio`), `Train Agent` (`#/lab`), `Simulation` (`#/autonomous`), and `Results` (`#/results` placeholder).
   - Existing hash routes (`#/studio`, `#/lab`, `#/autonomous`) preserved.
2. **Home Overview (`frontend/src/components/HomeOverview.jsx`, `homeHelpers.js`)**:
   - Fetches real backend data (`/api/graph`, `/api/config`, `/api/environments/validate`, `/api/rl/policies`, `/api/rl/train/status`, `/api/simulation/autonomous/active`) and derives `summarizeActiveEnvironment` and `deriveAgentReadiness` (`Training`, `Ready`, `Needs retraining`, `Needs evaluation / approval`, `Not trained`) with a single workflow-aware Next Step CTA.
3. **Train Agent Advanced Disclosure (`frontend/src/components/TrainingEvalLab.jsx`)**:
   - `showAdvanced` defaults to `false` (`aria-expanded={showAdvanced}`), collapsing advanced hyperparameters under **Advanced Settings** (`D-06` closed pending acceptance) and prioritizing `ENVIRONMENT SNAPSHOT` over raw hashes.
4. **Tests & protected data**:
   - `frontend/tests/homeHelpers.test.mjs`: 3/3 unit tests pass.
   - `KNOWN_ISSUES.md` marks `D-06` closed (pending acceptance) and `D-04` partial (`Results` in `PHASE5-02`); `ROADMAP_AND_TASK_REGISTER.md` marks `PHASE4-01` accepted and records `PHASE5-01`.
   - `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), and `1cfe/q_table_final.json` (`9D940506...`) verified unchanged.

### Independently Reproduced Checks
- **Backend tests**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **105 / 105 PASS** (`16.807s`).
- **Frontend tests**: `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/homeHelpers.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` → **40 / 40 PASS** (`381.19ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`761ms`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live browser checks were not re-executed during this read-only review (`CHANGELOG.md` and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `1440×900` & `768×900` pass across `#/home`, `#/studio`, `#/lab`, and `#/autonomous` with `0` console errors, `0` failed requests, and `0` overflow).

---

## Review: `PHASE5-02` — Results Dashboard & Read-Only Results Endpoints (`D-04` Completion)
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Read-only backend endpoint (`backend/api/main.py`)**:
   - `GET /api/rl/policies/{policy_id}/training-history` validates `policy_id` (422 on traversal), confines `policy_dir` and `history_path` to `reg.allowed_models_dir` (422 on escape), returns 404 when missing, 422 on corrupt/malformed JSON, and aggregates `training_history.json` episodes into a bucketed series (`avg_reward`, `completion_rate`, `depletion_rate`, `avg_steps`).
2. **Results Dashboard (`frontend/src/components/ResultsDashboard.jsx`, `resultsHelpers.js`, `main.jsx`)**:
   - Replaces `ResultsPlaceholder.jsx` on `#/results` with separated **Training** (SVG charts with units, min/max labels, episode ranges, and explanations), **Missions** (live/recent session + evaluated policy summary table), and **Compare Runs** (side-by-side comparison with `checkRunComparability` `env_fingerprint` match/mismatch status).
3. **Tests, governance & protected data**:
   - `backend/tests/test_phase5_02_results_api.py`: 2 isolated tests pass.
   - `frontend/tests/resultsHelpers.test.mjs`: 3 unit tests pass.
   - `KNOWN_ISSUES.md` marks `D-04` closed (pending acceptance); `ROADMAP_AND_TASK_REGISTER.md` marks `PHASE5-01` accepted and records `PHASE5-02`.
   - `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), and `1cfe/q_table_final.json` (`9D940506...`) verified unchanged.

### Independently Reproduced Checks
- **Targeted backend tests**: `.\.venv\Scripts\python.exe -m unittest backend.tests.test_phase5_02_results_api -v` → **2 / 2 PASS** (`0.128s`).
- **Full backend suite**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **107 / 107 PASS** (`16.361s`).
- **Full frontend suite**: `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/homeHelpers.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/resultsHelpers.test.mjs frontend/tests/studioHelpers.test.mjs` → **43 / 43 PASS** (`360.18ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`765ms`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live browser checks were not re-executed during this read-only review (`CHANGELOG.md` and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `1440×900` & `768×900` pass across `#/results`, `#/home`, `#/lab`, and `#/autonomous` with `0` console errors, `26/26` requests, and `0` overflow).

---

## Review: `PHASE6-01` — Exhibition Hardening & Final Verification
- **Date**: 2026-12-01
- **Verdict**: **APPROVED**
- **Reviewer**: Independent Technical Reviewer & Project Coordinator

### Verified Criteria
1. **Exhibition Demo Script & Documentation (`README.md`)**:
   - `README.md` documents all 5 destination URLs (`#/home`, `#/studio`, `#/lab`, `#/autonomous`, `#/results`), the updated frontend test command (`node --test frontend/tests/*.test.mjs`), and the step-by-step **Exhibition Demo Script** with honest visitor talking points (action-masked blocked edges, read-only mission execution, V4 safety supervision, and known limitations).
2. **Cleanup & Keyboard Accessibility (`frontend/src/style.css`)**:
   - Unused `frontend/src/components/ResultsPlaceholder.jsx` is removed (`Test-Path` → `False`).
   - `:focus-visible` keyboard focus outlines (`outline: 2px solid var(--forest); outline-offset: 2px;`) added for `button`, `a`, `input`, and `select`.
   - `backend/data/environments/` contains `0` live presets.
   - *Non-blocking note*: `CHANGELOG.md` contains a duplicate `PHASE6-01` heading at the bottom; `PHASE2-02` remains marked pending independent reviewer acceptance in `ROADMAP_AND_TASK_REGISTER.md` (not part of this review request).
3. **Protected Data Preservation**:
   - `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), and `1cfe/q_table_final.json` (`9D940506...`) verified unchanged.

### Independently Reproduced Checks
- **Backend tests**: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` → **107 / 107 PASS** (`16.714s`).
- **Frontend tests**: `node --test frontend/tests/*.test.mjs` → **43 / 43 PASS** (`361.54ms`).
- **Production build**: `npm --prefix frontend run build` → **PASS** (`681ms`).

### Verification Limitations
- `.git` directory is absent in the workspace; Git diff/status checks could not be run.
- Live `/api/health` and 5-destination browser audit (`1440×900` & `768×900`) were not re-executed during this read-only review (`PROJECT_STATUS.md`, `CHANGELOG.md`, and `ROADMAP_AND_TASK_REGISTER.md` record the implementation agent's `0` console errors, `0` failed requests, `0` overflow, and `aria-current`/`aria-expanded` pass).
