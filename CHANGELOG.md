# Changelog

## 2026-12-01 — PHASE1-01 — Stabilize Reset Confirmation, Snapshot Edge Consistency, Seed 0 & Docs Sync
- Added/changed:
  - Added `window.confirm` guard before `POST /api/reset` in `frontend/src/components/EnvironmentStudio.jsx`.
  - Exposed immutable snapshot `edge_conditions` in `AutonomousSimulationManager._build_telemetry()` (`backend/reinforcement_learning/autonomous_controller.py`) and wired `resolveDisplayedEdgeConditions(session, cfg)` in `frontend/src/components/AutonomousDashboard.jsx`.
  - Added `parseMissionSeed(rawSeed)` in `frontend/src/utils/autonomousHelpers.js` and updated `handleStart` / `handleReset` in `AutonomousDashboard.jsx` so `seed = 0` is preserved.
  - Updated `README.md` (`#/lab`, 36 API routes, all 3 frontend test files); initialized `KNOWN_ISSUES.md` and `CHANGELOG.md`.
- Fixed: `D-01` (unconfirmed reset), `D-02` (`README.md` drift), `D-03` (snapshot `edge_conditions` map mismatch), `D-08` (`seed = 0` coercion to `42`).
- Tests: Backend `85 / 85 PASS` (`13.578 s`), Frontend `28 / 28 PASS` (`377.33 ms`), `vite build` `PASS` (`1.36 s`), Browser (`1440×900` & `768×900`) `0` console errors / `0` failed requests.
- Data inventory: `simulation_sites.json` (Layout B `9bf97bdd...`, SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), and `1cfe/q_table_final.json` (SHA-256 `9D940506...`) remain intact. `registry.json` (SHA-256 `C2DEB393...`) currently holds **10** policies (vs reviewer baseline `017F1166...`) and **8** evaluation result directories due to `babd` (`11:13:57Z`), `8115` (`11:36:12Z`), and `c2fb` (`13:51:14Z`, evaluated `14:08:47Z` outside agent `PHASE1-01` tool windows).
- Known limitations: `D-04`–`D-07`, `D-09` remain tracked in `KNOWN_ISSUES.md` for Phases 2–5.
- User acceptance: pending

## 2026-12-01 — PHASE1-02 — Honest Interrupted-Job Recovery
- Added/changed:
  - Added optional `evaluation_status` parameter to `PolicyRegistry.update_status()` (`backend/reinforcement_learning/policy_registry.py`).
  - Added idempotent `reconcile_interrupted_jobs()` on startup in `TrainingJobManager` (`TRAINING -> FAILED`, `training_status='interrupted_by_restart'`) and `EvaluationJobManager` (`EVALUATING -> TRAINED`, `evaluation_status='interrupted_by_restart'`) and exposed `interrupted_policies` in `get_status()`.
  - Added `backend/tests/test_phase1_02_recovery.py` verifying orphaned `TRAINING` and `EVALUATING` reconciliation and startup idempotency.
  - Added `buildInterruptedJobsNotice` + `interrupted_by_restart` governance explanations (`labHelpers.js`, `TrainingEvalLab.jsx`) and `formatLostSessionNotice` (`autonomousHelpers.js`, `AutonomousDashboard.jsx`: `"could not be recovered; the backend may have restarted"`).
