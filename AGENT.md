# EcoSweep — Agent Project Memory

> **Read this file before changing the project.** It is the living project ledger: agreed decisions, current implementation status, test evidence, limitations, and next approved work. The user's attached phased plan is the source of truth.

## 1. Mandatory working rules

1. **Work phase by phase.** Follow the user's seven phases in order unless the user explicitly approves a change.
2. **No coding ahead of approval.** Before implementing a new feature, screen, endpoint, algorithm, or architectural change, explain the exact scope and wait for approval. Approval for one milestone is not approval for later milestones.
3. **One reviewable milestone at a time.** Do not implement later phases in parallel.
4. **Test before claiming completion.** Run relevant automated tests, report exact commands and results, and provide manual verification steps where browser testing is required.
5. **User acceptance is mandatory.** Existing code is not proof of completion. A milestone is `COMPLETE` only after its tests pass and the user explicitly accepts it.
6. **Never fabricate results.** Do not invent test results, metrics, real waste-bin locations, charging infrastructure, campus boundaries, or obstacle locations. Label simulation assumptions and demo placeholders.
7. **Backend is the source of truth.** React must display actual Python backend state; it must not invent robot positions, routes, rewards, or analytics.
8. **Explain each milestone first.** State what will change, what is out of scope, and how it will be tested.
9. **Update this file after every approved milestone.** Update the phase ledger, test log, limitations, and next approved action.
10. **Do not silently change agreed decisions.** Explain a proposed change and ask first.

## 2. Project definition

EcoSweep is a **simulation of one autonomous campus waste-collection robot** operating on a graph derived from KIET campus pedestrian pathways. It is intended to navigate between configured waste collection destinations, collect finite waste quantities, manage battery, learn when to recharge, handle stochastic movement and path conditions, and use tabular Q-learning with epsilon-greedy action selection.

It is a simulation, not a physical robot deployment. Do not claim live GPS, computer vision, physical sensors, verified bin locations, or field-validated routing unless separately implemented and evidenced.

## 3. Agreed design decisions

### Campus graph
- Use a navigation graph, not a square grid.
- Source: user-provided OpenStreetMap-derived KIET GeoJSON.
- Adaptive waypoint spacing: target up to **20 m on straight paths** and **8 m on bends**. Preserve junctions and endpoints even when closer together.
- Keep genuine disconnected components visible; never artificially connect them just to make the map look connected.
- Initial simulation objects should be placed on the largest connected component.
- Buildings/restricted polygons must remain non-traversable. Do not infer entrances or shortcuts without evidence.

### Initial object quantities
| Object | Initial quantity |
|---|---:|
| Robot | 1 |
| Waste collection points | 5 |
| Charging stations | 1 |
| Restricted areas | As mapped |
| Dynamic obstacles | A few simulated ones |

The current five collection points and one charger are **suggested demo positions**, not verified physical campus assets. They must be reviewed/repositioned before being described as real infrastructure.

### Planned robot and bin state
Robot: current graph location, exact battery percentage, discretized battery category, collected waste, current task.

Each bin: location, waste fill percentage/finite quantity, collection status, collection capacity.

### Stochastic movement — initial proposal
For a normal move attempt:
- 80%: reach intended neighbouring node.
- 10%: slip/divert to another valid neighbouring node.
- 10%: movement is blocked; remain at current node.

These are simulation assumptions, not measured KIET statistics. Probabilities may vary by path condition. Random outcomes must never place the robot inside a building or on an invalid/non-neighbour node.

### Q-learning — planned
Initial state: `S = (P, B, W)` where `P` is current graph node, `B` is battery category, and `W` is remaining-bin bitmask.

Battery categories (revised 2026-11-29):
- VERY_HIGH: 80–100% (`>= 80.0`)
- HIGH: 60–<80% (`>= 60.0`)
- MEDIUM: 40–<60% (`>= 40.0`)
- LOW: 20–<40% (`>= 20.0`)
- CRITICAL: >0–<20% (`> 0.0`)
- EMPTY: 0% (`<= 0.0`)

Compatibility note: Q-tables trained under the earlier 4-category scheme (`backend/models/q_table_final.json`, `backend/models/exp_gamma98_8k/q_table_final.json`) are semantically incompatible with 6-category state keys and must not be loaded or migrated.

Actions: move to a connected neighbour; collect at an eligible pending bin; charge at the charging station. Only valid actions may be offered.

Use epsilon-greedy selection and the standard Q-learning update. Handle terminal states correctly and update only valid state-action pairs.

Initial reward proposal (not final; tune and test):
| Event | Reward |
|---|---:|
| Successfully collect a bin | +20 |
| Complete all assigned collections | +30 |
| Movement | -1 |
| Blocked/failed movement | -5 |
| Battery depletion | -30 |
| Safely reach charger when needed | +5 |

Prevent reward hacking: no repeated collection reward for cleared bins and no infinite charging reward. Charging should be learned; any emergency safety cutoff must be disclosed separately.

### Training and evaluation — planned
- Train for configurable hundreds/thousands of episodes as practical.
- Save and reload the Q-table.
- Separate Training mode (updates Q-values) from Demonstration mode (uses saved Q-table, normally epsilon=0).
- Compare against a rule-based baseline.
- Record actual average episode reward, bin completion, battery depletion rate, successful return-to-charger rate, distance travelled, and charging trips.
- A rising reward curve alone is not proof of useful learning.

### Dashboard direction — planned
Warm ivory background, deep forest-green primary accent, charcoal typography, muted orange warnings, soft-grey map surfaces, clear charts, restrained animation. Avoid generic neon/futuristic AI styling.

## 4. Repository audit (2026-11-27)

### Map and graph artefacts
Present in repository:
- `backend/data/export.geojson`
- `backend/data/kiet_campus.geojson`
- `backend/data/navigation_graph.json`
- `backend/data/simulation_sites.json`
- `backend/tools/inspect_map.py`
- `backend/tools/process_campus.py`
- `backend/tools/build_navigation_graph.py`
- `results/navigation_graph_preview.png`
- `results/navigation_graph_summary.json`

Latest graph summary:
| Metric | Source Graph | Active Graph |
|---|---:|---:|
| Source path geometries | 34 | 34 |
| Buildings | 29 | 29 |
| Nodes | 125 | 117 |
| Edges | 127 | 121 |
| Connected components | 3 (117, 4, 4) | 1 |
| Isolated nodes | 0 | 0 |
| Preserved junctions / endpoints | — | 28 / 21 |
| Total edge length | 1,722.81 m | 1,622.06 m |
| Straight spacing (min / med / mean / max) | — | 2.13 / 18.41 / 15.50 / 25.88 m |
| Curve spacing (min / med / mean / max) | — | 3.82 / 6.87 / 6.75 / 9.41 m |

Known limitations: source OSM export has 3 connected components (stored in `backend/data/navigation_graph_source.json`); the active simulation graph (`backend/data/navigation_graph.json`) is filtered to the largest connected component (1 component, 117 nodes, 121 edges). 11 OSM-derived edges cross/touch building polygons in raw OSM geometry and require manual review. Campus boundary and OSM-derived paths remain provisional. Building footprints and collision-aware labels are rendered in the Environment Studio.

### Existing Environment Editor (implemented, not yet user-accepted)
Files present:
- `backend/api/main.py`
- `backend/environment/config_store.py`
- `backend/data/simulation_sites.json`
- `frontend/src/main.jsx`
- `frontend/src/style.css`
- `frontend/package.json`

Capabilities observed in code:
- Load graph and environment configuration.
- Start with five suggested collection points and one suggested charger.
- Add/remove collection points.
- Move charger and robot starting node.
- Mark an existing graph edge as `blocked`, `slippery`, or `normal`.
- Save/reset environment configuration.
- Validate configured node and edge IDs against the graph.

Limitations:
- This is an environment setup editor, not the complete dashboard or robot simulation.
- Bin fill percentage, finite waste quantity, collection capacity, and collection history are not implemented in the config model.
- No robot movement or stochastic transition engine yet.
- Blocked/slippery states are configured on edges; dynamic timed obstacle events are not implemented.
- No Q-learning agent, training loop, baseline, or model persistence yet.
- Building footprints are now displayed; however, OSM building/path alignment and connectivity remain provisional pending campus verification.
- User browser acceptance is still pending.

## 5. Phase ledger — user's seven-phase plan

Status meanings:
- `NOT STARTED`: no implementation evidence.
- `IN PROGRESS`: some work exists, acceptance criteria incomplete.
- `IMPLEMENTED — TESTING`: code exists, tests/verification incomplete.
- `TESTED — AWAITING USER ACCEPTANCE`: automated tests pass, user review pending.
- `COMPLETE`: required automated and manual tests pass and user explicitly accepts.
- `BLOCKED`: a named issue prevents progress.

### Phase 1 — Build the campus environment
**Overall: IN PROGRESS — NOT ACCEPTED**

#### Step 1: Process the KIET map
- [x] GeoJSON source downloaded and present.
- [x] Building/path data processed into a provisional campus dataset.
- [x] Walkable path geometries extracted.
- [x] Graph built rather than square grid.
- [x] Adaptive spacing set to 20 m straight / 8 m bends, preserving junctions/endpoints.
- [ ] Confirm campus clipping/boundary is accurate enough for demonstration.
- [ ] Resolve or explicitly scope the three disconnected components.
- [ ] Verify important routes and non-traversable building/restricted geometries.
- [ ] Confirm no graph edges cross building footprints.
- [ ] User reviews and accepts map/graph.

#### Step 2: Add simulation objects
- [x] Editor starts with five suggested collection points.
- [x] Editor starts with one suggested charging station.
- [x] Robot starting node can be configured.
- [x] Edge conditions can be configured as blocked/slippery/normal.
- [ ] Confirm five demo collection locations and charger placement on map.
- [x] Add bin fill percentage / finite waste quantity / capacity / collection lifecycle.
- [ ] Add restricted-area handling to simulation environment.
- [ ] Add a few explicit simulated dynamic obstacles and define appearance/disappearance.
- [x] Implement complete robot state (position, battery, collected waste, current task).

#### Step 3: Define movement uncertainty
- [x] Implement stochastic movement transition logic.
- [x] Configure/document probabilities (initial proposal 80/10/10 normal, 55/30/15 slippery).
- [x] Ensure diversion selects only valid neighbouring nodes.
- [x] Ensure blocked edges/buildings cannot be crossed.
- [x] Test reproducibility with controllable random seed.
- [ ] User accepts Phase 1.

### Phase 2 — Develop the Q-learning agent
**Overall: IN PROGRESS (Phase 2.1 ACCEPTED AND FROZEN; Phase 2.2 ACCEPTED AND FROZEN — formally accepted by user)**
- [x] Define and implement `(position, battery category, remaining-bin bitmask)` state.
- [x] Implement valid movement, collection, and charging actions.
- [x] Implement and test initial reward design.
- [x] Implement epsilon-greedy selection.
- [x] Implement Bellman Q-learning update with terminal handling.
- [x] Unit-test valid-action filtering and terminal transitions.
- [ ] User approves Phase 2.

### Phase 3 — Train the agent
**Overall: NOT STARTED**
- [ ] Implement episode reset and training lifecycle.
- [ ] Train for configurable episodes.
- [ ] Persist and reload Q-table.
- [ ] Separate training and demonstration modes.
- [ ] Record agreed performance metrics.
- [ ] Implement rule-based baseline.
- [ ] Compare trained agent to baseline using repeated runs/seeds.
- [ ] User approves Phase 3.

### Phase 4 — Complete robot journey
**Overall: NOT STARTED**
- [ ] End-to-end journey: start, navigate, collect, decide to charge, recharge, resume, finish.
- [ ] Finite waste quantity prevents repeat collection rewards.
- [ ] Battery depletion and step-limit terminal cases work.
- [ ] Episode result metrics are calculated from actual transitions.
- [ ] User approves Phase 4.

### Phase 5 — Build the dashboard
**Overall: IN PROGRESS — ONLY ENVIRONMENT EDITOR EXISTS**
- [x] Environment setup editor UI exists.
- [ ] Overview dashboard.
- [ ] Live campus simulation screen.
- [ ] Actual robot icon and backend-driven position/route.
- [ ] Agent decision panel with real state/action/Q-values.
- [ ] Training analytics with actual recorded metrics.
- [ ] Waste and charging management.
- [ ] Agreed visual direction consistently applied.
- [ ] User approves dashboard milestone(s).

### Phase 6 — Dashboard/agent communication
**Overall: IN PROGRESS — ENVIRONMENT CONFIG API ONLY**
- [x] FastAPI environment configuration endpoints exist.
- [ ] Simulation lifecycle endpoints (start/pause/resume/reset).
- [ ] Training endpoints and status.
- [ ] State/history/decision/analytics endpoints.
- [ ] Polling or SSE for live updates.
- [ ] Backend remains the single source of truth.
- [ ] Integration tests and user acceptance.

