# Reward Design and Evaluation

## Objective
Reward reliable, efficient completion of the waste-collection mission, not merely a high score. Do not tune numbers by intuition alone.

## Desired learned behaviours
Collect required bins; navigate obstacles and avoid invalid moves; avoid pointless wandering; manage battery; return to charger before depletion; charge when useful; avoid loops; complete mission reliably.

## Reward components to inspect
For every existing component document trigger, exact value, once/repeated application, scaling, and possible reward exploitation:
- successful collection
- mission completion
- useful progress shaping (only if it does not distort the optimal policy)
- movement/distance cost
- invalid move/collision attempt
- battery use, if justified
- battery depletion terminal penalty
- safe return to charger
- charging without encouraging endless charging
- loop penalty only if needed; do not punish legitimate revisits

## Tuning process
1. Inspect current state, action space, reward and termination logic.
2. Publish a plain-language table of exact current reward values.
3. Identify conflicts/exploit paths.
4. Design controlled experiments with fixed seeds and multiple layouts.
5. Change one factor at a time.
6. Compare completion, bins collected, depletion, distance, steps, charging, invalid moves and reward.
7. Keep the simplest reliable reward function.
8. Record evidence for every chosen value.

## Evaluation
Never claim improvement from one lucky episode. Use documented fixed seeds, multiple episodes, same environment snapshot, same episode limits and comparable conditions. Baselines must be defined. Separate training reward from mission performance.

Core metrics: completion rate, average bins collected, battery depletion/failure, distance, steps, charging visits/amount, invalid moves/collisions, safety interventions and reward (supporting metric only).

## Proposed initial targets — validate, do not assume
- All episodes use intended environment and correct model.
- No incompatible model starts silently.
- No unhandled crash in standard workflow.
- Target at least 90% mission completion on agreed standard layouts after adequate training.
- Target at most 5% battery depletion on those layouts.
- No collisions through obstacles; attempted collisions must be measured if modelled.
- Results reproducible within expected stochastic variation.

If targets fail, report actual outcomes and diagnose. Do not manipulate test conditions. Never overwrite a valuable exhibition model without approval.

## Required experiment report
Environment snapshots; training settings/seeds/episodes; evaluation episodes/seeds; before/after metrics; failures; evidence Q-table updated; evidence mission used trained Q-table; limitations; keep/revise/revert recommendation.
