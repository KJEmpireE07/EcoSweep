# Experiment 3A V1 — Failure Diagnosis Report

**Checkpoint**: `backend/models/layout_b_bat6_charge_reward_v1/q_table_final.json` (`8,000` episodes, `alpha=0.1`, `gamma=0.98`, `epsilon=0.05`)  
**Evaluation Dataset**: `results/evaluation/layout_b_bat6_charge_reward_v1/evaluation_results.json` (`100` paired seeds `10000`–`10099`)  
**Overall Result**: `74/100` (`74.0%`) completed, `22` `battery_depleted`, `4` `max_steps_reached` (baseline: `100/100`).

---

## A. All 22 Battery-Depletion Episodes

| Seed | Bins | Steps | Dist (m) | Charges | Final Batt | Last Chg Step | Dist After Chg (m) | Final Node | d_to_chg (m) | Motion | Charger Skips |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---:|
| 10002 | 3/5 | 124 | 1,115.79 | 0 | 0.00% | 0 | 1,115.79 | `n_158110.54_3185529.36` | 116.85 | oscillating | 0 |
| 10012 | 3/5 | 99 | 1,187.72 | 0 | 0.48% | 0 | 1,187.72 | `n_158110.54_3185529.36` | 116.85 | oscillating | 0 |
| 10016 | 3/5 | 166 | 1,153.04 | 0 | 0.25% | 0 | 1,153.04 | `n_158049.39_3185507.83` | 144.34 | oscillating | 0 |
| 10020 | 3/5 | 97 | 1,189.86 | 0 | 0.31% | 0 | 1,189.86 | `n_158093.61_3185513.75` | 139.87 | oscillating | 0 |
| 10032 | 3/5 | 132 | 1,177.85 | 0 | 0.27% | 0 | 1,177.85 | `n_158105.51_3185509.23` | 153.73 | oscillating | 0 |
| 10033 | 3/5 | 136 | 1,163.99 | 0 | 0.38% | 11 | 974.17 | `n_158048.39_3185600.26` | 47.46 | oscillating | 0 |
| 10041 | 3/5 | 177 | 1,726.22 | 2 | 0.00% | 94 | 478.28 | `n_158109.55_3185567.92` | 106.59 | oscillating | 9 |
| 10058 | 4/5 | 169 | 1,171.05 | 0 | 0.00% | 0 | 1,171.05 | `n_158052.73_3185592.33` | 43.11 | oscillating | 0 |
| 10059 | 3/5 | 164 | 1,131.07 | 0 | 0.02% | 0 | 1,131.07 | `n_158086.66_3185559.40` | 80.01 | moving_toward_bin | 0 |
| 10060 | 3/5 | 114 | 1,184.87 | 0 | 0.00% | 0 | 1,184.87 | `n_158089.04_3185550.46` | 86.73 | oscillating | 0 |
| 10061 | 3/5 | 99 | 1,189.50 | 0 | 0.00% | 0 | 1,189.50 | `n_158110.54_3185529.36` | 116.85 | returning_to_charger | 0 |
| 10068 | 3/5 | 111 | 1,168.74 | 0 | 0.00% | 11 | 988.46 | `n_158067.47_3185568.95` | 56.26 | returning_to_charger | 0 |
| 10069 | 4/5 | 101 | 1,174.36 | 0 | 0.55% | 44 | 611.91 | `n_157942.06_3185682.96` | 115.10 | returning_to_charger | 1 |
| 10070 | 4/5 | 118 | 1,147.71 | 0 | 0.18% | 16 | 1,014.17 | `n_158057.66_3185586.55` | 50.71 | oscillating | 0 |
| 10076 | 3/5 | 90 | 1,171.14 | 0 | 0.81% | 23 | 843.51 | `n_157784.51_3185773.93` | 336.50 | oscillating | 1 |
| 10077 | 2/5 | 79 | 1,181.87 | 0 | 0.45% | 0 | 1,181.87 | `n_157836.69_3185721.56` | 262.47 | returning_to_charger | 0 |
| 10080 | 3/5 | 184 | 2,071.78 | 3 | 0.26% | 107 | 471.08 | `n_158102.40_3185569.33` | 99.30 | oscillating | 15 |
| 10083 | 3/5 | 89 | 1,144.25 | 0 | 1.46% | 25 | 827.58 | `n_157811.33_3185748.57` | 299.52 | oscillating | 1 |
| 10087 | 3/5 | 154 | 1,165.63 | 0 | 0.25% | 0 | 1,165.63 | `n_158102.40_3185569.33` | 99.30 | oscillating | 0 |
| 10088 | 3/5 | 156 | 1,424.52 | 1 | 0.75% | 19 | 1,115.63 | `n_158047.45_3185559.97` | 64.19 | moving_toward_bin | 0 |
| 10089 | 3/5 | 147 | 1,168.47 | 0 | 0.02% | 0 | 1,168.47 | `n_158087.49_3185549.00` | 84.60 | oscillating | 0 |
| 10096 | 3/5 | 122 | 1,153.50 | 0 | 0.72% | 0 | 1,153.50 | `n_158110.54_3185529.36` | 116.85 | oscillating | 0 |

- **Patterns**: `19/22` (`86.4%`) had `0` charges; `16/22` (`72.7%`) ended in local oscillation loops; `18/22` stopped at `3/5` bins; `5/22` skipped the charger at least once.