### Phase 7 — Testing and validation
**Overall: IN PROGRESS — LIMITED ENVIRONMENT API TESTS ONLY**
- [x] Environment API smoke tests: 12/12 passed in assistant local audit on 2026-11-27 (health, graph, reset defaults, add/remove point, move charger, block/slippery/restore edge, invalid-node rejection).
- [ ] Frontend production build.
- [ ] User browser acceptance of Environment Studio.
- [ ] Robot start/movement/stochastic/blocked/collection/repeat-collection tests.
- [ ] Battery depletion/charging tests.
- [ ] Training/Q-table save-load tests.
- [ ] Dashboard/backend synchronization tests.
- [ ] Edge cases: no reachable bins, charger inaccessible, max step count, all bins collected, stochastic detour, backend unavailable.
- [ ] Full end-to-end acceptance by user.

## 6. Test log

| Date | Scope | Result | Evidence / notes |
|---|---|---|---|
| 2026-11-27 | Navigation graph generation | Generated | 191 nodes, 193 edges, 3 components (179/8/4), 1,726.61 m. Generation is not map acceptance. |
| 2026-11-27 | Environment API smoke tests | 12/12 PASS | TestClient checks: health, graph, defaults, add/remove point, move charger, blocked/slippery/normal edge, invalid-node rejection, reset. |
| 2026-11-27 | Frontend production build | NOT RUN | `frontend/node_modules` absent in audit environment. Run `npm install` then `npm run build` in user's project. |
| 2026-11-28 | Navigation graph regeneration | Generated | 145 nodes, 147 edges, 3 components (137/4/4), 1,741.28 m, 29 buildings. Run-based adaptive spacing (20 m straight / 8 m curve) preserving junctions, sharp corners, and endpoints. |
| 2026-11-28 | Backend + graph + building checks | 14/14 PASS | Direct endpoint and graph assertions: health, graph counts, 29 building polygons & metric alignment, 5-bin default config, add/duplicate(409)/invalid(422)/delete collection point, move charger, robot start, blocked/slippery/normal edge, invalid edge(422), reset. |
| 2026-11-28 | Frontend production build | PASS | `npm --prefix frontend run build` (`vite build` succeeded in 912 ms, 0 errors). |
| 2026-11-28 | Corrective graph rebuild (source + active) | PASS | Source: 125 nodes, 127 edges, 3 components (117/4/4), 1,722.81 m. Active: 117 nodes, 121 edges, 1 component, 0 isolated, 28 junctions, 21 endpoints, 1,622.06 m. `linemerge` + even chain sampling. |
| 2026-11-28 | Graph, config, reachability & API validation | PASS | Verified source/active separation, 1 active component, 5 bins + 1 charger + robot start all reachable and outside buildings, and all API CRUD/edge/reset endpoints. |
| 2026-11-28 | Frontend production build (post-fix) | PASS | `npm --prefix frontend run build` (`vite build` succeeded in 2.62 s, 0 errors). |
| 2026-11-28 | Surrounding context layer + graph invariance | PASS | Added 2 surrounding buildings from `export.geojson` as visual-only `surrounding_buildings`. Active graph unchanged (117 nodes, 121 edges, 1 component, 1,622.06 m); 0 nodes inside surrounding buildings; 5 bins + 1 charger + start valid. |
| 2026-11-28 | Frontend production build (context layer) | PASS | `npm --prefix frontend run build` (`vite build` succeeded in 756 ms, 0 errors). |
| 2026-11-28 | Phase 1B simulation unit & API tests | 13/13 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.165 s): state, reset/pause/resume, distance battery, blocked/invalid edge rejection, stochastic diversion/slippery, finite collection, charging cap, rule-based journey, API endpoints. |
| 2026-11-28 | Phase 1B rule-based baseline journey | COMPLETED | Seed 42: 5/5 bins (100.0 waste), 148 steps, 140 moves, 3 charges, 1,662.508 m, final battery 35.999%. |
| 2026-11-28 | Phase 1B 50-seed validation (seeds 0..49) | 50/50 COMPLETED | 100.0% completion, 0.0% battery depletion, avg 1,421.25 m, avg 133.82 steps, avg 38.51% final battery, avg 2.34 charges. |
| 2026-11-28 | Phase 1B obstacle configs (3 configs) | VERIFIED | Config 1 (slippery corridor, seeds 0..9): 8/10 COMPLETED (2 stopped early/depleted due to 1.25x slippery cost & diversions); Config 2 (2 blocked detours, seeds 0..9): 10/10 COMPLETED, 0 blocked crossings; Config 3 (unreachable bin_2 + slippery, seed 0): 4/5 bins collected, 0 blocked crossings. |
| 2026-11-28 | Complete backend test suite (`unittest`) | 13/13 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.217 s, after fixing test-isolation in `test_phase1b_simulation.py` to use `default_config()`). |
| 2026-11-28 | Phase 1B controller fix + unittest suite | 15/15 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.390 s): includes slippery battery-cost multiplier & unreachable-bin termination tests. |
| 2026-11-28 | Phase 1B 4-scenario validation (post-fix) | PASS (all terminal) | Normal (0..49): 47 COMPLETED, 2 BATTERY_DEPLETED, 1 FAILED (max_steps); Slippery (0..9): 7 COMPLETED, 2 FAILED, 1 BATTERY_DEPLETED; Blocked detours (0..9): 9 COMPLETED, 1 FAILED (max_steps); Unreachable bin (seed 0): FAILED (unreachable_bins_remaining, 4/5 bins). |
| 2026-11-28 | Phase 2.1 Q-learning core + full backend suite | 28/28 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.612 s): Phase 1B 15/15 PASS + Phase 2.1 13/13 PASS (state encoder, stable bin bitmask, action masking, seeded tie-breaking, Bellman & terminal updates, stochastic diversion). |
| 2026-11-28 | Phase 2.1 review corrections + full suite | 29/29 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.607 s): Phase 1B 15/15 PASS + Phase 2.1 14/14 PASS (split blocked vs unaffordable MOVE masking tests, added duplicate bin-ID ValueError tests, hardened `is_terminal_state` for both `str` and `SimulationStatus`). |
| 2026-11-29 | Phase 2.2 training engine + full suite | 37/37 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (0.942 s): Phase 1B 15/15 PASS + Phase 2.1 14/14 PASS + Phase 2.2 8/8 PASS (rewards, epsilon decay, checkpoints, training loop, reproducibility). |
| 2026-11-29 | Phase 2.2 20-episode smoke test | PASS | Temp dir smoke test (seed 42, 20 eps, decay 16, checkpoint interval 10): Q-table grew 61 -> 429 -> 559; epsilon 1.0 -> 0.465625 -> 0.05; all episodes terminated safely; checkpoints & history persisted. |
| 2026-11-29 | Phase 2.2 targeted corrections + full suite | 39/39 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (1.097 s): Phase 1B 15/15 + Phase 2.1 14/14 + Phase 2.2 10/10 PASS (added tests for no-valid-actions terminal penalty & Q-update, real CampusEnvironment final-bin bonus & fallback, non-finite/duplicate checkpoint rejection, dynamic rolling-window key naming). |
| 2026-11-29 | Phase 2.2 final corrective pass + full suite | 40/40 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (1.153 s): Phase 1B 15/15 + Phase 2.1 14/14 + Phase 2.2 11/11 PASS (eliminated duplicate Q-update on no-valid-actions transitions, added `agent_params` validation in `CheckpointManager`, updated `AGENT.md` Section 8). |
| 2026-11-29 | Phase 2.3 evaluation engine + full suite | 46/46 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (4.247 s): Phase 1B 15/15 + Phase 2.1 14/14 + Phase 2.2 11/11 + Phase 2.3 6/6 PASS (synthetic checkpoints in temp dirs: reproducibility, Q-table immutability, greedy selection, population std dev, `_RewardRecordingEnvProxy` parity, JSON/CSV/TXT reports). |
| 2026-11-29 | Six-category battery revision + full suite | 46/46 PASS | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (3.072 s): Phase 1B 15/15 + Phase 2.1 14/14 + Phase 2.2 11/11 + Phase 2.3 6/6 PASS (verified 6-category boundaries, state encoding, checkpoint round-trip, and unchanged `<30%`/`>=70%` reward thresholds). |
| Pending | User browser test | PENDING | Verify 1-component active map, surrounding context buildings, non-overlapping building labels, and cursor behaviour in browser. |

## 7. Approval and change protocol

For every next milestone:
1. **Propose:** list exact files/features to change and what is out of scope.
2. **Wait:** obtain explicit user approval before implementation.
3. **Implement:** make only the approved changes.
4. **Test:** run automated checks and record exact commands and pass/fail counts.
5. **User verification:** give concise manual steps; wait for screenshots/results where needed.
6. **Update memory:** update this file with changes, evidence, limitations, and next action.
7. **Sign off:** mark `COMPLETE` only after explicit user acceptance.

If the user reports an issue, pause new features and fix/test that issue first.

## 8. Current next action

- **Phase 1A (Map & Environment Editor)**: `TESTED — AWAITING USER BROWSER ACCEPTANCE` (browser verification remains pending per Sections 4, 5, and 6).
- **Phase 1B (Environment Simulation Core)**: `ACCEPTED AND FROZEN`.
- **Phase 2.1 (Q-Learning Core)**: `ACCEPTED AND FROZEN`.
- **Phase 2.2 (Training Engine)**: `ACCEPTED AND FROZEN`.
- **Phase 2.3 (Evaluation Engine)**: `IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE`.

Do not begin Phase 2.4 or full 2,000-episode training/evaluation until the user explicitly accepts Phase 2.3 and approves the next step.

## 9. Session update template

Append after each approved milestone:

```md
### YYYY-MM-DD — Milestone name
- User approval: [what was approved]
- Files changed: [list]
- Implemented: [list]
- Automated tests: [commands and exact pass/fail counts]
- Manual verification: [user result / pending]
- Known limitations: [list]
- Status: [IN PROGRESS / TESTED — AWAITING USER ACCEPTANCE / COMPLETE]
- Next action: [one approved next step]
```

### 2026-11-28 — Environment Editor Refinement
- User approval: Approved Phase 1 Environment Editor refinement scope (adaptive node spacing, building footprints, visual polish, cursor & interaction safety).
- Files changed:
  - `backend/tools/build_navigation_graph.py`
  - `backend/data/navigation_graph.json`
  - `backend/data/simulation_sites.json`
  - `results/navigation_graph_summary.json`
  - `results/navigation_graph_preview.png`
  - `frontend/src/main.jsx`
  - `frontend/src/style.css`
  - `AGENT.md`
- Implemented:
  - Run-based adaptive spacing in `build_navigation_graph.py` (~20 m straight, ~8 m curved, optimal segment count minimizing deviation from target spacing, preserving junctions, sharp corners >= 40°, and endpoints).
  - Extracted 29 building polygon footprints in `EPSG:32644` metric coordinates into `navigation_graph.json`.
  - Rendered building footprints behind pathways/markers in `frontend/src/main.jsx` with 1:1 metric aspect ratio projection and clean named building labels.
  - Replaced emoji markers with vector SVG icons for collection points, charging station, and robot start; removed red cross markers on blocked edges in favour of red/yellow pathway segments.
  - Fixed tool-specific cursor rules (`default` in Select mode and on non-targets; `pointer` only on valid nodes/edges for the active tool; no accidental placement on empty space or buildings).
  - Refined warm ivory, deep forest green, charcoal, muted orange, and soft grey visual design in `frontend/src/style.css`.
- Automated tests:
  - `.\.venv\Scripts\python.exe backend/tools/build_navigation_graph.py` — PASS (145 nodes, 147 edges, 3 components [137, 4, 4], 1,741.28 m, 29 buildings).
  - Direct Python backend/graph/building verification (14 assertions) — 14/14 PASS.
  - `npm --prefix frontend run build` — PASS (`vite build` in 912 ms).
- Manual verification: Pending user browser verification of interactive cursors, building footprints, and layout.
- Known limitations: 3 disconnected components remain as in source OSM data; `httpx` is not installed in `.venv` so `fastapi.testclient.TestClient` was not used (route functions were tested directly instead); browser UI interactions not yet manually verified in a live browser session.
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews the refined Environment Editor in the browser and confirms acceptance before proposing the remaining Phase 1 work.

### 2026-11-28 — Corrective Navigation Graph and Map Refinement
- User approval: Approved corrective milestone within Phase 1 (separate source vs. active graph, `linemerge` chain sampling, building-label collision avoidance, config validation).
- Root cause of previous issues:
  1. `build_navigation_graph.py` wrote all 3 connected components into `navigation_graph.json`, and `GET /api/graph` + `frontend/src/main.jsx` rendered all 3 components without filtering to the largest component.
  2. `unary_union(snapped)` left 8 degree-2 OSM way joins unmerged, and `sample_line_adaptive` split at sharp corners even on <5 m stubs, producing 31 short (<5 m) edge artefacts.
  3. Long single-line building names (e.g. Vivekananda Hall of Residence, Aryabhatt Hall of Residence, Tagore Hall of Residence) overlapped horizontally in the lower campus area.
