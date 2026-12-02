# EcoSweep — Campus Waste-Collection Simulation Platform

EcoSweep is a full-stack simulation of one autonomous campus waste-collection robot operating on a pedestrian navigation graph derived from OpenStreetMap data for the KIET campus. It combines an interactive **Environment Studio** (`#/studio`), a **Training & Evaluation Lab** (`#/lab`), **V4 inference-time safety supervision**, and an **Autonomous Mission Dashboard** (`#/autonomous`).

> **Simulation Notice**: EcoSweep is a software simulation, not a physical robot deployment. It does not use live GPS, computer vision, or physical sensors. Collection points and charging infrastructure are simulated placements on a provisional campus graph.

---

## Implemented Capabilities

- **Environment Studio (`#/studio`)**:
  - Interactive SVG campus map built from `backend/data/navigation_graph.json` (`117` nodes, `121` edges, `1` active connected component filtered from a `3`-component `117 / 4 / 4` OSM source graph, and `29` non-traversable building footprints with collision-aware labels).
  - Add/remove collection bins, move the charging station or robot start node, mark pathway segments as `blocked`, `slippery`, or `normal`, and reset to canonical **KIET Campus Layout B** (`bin_1`–`bin_5`, charger & start at `n_158021.91_3185600.08`).
  - Atomic, lock-protected configuration persistence (`backend/environment/config_store.py`) to `backend/data/simulation_sites.json`.
- **Q-Learning & Policy Governance (`backend/reinforcement_learning/`)**:
  - **Environment Fingerprinting**: Deterministic SHA-256 fingerprint (`env_fingerprint.py`) invalidating policies (`STALE`) whenever graph, bin, charger, start, edge, or simulation parameters change.
  - **Training Engine & Job Manager**: Background tabular Q-learning (`v2_6cat_return_safety` 4-tuple state, `epsilon` decay, cooperative cancellation, isolated per-policy checkpoint directories).
  - **Independent Evaluation & Approval Gate**: Greedy (`epsilon = 0.0`) evaluation over independent seeds against a rule-based shortest-path baseline, acceptance-criteria checks (`min_completion_rate = 0.75`, `max_battery_depletion_rate = 0.20`), and explicit manual approval/rejection in `PolicyRegistry`.
  - **V4 Inference-Time Safety Supervision**: `apply_return_safety_guard` (`RETURN_AT_RISK` charger-progress filtering) and a 6-transition rolling 2-node loop-breaker applied at inference time (`epsilon = 0.0`).
  - **Training & Evaluation Lab (`#/lab`)**:
    - Configure and launch Q-learning runs (`POST /api/rl/train`), monitor cumulative vs. rolling progress and cooperative cancellation (`CANCEL_REQUESTED` vs. `CANCELLED`), run independent paired-seed evaluations against the rule-based baseline (`GET /api/rl/policies/{policy_id}/evaluations/latest/report`), inspect stored `training_config` metadata, and manually approve or reject policies.
- **Autonomous Mission Dashboard (`#/autonomous`)**:
  - Backend-verified eligible policy selection, live robot telemetry, interactive `viewBox` zoom/pan map with traversed path and bin status, AI Decision Inspector (encoded state, valid actions, exact Q-values, V4 intervention status, movement outcome), bounded `Run (1..250)` with intermediate transitions and interruptible `Pause`/`Stop`, Post-Mission Summary, and active/terminal session recovery across page refreshes.

---

## Run on Windows (PowerShell)

### Terminal 1 — Backend (FastAPI)

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

Health check: `http://127.0.0.1:8000/api/health` (`{"status":"ok","service":"ecosweep-environment-api"}`). OpenAPI docs: `http://127.0.0.1:8000/docs`.

### Terminal 2 — Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173/#/home` (Home Overview), `http://127.0.0.1:5173/#/studio` (Environment), `http://127.0.0.1:5173/#/lab` (Train Agent), `http://127.0.0.1:5173/#/autonomous` (Simulation), or `http://127.0.0.1:5173/#/results` (Results Dashboard).

---

## Testing & Build Commands

```powershell
# Complete backend test suite
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v

# Frontend unit tests (Node built-in test runner)
node --test frontend/tests/*.test.mjs

# Frontend production build
npm --prefix frontend run build
```

---

## API Routes (`backend/api/main.py`)

