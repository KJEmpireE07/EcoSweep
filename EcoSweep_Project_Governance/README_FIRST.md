# EcoSweep Governance Pack

Read these files in order before doing project work:
1. PRODUCT_VISION.md
2. PRODUCT_REQUIREMENTS.md
3. USER_EXPERIENCE_AND_DASHBOARD.md
4. TECHNICAL_AND_AGENT_DESIGN.md
5. REWARD_AND_EVALUATION_SPEC.md
6. ROADMAP_AND_TASK_REGISTER.md
7. DESIGN_SYSTEM.md
8. AGENT_WORK_PROTOCOL.md
9. DECISIONS.md

Then inspect the real repository, existing AGENT.md, source, tests and data. This pack defines intended direction; it does not prove what is currently implemented.

## Non-negotiable
- First task is read-only repository discovery. Do not code until the user approves a scoped task.
- Do not silently change product direction, roadmap, reward design, algorithm, navigation or acceptance criteria.
- Do not delete/reset/retrain/overwrite environments, Q-tables, checkpoints, policies, logs or results without explicit approval.
- Work one approved task at a time. Test, document and report before proposing the next.
- The coding agent may choose the best technical implementation within the approved scope.
- Never fake learning, metrics, routes, obstacle avoidance or success.
- Keep technical complexity out of the primary user workflow.

## Historical audit context — verify again
An earlier audit of an uploaded ZIP found React/Vite + FastAPI, Studio/Lab/Autonomous screens, Q-learning, evaluation and telemetry. The saved ZIP environment contained a blocked edge and a training record in progress. Backend tests were 83/84 on that saved environment; 84/84 on a disposable copy reset to defaults. Frontend tests were 26/26. A fresh build could not be verified because Vite was unavailable in that audit environment. No browser interaction audit was performed. These are historical observations, not current facts.

## User-approved direction (2026-12-01)
- Four-step product: Build environment → Train agent → Run simulation → View results.
- One trained Q-table per meaningful environment configuration. Environment changes must not silently reuse an incompatible model.
- Five main dashboard destinations: Home, Environment, Train Agent, Simulation, Results.
- Genuine Q-learning; simulation uses the trained Q-table, not a hardcoded route.
- Professional, restrained, map-centric visual design; avoid generic AI dashboard aesthetics.
- AI coding agent executes implementation and maintains persistent project records.