- Files changed:
  - `backend/tools/build_navigation_graph.py`
  - `backend/data/navigation_graph_source.json` (new source backup)
  - `backend/data/navigation_graph.json` (active 1-component graph)
  - `backend/data/simulation_sites.json`
  - `results/navigation_graph_summary.json`
  - `results/navigation_graph_preview.png`
  - `frontend/src/main.jsx`
  - `frontend/src/style.css`
  - `AGENT.md`
- Implemented:
  - Separated `navigation_graph_source.json` (3 components, 125 nodes, 127 edges) from active `navigation_graph.json` (1 component, 117 nodes, 121 edges, 0 isolated nodes, `source_graph_meta` included).
  - Added `linemerge(noded)` before chain sampling and merged <5 m run stubs to eliminate artificial micro-edges while preserving all 28 junctions and 21 endpoints.
  - Added greedy bounding-box label placement with 2-line wrapping, priority by building `area_m2`, and marker reservation boxes in `frontend/src/main.jsx`.
  - Updated map footer to clearly distinguish active simulation graph connectivity (1 component) from source OSM metadata (3 components).
- Automated tests:
  - `.\.venv\Scripts\python.exe backend/tools/build_navigation_graph.py` — PASS.
  - Python graph, reachability, building-containment, and backend API validation — PASS.
  - `npm --prefix frontend run build` — PASS (`vite build` in 2.62 s).
- Manual verification: Pending user browser verification.
- Known limitations: 11 raw OSM-derived edges cross/touch building polygons (e.g. covered/adjacent paths at D Block, B-Block, E-Block, Tagore Hall); `httpx` absent in `.venv` so `TestClient` was not used (route functions tested directly).
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User verifies the updated Environment Studio in the browser and confirms acceptance before moving to the remaining Phase 1 tasks.

### 2026-11-28 — Surrounding Building Context Layer
- User approval: Approved adding surrounding building footprints as a visual-only context layer within Phase 1.
- Data source: `backend/data/export.geojson` (contains 31 total buildings: 29 campus buildings in `kiet_campus.geojson` + 2 surrounding buildings outside it).
- Files changed:
  - `backend/tools/build_navigation_graph.py`
  - `backend/data/navigation_graph.json`
  - `backend/data/navigation_graph_source.json`
  - `backend/data/simulation_sites.json`
  - `results/navigation_graph_summary.json`
  - `frontend/src/main.jsx`
  - `AGENT.md`
- Implemented:
  - Extracted the 2 surrounding building polygons from `export.geojson` into a separate `surrounding_buildings` field (never added to `paths`, `nodes`, `edges`, or `components`).
  - Rendered `surrounding-buildings-layer` beneath campus buildings and the navigation layer in `frontend/src/main.jsx` using lighter warm-grey (`#eceae2` / `#d2cfc5`) styling without extra labels.
- Automated tests:
  - `.\.venv\Scripts\python.exe backend/tools/build_navigation_graph.py` — PASS (29 campus buildings, 2 surrounding buildings).
  - Graph invariance + config validation — PASS (active graph unchanged: 117 nodes, 121 edges, 1 component, 1,622.06 m; 0 nodes inside surrounding buildings; 5 bins, 1 charger, 1 robot start valid and reachable).
  - `npm --prefix frontend run build` — PASS (`vite build` in 756 ms).
- Manual verification: Pending user browser verification.
- Known limitations: `export.geojson` only contains 2 buildings outside `kiet_campus.geojson` (the large 5,223 m² ITS Hospital polygon west of campus and a 443.3 m² unnamed building 185 m north). A wider OSM export would be required to show additional surrounding blocks.
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews the campus + surrounding context map in the browser and confirms acceptance.

### 2026-11-28 — Phase 1B: Environment Simulation Core
- User approval: Approved Phase 1B — Environment Simulation Core (distinct from Phase 1A map/editor work).
- Files created / modified:
  - `backend/environment/campus_env.py` (new: `CampusEnvironment`, `RobotState`, `CollectionBinState`, `SimulationStatus`, `battery_category`)
  - `backend/environment/baseline_journey.py` (new: `run_rule_based_journey` baseline for testing)
  - `backend/environment/config_store.py` (added `default_simulation_params()` and validation)
  - `backend/api/main.py` (added `/api/simulation/reset`, `/state`, `/move`, `/collect`, `/charge`, `/events`)
  - `backend/tests/test_phase1b_simulation.py` (new: 13 unit & integration tests)
  - `AGENT.md`
- Robot state schema: `current_node_id`, `battery`, `battery_max` (100.0%), `battery_category` (`HIGH`/`MEDIUM`/`LOW`/`EMPTY`), `low_battery`, `total_waste_collected`, `current_task`, `status` (`READY`/`RUNNING`/`PAUSED`/`COMPLETED`/`BATTERY_DEPLETED`/`FAILED`), `step_count`, `max_steps` (250), `movement_count`, `total_distance_m`, `charging_count`, `collection_history`.
- Provisional battery model: distance-based (`0.08` %/m on normal edges, `1.25x` on slippery edges, `0.5` % on failed stay moves, `30.0` % low-battery threshold, `25.0` % per charge step capped at 100%).
- Waste collection model: finite waste per bin (`capacity=20.0`, `initial_waste=20.0`, `remaining_waste`, `collected_quantity`, `fill_percentage`, `status`). Collects only at matching node, rejects duplicate collection on empty bins.
- Movement transition model: active 1-component graph only; rejects invalid/non-neighbour/blocked edges; normal `80%` success / `10%` divert to valid non-blocked neighbour / `10%` stay; slippery `55%` success / `30%` divert / `15%` stay (provisional); deterministic with `seed`.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **13/13 PASS** (0.165 s).
  - Rule-based journey (seed 42): `COMPLETED` — 5/5 bins (100.0 waste), 148 steps, 140 moves, 3 charging actions, 1,662.508 m travelled, 35.999% final battery.
- Known limitations: Battery/slippery/waste parameters are provisional simulation defaults pending user review; dynamic timed obstacle events are not yet implemented; Q-learning (Phase 2) is not started.
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews Phase 1B simulation core, provisional parameters, and test results before approving Phase 2 (Q-learning agent).

### 2026-11-28 — Phase 1B Extended Validation Milestone
- User approval: Approved additional Phase 1B validation milestone (50-seed baseline, 3 obstacle configurations, invariant & edge-case checks, full backend test suite).
- Files modified:
  - `backend/tests/test_phase1b_simulation.py` (fixed test-isolation defect: unit tests now use `default_config()` instead of mutable `simulation_sites.json` on disk)
  - `AGENT.md`
- 50-seed baseline (`run_rule_based_journey`, seeds `0..49` on `load_config()`):
  - Completion rate: `50/50` (`100.0%`)
  - Battery-depletion rate: `0/50` (`0.0%`)
  - Average distance travelled: `1,421.25 m`
  - Average steps: `133.82`
  - Average final battery: `38.51 %`
  - Average charging actions: `2.34`
- Obstacle configurations tested:
  1. **Slippery corridor** (8 edges near charger/bins set to `slippery`, seeds `0..9` on `default_config()`): `7/10` `COMPLETED`, `1` `BATTERY_DEPLETED` (seed 1, 3/5 bins, 0.623% battery), `1` `FAILED` at `max_steps=250` (seed 4, 4/5 bins, 37.145% battery), `1` stopped in `RUNNING` (seed 5, 3/5 bins, 0.515% battery). Cause: `baseline_journey.py` estimates `needed_battery` using normal `0.08 %/m` without `slippery_battery_multiplier` (1.25x) and breaks if the chosen step to charger is unaffordable, while slippery `30%` divert / `15%` stay probabilities can exhaust 250 steps.
  2. **Blocked detours** (2 edges on shortest paths set to `blocked`, alternate routes available, seeds `0..9`): `10/10` `COMPLETED`, avg distance `1,765.09 m`, avg steps `147.8`, avg charges `4.0`, avg final battery `51.39%`, `0` blocked-edge crossings.
  3. **Unreachable bin + slippery** (all edges incident to `bin_2` blocked + 3 slippery edges, seed `0`): collected `4/5` reachable bins (`80.0` waste, `144` steps, `1,545.822 m`, `3` charges, `42.834%` final battery), `0` blocked-edge crossings, stopped safely without crashing.
- Invariant & edge-case checks:
  - Charging occurred only at configured charging station across all runs.
  - Blocked edges were never crossed, including during stochastic diversion.
  - Collection points never awarded waste twice.
  - Robot never moved to an invalid node or disconnected component.
  - Insufficient-battery / `BATTERY_DEPLETED` edge case verified (`battery >= 0`, `status == BATTERY_DEPLETED`).
- Complete backend test suite:
  - Command: `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v`
  - Result: **13 / 13 PASS** in `0.217 s`.
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews Phase 1B validation results and decides whether to accept Phase 1B before starting Phase 2 (Q-learning).

### 2026-11-28 — Phase 1B Rule-Based Controller Fix (Battery Estimation & Termination)
- User approval: Approved fix for Phase 1B rule-based baseline controller (`baseline_journey.py`) and terminal-reason reporting (`campus_env.py`).
- Files modified:
  - `backend/environment/baseline_journey.py`
  - `backend/environment/campus_env.py`
  - `backend/tests/test_phase1b_simulation.py`
  - `AGENT.md`
- Changes made:
  - Weighted pathfinding by exact `battery_cost` (`length_m * battery_cost_per_meter * (1.25 if slippery else 1.0)`) instead of raw distance, and added a safe-return margin check before stepping toward a bin.
  - Added `termination_reason` to `RobotState` and `CampusEnvironment.terminate(status, reason)` so journeys never remain `RUNNING` when stopping due to unreachable bins (`unreachable_bins_remaining`), charger unreachable (`charger_unreachable_and_low_battery`), insufficient safe-return battery (`insufficient_battery_for_safe_return`), battery depletion (`battery_depleted`), or step limit (`max_steps_reached`).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **15 / 15 PASS** in `0.390 s`.
- Post-fix validation (all journeys terminal, 0 `RUNNING`, all invariants verified):
  1. Normal baseline (`default_config()`, seeds `0..49`): `47` `COMPLETED`, `2` `BATTERY_DEPLETED`, `1` `FAILED` (`max_steps_reached`); avg distance `1,838.0 m`, avg steps `163.68`, avg charges `3.68`, avg final battery `37.22%`.
  2. Slippery corridor (8 slippery edges, seeds `0..9`): `7` `COMPLETED`, `1` `BATTERY_DEPLETED`, `2` `FAILED` (`1` `max_steps_reached`, `1` `insufficient_battery_for_safe_return`); avg distance `2,111.24 m`, avg steps `191.6`, avg charges `4.9`, avg final battery `33.8%`.
  3. Blocked detours (2 blocked edges, seeds `0..9`): `9` `COMPLETED`, `1` `FAILED` (`max_steps_reached`); avg distance `2,288.22 m`, avg steps `184.5`, avg charges `5.8`, avg final battery `52.54%`.
  4. Unreachable bin + slippery (`bin_2` isolated, seed `0`): `1` `FAILED` (`unreachable_bins_remaining`), collected `4/5` reachable bins, distance `1,273.06 m`, steps `126`, charges `2`, final battery `40.15%`.
- Known limitations: Rule-based controller uses static shortest-battery-cost paths with a `1.25x` safety margin; under severe stochastic diversions on slippery paths, `max_steps=250` or unexpected diversion battery drain can still legitimately cause `FAILED` or `BATTERY_DEPLETED` outcomes.
- Status: TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews the Phase 1B controller fix and validation results before approving Phase 2 (Q-learning agent).

### 2026-11-28 — Phase 2.1: Q-Learning Core
- User approval: Approved Phase 2.1 — Q-Learning Core implementation.
- Files created:
  - `backend/reinforcement_learning/__init__.py`
  - `backend/reinforcement_learning/state_encoder.py`
  - `backend/reinforcement_learning/q_learning_agent.py`
  - `backend/tests/test_phase2_1_q_learning.py`
- Implemented:
  - `encode_state(state, bin_order)` returning `(position, battery_category, remaining_bins_mask)` using `campus_env.battery_category()` and stable sorted `bin_order` (`encode_remaining_bins_mask`).
  - `get_valid_agent_actions(state, actions_dict)` generating immutable tuple actions (`('MOVE', node_id)`, `('COLLECT',)`, `('CHARGE',)`) masked to non-blocked affordable neighbours, non-empty bin collection, charger with `< 100%` battery, and `[]` for terminal states.
  - `QLearningAgent(alpha=0.1, gamma=0.9, epsilon=1.0, min_epsilon=0.05, seed=42)` with dictionary `Q_table` (default `0.0`), seeded epsilon-greedy selection with random tie-breaking, and Bellman update (no bootstrapping on terminal transitions or empty `next_valid_actions`).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **28 / 28 PASS** (`0.612 s`): Phase 1B `15 / 15 PASS`, Phase 2.1 `13 / 13 PASS`.
  - Phase 1B files (`campus_env.py`, `baseline_journey.py`, `config_store.py`, `main.py`, `test_phase1b_simulation.py`) remain untouched.
