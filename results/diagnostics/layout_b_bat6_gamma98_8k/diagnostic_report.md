# Layout B Six-Category Q-Learning Policy Diagnostic Report

**Checkpoint**: `backend/models/layout_b_bat6_gamma98_8k/q_table_final.json` (8,000 episodes, `alpha=0.1`, `gamma=0.98`, `epsilon=0.05`)  
**Evaluation Dataset**: `results/evaluation/layout_b_bat6_gamma98_8k/evaluation_results.json` (100 paired seeds `10000`–`10099`)  
**Overall Result**: Q-learning `66/100` (`66.0%`) vs. Rule-based baseline `100/100` (`100.0%`); all `34` Q-learning failures are `BATTERY_DEPLETED`.

---

## 1. Failed Episode Analysis (34 Episodes)

- **Failed seeds**: `10001, 10002, 10005, 10008, 10012, 10015, 10016, 10017, 10023, 10024, 10027, 10029, 10032, 10033, 10034, 10038, 10039, 10041, 10042, 10052, 10057, 10058, 10059, 10061, 10065, 10068, 10071, 10072, 10074, 10087, 10090, 10094, 10095, 10096`
- **Bins collected before failure**: `3` bins (`21` episodes), `4` bins (`11` episodes), `2` bins (`1` episode), `1` bin (`1` episode); average `3.235 / 5`.
- **Steps & distance before failure**: avg `113.21` steps, avg `1,331.92 m`.
- **Battery at last decision**: avg `1.23%` (in `CRITICAL`).
- **Charging actions before failure**: `0` charges in **28 / 34 (82.4%)** episodes; `2` charges in `1` episode; `3` charges in `5` episodes; avg `0.50` charges.
- **Distance after last charger visit**: avg `1,091.94 m` (near the `~1,250 m` theoretical single-charge range at `0.08 %/m`).
- **Direction at depletion**: `16` moving toward charger, `18` moving away or staying (`1` episode encountered an unseen state).

## 2. Successful Episode Analysis (66 Episodes)

- **All 5 bins collected**: `66 / 66` (`100%` of successful episodes; `CampusEnvironment` terminates immediately on collecting the 5th bin, so `0/10` sampled episodes ended at the charger).
- **Averages (66 successful Q-learning episodes vs. baseline on same 66 seeds)**:
  - Steps: `114.8` vs. `94.02` (`+20.78`)
  - Distance: `1,485.5 m` vs. `1,043.35 m` (`+442.15 m`)
  - Charging actions: `2.97` vs. `0.91` (`+2.06`)
  - Final battery: `49.52%`
- **Bin collection order**: In all 10 sampled successful seeds (`10000, 10003, 10004, 10006, 10007, 10009, 10010, 10011, 10013, 10014`), the agent followed the exact same order: `['bin_2', 'bin_5', 'bin_3', 'bin_1', 'bin_4']` (C Block → F Block → Amul → Admin → Auditorium).

## 3. Charging Policy & Oscillation Diagnosis

- **Leaving the charger without charging**: Across `76` non-terminal states at the charging station (`n_158021.91_3185600.08`) in `q_table_final.json`, **`43` (`56.6%`)** have `max(Q(MOVE)) > Q(CHARGE)`, including `LOW`, `MEDIUM`, and `CRITICAL` states (e.g. `('n_158021.91_3185600.08', 'LOW', '10011'): CHARGE=-5.85 < MOVE=1.29`; `('n_158021.91_3185600.08', 'CRITICAL', '01011'): CHARGE=-2.40 < MOVE=-0.48`).
- **2-node oscillation loops under `CRITICAL` battery**: In `CRITICAL` states (`1,814` states), greedy actions are `MOVE` (`1,768`), `COLLECT` (`33`), `CHARGE` (`13`). When `Q` values on adjacent `CRITICAL` nodes point to each other, the greedy policy enters an infinite 2-node ping-pong loop until battery hits `0%`:
  - **Seed `10001`**: passed charger at step 2 with `0` charges, collected `['bin_2', 'bin_5', 'bin_4']`, then oscillated between `n_158110.54_3185529.36` and `n_158093.61_3185513.75` from step 75–81 (`13.95%` → `1.06%`) before depleting at step 82 (`0.45%`, `139.87 m` from charger).
  - **Seed `10002`**: `0` charges, collected `['bin_2', 'bin_5', 'bin_4']`, oscillated between `n_158105.51_3185509.23` and `n_158111.92_3185510.92` from step 112–119 (`5.37%` → `1.66%`) before depleting at step 121 (`0.02%`, `147.51 m` from charger).

