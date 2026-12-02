# Frozen Roadmap and Task Register

The product direction is frozen. Implementation details can be optimized within a task; phases and requirements cannot be silently changed. If a blocker requires scope change, stop, explain options/risks/data impact and request approval.

## Phase 0 — Repository discovery (NEXT; read-only)
Inspect governance files, existing AGENT.md/README, source, routes, APIs, reward function, state/action model, persistence, tests and data. Verify environment and active jobs without resetting or retraining. Run existing tests/build where dependencies permit.

Deliver:
- PROJECT_STATUS.md — implemented/partial/missing/broken against requirements.
- TECHNICAL_AUDIT.md — evidence-backed prioritized defects.
- IMPLEMENTATION_PLAN.md — map current code to target UX/architecture.
- One proposed Phase 1 task with exact files, risks and acceptance criteria.

Acceptance: no source/data changed; claims have path/test/command evidence; unknowns labelled; no speculative features. User reviews and approves before Phase 1.

## Phase 1 — Stabilize and simplify
Fix reliability defects, test isolation, interrupted-job recovery, environment snapshot consistency, destructive reset confirmation, validation and documentation drift. Remove genuinely dead/duplicate UI only after dependency analysis. Do not remove useful evaluation infrastructure without mapping it.

Acceptance: no data/checkpoint loss; essential workflow tests pass; backend/frontend suites pass; production build succeeds; browser checks at 1440×900 and 768×900; no console errors/overflow; docs match actual product.

## Phase 2 — Environment builder
Reliable placement/edit/removal of start, charger, bins, obstacles; save/load; plain-language validation; same snapshot passed to training and simulation; preserve historical environments. Tests cover editor, persistence, validation and compatibility.

## Phase 3 — Q-learning and reward quality
Document exact reward values; review state/action/reward/termination; prove Q-table updates; test obstacle, battery and charging behaviour; run fixed-seed multi-episode evaluation; report honestly; no hardcoded route.

## Phase 4 — Autonomous simulation
Require compatible trained Q-table; reliable controls; live map/telemetry reflect actual simulation; explanations grounded in state; pause/resume/stop/recovery tested; safety interventions transparent; no map mismatch.

## Phase 5 — Results dashboard
Separate training and mission metrics; charts labelled with units/source; historical runs available; comparisons only under comparable conditions; no fabricated metrics.

## Phase 6 — Exhibition hardening
Reliable startup; preserve demo environment/model; full test/build/browser verification; responsive/accessibility review; documentation and demo script.