- Known limitations: Phase 2.1 provides only the Q-learning core; reward shaping, training episodes, epsilon decay, and Q-table checkpointing are deferred to Phase 2.2 / Phase 3.
- Next milestone: Phase 2.2 — Training Engine.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-28 — Phase 2.1 Final Review Corrections
- User approval: Approved targeted review corrections for Phase 2.1 (`test_phase2_1_q_learning.py`, `state_encoder.py`, and `AGENT.md`).
- Files modified:
  - `backend/reinforcement_learning/state_encoder.py` (hardened `is_terminal_state()` to handle both string status values returned by `get_state()` and `SimulationStatus` enum instances)
  - `backend/tests/test_phase2_1_q_learning.py` (split blocked-edge and unaffordable-edge `MOVE` masking into independent tests; added duplicate bin-ID `ValueError` tests for `get_bin_order()`, `bins`, and `bin_order`)
  - `AGENT.md` (updated Section 8 so it no longer states Q-learning has not started; recorded frozen Phase 1B, Phase 2.1 test results, and Phase 2.2 pending approval)
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **29 / 29 PASS** (`0.607 s`): Phase 1B `15 / 15 PASS`, Phase 2.1 `14 / 14 PASS`.
- Phase 1B status: Frozen and untouched.
- Phase 2.2 status: Pending explicit user approval.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-29 — Phase 2.2: Training Engine
- User approval: Approved Phase 2.2 — Training Engine (Phase 1B and Phase 2.1 frozen).
- Files created:
  - `backend/reinforcement_learning/reward_calculator.py`
  - `backend/reinforcement_learning/epsilon_scheduler.py`
  - `backend/reinforcement_learning/checkpoint_manager.py`
  - `backend/reinforcement_learning/training_engine.py`
  - `backend/tests/test_phase2_2_training.py`
- Files modified:
  - `backend/reinforcement_learning/__init__.py` (re-exported Phase 2.2 symbols)
  - `AGENT.md`
