# Technical and Agent Design

This is a target contract, not a claim about current code. Inspect the repository and propose a migration plan before changing architecture.

## Q-learning loop
Observe state → determine available actions → choose action (exploration during training) → apply action → receive reward and next state → update Q-value → repeat until terminal → persist Q-table and run metadata.

Canonical update:
`Q(s,a) ← Q(s,a) + α [r + γ max_a' Q(s',a') − Q(s,a)]`

If existing implementation uses a justified variant, document it. Do not change algorithm without approval.

## One authoritative environment model
The editor, validator, training, simulation, map rendering and results must refer to the same environment snapshot. Conceptual fields: stable ID/name, version or immutable snapshot, topology/grid, start, charger and charging behaviour, bin positions/quantities/status, obstacles/blocked edges/terrain costs, validation and timestamps. Reuse sound existing structures; inspect migrations first.

## Training record
Record run/model ID, exact environment snapshot, compatibility identifier, Q-table/checkpoint integrity, algorithm version, hyperparameters, seed, episode count, status, metrics and timestamps, cancellation/error details. Display friendly names in UI; keep hashes internal.

## Compatibility
A model belongs to its training environment snapshot. Meaningful changes to bins, start, charger, obstacles, topology or movement costs make it incompatible by default. Never silently run it. Preserve historical runs. Cosmetic changes may preserve compatibility only if proven irrelevant and tested.

## Training vs mission
Training may explore. Deployment/mission normally uses the learned greedy policy or explicitly documented deployment policy. Do not update Q-table during a normal demonstration mission unless online learning is explicitly started. No hidden route scripts. If safety logic changes an action, record proposed action, applied action and reason.

## Obstacles
Document whether obstacle means blocked cell, blocked edge or terrain cost; how attempted invalid moves behave; what the agent can observe; and whether state representation supports learning avoidance. Do not claim learned avoidance if unsafe actions are simply removed from action space; describe constrained navigation honestly.

## Battery and charging
Define/test movement cost, charging amount/rate, whether charging consumes a step, return feasibility, depletion termination and whether state contains enough information to learn charging. User-visible explanations must match mechanics.

## Persistence and recovery
Persist completed training and missions. Recover or clearly mark interrupted jobs after restart. Never mark interrupted runs complete or auto-promote them. Preserve historical data. Use atomic writes/transactions where appropriate. Handle corrupt/missing checkpoints with actionable messages.

## Architecture
Prefer clear responsibilities: environment/validation; Q-learning/training; model persistence/compatibility; simulation; telemetry/results; API; frontend. Avoid abstractions for their own sake. AI agent chooses implementation details within approved scope and explains trade-offs.