## 4. Route Efficiency

- Even in successful episodes, Q-learning travels `+442.15 m` farther than the baseline (`1,485.5 m` vs. `1,043.35 m`), revisits `23`–`31` nodes per episode (in the 10 sampled successful seeds), and performs `2.97` charging actions vs. `0.91` for the baseline.
- Example: Seed `10003` took `2,401.28 m` / `174` steps / `6` charges vs. baseline `1,120.82 m` / `91` steps / `1` charge.

## 5. State-Space Coverage

- **Unique states in Q-table**: `7,124` (`14,652` state-action entries; `training_history.json` records `q_table_size` rather than unique state count).
- **By battery category (unique states / entries)**:
  - `VERY_HIGH`: `775` / `1,587`
  - `HIGH`: `1,269` / `2,594`
  - `MEDIUM`: `1,541` / `3,177`
  - `LOW`: `1,725` / `3,558`
  - `CRITICAL`: `1,814` / `3,736`
- **By remaining bins**: `5` bins (`519`), `4` bins (`1,741`), `3` bins (`2,233`), `2` bins (`1,575`), `1` bin (`1,056`).
- Only `1` of the `34` failed episodes encountered an unseen state (`0.0` Q-values), confirming the issue is **not** primarily missing state coverage, but poorly converged Q-values in visited `LOW`/`CRITICAL` and charger states.

## 6. Top Three Confirmed Causes & Ranked Recommendations

### Confirmed Causes
1. **Failure to charge before long multi-bin excursions (28/34 failures had 0 charges)** and leaving the charger without charging (`43/76` non-terminal charger states prefer `MOVE` over `CHARGE`).
2. **2-node oscillation loops in `CRITICAL` battery states**, draining remaining battery (`13.95%` → `0%`) instead of routing to the charger.
3. **Suboptimal routing and excessive backtracking** (`+442.15 m` extra distance and `23`–`31` revisited nodes even in successful episodes), increasing battery demand and triggering extra charging trips (`2.97` vs. `0.91`).

### Primary Diagnosis
The failure is a **combination of charging policy defects and suboptimal route selection** (primarily charging decisions + cyclic greedy `MOVE` Q-values), **not** state-space coverage (only 1/34 failed episodes hit an unseen state, and `7,124` states / `14,652` entries were learned).

### Ranked Recommendations (Expected Impact)
1. **High Impact — Potential-based / distance-aware reward shaping or charger-return incentive at `LOW`/`CRITICAL` battery**: Currently `RewardConfig` gives `0.0` for `necessary_charge` and `+5.0` only once per charger visit when `< 30%`, while `MOVE` costs `-1.0` per step. That makes charging look locally unrewarding compared to chasing a `+20.0` bin, and creates flat/cyclic `Q` landscapes in `CRITICAL` states.
2. **High Impact — Extended training / slower epsilon decay with optimistic or cycle-penalizing exploration**: `8,000` episodes with `7,124` states yields ~`2` visits per state-action on average (`14,652` entries); increasing episodes (e.g., `20,000`–`30,000`) or using a decayed learning rate `alpha` stabilizes Bellman backups so `CRITICAL` loops and charger `MOVE > CHARGE` artifacts are overwritten.
3. **Medium Impact — Include `charging_needed` or distance-to-charger feature / action-masking**: Coarse 20%-wide `LOW` (`20–39%`) and `CRITICAL` (`1–19%`) buckets alias states that are 30 m from the charger with states 150 m from the charger under the same `(node, category, mask)` key.