## Current state
- Phase 0 (Read-only discovery): **COMPLETE** (`PROJECT_STATUS.md`, `TECHNICAL_AUDIT.md`, `IMPLEMENTATION_PLAN.md` created).
- `PHASE1-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE1-02`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE1-03`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE2-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE2-02`: **IMPLEMENTED & SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE**.
- `PHASE3-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE3-02`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE4-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE5-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE5-02`: **ACCEPTED BY INDEPENDENT REVIEWER**.
- `PHASE6-01`: **ACCEPTED BY INDEPENDENT REVIEWER**.

## Task record: PHASE6-01 (2026-12-01)
- **Approved scope**: Exhibition hardening & final verification — added step-by-step **Exhibition Demo Script** and updated route/test documentation in `README.md`; removed unused `ResultsPlaceholder.jsx`; added `:focus-visible` keyboard focus rings in `style.css`; verified `/api/health` (`200 OK`), all 5 destinations at `1440×900` & `768×900`, and protected data invariance.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders preserved untouched; `0` live presets in `backend/data/environments/`.
- **Implementation-agent self-tests**: Backend `107 / 107 PASS` (`16.698 s`); Frontend `43 / 43 PASS` (`376.41 ms`); `vite build` `PASS` (`1.05 s`); Browser (`#/home`, `#/studio`, `#/lab`, `#/autonomous`, `#/results` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` horizontal overflow, `aria-current="page"` & `aria-expanded` verified.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE5-02 (2026-12-01)
- **Approved scope**: Read-only `GET /api/rl/policies/{policy_id}/training-history` endpoint with path-confinement & schema guards; `ResultsDashboard.jsx` (`#/results`) replacing `ResultsPlaceholder.jsx` with **Training** SVG charts (units, axis labels, explanations), **Missions** summary table, and **Compare Runs** comparability check (`env_fingerprint` match vs. mismatch warning); `backend/tests/test_phase5_02_results_api.py` & `frontend/tests/resultsHelpers.test.mjs` (`D-04` closed pending acceptance).
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders preserved untouched; `RewardConfig`, `QLearningAgent`, `state_encoder.py`, `CampusEnvironment`, `EvaluationEngine`, and evaluation thresholds untouched.
- **Implementation-agent self-tests**: Backend `107 / 107 PASS` (`20.568 s`, including `2/2` in `test_phase5_02_results_api.py`); Frontend `43 / 43 PASS` (`459.52 ms`, including `3/3` in `resultsHelpers.test.mjs`); `vite build` `PASS` (`658 ms`); Browser (`#/results`, `#/home`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`26/26`), `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE5-01 (2026-12-01)
- **Approved scope**: Unified 5-destination sidebar/mobile navigation (`Home`, `Environment`, `Train Agent`, `Simulation`, `Results` placeholder), `HomeOverview` (`#/home` default `#/`) with Campus Environment mini-map + Agent & Mission Readiness + single Next Step CTA grounded in real backend endpoints, and `TrainingEvalLab.jsx` **Advanced Settings** disclosure (`D-06` closed pending acceptance; `D-04` partial).
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and all backend Python RL/environment files untouched.
- **Implementation-agent self-tests**: Backend `105 / 105 PASS` (`15.635 s`); Frontend `40 / 40 PASS` (`468.25 ms`, including `homeHelpers.test.mjs`); `vite build` `PASS` (`691 ms`); Browser (`#/home`, `#/studio`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE4-01 (2026-12-01)
- **Approved scope**: Close `D-07` by exposing `raw_selected_action` and `intervention_reason` (`None`, `'return_safety_guard'`, `'loop_breaker'`, or `'return_safety_guard+loop_breaker'`) in `AutonomousSimulationManager._select_action()` & `_step_unlocked()`, grounding `getDecisionExplanation(decision, telemetry)` in actual state/action, and displaying proposed vs. applied action + reason in `AutonomousDashboard.jsx` AI Decision Inspector when `safety_intervened === true`.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders preserved untouched; V4 action-selection logic, `RewardConfig`, `QLearningAgent`, and evaluation thresholds unchanged.
- **Implementation-agent self-tests**: Backend `105 / 105 PASS` (`16.777 s`, including `3/3` in `test_phase4_01_explainability.py`); Frontend `37 / 37 PASS` (`334.52 ms`, including `formatInterventionReason` & `getDecisionExplanation` in `autonomousDashboard.test.mjs`); `vite build` `PASS` (`725 ms`); Browser (`#/autonomous` & `#/lab` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`50/50`), `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE3-02 (2026-12-01)
- **Approved scope**: Add isolated `backend/tests/test_phase3_02_eval_evidence.py` proving controlled fixed-seed Layout B evaluation reproducibility (`1cfe` vs. baseline), blocked-edge exclusion under stochastic diversion, charging/battery-depletion mechanics, and paired-seed evaluation reproducibility; document observed fixed-seed metrics and honest limitations in `README.md`.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders (`8` eval runs) preserved untouched; all reward values, Q-learning equations, safety rules, and evaluation thresholds unchanged.
- **Implementation-agent self-tests**: Targeted `test_phase3_02_eval_evidence` `3 / 3 PASS` (`8.172 s`); Backend `102 / 102 PASS` (`24.453 s`); Frontend `36 / 36 PASS` (`343.72 ms`); `vite build` `PASS` (`749 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`49/49` `200 OK`), `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE3-01 (2026-12-01)
- **Approved scope**: Document exact `RewardConfig` values, state/action schemas, safety action masking (blocked edges excluded, not learned collision avoidance), battery/charging rules, and Bellman Q-learning update in `README.md`; add isolated `test_phase3_01_q_evidence.py` proving Q-value updates, blocked-action exclusion, one-time terminal rewards/penalties, and Q-table/checkpoint immutability during autonomous missions.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders (`8` eval runs) preserved untouched; all reward values, Q-learning equations, safety rules, and evaluation thresholds unchanged.
- **Implementation-agent self-tests**: Backend `99 / 99 PASS` (`11.494 s`, including `4/4` in `test_phase3_01_q_evidence.py` using synthetic configs & `tempfile.TemporaryDirectory()`); Frontend `36 / 36 PASS` (`316.90 ms`); `vite build` `PASS` (`894 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`24/24` `200 OK`), `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE2-02 (2026-12-01)
- **Approved scope**: Read-only plain-language environment validation (`GET /api/environments/validate`, `validate_environment_readiness`) checking robot start, charging station, active collection points, and BFS reachability excluding blocked edges, plus Environment Studio `Environment check` panel and `Validate environment` button without auto-repairing user choices.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders (`8` eval runs) preserved untouched; `0` live presets created.
- **Implementation-agent self-tests**: Backend `95 / 95 PASS` (`12.050 s`, including `4/4` in `test_phase2_02_validation.py` using `tempfile.TemporaryDirectory()`); Frontend `36 / 36 PASS` (`387.18 ms`, including `formatEnvironmentValidation` in `studioHelpers.test.mjs`); `vite build` `PASS` (`828 ms`); Browser (`#/studio` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`GET /api/environments/validate` `200 OK`), `0` horizontal overflow.
- **Independent reviewer acceptance**: pending