### Environment & Configuration
- `GET /api/health`
- `GET /api/graph`
- `GET /api/config`
- `PUT /api/config`
- `POST /api/collection-points`
- `DELETE /api/collection-points/{point_id}`
- `PUT /api/charging-station`
- `PUT /api/edge-condition`
- `POST /api/reset`
- `GET /api/environments`
- `POST /api/environments/save-as`
- `POST /api/environments/load`
- `GET /api/environments/validate`

### Manual Simulation (Phase 1B)
- `POST /api/simulation/reset`
- `GET /api/simulation/state`
- `POST /api/simulation/move`
- `POST /api/simulation/collect`
- `POST /api/simulation/charge`
- `GET /api/simulation/events`

### RL Training, Evaluation & Policy Governance
- `POST /api/rl/train`
- `GET /api/rl/train/status`
- `GET /api/rl/train/{job_id}`
- `POST /api/rl/train/{job_id}/cancel`
- `GET /api/rl/policies`
- `POST /api/rl/evaluate`
- `GET /api/rl/evaluate/status`
- `GET /api/rl/evaluate/{evaluation_job_id}`
- `GET /api/rl/policies/{policy_id}/evaluations`
- `GET /api/rl/policies/{policy_id}/evaluations/latest/report`
- `GET /api/rl/policies/{policy_id}/training-history`
- `POST /api/rl/policies/{policy_id}/approve`
- `POST /api/rl/policies/{policy_id}/reject`

### Autonomous Simulation
- `POST /api/simulation/autonomous/start`
- `POST /api/simulation/autonomous/{session_id}/step`
- `POST /api/simulation/autonomous/{session_id}/run`
- `POST /api/simulation/autonomous/{session_id}/pause`
- `POST /api/simulation/autonomous/{session_id}/resume`
- `POST /api/simulation/autonomous/{session_id}/stop`
- `POST /api/simulation/autonomous/{session_id}/reset`
- `GET /api/simulation/autonomous/active`
- `GET /api/simulation/autonomous/{session_id}`

---