- Fixed: Orphaned `TRAINING`/`EVALUATING` registry lock-in after backend restart; silent autonomous `404` recovery swallowing.
- Tests: Backend `87 / 87 PASS` (`12.906 s`); Frontend `32 / 32 PASS` (`417.17 ms`); `vite build` `PASS` (`813 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and all `8` evaluation result directories untouched.
- Known limitations: `sessionStorage` injection for live `404` autonomous recovery could not be triggered in `webview_browser` sandbox (covered by unit test `formatLostSessionNotice`).
- User acceptance: pending

## 2026-12-01 — PHASE1-03 — Eliminate Lab Error-Alert Overflow
- Added/changed:
  - Updated `.lab-inline-alert` (`min-width: 0; max-width: 100%; overflow-wrap: anywhere; word-break: break-word`) and `.error-banner span` (`min-width: 0; overflow-wrap: anywhere`) in `frontend/src/style.css`.
  - Added `D-10` CSS regression test in `frontend/tests/labHelpers.test.mjs`.
  - Updated `KNOWN_ISSUES.md` (`D-10` closed pending acceptance) and `ROADMAP_AND_TASK_REGISTER.md` (`PHASE1-01` accepted by independent reviewer; `PHASE1-03` recorded).
- Fixed: `D-10` (long unbroken Windows file-path overflow in `#/lab` alerts).
- Tests: Backend `87 / 87 PASS` (`11.325 s`); Frontend `33 / 33 PASS` (`326.11 ms`); `vite build` `PASS` (`799 ms`); Browser (`#/lab` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and all `8` evaluation result directories untouched.
- Known limitations: None for `D-10`.
- User acceptance: pending

## 2026-12-01 — PHASE2-01 — Named Environment Presets: Save As, List, and Load
- Added/changed:
  - Added atomic preset storage under `backend/data/environments/` (`ENVIRONMENTS_DIR`, `validate_preset_name`, `list_environment_presets`, `save_environment_preset`, `load_environment_preset`, `PresetConflictError`, `PresetNotFoundError`) in `backend/environment/config_store.py`.
  - Added `GET /api/environments`, `POST /api/environments/save-as`, and `POST /api/environments/load` in `backend/api/main.py` (`409` on duplicate without `overwrite`, `404` on missing preset, `422` on invalid/corrupt preset/name).
  - Added `fetchEnvironmentPresets`, `saveEnvironmentPreset`, and `loadEnvironmentPreset` in `frontend/src/api/client.js`; added `validatePresetName` and `executeConfirmedLoadPreset` in `frontend/src/utils/studioHelpers.js`.
  - Added compact `Saved presets` panel in `EnvironmentStudio.jsx` & `style.css` with Save As, duplicate-overwrite confirmation, preset selector, metadata counts, Load confirmation, and feedback banner.
  - Added `backend/tests/test_phase2_01_presets.py` (isolated `tempfile.TemporaryDirectory()`) and `studioHelpers.test.mjs` preset unit tests.
- Fixed: Partial `D-05` (multi-environment named presets Save As / List / Load).
- Tests: Backend `91 / 91 PASS` (`12.431 s`); Frontend `35 / 35 PASS` (`453.228 ms`); `vite build` `PASS` (`944 ms`); Browser (`#/studio` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and `6` policy evaluation folders (`8` eval runs) untouched; `0` live presets created.
- Known limitations: Plain-language UI reachability/disconnect warnings remain open in `D-05` for a subsequent Phase 2 task.
- User acceptance: pending

## 2026-12-01 — PHASE2-02 — Plain-Language Environment Validation
- Added/changed:
  - Added read-only `validate_environment_readiness()` and `_bfs_reachable()` in `backend/environment/config_store.py` and `GET /api/environments/validate` in `backend/api/main.py` checking robot start, charging station, active collection points, and BFS reachability excluding blocked edges.
  - Added `validateActiveEnvironment()` in `frontend/src/api/client.js`, `formatEnvironmentValidation()` in `frontend/src/utils/studioHelpers.js`, and the `Environment check` panel + `Validate environment` button in `EnvironmentStudio.jsx` & `style.css`.
  - Added `backend/tests/test_phase2_02_validation.py` (isolated `tempfile.TemporaryDirectory()` tests for valid, blocked-bin, blocked-charger, disconnected, and missing placements) and `formatEnvironmentValidation` unit test in `studioHelpers.test.mjs`.
- Fixed: Remainder of `D-05` (plain-language reachability/disconnect validation in Environment Studio).
- Tests: Backend `95 / 95 PASS` (`12.050 s`); Frontend `36 / 36 PASS` (`387.18 ms`); `vite build` `PASS` (`828 ms`); Browser (`#/studio` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and `6` policy evaluation folders (`8` eval runs) untouched; `0` live presets created.
- Known limitations: None for `D-05`.
- User acceptance: pending

## 2026-12-01 — PHASE3-01 — Reward Specification and Q-Learning Evidence
- Added/changed:
  - Added visitor-friendly `Reward Specification & Q-Learning Guide` and environment endpoint list to `README.md`, matching `RewardConfig` (`reward_calculator.py`), `state_encoder.py`, and `q_learning_agent.py` verbatim.
  - Added `backend/tests/test_phase3_01_q_evidence.py` (using synthetic graphs/configs and `tempfile.TemporaryDirectory()`) proving Bellman Q-value updates, blocked-edge safety action masking, one-time terminal rewards/penalties, and Q-table/checkpoint immutability during autonomous missions.
- Tests: Backend `99 / 99 PASS` (`11.494 s`); Frontend `36 / 36 PASS` (`316.90 ms`); `vite build` `PASS` (`894 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`24/24`), `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and all reward/algorithm/safety rules untouched.
- User acceptance: pending

## 2026-12-01 — PHASE3-02 — Controlled Fixed-Seed Evaluation & Charging/Obstacle Behaviour Evidence
- Added/changed:
  - Added `backend/tests/test_phase3_02_eval_evidence.py` using isolated `deepcopy`/`tempfile.TemporaryDirectory()` snapshots verifying paired-seed `EvaluationEngine` reproducibility on canonical Layout B (`pol_20261129_212634_9bf97bdd_1cfe`), blocked-edge exclusion under forced stochastic diversion, and charging/battery-depletion mechanics.
  - Documented observed `100`-episode fixed-seed (`10000..10099`) `1cfe` vs. rule-based baseline metrics and honest limitations in `README.md`.
- Tests: Targeted `3 / 3 PASS` (`8.172 s`); Backend `102 / 102 PASS` (`24.453 s`); Frontend `36 / 36 PASS` (`343.72 ms`); `vite build` `PASS` (`749 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`49/49`), `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and `6` policy evaluation folders untouched.
- User acceptance: pending

## 2026-12-01 — PHASE4-01 — V4 Safety Intervention Telemetry & Autonomous Decision Explainability (D-07)
- Added/changed:
  - Updated `AutonomousSimulationManager._select_action()` and `_step_unlocked()` (`backend/reinforcement_learning/autonomous_controller.py`) to expose `raw_selected_action` and `intervention_reason` (`None`, `'return_safety_guard'`, `'loop_breaker'`, or `'return_safety_guard+loop_breaker'`) in `last_decision`.
  - Added `formatInterventionReason` and grounded `getDecisionExplanation(decision, telemetry)` in `frontend/src/utils/autonomousHelpers.js`; updated `AutonomousDashboard.jsx` & `style.css` AI Decision Inspector to display proposed vs. applied action and reason when `safety_intervened === true`.
  - Added `backend/tests/test_phase4_01_explainability.py` and `autonomousDashboard.test.mjs` explainability tests.
- Fixed: `D-07` (V4 safety intervention transparency and state-grounded explanations).
- Tests: Backend `105 / 105 PASS` (`16.777 s`); Frontend `37 / 37 PASS` (`334.52 ms`); `vite build` `PASS` (`725 ms`); Browser (`#/autonomous` & `#/lab` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`50/50`), `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and `6` policy evaluation folders untouched.
- User acceptance: pending

## 2026-12-01 — PHASE6-01 — Exhibition Hardening & Final Verification
- Added/changed:
  - Added the step-by-step **Exhibition Demo Script** and updated all 5 destination URLs and frontend test command (`node --test frontend/tests/*.test.mjs`) in `README.md`.
  - Removed unused `frontend/src/components/ResultsPlaceholder.jsx` and added `:focus-visible` keyboard focus outlines in `frontend/src/style.css`.
  - Verified `/api/health` (`200 OK`), all 5 destinations (`#/home`, `#/studio`, `#/lab`, `#/autonomous`, `#/results`) at `1440×900` & `768×900`, `aria-current="page"`, and `aria-expanded` mobile drawer toggling.
- Tests: Backend `107 / 107 PASS` (`16.698 s`); Frontend `43 / 43 PASS` (`376.41 ms`); `vite build` `PASS` (`1.05 s`); Browser (`1440×900` & `768×900` across all 5 routes) `0` console errors, `0` failed requests, `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), `6` policy evaluation folders untouched, and `0` live presets in `backend/data/environments/`.
- User acceptance: accepted (2026-12-01)

## 2026-12-01 — PHASE5-01 — Unified Sidebar Navigation, Home Overview & Train Agent Advanced Disclosure
- Added/changed:
  - Added unified 5-destination desktop sidebar + responsive mobile drawer (`Home`, `Environment`, `Train Agent`, `Simulation`, `Results`) in `frontend/src/main.jsx` and `frontend/src/style.css`, preserving `#/studio`, `#/lab`, and `#/autonomous` and adding `#/home` (default `#/`) and `#/results` placeholder (`ResultsPlaceholder.jsx`).
  - Added `HomeOverview.jsx` and `homeHelpers.js` (`parseHashRoute`, `routeToHash`, `deriveAgentReadiness`, `summarizeActiveEnvironment`) showing active campus mini-map, validation status, plain-language agent readiness, real backend activity, and a single Next Step CTA.
  - Collapsed the 8 advanced Q-learning parameters in `TrainingEvalLab.jsx` under an accessible **Advanced Settings** toggle (`D-06`) and made `ENVIRONMENT SNAPSHOT` primary over `COMPATIBILITY ID`.
  - Added `frontend/tests/homeHelpers.test.mjs`.
- Fixed: `D-06` (Train Agent Advanced disclosure); partial `D-04` (`Home` + unified navigation).
- Tests: Backend `105 / 105 PASS` (`15.635 s`); Frontend `40 / 40 PASS` (`468.25 ms`); `vite build` `PASS` (`691 ms`); Browser (`#/home`, `#/studio`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` horizontal overflow.
- Data preserved: All backend RL/environment files and protected data (`simulation_sites.json`, `navigation_graph.json`, `registry.json`, `1cfe/q_table_final.json`) untouched.
- User acceptance: pending

## 2026-12-01 — PHASE5-02 — Results Dashboard & Read-Only Results Endpoints
- Added/changed:
  - Added read-only `GET /api/rl/policies/{policy_id}/training-history` in `backend/api/main.py` with `PolicyRegistry` lookup, path-traversal/confinement checks, schema validation, and bucketed training series aggregation.
  - Added `fetchPolicyTrainingHistory` in `frontend/src/api/client.js`, `resultsHelpers.js` (`buildChartPolyline`, `checkRunComparability`, `extractEvaluatedPolicies`, `summarizeTrainingSeries`), and `ResultsDashboard.jsx` (`#/results`) with separated **Training**, **Missions**, and **Compare Runs** tabs wired in `main.jsx` & `style.css`.
  - Added `backend/tests/test_phase5_02_results_api.py` and `frontend/tests/resultsHelpers.test.mjs`.
  - Updated `README.md` API route list with `GET /api/rl/policies/{policy_id}/training-history`.
- Fixed: `D-04` (Results Dashboard implemented; closed pending reviewer acceptance).
- Tests: Backend `107 / 107 PASS` (`20.568 s`); Frontend `43 / 43 PASS` (`459.52 ms`); `vite build` `PASS` (`658 ms`); Browser (`#/results`, `#/home`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`26/26`), `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), and `6` policy evaluation folders untouched.
- User acceptance: pending

## 2026-12-01 — PHASE6-01 — Exhibition Hardening & Final Verification
- Added/changed:
  - Added the step-by-step **Exhibition Demo Script** and updated all 5 destination URLs and frontend test command (`node --test frontend/tests/*.test.mjs`) in `README.md`.
  - Removed unused `frontend/src/components/ResultsPlaceholder.jsx` and added `:focus-visible` keyboard focus outlines in `frontend/src/style.css`.
  - Verified `/api/health` (`200 OK`), all 5 destinations (`#/home`, `#/studio`, `#/lab`, `#/autonomous`, `#/results`) at `1440×900` & `768×900`, `aria-current="page"`, and `aria-expanded` mobile drawer toggling.
- Tests: Backend `107 / 107 PASS` (`16.698 s`); Frontend `43 / 43 PASS` (`376.41 ms`); `vite build` `PASS` (`1.05 s`); Browser (`1440×900` & `768×900` across all 5 routes) `0` console errors, `0` failed requests, `0` horizontal overflow.
- Data preserved: `simulation_sites.json` (SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), `registry.json` (SHA-256 `C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (SHA-256 `9D940506...`), `6` policy evaluation folders untouched, and `0` live presets in `backend/data/environments/`.
- User acceptance: accepted (2026-12-01)
