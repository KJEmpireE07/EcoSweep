# Approved Decisions

Only explicitly user-approved decisions belong here. Proposals remain proposals.

## D-001 — Four-step product (approved 2026-12-01)
Build environment → Train agent → Run simulation → View results. Keep the user workflow understandable.

## D-002 — One trained Q-table per environment (approved 2026-12-01)
A custom environment has its own compatible trained model. Meaningful changes must not silently reuse an incompatible Q-table. Preserve old models and results.

## D-003 — Dashboard navigation (approved direction 2026-12-01)
Home, Environment, Train Agent, Simulation, Results. Reuse existing implementation where possible.

## D-004 — Genuine learning (approved direction 2026-12-01)
Q-learning genuinely updates the Q-table; simulation uses that learned Q-table. No hardcoded route disguised as intelligence. Reward and agent quality reviewed with evidence in a dedicated phase.

## D-005 — Visual design (approved direction 2026-12-01)
Professional, restrained, map-centric design. Avoid AI-slop/generic dashboard visuals. Preserve current palette unless justified and approved.

## D-006 — AI agent executes implementation (approved 2026-12-01)
User continues in their coding agent. It maintains persistent project records and chooses optimized implementation details within scope, but cannot add random features or change product direction.

## D-007 — Frozen roadmap (approved direction 2026-12-01)
First perform read-only discovery. User reviews and approves before implementation begins.