## Known Limitations
- **Single-process locking**: `config_store.py`, `PolicyRegistry`, `TrainingJobManager`, `EvaluationJobManager`, and `AutonomousSimulationManager` use in-process `threading.Lock`/`RLock` and are designed for single-process `uvicorn` (`--workers 1`), not multi-worker OS processes.
- **In-memory job & session state**: Active training/evaluation job trackers and autonomous simulation sessions reside in memory and are cleared if the FastAPI process restarts.
- **Map provenance**: Campus pathways and building footprints are derived from OpenStreetMap (© OpenStreetMap contributors, ODbL: https://www.openstreetmap.org/copyright) and remain provisional pending field verification.

---

## Reward Specification & Q-Learning Guide

EcoSweep trains a tabular Q-learning agent (`v2_6cat_return_safety`) on `CampusEnvironment`. This section documents the exact implemented rules in [reward_calculator.py](backend/reinforcement_learning/reward_calculator.py), [state_encoder.py](backend/reinforcement_learning/state_encoder.py), and [q_learning_agent.py](backend/reinforcement_learning/q_learning_agent.py).

### 1. State Representation (`State`)
Each discrete state is a 4-tuple `(current_node_id, battery_category, remaining_bins_mask, return_feasibility)`:
- **`current_node_id`**: The robot's current graph node ID.
- **`battery_category`**: Six-tier discretization of continuous battery `%`: `VERY_HIGH` (`>= 80%`), `HIGH` (`>= 60%`), `MEDIUM` (`>= 40%`), `LOW` (`>= 20%`), `CRITICAL` (`> 0%`), and `EMPTY` (`<= 0%`).
- **`remaining_bins_mask`**: Bitmask string in sorted bin-ID order (`1` = waste remaining, `0` = collected).
- **`return_feasibility`**: `RETURN_SAFE` when continuous battery covers `1.25 ×` the minimum Dijkstra return cost to the charging station (or when already at the charger), otherwise `RETURN_AT_RISK`.

### 2. Action Space & Blocked-Edge Safety Masking
Valid actions in any non-terminal state are generated by `get_valid_agent_actions`:
- `('MOVE', neighbor_node_id)`: Allowed only for adjacent neighbors where `blocked == False` and `affordable == True`. **Blocked pathways are excluded by safety action masking** (and excluded from stochastic slip diversion); the agent is never allowed to enter a blocked edge, rather than learning avoidance through collisions.
- `('COLLECT',)`: Allowed when positioned at an uncollected active bin (`can_collect == True`).
- `('CHARGE',)`: Allowed when positioned at the charging station with `battery < battery_max` (`can_charge == True`).
- **Terminal states** (`COMPLETED`, `BATTERY_DEPLETED`, `FAILED`): No valid actions (`[]`).

### 3. Battery, Charging & Terminal Conditions
- Default parameters (`config_store.py`): `battery_max = 100.0%`, `initial_battery = 100.0%`, `battery_cost_per_meter = 0.08 %/m`, `slippery_battery_multiplier = 1.25`, `failed_move_battery_cost = 0.5%`, `charge_amount_per_step = 25.0%` (capped at `battery_max`), `max_steps = 250`.
- Episodes end in `COMPLETED` (all active bins collected), `BATTERY_DEPLETED` (battery reaches `0%` before completion), or `FAILED` (`max_steps_reached` or no valid actions).

### 4. Exact Reward Table (`RewardConfig`)
Rewards are computed strictly from actual transition outcomes (`EpisodeRewardTracker` prevents duplicate bin, charger-arrival, or terminal rewards/penalties):

| Event / Outcome | `RewardConfig` Field | Value | Rule |
|---|---|---:|---|
| Collect bin | `collect_bin` | `+20.0` | Awarded once per bin when `collected_amount > 0`. |
| Final bin bonus | `final_bin_bonus` | `+30.0` | Added once when collecting the last remaining bin (`+50.0` total on that step). |
| Move succeeded | `move_success` | `-1.0` | Intended `MOVE` reached target neighbor. |
| Move failed / diverted | `move_failed` | `-3.0` | `MOVE` ended in stochastic `'divert'` or `'stay'`. |
| Low-battery charger arrival | `safe_charger_low_battery` | `+5.0` | Awarded once per charger visit when arriving with `0 < battery < 30%` of `battery_max`. |
| Charge (`CRITICAL`, `0–20%`) | `charge_critical` | `+4.0` | `CHARGE` at charger when pre-charge battery is `CRITICAL`. |
| Charge (`LOW`, `20–40%`) | `charge_low` | `+2.0` | `CHARGE` at charger when pre-charge battery is `LOW`. |
| Charge (`MEDIUM`, `40–60%`) | `charge_medium` | `0.0` | `CHARGE` at charger when pre-charge battery is `MEDIUM`. |
| Charge (`HIGH`, `60–80%`) | `charge_high` | `0.0` | `CHARGE` at charger when pre-charge battery is `HIGH`. |
| Charge (`VERY_HIGH`, `>= 80%`) | `charge_very_high` | `-3.0` | `CHARGE` at charger when pre-charge battery is `VERY_HIGH` (discourages unnecessary top-ups). |
| Battery depleted | `battery_depleted` | `-50.0` | Terminal penalty applied at most once on `BATTERY_DEPLETED`. |
| Max steps / incomplete failure | `max_steps_reached` / `incomplete_task` | `-30.0` | Terminal penalty applied at most once on `FAILED`. |

### 5. Q-Learning Update & Read-Only Autonomous Execution
- **Training (`QLearningAgent.update`)**: Uses the standard tabular Bellman update with `epsilon`-greedy exploration:
  $$Q(s, a) \leftarrow Q(s, a) + \alpha \Bigl(r + \gamma \max_{a' \in \mathcal{A}_{\text{valid}}(s')} Q(s', a') - Q(s, a)\Bigr)$$
  where $\max_{a'} Q(s', a') = 0$ on terminal states (`done == True` or no valid next actions).
- **Autonomous Missions (`AutonomousSimulationManager`)**: Loads the approved policy checkpoint once, executes greedily ($\varepsilon = 0.0$) with V4 inference-time safety supervision, and **never updates or mutates** the Q-table during mission execution.

### 6. Controlled Fixed-Seed Evaluation & Behaviour Evidence (Layout B)
Observed paired-seed evaluation of the approved 8,000-episode demo policy (`pol_20261129_212634_9bf97bdd_1cfe`) vs. the rule-based shortest-path baseline on canonical KIET Campus Layout B (`100` episodes, paired seeds `10000..10099`, `comparison_summary.txt`):

| Metric | Q-Learning (`1cfe`) | Rule-Based Baseline | Delta (`Q - B`) |
|---|---:|---:|---:|
| Completion rate | `83.00%` (`0.8300`) | `100.00%` (`1.0000`) | `-0.1700` |
| Battery depletion rate | `13.00%` (`0.1300`) | `0.00%` (`0.0000`) | `+0.1300` |
| Avg reward | `-15.280` | `16.170` | `-31.450` |
| Avg steps | `111.98` | `91.57` | `+20.41` |
| Avg distance (m) | `1330.12` | `1018.26` | `+311.86` |
| Avg final battery (%) | `48.89%` | `34.56%` | `+14.33` |
| Avg charging actions | `2.43` | `0.81` | `+1.62` |

- **Failure breakdown**: `1cfe` had `13` `battery_depleted` and `4` `max_steps_reached` episodes (`0` failures for baseline).
- **Reproducibility & charging/obstacle verification** (`backend/tests/test_phase3_02_eval_evidence.py`):
  - Repeated `EvaluationEngine` runs on an isolated deep copy of Layout B (`20` episodes, seeds `10000..10019`) and a synthetic obstacle layout (`5` episodes, seeds `20000..20004`) produce identical paired-seed metrics with zero checkpoint mutation.
  - Blocked edges are excluded via safety action masking and never entered even under forced stochastic diversion; `CHARGE` increases battery only at the charging station (`+25.0%/step`, capped at `100.0%`), and `BATTERY_DEPLETED` terminates at `0.0%`.
- **Honest limitations**: `1cfe` passes the current Phase B2 approval gate (`>= 75%` completion, `<= 20%` depletion) but trails the rule-based baseline (`83%` vs `100%`) and the aspirational `REWARD_AND_EVALUATION_SPEC.md` target (`>= 90%` completion, `<= 5%` depletion). Blocked-edge avoidance is enforced by safety action masking rather than learned collision penalties.

---

## Exhibition Demo Script

Follow this 4-step walkthrough during live exhibition demonstrations:

1. **Start Backend & Frontend**:
   - Terminal 1: `.\.venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000` (verify `/api/health` returns `200 OK`).
   - Terminal 2: `cd frontend; npm run dev` and open `http://127.0.0.1:5173/#/home`.
2. **Home (`#/home`)**:
   - Show the active KIET Campus Layout B mini-map (`117` nodes, `5` bins, `0` blocked paths), **Ready** environment status, and **Ready** agent status (`83%` eval completion), then click **Go to Simulation** (or walk through **Environment** first).
3. **Environment (`#/studio`)**:
   - Show the interactive OSM campus map, zoom/pan controls, **Saved presets** (`Save As` / `Load`), and click **Validate environment** to demonstrate read-only BFS reachability checking from robot start to the charging station and all 5 collection bins. (Do not overwrite Layout B if demonstrating the pre-trained `1cfe` model.)
4. **Train Agent (`#/lab`)**:
   - Point out the approved demo policy `pol_20261129_212634_9bf97bdd_1cfe` (`APPROVED`, `8,000` episodes, `83%` completion vs. `100%` rule-based baseline) and show the **Advanced Settings** disclosure (`α=0.1, γ=0.98, ε=1→0.05, seed=42`).
5. **Simulation (`#/autonomous`)**:
   - Select `pol_20261129_212634_9bf97bdd_1cfe`, keep seed `42`, click **Start**, and use **Step** or **Run** to watch the robot collect bins using its frozen Q-table (`ε = 0.0`). Highlight the **AI Decision Inspector** showing exact Q-values, `"What is the robot doing?"` explanation, and **V4 safety supervision** (`raw_selected_action` vs. `selected_action` + `intervention_reason` when triggered).
6. **Results (`#/results`)**:
   - Show the **Training** SVG reward/completion/depletion curves (`8,000` episodes), **Missions** summary table, and **Compare Runs** (`env_fingerprint` comparability guard warning when two runs belong to different campus configurations).

### Honest Talking Points for Visitors
- **Safety masking vs. learned obstacle avoidance**: Blocked pathways are removed from the valid action space (`CampusEnvironment` / `state_encoder.py`) rather than learned through collisions.
- **Read-only mission execution**: Autonomous missions never update the Q-table; learning occurs only during training runs.
- **Known limitations**: Single-process `uvicorn` locking; in-memory active job/session state; `1cfe` achieves `83%` completion (`13%` depletion) vs. `100%` (`0%` depletion) for the shortest-path baseline.
