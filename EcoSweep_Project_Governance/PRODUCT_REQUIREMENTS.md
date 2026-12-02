# Product Requirements

## Main navigation
1. Home
2. Environment
3. Train Agent
4. Simulation
5. Results

Reuse existing screens/components where sensible. Do not rewrite the frontend solely to rename routes.

## Home
Show current environment and map preview, validation/readiness, whether a compatible trained agent exists, latest training and mission summaries, and exactly one clear next action. Do not lead with raw hashes, internal IDs or backend states. Never fabricate metrics.

## Environment
User can create/edit/save/load environments; place/move/remove bins; place/move charger and start; add/remove obstacles or blocked paths; validate and reset with confirmation. Validation explains missing/invalid placements, obstacles overlapping objects, unreachable locations, disconnected map and other unusable configurations in plain language. Do not silently alter meaningful user choices.

## Train Agent
Select environment; explain learning simply; choose a small set of meaningful settings with advanced options collapsed; start training; see real progress; cancel only if supported safely; see completion/failure/cancellation; inspect training history. Training must use an exact environment snapshot. Save Q-table, environment identity, settings and metrics. Failed/cancelled training is not a successful model. Never silently reuse a model from another environment.

## Simulation
Select a compatible trained model; start/pause/resume/step/stop where supported; visualize robot, path, bins, charger and obstacles; show battery, collection progress and current action; explain last action only from actual state. Mission must use the trained Q-table. Safety constraints may prevent impossible actions but must be visible and measured. Map and simulation must use the same environment snapshot.

## Results
Separate Training Results from Mission Results.

Training: reward curve with clear raw/rolling-average label, completion rate, collection performance, battery failures, training duration/settings.

Mission: success/failure, bins/waste collected, distance, steps, battery consumed/final battery, charging visits/amount if tracked, obstacle collisions/blocked attempts if tracked, safety interventions if applicable, duration if tracked.

Show unavailable metrics as “Not recorded” or omit them. Never invent. Do not treat high training reward as proof of mission success. Preserve historical runs.

## Workflow rules
Meaningful changes to bins, start, charger, obstacles, topology or movement costs make old training incompatible by default. Explain why retraining is needed. Keep old runs for history. Do not auto-start training or missions.