---

## B. All 4 Maximum-Step Episodes

| Seed | Bins | Order | Steps | Dist (m) | Final Batt | Charges | Max Node Visits | Revisited Nodes | Repeated Edges | End State |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 10004 | 3/5 | `['bin_2', 'bin_3', 'bin_1']` | 250 | 3,350.49 | 43.46% | 9 | 74 | 22 | 22 | `d_chg=5.27m`, `d_bin=138.36m` |
| 10018 | 4/5 | `['bin_2', 'bin_5', 'bin_3', 'bin_1']` | 250 | 3,632.03 | 46.44% | 10 | 73 | 25 | 26 | `d_chg=134.73m`, `d_bin=42.12m` |
| 10037 | 3/5 | `['bin_2', 'bin_3', 'bin_1']` | 250 | 3,157.72 | 37.38% | 8 | 61 | 24 | 16 | `d_chg=0m`, `d_bin=143.62m` |
| 10084 | 3/5 | `['bin_2', 'bin_3', 'bin_1']` | 250 | 3,391.75 | 42.16% | 9 | 71 | 23 | 19 | `d_chg=5.27m`, `d_bin=138.36m` |

- **Root cause**: All 4 are **genuine route/charging-loop inefficiency**, not slow forward progress. In `10004` and `10084`, the agent repeatedly bounced between the charger (`n_158021.91_3185600.08`) and neighbor `n_158008.19_3185587.02` at `LOW` battery until hitting `CRITICAL`, charged once (`+4.0`), and repeated (`71–74` visits to the same node, `3,157–3,632 m` travelled).

---

## C. Charging Decisions (V1 vs. V0)

- **Q-table charger states**: `39 / 86` (`45.3%`) non-terminal charger states prefer `MOVE` over `CHARGE` (`VERY_HIGH: 15`, `HIGH: 10`, `MEDIUM: 7`, `LOW: 7`, **`CRITICAL: 0`**) — improved from V0's `43 / 76` (`56.6%`, including `2` `CRITICAL` states).
- **Replayed episodes (36 episodes: 26 failed + 10 sampled successful)**: `353` charger visits, `276` skips while `< 80%` battery; charges by pre-charge category: `CRITICAL: 53`, `MEDIUM: 11`, `HIGH: 3` (`LOW: 0`).
- **CRITICAL states in Q-table**: `1,920` states; greedy actions: `MOVE: 1,867`, `COLLECT: 36`, `CHARGE: 17`.

---

## D. Route Efficiency & Concrete Examples

- **26 failed seeds**: avg Q-learning distance `1,572.88 m` vs. baseline `973.95 m` (`+598.93 m`).
- **10 sampled successful seeds**: avg Q-learning distance `1,269.91 m` vs. baseline `988.56 m` (`+281.35 m`); dominant bin order `('bin_2', 'bin_5', 'bin_3', 'bin_1', 'bin_4')` (`8/10`).
- **Example 1 (`10002`, depletion oscillation)**: collected `['bin_2', 'bin_5', 'bin_4']`, then oscillated between `n_158110.54_3185529.36` and `n_158093.61_3185513.75` (`steps 117–122`, `14.1% -> 4.9%`), depleted at `1,115.79 m` (baseline `925.66 m`).
- **Example 2 (`10059`, non-oscillation depletion)**: collected `['bin_2', 'bin_5', 'bin_4']`, drifted near `n_158086.66_3185559.40` (`steps 157–164`, `4.1% -> 0.02%`), depleted at `1,131.07 m` (baseline `756.85 m`).
- **Example 3 (`10084`, max-steps charger-neighbor loop)**: bounced `n_158008.19_3185587.02 <-> n_158021.91_3185600.08` (`steps 243–248`, `25.7% -> 19.1%`), charged at `step 249` (`17.6% CRITICAL`), moved away at `step 250`, `3,391.75 m` total.

---

## E. State Representation Analysis

- **Confirmed aliasing**: Identical `(position, CRITICAL, pending_bins)` states have different return feasibility. In `seed=10002` (`steps 120–124`), `n_158093.61_3185513.75` requires `11.19%` battery to reach the charger (`139.87 m * 0.08 %/m`), which is feasible at `19.9%` (`CRITICAL` upper bound) but impossible at `8.62%` or `4.94%` (`CRITICAL` actual).
- **Conclusion**: The remaining `26` failures are driven by **a combination of cyclic/suboptimal routing, charger-neighbor `LOW`-battery oscillation (`max_steps`), and `CRITICAL`/`LOW` state aliasing (missing return-feasibility / charger-cost signal)**.

## V2 Recommendations
1. **Add a compact return-feasibility / battery-margin flag** (e.g., `can_return_safely` or quantized battery-to-charger-cost margin) to eliminate `LOW`/`CRITICAL` state aliasing.
2. **Penalize immediate node backtracking / oscillation or extend training with `alpha` decay** so cyclic `MOVE` Q-values in `CRITICAL` and charger-adjacent `LOW` states converge cleanly.
3. **Slightly reduce or remove repeated `MOVE -> charger` `+5.0` farmability** (or require battery gain / non-immediate-return) if `LOW`-battery charger-bounce loops persist.