- Reward configuration (`RewardConfig`): `collect_bin=+20.0`, `final_bin_bonus=+30.0` (+50.0 total), `move_success=-1.0`, `move_failed=-3.0` (`divert` and `stay`), `battery_depleted=-50.0`, `safe_charger_low_battery=+5.0` (once per charger visit when arriving with `0 < battery < 30%`), `unnecessary_charge_high_battery=-3.0` (`>= 70%`), `necessary_charge=0.0`, `incomplete_task=-30.0`, `max_steps_reached=-30.0`. Terminal penalties awarded at most once per episode.
- Training & epsilon configuration (`TrainingConfig`): `episodes=2000`, `alpha=0.1`, `gamma=0.9`, `initial_epsilon=1.0`, `min_epsilon=0.05`, linear decay over `decay_episodes=1600` (clamped at `0.05` for episodes `1600..2000`), `checkpoint_interval=100`, `rolling_window=100`.
- Checkpoint & history format: Atomic JSON persistence to `backend/models/q_table_latest.json` (every 100 episodes), `backend/models/q_table_final.json`, and `backend/models/training_history.json` with validated tuple `(state, action) -> q_value` serialization and 100-episode rolling averages.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **37 / 37 PASS** (`0.942 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `8 / 8`.
  - 20-episode smoke test (temp dir, seed 42): Q-table grew to `559` entries, epsilon decayed `1.0 -> 0.05`, checkpoints and `training_history.json` written.
- Known limitations: Automatic resume from an interrupted checkpoint is not implemented; full 2,000-episode training and evaluation (Phase 2.3) have not been run yet.
- Next milestone: Phase 2.3 — Evaluation Engine (pending explicit user approval).
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-29 — Phase 2.2 Final Corrective Pass
- User approval: Approved final narrowly scoped corrective pass on Phase 2.2 (`training_engine.py`, `checkpoint_manager.py`, `test_phase2_2_training.py`, `AGENT.md`).
- Files modified:
  - `backend/reinforcement_learning/training_engine.py` (restructured `run_episode()` so `next_valid_actions` is checked before calling `agent.update()`; if `not done and not next_valid_actions`, terminates `env` as `FAILED` (`no_valid_actions`) and performs a single `agent.update(..., done=True)` with the `-30.0` penalty included; initial dead-end state records `-30.0` without any Q-table update)
  - `backend/reinforcement_learning/checkpoint_manager.py` (added `_validate_agent_params()` validating `alpha`, `gamma`, `epsilon`, `min_epsilon`, `seed` types, finiteness, and ranges while preserving version-1 compatibility)
  - `backend/tests/test_phase2_2_training.py` (added spy-agent single-update verification, initial dead-end test, and `test_checkpoint_agent_params_validation`)
  - `AGENT.md` (updated Section 8 to reflect Phase 1A TESTED — AWAITING USER BROWSER ACCEPTANCE, Phase 1B/2.1 ACCEPTED AND FROZEN, Phase 2.2 awaiting user acceptance, Phase 2.3 not approved/started)
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **40 / 40 PASS** (`1.153 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `11 / 11`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-29 — Phase 2.2 Targeted Corrections
- User approval: Approved targeted Phase 2.2 review corrections (`training_engine.py`, `reward_calculator.py`, `checkpoint_manager.py`, `test_phase2_2_training.py`, `AGENT.md`).
- Files modified:
  - `backend/reinforcement_learning/training_engine.py` (added `-30.0` `incomplete_task` terminal penalty & terminal `done=True` Q-update on both `not valid_actions` and `select_action() -> None` paths; rolling-average metric keys now use configured `rolling_window` instead of hardcoded `_100`)
  - `backend/reinforcement_learning/reward_calculator.py` (added `compute_terminal_penalty()` and `_all_bins_collected()` fallback deriving completion from `bins` / `robot.status` if `remaining_bins_count` is absent)
  - `backend/reinforcement_learning/checkpoint_manager.py` (rejects non-finite Q-values `NaN`/`inf`/`-inf`, duplicate `(state, action)` keys, and malformed `completed_episodes`/`agent_params`/`metadata` with `CheckpointError`)
  - `backend/tests/test_phase2_2_training.py` (added tests for both `no_valid_actions` paths, real `CampusEnvironment` final-bin bonus & fallback, non-finite/duplicate checkpoint rejection, and rolling-window metric naming)
  - `AGENT.md`
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **39 / 39 PASS** (`1.097 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `10 / 10`.
- Known limitations: Automatic training resume from an interrupted checkpoint is not implemented; full 2,000-episode training and Phase 2.3 evaluation have not yet been executed.
- Next milestone: Phase 2.3 — Evaluation Engine (pending explicit user approval).
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-29 — Phase 2.2 Final Corrective Pass
- User approval: Approved final narrowly scoped corrective pass on Phase 2.2 (`training_engine.py`, `checkpoint_manager.py`, `test_phase2_2_training.py`, `AGENT.md`).
- Files modified:
  - `backend/reinforcement_learning/training_engine.py` (restructured `run_episode()` so `next_valid_actions` is checked before calling `agent.update()`; if `not done and not next_valid_actions`, terminates `env` as `FAILED` (`no_valid_actions`) and performs a single `agent.update(..., done=True)` with the `-30.0` penalty included; initial dead-end state records `-30.0` without any Q-table update)
  - `backend/reinforcement_learning/checkpoint_manager.py` (added `_validate_agent_params()` validating `alpha`, `gamma`, `epsilon`, `min_epsilon`, `seed` types, finiteness, and ranges while preserving version-1 compatibility)
  - `backend/tests/test_phase2_2_training.py` (added spy-agent single-update verification, initial dead-end test, and `test_checkpoint_agent_params_validation`)
  - `AGENT.md` (updated Section 8 to reflect Phase 1A TESTED — AWAITING USER BROWSER ACCEPTANCE, Phase 1B/2.1 ACCEPTED AND FROZEN, Phase 2.2 awaiting user acceptance, Phase 2.3 not approved/started)
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **40 / 40 PASS** (`1.153 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `11 / 11`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE

### 2026-11-29 — Phase 2.3: Evaluation Engine
- User approval: Approved Phase 2.3 — Evaluation Engine implementation (Phase 1B, 2.1, and 2.2 frozen).
- Files created:
  - `backend/reinforcement_learning/evaluation_engine.py` (`EvaluationConfig`, `_RewardRecordingEnvProxy`, `compute_policy_aggregates`, `EvaluationEngine`)
  - `backend/tests/test_phase2_3_evaluation.py`
- Files modified (additively):
  - `backend/reinforcement_learning/__init__.py` (exported `EvaluationConfig`, `EvaluationEngine`, `compute_policy_aggregates`)
  - `AGENT.md`
- Implemented:
  - Paired-seed evaluation (`eval_episodes=100`, `eval_seed_start=10000` -> `10000..10099`) comparing greedy Q-learning (`epsilon=0.0`, `Q_table` copied and asserted immutable) against `run_rule_based_journey` via `_RewardRecordingEnvProxy` using identical `RewardCalculator` rules.
  - Aggregate metrics with population standard deviation (`statistics.pstdev`, `0.0` when `n < 2`), failure-reason breakdowns, and comparison deltas.
  - Report outputs under `results/evaluation/`: `evaluation_results.json`, `episode_metrics.csv`, and `comparison_summary.txt`.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **46 / 46 PASS** (`4.247 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `11 / 11`, Phase 2.3 `6 / 6` (tested with synthetic checkpoints in temporary directories).
- Outstanding prerequisite & limitations: The 2,000-episode training run has not yet been executed, so `backend/models/q_table_final.json` does not exist yet; real evaluation against a trained checkpoint is pending completion of training.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews Phase 2.3 implementation and test results before approving the 2,000-episode training + evaluation run or Phase 2.4.

### 2026-11-29 — Phase 2.3 Final Corrective Pass
- User approval: Approved narrowly scoped Phase 2.3 audit corrections (`evaluation_engine.py`, `test_phase2_3_evaluation.py`, `AGENT.md`).
- Files modified:
  - `backend/reinforcement_learning/evaluation_engine.py` (enforced `required_training_episodes == 2000` by default in `_load_frozen_agent()`, raising `CheckpointError` on incomplete training checkpoints; renamed per-episode `completion_rate` to `bin_collection_rate` in episode records and CSV while preserving aggregate `completion_rate`)
  - `backend/tests/test_phase2_3_evaluation.py` (added incomplete `< 2000` episode checkpoint rejection test, CSV `bin_collection_rate` header check, competing lower-Q `MOVE` action in `test_greedy_action_selection_uses_highest_q`, and exact event-by-event reward parity assertion in `test_reward_proxy_parity_completed_depleted_and_failed`)
  - `AGENT.md`
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **46 / 46 PASS** (`5.868 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `11 / 11`, Phase 2.3 `6 / 6`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE
- Next action: User reviews Phase 2.3 and decides whether to accept it before starting the 2,000-episode training + evaluation run.

### 2026-11-29 — Six-Category Battery State Revision
- User approval: Approved 6-category battery state revision across `campus_env.py`, `test_phase1b_simulation.py`, `test_phase2_1_q_learning.py`, `test_phase2_3_evaluation.py`, and `AGENT.md`.
- Files modified:
  - `backend/environment/campus_env.py` (`battery_category()`: `VERY_HIGH` `>=80%`, `HIGH` `>=60%`, `MEDIUM` `>=40%`, `LOW` `>=20%`, `CRITICAL` `>0%`, `EMPTY` `<=0%`)
  - `backend/tests/test_phase1b_simulation.py` (updated `100%` initial battery category assertion to `VERY_HIGH`)
  - `backend/tests/test_phase2_1_q_learning.py` (updated 6-category boundary tests and all-category `encode_state` tests)
  - `backend/tests/test_phase2_3_evaluation.py` (updated `100%` synthetic checkpoint key to `VERY_HIGH`, verified 6-category checkpoint round-trip and unchanged `<30%`/`>=70%` `RewardCalculator` thresholds)
  - `AGENT.md`
- Compatibility warning: Existing 4-category checkpoints (`backend/models/q_table_final.json` and `backend/models/exp_gamma98_8k/q_table_final.json`) are semantically incompatible with 6-category state keys and must not be loaded or migrated. Subsequent training must start with a fresh Q-table.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **46 / 46 PASS** (`3.072 s`): Phase 1B `15 / 15`, Phase 2.1 `14 / 14`, Phase 2.2 `11 / 11`, Phase 2.3 `6 / 6`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER ACCEPTANCE
- Next action: Wait for user acceptance of the 6-category battery revision before running fresh training.

### 2026-11-29 — Experiment 3A: Phase 2.2 Charging Reward Amendment (V1)
- User approval: Approved battery-category-dependent charging rewards in `reward_calculator.py`, `test_phase2_2_training.py`, and `AGENT.md`.
- Files modified:
  - `backend/reinforcement_learning/reward_calculator.py`
  - `backend/tests/test_phase2_2_training.py`
  - `AGENT.md`
- Implemented charging reward table (pre-charge battery category, awarded only at charging station when `charged_amount > 0`, `not already_full`, `prev_battery > 0`, and `next_battery > prev_battery`):
  - `CRITICAL` (`>0%` and `<20%`): `+4.0`
  - `LOW` (`>=20%` and `<40%`): `+2.0`
  - `MEDIUM` (`>=40%` and `<60%`): `0.0`
  - `HIGH` (`>=60%` and `<80%`): `0.0`
  - `VERY_HIGH` (`>=80%`): `-3.0` (supersedes previous `>=70%` `-3.0` penalty)
  - `EMPTY` (`<=0%`): `0.0` (follows existing environment behavior; no new successful charging scenario)
- Unchanged rewards: `+20.0` collection, `+30.0` final-bin bonus, `-1.0` move success, `-3.0` move failed, `-50.0` battery depletion, `+5.0` safe charger arrival (`0 < battery < 30%` once per visit), `-30.0` max steps / incomplete task (applied at most once).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **44 / 46 PASS, 2 FAIL** (`2.755 s`): Phase 1B `15 / 15 PASS`, Phase 2.1 `14 / 14 PASS`, Phase 2.2 `11 / 11 PASS`, Phase 2.3 `4 / 6 PASS` (2 failures in untouched `backend/tests/test_phase2_3_evaluation.py` asserting superseded `>=70%` `-3.0` charge penalty and `0.0` charge-event parity).
- Status: IMPLEMENTED AND TESTED — AWAITING USER APPROVAL
- Next action: User reviews the two superseded assertions in `backend/tests/test_phase2_3_evaluation.py` and approves Experiment 3A training.

### 2026-11-29 — V2: Return-Safety State Representation Amendment
- User approval: Approved V2 four-element state representation amendment to Phase 2.1/2.2/2.3 (`state_encoder.py`, `checkpoint_manager.py`, `training_engine.py`, `evaluation_engine.py`, tests, and `AGENT.md`).
- V2 State schema: `State = tuple[str, str, str, str]` = `(position, battery_category, remaining_bins_mask, return_feasibility)` where `return_feasibility` is `'RETURN_SAFE'` or `'RETURN_AT_RISK'`.
- Return-feasibility calculation:
  - `compute_return_battery_costs(graph, config)` precomputes shortest-path battery cost to `charging_station['node_id']` over non-blocked edges using `battery_cost_per_meter` and `slippery_battery_multiplier` (same conventions as `CampusEnvironment`).
  - `classify_return_feasibility(current_node, actual_battery, return_costs, safety_margin=1.25)` compares continuous `actual_battery >= return_costs[current_node] * 1.25` (margin applied once); charger node (`cost <= 0.0`) -> `'RETURN_SAFE'`; unreachable charger (`None`) -> `'RETURN_AT_RISK'`.
  - `encode_state()` requires `return_costs` and raises `ValueError` if missing.
- Checkpoint compatibility: `deserialize_q_table()` now requires 4-element string tuples with `state[3] in {'RETURN_SAFE', 'RETURN_AT_RISK'}`, rejecting legacy 3-element V0/V1 checkpoints with `CheckpointError`.
- Files modified:
  - `backend/reinforcement_learning/state_encoder.py`
  - `backend/reinforcement_learning/checkpoint_manager.py`
  - `backend/reinforcement_learning/training_engine.py`
  - `backend/reinforcement_learning/evaluation_engine.py`
  - `backend/tests/test_phase2_1_q_learning.py`
  - `backend/tests/test_phase2_2_training.py`
  - `backend/tests/test_phase2_3_evaluation.py`
  - `AGENT.md`
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **47 / 47 PASS** (`14.666 s`): Phase 1B `15 / 15`, Phase 2.1 `15 / 15`, Phase 2.2 `11 / 11`, Phase 2.3 `6 / 6`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER APPROVAL
- Next action: Wait for explicit user approval before starting V2 training.

### 2026-11-29 — V3: Safety-Supervised V2 Q-Learning (Inference Layer)
- User approval: Approved minimal greedy safety-supervision layer (`q_learning_agent.py`, `state_encoder.py`, `evaluation_engine.py`, tests, `AGENT.md`).
- Scope & distinction from pure Q-learning: Applies **only during greedy evaluation (`epsilon = 0.0`)** as an inference-time safety-supervision wrapper (`Safety-supervised V2 Q-learning (V3 inference policy)`). It is **not** a newly trained Q-learning model; V2 checkpoint weights (`backend/models/layout_b_bat6_return_safety_v2/q_table_final.json`), training exploration, Q-updates, rewards, environment physics, and baseline remain unchanged.
- Implemented:
  - **Part A — Greedy loop breaker** (`QLearningAgent.select_greedy_safe_action()` + episode-local tracking in `EvaluationEngine._run_q_episode()`): avoids immediate 2-node reversals and repeated `(state, action)` cycles when another valid safe action exists, while permitting backtracking when it is the sole valid safe action and never blocking transitions caused by stochastic `divert` or `stay`.
  - **Part B — `RETURN_AT_RISK` charger-progress guard** (`apply_return_safety_guard()` in `state_encoder.py`): when `state[3] == 'RETURN_AT_RISK'` and away from the charger, prioritizes valid affordable `MOVE` actions that strictly reduce `return_costs[target]` without applying a second `1.25` margin; falls back to `valid_actions` unchanged if none exist. `COLLECT` at the current node consumes `0%` battery and is retained alongside charger-progress moves.
- Known limitations: Greedy loop-breaking and `RETURN_AT_RISK` move filtering are inference-time safety overrides on top of raw Q-values; a stochastic `divert` on the final ~1% battery step can still cause depletion.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **49 / 49 PASS** (`13.945 s`): Phase 1B `15 / 15`, Phase 2.1 `16 / 16`, Phase 2.2 `11 / 11`, Phase 2.3 `7 / 7`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER APPROVAL (NOT ACCEPTED OR FROZEN)
- Next action: Wait for explicit user approval before running V3 evaluation.

### 2026-11-29 — V4: Conservative Safety-Supervised V2 Q-Learning (Inference Layer)
- User approval: Approved V4 refinement replacing V3's aggressive episode-wide `(s, a)` + 1-step reversal blocking (which caused `2,800` interventions and `31%` completion on Layout B) with a conservative 6-transition rolling loop detector (`evaluation_engine.py`, `test_phase2_3_evaluation.py`, `AGENT.md`).
- Implemented (`V4 conservative safety-supervised V2 Q-learning`):
  - **Part A — Conservative loop detection** (`EvaluationEngine._run_q_episode()`): tracks `recent_moves: deque[tuple[str, str]] = deque(maxlen=6)` of intentional `MOVE` transitions (`outcome == 'success'` and `next_node != prev_node`); clears on `COLLECT`/`CHARGE` and never records `divert`/`stay`. Triggers loop-breaking only when `len(recent_moves) == 6`, all `6` transitions involve exactly `2` distinct nodes, and the greedy `MOVE` continues inside that 2-node pair; clears `recent_moves` after an intervention and resets at each episode start. Falls back to the original valid action if no safe alternative exists.
  - **Part B — `RETURN_AT_RISK` charger-progress guard**: retained unchanged from V3 (`apply_return_safety_guard()`).
- V2 checkpoint weights (`backend/models/layout_b_bat6_return_safety_v2/q_table_final.json`), state schema, rewards, training engine, environment physics, and baseline remain unchanged.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` (with Layout B preserved and restored on disk around `test_phase1b_simulation.py`) — **49 / 49 PASS** (`3.850 s`): Phase 1B `15 / 15`, Phase 2.1 `16 / 16`, Phase 2.2 `11 / 11`, Phase 2.3 `7 / 7`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER APPROVAL (NOT ACCEPTED OR FROZEN)
- Next action: Wait for explicit user approval before running V4 evaluation.

### 2026-11-29 — Phase A: Environment Fingerprint & Policy Registry
- User approval: Approved Phase A implementation (`env_fingerprint.py`, `policy_registry.py`, `test_phase_a_registry.py`, `AGENT.md`).
- Modules created:
  - `backend/reinforcement_learning/env_fingerprint.py`: `compute_env_fingerprint(graph_data, config_data)` (full SHA-256 of canonical sorted JSON with `env_fp_v1` schema, normalized floats, sorted nodes/edges/bins/edge_conditions, excluding cosmetic `label`/`notes`/legend fields) and `current_policy_compatibility()` (`state_schema_version='v2_6cat_return_safety'`, `action_schema_version='v1_move_collect_charge'`, `reward_version='v1_charge_reward'`, `safety_supervision_version`).
  - `backend/reinforcement_learning/policy_registry.py`: `PolicyRegistry` atomic JSON store supporting `register_policy`, `get_policy`, `list_policies`, `update_status`, `record_evaluation`, `approve_policy`, `reject_policy`, and `check_policy_staleness`.
  - Lifecycle states: `TRAINING`, `TRAINED`, `EVALUATING`, `APPROVED`, `REJECTED`, `STALE`, `FAILED`. Approval requires compatible metadata, non-empty evaluation metrics (`completion_rate`, `battery_depletion_rate`), `evaluation_timestamp`, and matching `active_env_fingerprint`.
- Existing V2/V4 checkpoints: left untouched (`backend/models/layout_b_bat6_return_safety_v2/q_table_final.json` SHA-256 unchanged; not auto-registered).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_a_registry.py -v` — **9 / 9 PASS** (`1.482 s`, after corrective fixes). Full suite was intentionally not run to avoid `test_phase1b_simulation.py` resetting `simulation_sites.json`.
- Phase A corrective fixes applied (2026-11-29):
  - `policy_registry.py`: restricted `evaluation_status` to `{'completed', 'passed'}`; enforced `[0.0, 1.0]` finite numeric bounds on `completion_rate` and `battery_depletion_rate`; forbade `update_status(..., 'APPROVED')` bypass; added `allowed_models_dir` confinement (`DEFAULT_MODELS_DIR` = `backend/models/`), regular-file existence checks, and `evaluated_checkpoint_sha256` / `evaluated_env_fingerprint` / `evaluated_compatibility` verification before approval; validated `safety_supervision_version` against `{'none', 'v3_aggressive', 'v4_conservative'}`; added per-path `threading.Lock` around read-modify-write operations.
  - `env_fingerprint.py`: re-canonicalized undirected `edge_conditions` keys via `edge_key()` and raised `ValueError` on malformed or conflicting keys.
- Remaining limitations: Registry locking uses an in-process `threading.Lock` (protects concurrent threads in one FastAPI process, not concurrent external OS processes).
- Status: IMPLEMENTED AND TESTED — AWAITING USER REVIEW (NOT FROZEN)
- Next action: Wait for user review before Phase B (Training & Evaluation APIs).

### 2026-11-29 — Phase B1: Training API Integration
- User approval: Approved Phase B1 (`training_manager.py`, additive callbacks in `training_engine.py`, B1 routes in `backend/api/main.py`, `test_phase_b1_training_api.py`, `AGENT.md`).
- Implemented:
  - `backend/reinforcement_learning/training_engine.py`: added optional backward-compatible `progress_callback` and `should_cancel` to `TrainingEngine.train()`, skipping `save_final()` when cancelled.
  - `backend/reinforcement_learning/training_manager.py`: `TrainingJobManager` managing single-active background training jobs (`QUEUED` -> `RUNNING` -> `COMPLETED` / `CANCEL_REQUESTED` -> `CANCELLED` / `FAILED`) with deep-copied `(graph, config)` snapshots, per-policy isolated directories (`backend/models/policies/<policy_id>/`), cooperative between-episode cancellation, and Phase A `PolicyRegistry` integration (`TRAINING` -> `TRAINED` on completion; `FAILED` on error/cancel; never auto-evaluates or auto-approves).
  - `backend/api/main.py`: added `POST /api/rl/train`, `GET /api/rl/train/status`, `GET /api/rl/train/{job_id}`, `POST /api/rl/train/{job_id}/cancel`, and `GET /api/rl/policies`.
- Known limitations: `TrainingJobManager` is in-memory and uses a single-process `threading.Lock` (not multi-process safe).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_b1_training_api.py backend/tests/test_phase_a_registry.py -v` — **14 / 14 PASS** (`2.511 s`: Phase B1 `5 / 5`, Phase A `9 / 9`).
- Status: IMPLEMENTED AND TESTED — AWAITING USER REVIEW (NOT COMPLETE / B2 NOT STARTED)
- Next action: Wait for user review before Phase B2 (Evaluation & Approval APIs).

### 2026-11-29 — Phase B2: Evaluation API & Policy Approval Gate
- User approval: Approved Phase B2 (`evaluation_manager.py`, additive `progress_callback` in `evaluation_engine.py`, criteria/history/rejection support in `policy_registry.py`, B2 routes in `backend/api/main.py`, `test_phase_b2_evaluation_api.py`, `AGENT.md`).
- Implemented:
  - `backend/reinforcement_learning/evaluation_engine.py`: added optional backward-compatible `progress_callback(cur_ep, total_ep)` to `EvaluationEngine.evaluate()`.
  - `backend/reinforcement_learning/policy_registry.py`: added `criteria_passed`, `criteria_failures`, `latest_result_dir`, `evaluation_history`, `rejection_reason`, and `rejected_at`; `_validate_eval_evidence()` rejects `criteria_passed is False`; `reject_policy()` blocks rejecting `TRAINING`/`EVALUATING` policies.
  - `backend/reinforcement_learning/evaluation_manager.py`: `EvaluationJobManager` managing single-active background greedy evaluations (`QUEUED` -> `RUNNING` -> `COMPLETED` / `FAILED`) over deep-copied `(graph, config)` snapshots, pre/post checkpoint SHA-256 and `env_fingerprint` verification, isolated output directories (`backend/results/policy_evaluations/<policy_id>/<evaluation_job_id>/`), and `EvaluationAcceptanceCriteria` (`min_completion_rate=0.75`, `max_battery_depletion_rate=0.20`).
  - `backend/api/main.py`: added `POST /api/rl/evaluate`, `GET /api/rl/evaluate/status`, `GET /api/rl/evaluate/{evaluation_job_id}`, `GET /api/rl/policies/{policy_id}/evaluations`, `POST /api/rl/policies/{policy_id}/approve`, `POST /api/rl/policies/{policy_id}/reject`, and `eligible_for_autonomous` in `GET /api/rl/policies`.
- Known limitations: `EvaluationJobManager` is in-memory and uses a single-process `threading.Lock` (not multi-process safe).
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_b2_evaluation_api.py backend/tests/test_phase_a_registry.py backend/tests/test_phase_b1_training_api.py -v` — **19 / 19 PASS** (`10.533 s`, after B2 corrective fixes: Phase B2 `5 / 5`, Phase A `9 / 9`, Phase B1 `5 / 5`).
- Phase B2 corrective fixes applied (2026-11-30):
  - `policy_registry.py`: `approve_policy()` rejects `REJECTED`, `FAILED`, `TRAINING`, `EVALUATING`, and `STALE` policies (only `TRAINED` policies can be approved); `update_status()` blocks transitions out of `REJECTED` and `FAILED -> TRAINED`.
  - `evaluation_manager.py`: added `__post_init__` validation on `EvaluationAcceptanceCriteria` (`min_completion_rate` and `max_battery_depletion_rate` must be finite non-bool in `[0.0, 1.0]`); staged report writes to `.<eval_job_id>.staging` and promotes to `out_dir` only after post-eval SHA-256 and `env_fingerprint` checks pass; removed unused `EVAL_JOB_CANCELLED`.
- Status: IMPLEMENTED AND TESTED — AWAITING USER REVIEW (PHASE B NOT MARKED COMPLETE YET)
- Next action: Wait for user review before Phase C (Autonomous Simulation).

### 2026-11-30 — Phase C1: Backend Autonomous Simulation Controller
- User approval: Approved Phase C1 (`autonomous_controller.py`, C1 routes in `backend/api/main.py`, `test_phase_c1_autonomous.py`, `AGENT.md`).
- Implemented:
  - `backend/reinforcement_learning/autonomous_controller.py`: `AutonomousSimulationManager` validating `APPROVED` status, `eligible_for_autonomous`, active `env_fingerprint`, schema/reward/safety compatibility, checkpoint path confinement & SHA-256 match, and valid Q-table loading before creating an isolated `CampusEnvironment` snapshot session (`READY`, `RUNNING`, `PAUSED`, `COMPLETED`, `FAILED`, `STOPPED`; 1 active session at a time; independent of manual `_sim_env`).
  - Greedy action selection (`epsilon = 0.0`, no Q-updates, Q-table immutability asserted): distinguishes `pure_q_learning` (`safety_supervision_version='none'`) from `v4_conservative_safety_supervised` (`v4_conservative`, using `apply_return_safety_guard` + 6-transition `recent_moves` loop detector) and exposes `last_decision` (`state_key`, `valid_actions`, `q_values`, `selected_action`, `epsilon`, `safety_intervened`, `policy_type`) plus stochastic `last_outcome`.
  - `backend/api/main.py`: added `POST /api/simulation/autonomous/start`, `POST /api/simulation/autonomous/{session_id}/step`, `POST /api/simulation/autonomous/{session_id}/run`, `POST /api/simulation/autonomous/{session_id}/pause`, `POST /api/simulation/autonomous/{session_id}/resume`, `POST /api/simulation/autonomous/{session_id}/stop`, `POST /api/simulation/autonomous/{session_id}/reset`, and `GET /api/simulation/autonomous/{session_id}`.
- Known limitations: In-memory session store with single-process `threading.Lock` (not persisted across server restarts).
- Phase C1 Acceptance Audit & Concurrency Fix (2026-11-30):
  - `backend/reinforcement_learning/autonomous_controller.py`: added per-session `exec_lock` (`threading.Lock`) serializing `step_session`, `run_session`, and `reset_session` outside `self._lock`, while `run_session()` acquires `self._lock` per step and yields (`time.sleep(0)`) between steps so concurrent `pause_session` / `stop_session` calls interrupt a running batch mid-execution without racing on `env`.
  - `backend/tests/test_phase_c1_autonomous.py`: expanded to 6 focused tests covering all 24 C1 scenarios, including V2 vs V4 supervision isolation (`safety_intervened`), active environment mutation rejection post-approval, concurrent `/pause` and `/stop` interrupting `/run`, and simultaneous `/step` serialization.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_c1_autonomous.py backend/tests/test_phase_a_registry.py backend/tests/test_phase_b1_training_api.py backend/tests/test_phase_b2_evaluation_api.py -v` — **25 / 25 PASS** (`19.902 s`: Phase C1 `6 / 6`, Phase A `9 / 9`, Phase B1 `5 / 5`, Phase B2 `5 / 5`).
- Status: IMPLEMENTED AND TESTED — AWAITING USER REVIEW (PHASE C NOT MARKED COMPLETE YET)
- Next action: Wait for user review before Phase C2 / Frontend integration.

### 2026-11-30 — Phase C2: Frontend Integration & Autonomous Mission Dashboard
- Route & Navigation:
  - Hash-based routing in `frontend/src/main.jsx` (`#/studio` for Environment Studio, `#/autonomous` for Autonomous Mission Dashboard) with header navigation tabs.
- New & Updated Frontend Files:
  - `frontend/src/api/client.js`: Shared `API_BASE` (`http://127.0.0.1:8000/api`), `ApiError`, and wrappers for `/graph`, `/config`, `/rl/policies`, and `/simulation/autonomous/*`.
  - `frontend/src/utils/mapProjection.js`: Shared SVG projection (`createMapProjection`), building polygon/label placement, and edge key utilities.
  - `frontend/src/utils/autonomousHelpers.js`: Pure helpers for backend-confirmed policy eligibility (`isPolicyEligible`), policy type labels (`Pure Q-Learning` vs `V4 Safety-Supervised`), action formatting, mission progress (`collected / total`), decision explanation, and control-state gating (`getControlStates`).
  - `frontend/src/components/EnvironmentStudio.jsx`: Extracted Environment Studio preserving all Phase 1 editing behavior and visual design.
  - `frontend/src/components/AutonomousDashboard.jsx`: Exhibition-ready Autonomous Mission Dashboard with Mission Header, Live Robot Telemetry, Policy Registry selector (disabling ineligible/stale policies), Mission Controls (`Start`, `Step`, `Run` bounded `1..250`, `Pause`, `Resume`, `Reset`, `Stop` with confirmation), SVG Live Simulation Map (actual graph, traversed path from backend node transitions, collected vs pending bins, charger, robot marker, stochastic outcome), and AI Decision Inspector (`state_key`, all `valid_actions` with exact backend `q_values`, `Selected` vs `Alternative`, `epsilon`, `safety_intervened`, and factual explanation).
  - `frontend/src/style.css` & `frontend/index.html`: Warm-ivory / forest-green / charcoal / muted-orange Phase C2 styling and updated title.
  - `frontend/tests/autonomousDashboard.test.mjs`: Node built-in `node --test` suite covering eligibility, formatting, progress, control gating, and API error handling.
- State & Data Flow:
  - Backend responses are the sole source of truth. `inFlightRef` prevents overlapping requests; conservative `1500 ms` polling runs only while a session is active (`READY`/`RUNNING`/`PAUSED`) and stops on terminal status, `404` (expired/restarted), or unmount.
- Automated checks:
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **5 / 5 PASS** (`319.8 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `8.24 s`, `dist/` built cleanly).
- Remaining limitations:
  - No eligible approved policy existed in the live registry during verification, so live browser mission execution (`Start`/`Step`/`Run`/`Pause`/`Resume`/`Stop`/`Reset`) with a real policy remains unverified in the browser (covered in backend unit/API tests in `test_phase_c1_autonomous.py`).
  - `/api/simulation/autonomous/{session_id}/run` returns only the final telemetry state at the end of a batch (not an array of intermediate transitions), and `AutonomousDashboard.jsx` sets `busy = true` / `inFlightRef = true` while awaiting `/run` — so during a `/run` batch, the map updates only with observed endpoints (`prev_node -> final_node`) and `Pause`/`Stop` are disabled in the UI until `/run` returns.
- Browser Verification (2026-11-30):
  - Verified `http://127.0.0.1:5173/#/autonomous` (`1440x900` and `768x900`) and `http://127.0.0.1:5173/#/studio` (`1440x900`) against live backend `http://127.0.0.1:8000`: 0 console errors, 0 failed API requests (`GET /api/graph`, `GET /api/config`, `GET /api/rl/policies` all `200 OK`), clean responsive stacking, empty-state policy notice and disabled controls verified, and Environment Studio (`117 nodes · 121 segments`, 5 collection points) verified intact.

### 2026-11-30 — Phase C2.1: Run Telemetry and Interruptible Controls
- Implemented:
  - `backend/reinforcement_learning/autonomous_controller.py`: `run_session()` now returns ordered `transitions` (`step`, `from_node`, `to_node`, `intended_action`, `actual_outcome`), `steps_executed`, and `final_state` while preserving all existing telemetry fields (`steps_executed_in_batch`, `current_state`, etc.) and partial transitions when interrupted by `pause_session`/`stop_session`.
  - `frontend/src/utils/autonomousHelpers.js`: added `appendTransitionsToPath(prevPath, transitions, fallbackCurrentNode)` (preserving earlier path history, recording actual destinations without fabrication, and avoiding polling duplicates); updated `getControlStates()` to accept `{ stepInFlight, runInFlight, controlInFlight }` so `Pause` and `Stop` remain enabled during an active `/run` while duplicate `Run`/`Step` are blocked.
  - `frontend/src/components/AutonomousDashboard.jsx`: separated `runMutatingAction` (`stepInFlight` / `runInFlight`) from `runControlAction` (`controlInFlight`) so `Pause`/`Stop` send immediately without waiting for `/run` to settle, handle `409` terminal races by refreshing authoritative state, and consume `transitions` from `/run`.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_c1_autonomous.py -v` — **7 / 7 PASS** (`2.526 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **7 / 7 PASS** (`211.4 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.43 s`).
- Status: IMPLEMENTED AND TESTED — AWAITING USER REVIEW
- Next action: Wait for user review.

### 2026-11-30 — Controlled V4 Safety Demonstration (Backend Test Only)
- Scope: Created `backend/tests/test_v4_safety_demo.py` using isolated in-memory copies of `load_graph()` and `load_config()` and read-only loading of approved policy `pol_20261129_212634_9bf97bdd_1cfe` (no UI, training/evaluation, controller, registry, or Layout B changes).
- Verified:
  - Slippery-edge `1.25x` return-cost multiplier (`compute_return_battery_costs`) and `slippery_transition_probs` (`0.55 / 0.30 / 0.15`).
  - Reproducible `RETURN_AT_RISK` intervention at `('n_157874.72_3185681.03', 'CRITICAL', '11111', 'RETURN_AT_RISK')` (`12.0%` battery): raw greedy `MOVE` to `n_157874.77_3185671.62` (`Q = -2.204`) overridden by `apply_return_safety_guard()` to `MOVE` to `n_157880.90_3185686.83` (`Q = -2.557`, `safety_intervened = True`) and executed in `CampusEnvironment` without modifying Q-values.
  - Canonical Layout B fingerprint (`9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f`) and approved checkpoint SHA-256 (`9d940506f569b7c9a429cb220e6cf8be5015cc436c2e6cb95b6c3c8d0c4445e8`) unchanged before/after.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_v4_safety_demo.py backend/tests/test_phase_c1_autonomous.py backend/tests/test_phase_a_registry.py backend/tests/test_phase_b1_training_api.py backend/tests/test_phase_b2_evaluation_api.py -v` — **27 / 27 PASS** (`9.847 s`).

### 2026-11-30 — Autonomous Session Recovery (Backend + Frontend)
- Implemented:
  - `backend/reinforcement_learning/autonomous_controller.py`: added `AutonomousSimulationManager.get_active_session()` returning `{'active': True, 'session_id': ..., 'session': telem}` for `READY`/`RUNNING`/`PAUSED` sessions under `self._lock`, or `{'active': False, 'session': None}` when no active session exists.
  - `backend/api/main.py`: added `GET /api/simulation/autonomous/active` before `GET /api/simulation/autonomous/{session_id}`.
  - `frontend/src/api/client.js`: added `fetchActiveAutonomousSession()`.
  - `frontend/src/utils/autonomousHelpers.js`: added `resolveInitialSessionRecovery(activeResp)` filtering strictly for `active === true` and `READY`/`RUNNING`/`PAUSED` statuses.
  - `frontend/src/components/AutonomousDashboard.jsx`: `loadInitialData()` now queries `fetchActiveAutonomousSession()` alongside `/graph`, `/config`, and `/rl/policies`, restoring `session`, `selectedPolicyId`, `pathNodes` (`[current_node]`), and `statusMsg` without starting a duplicate session, and uses `sessionEpochRef` to prevent stale load/poll responses from overwriting newer session state.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_c1_autonomous.py backend/tests/test_v4_safety_demo.py backend/tests/test_phase_a_registry.py backend/tests/test_phase_b1_training_api.py backend/tests/test_phase_b2_evaluation_api.py -v` — **28 / 28 PASS** (`9.708 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **9 / 9 PASS** (`152.7 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `984 ms`).

### 2026-11-30 — Canonical Layout B as Default Environment
- Implemented:
  - `backend/environment/config_store.py`: updated `default_config()` to return a fresh independent canonical Layout B configuration (`bin_1`..`bin_5`: Admin, C Block, Amul / Central Walkway, Auditorium, F Block / KSOP; charger and robot start at `n_158021.91_3185600.08`; `edge_conditions: {}`), matching fingerprint `9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f`.
  - `backend/tests/test_phase_a_registry.py`: added `test_default_config_matches_canonical_layout_b_and_is_independent`.
- Verification & Test Results:
  - `.\.venv\Scripts\python.exe -m unittest backend/tests/test_phase_a_registry.py backend/tests/test_phase_b1_training_api.py backend/tests/test_phase_b2_evaluation_api.py backend/tests/test_phase_c1_autonomous.py backend/tests/test_v4_safety_demo.py -v` — **29 / 29 PASS** (`8.806 s`).
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **72 / 78 PASS, 5 FAIL, 1 ERROR** (`9.608 s`): 5 pre-existing Phase 1B/2.1/2.2/2.3 tests (`test_waste_collection_and_no_duplicate_collection`, `test_collect_action_masking`, `test_no_valid_actions_empty_list_and_select_none_paths`, `test_greedy_action_selection_uses_highest_q`, `test_reward_proxy_parity_completed_depleted_and_failed`) implicitly assumed `default_config()` colocated `bin_1` at `robot_start_node` (leaving `simulation_sites.json` reset to `7e7518ff…`, which was subsequently restored via `save_config(default_config())` to `9bf97bdd…`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **9 / 9 PASS** (`173.1 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.16 s`).

### 2026-11-30 — Isolate Legacy Test Fixtures for Canonical Layout B Default
- Updated local test fixtures in `test_phase1b_simulation.py`, `test_phase2_1_q_learning.py`, `test_phase2_2_training.py`, and `test_phase2_3_evaluation.py` to explicitly set `bin_1` at `robot_start_node` in the 5 tests that require immediate `COLLECT` at `s0`.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **78 / 78 PASS** (`9.995 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **9 / 9 PASS** (`154.5 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.19 s`).

### 2026-11-30 — Roadmap Phase 1 (P1-A through P1-D)
- Implemented:
  - **P1-A (`config_store.py`, `main.py`)**: Added `_CONFIG_LOCK` (`threading.RLock`, single-process), atomic temp-file + `os.replace` writes in `save_config()` preserving previous valid config on failure, centralized `update_config(mutator, validate=True)` covering the full read-modify-validate-save transaction across all editor routes, and `validate_config()` in `PUT /api/edge-condition`.
  - **P1-B (`autonomous_controller.py`, `AutonomousDashboard.jsx`)**: Added deduplicated `path_history`, cumulative `safety_interventions_count`, and per-batch `batch_safety_interventions_count` (including intermediate `Run(N)` transitions) without changing Q-learning or V4 logic; updated dashboard recovery to restore `path_history` and display cumulative intervention count.
  - **P1-C (`mapProjection.js`, `EnvironmentStudio.jsx`, `AutonomousDashboard.jsx`)**: Unified `createMapProjection` (including `±120 m` `surrounding_buildings` bounds) and `placeBuildingLabels`, removing dead `computeBuildingLabels` and component duplication.
  - **P1-D (`README.md`, `PRODUCT_ROADMAP.md`)**: Updated `README.md` with current architecture, 35 API routes, run/test commands, single-process locking, and in-memory session limitations; added `PRODUCT_ROADMAP.md` marking Phase 1 complete.
- Automated tests:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **82 / 82 PASS** (`9.970 s`, including `test_phase1_config_api.py` and `test_path_history_and_safety_interventions_count_across_run_and_reset`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **10 / 10 PASS** (`208.7 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.22 s`).

### 2026-11-30 — Phase 1.1 Targeted UI Polish Pass
- Implemented (frontend-only polish pass):
  - **Policy toast sync (`AutonomousDashboard.jsx`)**: Added `selectedPolicyIdRef` + `selectPolicyId(id)` so `loadInitialData()` and `refreshPoliciesOnly()` resolve `nextSelectedId` synchronously before calling `setStatusMsg(...)`, eliminating the stale-state `"No approved eligible policy available."` toast when an approved eligible policy is selected.
  - **Eligible Policies overflow (`style.css`)**: Added `overflow-x: hidden;` to `.policy-list`, `flex-wrap: wrap; min-width: 0;` to `.policy-item-top`, `min-width: 0; overflow-wrap: anywhere; line-height: 1.3;` to `.policy-item-top b`, and `flex-shrink: 0;` to `.policy-status-tag` so full `policy_id` and `APPROVED` badge remain readable without a horizontal scrollbar.
  - **Map marker label collision (`mapProjection.js`, `EnvironmentStudio.jsx`, `AutonomousDashboard.jsx`)**: Added shared `placeMarkerLabels(...)` using `±12` icon bounds and `pad = 1` across 6 candidate offsets (`above`, `right`, `below`, `left`, `above-right`, `below-right`) so `"Amul / Central Walkway"` avoids overlapping `CHARGER` and `Robot` markers on both `#/studio` and `#/autonomous`.
- Verification:
  - `node --test frontend/tests/autonomousDashboard.test.mjs` — **10 / 10 PASS** (`189.8 ms`, including `placeMarkerLabels` collision-avoidance test).
  - `npm --prefix frontend run build` — **PASS** (`1.08 s`, `dist/assets/index-bWollTuG.css` `18.44 kB`, `dist/assets/index-BSuajMkF.js` `273.22 kB`).
  - Read-only browser verification (`#/studio` and `#/autonomous` at `1440×900` and `768×900`): `0` failed requests, `0` console errors, toast displays `"Policy pol_20261129_212634_9bf97bdd_1cfe selected and ready to start."`, no horizontal scrollbar in Eligible Policies, and zero overlap between `"Amul / Central Walkway"` and `CHARGER`/`Robot` markers.

### 2026-11-30 — Phase 2-A: Training & Evaluation Lab (`#/lab`)
- Implemented:
  - **Backend (`evaluation_manager.py`, `main.py`, `test_phase2a_eval_report_api.py`)**: Added `EvaluationJobManager.get_policy_latest_evaluation_report(policy_id)` and read-only `GET /api/rl/policies/{policy_id}/evaluations/latest/report` (now 36 FastAPI endpoints total) with `results_dir` path-confinement validation, missing/corrupt JSON handling, and `avg_bins_collected` derived from saved paired-seed `episodes` without altering `EvaluationEngine`, `PolicyRegistry`, or saved evaluation data.
  - **Frontend (`main.jsx`, `client.js`, `labHelpers.js`, `TrainingEvalLab.jsx`, `style.css`, `labHelpers.test.mjs`)**: Added `#/lab` route (`Training & Eval Lab`), RL training/evaluation/governance API wrappers, training parameter validation matching backend defaults (`8000 / 0.1 / 0.98 / 1.0 -> 0.05 / 6400 / 100 / 100 / 42`), Training Monitor separating cumulative vs rolling metrics and `CANCEL_REQUESTED` vs `CANCELLED` states, Policy Registry & Independent Paired-Seed Evaluation comparison table (Q-learning vs baseline), and Manual Governance Gate (acceptance criteria, staleness/ineligibility explanation, explicit Approve/Reject confirmation, and read-only protection for `APPROVED` reference policy `pol_20261129_212634_9bf97bdd_1cfe`).
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **84 / 84 PASS** (`11.110 s`, including `test_phase2a_eval_report_api.py`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs` — **17 / 17 PASS** (`234.685 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.12 s`, `dist/assets/index-DR0RxUF8.css` `24.15 kB`, `dist/assets/index-g8QR0nlv.js` `307.69 kB`).
  - Read-only browser verification (`#/lab` at `1440×900` and `768×900`, plus `#/studio` and `#/autonomous` at `1440×900`): `0` console errors, `0` failed requests (`22/22` `200 OK`), `pol_20261129_212634_9bf97bdd_1cfe` displayed as `APPROVED (Read-Only Reference)` with `100 paired seeds (10000..10099)` Q-learning vs baseline metrics, and no horizontal overflow at `1440×900` or `768×900`.
  - Unchanged invariants verified: Layout B fingerprint `9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f` and checkpoint SHA-256 `9d940506f569b7c9a429cb220e6cf8be5015cc436c2e6cb95b6c3c8d0c4445e8`.

### 2026-11-30 — Phase 2-B: Interactive Map & Post-Mission Summary
- Implemented (frontend-only, zero backend changes):
  - **P2-B1 (`mapViewport.js`, `useMapViewport.js`, `MapZoomControls.jsx`, `EnvironmentStudio.jsx`, `AutonomousDashboard.jsx`, `style.css`)**: Added shared SVG `viewBox` zoom (`1.0x..5.0x`, `1.25x` step), cursor-centered wheel zoom, clamped click-and-drag pan (`touch-action: none` + safe pointer capture/release), `> 5px` drag-click disambiguation (`onClickCapture` suppression so dragging never triggers Studio node/edge edits), and `+` / `−` / `Reset` controls on both `#/studio` and `#/autonomous`.
  - **P2-B2 (`autonomousHelpers.js`, `AutonomousDashboard.jsx`, `style.css`)**: Added `buildMissionSummary(session)` distinguishing `COMPLETED`, `STOPPED`, and all `FAILED` `terminal_reason` cases exclusively from backend telemetry, a dismissible/reopenable Post-Mission Summary card, and `sessionStorage` last-session-ID fallback to `GET /api/simulation/autonomous/{session_id}` on browser refresh (clearing gracefully on `404` after backend restart).
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **84 / 84 PASS** (`11.428 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs` — **23 / 23 PASS** (`237.046 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.15 s`, `dist/assets/index-B83Hn_Jh.css` `26.54 kB`, `dist/assets/index-DAh6wf8_.js` `317.17 kB`).
  - Non-mutating browser verification (`#/studio` and `#/autonomous` at `1440×900` and `768×900`, plus `#/lab` regression at `1440×900`): `0` console errors, `0` failed requests (`19/19` `200 OK`), zoom/pan/cursor-wheel/reset and `Collection point` drag-click disambiguation verified; no horizontal overflow. Post-Mission Summary logic verified via unit tests (live autonomous mission not started per non-mutating constraint).

### 2026-12-01 — Phase 2-A.1: Lab Configuration Transparency & Alpha Input Fix
- Implemented (frontend-only, zero backend changes):
  - **`labHelpers.js`**: Added `formatStoredTrainingConfig(cfg)` (never substitutes `DEFAULT_TRAINING_PARAMS`, renders `N/A` for missing fields) and `resolveRecoveredTrainingForm(trainJob, currentForm)` (hydrates form only when recovering an active `QUEUED`/`RUNNING`/`CANCEL_REQUESTED` job; preserves editable form state on completed/idle jobs).
  - **`TrainingEvalLab.jsx`, `style.css`**: Changed `alpha` input to `step="any"` (retaining `min={0.0001}` and `max={1}`), wired `resolveRecoveredTrainingForm` into `loadInitialData()`, and added read-only `"Submitted Training Configuration (Stored Job Metadata)"` in Training Monitor and `"Stored Policy Training Config (Read-Only Metadata)"` in Policy Governance.
  - **`labHelpers.test.mjs`**: Added unit tests for `alpha` decimals/bounds, `formatStoredTrainingConfig` (full/partial/missing), and `resolveRecoveredTrainingForm` (active vs completed).
- Verification:
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs` — **26 / 26 PASS** (`398.79 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `2.36 s`, `dist/assets/index-CNFc3EQc.css` `27.17 kB`, `dist/assets/index-BnzXrtKf.js` `319.30 kB`).
  - Read-only browser verification (`#/lab` at `1440×900` and `768×900`, plus `#/studio` and `#/autonomous` at `1440×900`): `0` console errors, `0` failed requests (`28/28` OK), `alpha` `step="any"` verified, stored `training_config` verified for `pol_20261130_102203_fc467113_22a5`, `pol_20261130_094249_371bf304_e8c6`, and `pol_20261129_212634_9bf97bdd_1cfe` independently of editable form defaults, and no horizontal overflow.

### 2026-12-01 — PHASE1-01: Reset Confirmation, Snapshot Edge Consistency, Seed 0 & Docs Sync
- Implemented:
  - **`EnvironmentStudio.jsx`**: Added `window.confirm` guard before `POST /api/reset`; declining leaves `simulation_sites.json` untouched.
  - **`autonomous_controller.py`, `AutonomousDashboard.jsx`, `autonomousHelpers.js`**: Added snapshot `edge_conditions` to `AutonomousSimulationManager._build_telemetry()`, added `resolveDisplayedEdgeConditions(session, cfg)` so active sessions render their immutable snapshot `edge_conditions`, and added `parseMissionSeed(rawSeed)` so `seed = 0` is preserved end-to-end.
  - **Docs**: Updated `README.md` (`#/lab`, 36 API routes, all 3 frontend test files); created `PROJECT_STATUS.md`, `TECHNICAL_AUDIT.md`, `IMPLEMENTATION_PLAN.md`, `KNOWN_ISSUES.md`, `CHANGELOG.md`; updated `ROADMAP_AND_TASK_REGISTER.md`.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **85 / 85 PASS** (`13.578 s`, including `test_active_session_telemetry_uses_snapshot_edge_conditions_after_live_config_mutation`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs` — **28 / 28 PASS** (`377.33 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.36 s`).
  - Browser verification (`1440×900` & `768×900`): `0` console errors, `0` failed requests (`16/16` `200 OK`); `#/studio` reset confirm dismissed with `0` `POST /api/reset` calls; `#/autonomous` `seed = 0` retained; `#/lab` long-path `.lab-inline-alert.error` overflow logged as `D-10` in `KNOWN_ISSUES.md`.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE1-02: Honest Interrupted-Job Recovery
- Implemented:
  - **`policy_registry.py`, `training_manager.py`, `evaluation_manager.py`**: Added optional `evaluation_status` to `PolicyRegistry.update_status()`; added idempotent `reconcile_interrupted_jobs()` on startup (`TRAINING -> FAILED` with `training_status='interrupted_by_restart'`; `EVALUATING -> TRAINED` with `evaluation_status='interrupted_by_restart'`) and exposed `interrupted_policies` in `get_status()`.
  - **`test_phase1_02_recovery.py`**: Added tests for orphaned `TRAINING` and `EVALUATING` reconciliation and startup idempotency.
  - **`labHelpers.js`, `TrainingEvalLab.jsx`, `autonomousHelpers.js`, `AutonomousDashboard.jsx`**: Added `buildInterruptedJobsNotice`, `interrupted_by_restart` governance explanations, and `formatLostSessionNotice` (`"could not be recovered; the backend may have restarted"`).
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **87 / 87 PASS** (`12.906 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **32 / 32 PASS** (`417.17 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `813 ms`).
  - Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`): `0` console errors, `0` failed requests, `0` overflow (`sessionStorage` injection unsupported in `webview_browser` sandbox).
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE1-03: Eliminate Lab Error-Alert Overflow (D-10)
- Implemented:
  - **`style.css`**: Added `min-width: 0; max-width: 100%; overflow-wrap: anywhere; word-break: break-word` to `.lab-inline-alert` and `min-width: 0; overflow-wrap: anywhere` to `.error-banner span` without truncating error text.
  - **`labHelpers.test.mjs`**: Added `D-10` CSS regression test verifying safe long-token wrapping rules.
  - **Docs**: Closed `D-10` in `KNOWN_ISSUES.md`; recorded `PHASE1-01` independent reviewer acceptance and `PHASE1-03` task record in `ROADMAP_AND_TASK_REGISTER.md`, `PROJECT_STATUS.md`, and `CHANGELOG.md`.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **87 / 87 PASS** (`11.325 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **33 / 33 PASS** (`326.11 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `799 ms`).
  - Browser (`#/lab` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`7/7`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE2-01: Named Environment Presets (Save As, List, Load)
- Implemented:
  - **`config_store.py`, `main.py`**: Added `ENVIRONMENTS_DIR` (`backend/data/environments/`), atomic preset persistence, strict name/path validation, duplicate `409` / overwrite guard, and `GET /api/environments`, `POST /api/environments/save-as`, `POST /api/environments/load`.
  - **`client.js`, `studioHelpers.js`, `EnvironmentStudio.jsx`, `style.css`**: Added `Saved presets` panel in Environment Studio with Save As, duplicate-overwrite confirm, preset selector + metadata, Load confirmation (`executeConfirmedLoadPreset`), and inline feedback.
  - **`test_phase2_01_presets.py`, `studioHelpers.test.mjs`**: Added isolated `tempfile.TemporaryDirectory()` backend tests (save-as, list, load restore, `409`/overwrite, unsafe names `422`, corrupt/missing preset safety, policy staleness after loading modified preset) and frontend unit tests.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **91 / 91 PASS** (`12.431 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **35 / 35 PASS** (`453.228 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `944 ms`).
  - Browser (`#/studio` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`GET /api/environments` `200 OK`), `0` horizontal overflow, invalid name `../bad` blocked inline.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE2-02: Plain-Language Environment Validation
- Implemented:
  - **`config_store.py`, `main.py`**: Added read-only `validate_environment_readiness()` + `_bfs_reachable()` and `GET /api/environments/validate` checking robot start, charging station, active collection points, and BFS reachability excluding blocked edges without modifying configuration.
  - **`client.js`, `studioHelpers.js`, `EnvironmentStudio.jsx`, `style.css`**: Added `validateActiveEnvironment()`, `formatEnvironmentValidation()`, and the `Environment check` panel with `Validate environment` button in `#/studio`.
  - **`test_phase2_02_validation.py`, `studioHelpers.test.mjs`**: Added isolated backend tests (valid, blocked-bin, blocked-charger, disconnected, and missing placements) and frontend formatting tests.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **95 / 95 PASS** (`12.050 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **36 / 36 PASS** (`387.18 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `828 ms`).
  - Browser (`#/studio` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`GET /api/environments/validate` `200 OK`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE3-01: Reward Specification and Q-Learning Evidence
- Implemented:
  - **`README.md`**: Documented `RewardConfig` values, 4-tuple `v2_6cat_return_safety` state, safety action masking for blocked edges, battery/charging mechanics, terminal conditions, Bellman Q-learning update, and read-only autonomous execution.
  - **`test_phase3_01_q_evidence.py`**: Added 4 isolated tests using synthetic graphs/configs and `tempfile.TemporaryDirectory()` proving Q-value updates, blocked-action exclusion, one-time terminal rewards/penalties, and Q-table/checkpoint immutability during autonomous missions.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **99 / 99 PASS** (`11.494 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **36 / 36 PASS** (`316.90 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `894 ms`).
  - Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`24/24`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE3-02: Controlled Fixed-Seed Evaluation & Charging/Obstacle Behaviour Evidence
- Implemented:
  - **`test_phase3_02_eval_evidence.py`**: Added 3 isolated tests using `deepcopy`/`tempfile.TemporaryDirectory()` verifying Layout B fixed-seed `EvaluationEngine` reproducibility (`1cfe`), blocked-edge exclusion under forced stochastic diversion, and charging/battery-depletion mechanics while asserting protected file SHA-256 invariance.
  - **`README.md`**: Documented the `100`-episode paired-seed (`10000..10099`) `1cfe` vs. rule-based baseline metrics (`83.00%` vs `100.00%` completion; `13.00%` vs `0.00%` depletion) and honest limitations.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest backend.tests.test_phase3_02_eval_evidence -v` — **3 / 3 PASS** (`8.172 s`).
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **102 / 102 PASS** (`24.453 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **36 / 36 PASS** (`343.72 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `749 ms`).
  - Browser (`#/lab` & `#/autonomous` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`49/49`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE4-01: V4 Safety Intervention Telemetry & Explainability (D-07)
- Implemented:
  - **`autonomous_controller.py`**: Exposed `raw_selected_action` and `intervention_reason` (`None`, `'return_safety_guard'`, `'loop_breaker'`, or `'return_safety_guard+loop_breaker'`) in `last_decision` without altering V4 selection logic.
  - **`autonomousHelpers.js`, `AutonomousDashboard.jsx`, `style.css`**: Added `formatInterventionReason`, grounded `getDecisionExplanation(decision, telemetry)` in actual action/battery state, and displayed proposed vs. applied action + reason in AI Decision Inspector when `safety_intervened === true`.
  - **`test_phase4_01_explainability.py`, `autonomousDashboard.test.mjs`**: Added backend and frontend unit tests covering `none`, `return_safety_guard`, and `loop_breaker` telemetry and explanations.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **105 / 105 PASS** (`16.777 s`).
  - `node --test frontend/tests/autonomousDashboard.test.mjs frontend/tests/labHelpers.test.mjs frontend/tests/mapViewport.test.mjs frontend/tests/studioHelpers.test.mjs` — **37 / 37 PASS** (`334.52 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `725 ms`).
  - Browser (`#/autonomous` & `#/lab` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`50/50`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE5-01: Unified Sidebar, Home Overview & Lab Advanced Disclosure (D-06, partial D-04)
- Implemented:
  - **`main.jsx`, `style.css`, `ResultsPlaceholder.jsx`**: Added persistent 5-destination desktop sidebar and responsive mobile drawer (`Home`, `Environment`, `Train Agent`, `Simulation`, `Results` placeholder).
  - **`HomeOverview.jsx`, `homeHelpers.js`**: Added `#/home` overview with Campus Environment mini-map, validation status, plain-language agent readiness (`Ready`, `Needs retraining`, `Training`, `Not trained`), real backend activity, and single Next Step CTA.
  - **`TrainingEvalLab.jsx`**: Collapsed 8 advanced hyperparameters under **Advanced Settings** (`aria-expanded`) and prioritized `ENVIRONMENT SNAPSHOT` over `COMPATIBILITY ID`.
  - **`homeHelpers.test.mjs`**: Added unit tests for route parsing, readiness derivation, and environment summary counts.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **105 / 105 PASS** (`15.635 s`).
  - `node --test frontend/tests/*.test.mjs` — **40 / 40 PASS** (`468.25 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `691 ms`).
  - Browser (`#/home`, `#/studio`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`): `0` console errors, `0` failed requests, `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE5-02: Results Dashboard & Read-Only Training-History Endpoint (D-04)
- Implemented:
  - **`main.py`, `client.js`**: Added read-only `GET /api/rl/policies/{policy_id}/training-history` with path-confinement/schema validation and `fetchPolicyTrainingHistory`.
  - **`ResultsDashboard.jsx`, `resultsHelpers.js`, `main.jsx`, `style.css`**: Replaced `ResultsPlaceholder.jsx` on `#/results` with **Training** SVG charts (units, axis labels, explanations), **Missions** summary table, and **Compare Runs** (`env_fingerprint` comparability banner & comparison table).
  - **`test_phase5_02_results_api.py`, `resultsHelpers.test.mjs`**: Added isolated backend and frontend unit tests.
- Verification:
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **107 / 107 PASS** (`20.568 s`).
  - `node --test frontend/tests/*.test.mjs` — **43 / 43 PASS** (`459.52 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `658 ms`).
  - Browser (`#/results`, `#/home`, `#/lab`, `#/autonomous` at `1440×900` & `768×900`): `0` console errors, `0` failed requests (`26/26`), `0` horizontal overflow.
- Status: IMPLEMENTED AND SELF-TESTED — AWAITING INDEPENDENT REVIEWER ACCEPTANCE.

### 2026-12-01 — PHASE6-01: Exhibition Hardening & Final Verification
- Implemented:
  - **`README.md`**: Added step-by-step **Exhibition Demo Script** (4-step workflow, `1cfe` demo policy, honest talking points) and updated all 5 destination URLs and frontend test command (`node --test frontend/tests/*.test.mjs`).
  - **Cleanup & Accessibility**: Removed unused `ResultsPlaceholder.jsx` and added `:focus-visible` outlines in `frontend/src/style.css`.
- Verification:
  - `/api/health`: `200 OK` (`{"status":"ok","service":"ecosweep-environment-api"}`).
  - `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` — **107 / 107 PASS** (`16.698 s`).
  - `node --test frontend/tests/*.test.mjs` — **43 / 43 PASS** (`376.41 ms`).
  - `npm --prefix frontend run build` — **PASS** (`vite build`, `1.05 s`).
  - Browser audit (`#/home`, `#/studio`, `#/lab`, `#/autonomous`, `#/results` at `1440×900` & `768×900`): `0` console errors, `0` failed requests, `0` horizontal overflow, `aria-current="page"` & `aria-expanded` verified.
- Status: ACCEPTED BY INDEPENDENT REVIEWER (2026-12-01).