## Task record: PHASE2-01 (2026-12-01)
- **Approved scope**: Named environment presets (`Save As`, `List`, `Load`) under `backend/data/environments/` with atomic persistence, safe name/path validation, duplicate `409` / overwrite guard, Environment Studio UI controls + load confirmation, and `env_fingerprint` staleness compatibility without deleting historical policies/results.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`, `10` policies), `1cfe/q_table_final.json` (`9D940506...`), and `6` policy evaluation folders (`8` eval runs) preserved untouched; `0` live presets created during testing.
- **Implementation-agent self-tests**: Backend `91 / 91 PASS` (`12.431 s`, including `4/4` in `test_phase2_01_presets.py` using `tempfile.TemporaryDirectory()`); Frontend `35 / 35 PASS` (`453.23 ms`, including `validatePresetName` & `executeConfirmedLoadPreset` in `studioHelpers.test.mjs`); `vite build` `PASS` (`944 ms`); Browser (`#/studio` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`GET /api/environments` `200 OK`), `0` horizontal overflow, invalid name `../bad` blocked inline.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE1-03 (2026-12-01)
- **Approved scope**: Fix `D-10` in `style.css` (`.lab-inline-alert` & `.error-banner span` long-token wrapping without truncation), add CSS regression test in `labHelpers.test.mjs`, and record `PHASE1-01` reviewer approval.
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), `1cfe/q_table_final.json` (`9D940506...`), and all `8` evaluation result directories preserved untouched.
- **Implementation-agent self-tests**: Backend `87 / 87 PASS` (`11.325 s`); Frontend `33 / 33 PASS` (`326.11 ms`, including `D-10` CSS regression test); `vite build` `PASS` (`799 ms`); Browser (`#/lab` at `1440×900` & `768×900`) `0` console errors, `0` failed requests (`7/7`), `0` horizontal overflow.
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE1-02 (2026-12-01)
- **Approved scope**: Idempotent startup reconciliation (`TRAINING -> FAILED`, `EVALUATING -> TRAINED` with `evaluation_status='interrupted_by_restart'`), `interrupted_policies` in `get_status()`, Lab recovery notice & governance explanations, and honest autonomous `404` lost-session message (`"could not be recovered; the backend may have restarted"`).
- **Protected files/data**: `simulation_sites.json` (`A077E1B5...`), `navigation_graph.json` (`38B92E1C...`), `registry.json` (`C2DEB393...`), `1cfe/q_table_final.json` (`9D940506...`), and all `8` evaluation result directories preserved untouched.
- **Implementation-agent self-tests**: Backend `87 / 87 PASS` (`12.906 s`); Frontend `32 / 32 PASS` (`417.17 ms`); `vite build` `PASS` (`813 ms`); Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`) `0` console errors, `0` failed requests, `0` overflow (`sessionStorage` injection unsupported by browser sandbox).
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record: PHASE1-01 (2026-12-01)
- **Approved scope**: `Reset environment` confirmation in `EnvironmentStudio.jsx` (`studioHelpers.js`); snapshot `edge_conditions` consistency in `autonomous_controller.py` & `AutonomousDashboard.jsx`; preserve `seed = 0` via `parseMissionSeed`; sync `README.md` & initialize `KNOWN_ISSUES.md` / `CHANGELOG.md`.
- **Data inventory (read-only verified)**: `simulation_sites.json` (Layout B `9bf97bdd...`, SHA-256 `A077E1B5...`), `navigation_graph.json` (SHA-256 `38B92E1C...`), and `1cfe/q_table_final.json` (SHA-256 `9D940506...`) intact; `registry.json` (SHA-256 `C2DEB393...`, changed from reviewer baseline `017F1166...`) holds **10** policies and **8** evaluation result directories (`babd` `11:13:57Z`, `8115` `11:36:12Z`, `c2fb` `13:51:14Z`).
- **Implementation-agent self-tests**: Backend `85 / 85 PASS` (`10.581 s`); Frontend `30 / 30 PASS` (`312.44 ms`, including `studioHelpers.test.mjs`); `vite build` `PASS` (`1.10 s`); Browser (`1440×900` & `768×900` on `#/studio`, `#/autonomous`, `#/lab`) `0` console errors, `0` failed requests (`47/47`), `0` overflow (`D-10` logged in `KNOWN_ISSUES.md`).
- **Independent reviewer acceptance**: **accepted** (2026-12-01).

## Task record template
Task ID/phase; approved scope; files allowed; protected files/data; plan; acceptance criteria; tests; actual results; files changed; known issues; user acceptance.
