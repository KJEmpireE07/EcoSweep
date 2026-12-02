# User Experience and Dashboard

## Navigation
Persistent desktop sidebar; compact drawer or bottom navigation on small screens:
- Home (house)
- Environment (map)
- Train Agent (brain-circuit)
- Simulation (bot)
- Results (chart)

Each page has a clear title, one-sentence purpose, status and primary action.

## Home hierarchy
1. Welcome: “Campus waste collection, made autonomous.”
2. Environment card: name, mini-map, bin/obstacle count, Edit.
3. Agent readiness: Not trained / Training / Ready / Needs retraining, explained plainly.
4. One “Next step” action.
5. Latest mission summary, if available.
6. Short recent activity list.

## Environment
Large map canvas; secondary tool/properties panel. Tools grouped as Place (Start, Charger, Bin), Map (Select, Obstacle/Blocked Path, Erase), Environment (Save, Save As, Load, Validate, Reset). Selected tool/object is obvious. Show legend and scale. Confirm destructive reset/delete. Only implement undo/redo if reliable.

## Train Agent
Show selected environment and compatibility. Explain: “The agent learns by trying actions and improving its decisions over many practice runs.” Keep primary settings simple; put learning rate, discount factor and exploration settings under Advanced with explanations. Show genuine episode progress and status. On completion offer View Training Results and Go to Simulation.

## Simulation
Map is primary. Status strip: battery, bins collected/total, current action, mission status. Controls: Start, Pause/Resume, Step if supported, Stop/Reset. “What is the robot doing?” explanation must be grounded in actual state and action.

## Results
Clearly separated Training, Missions and Compare Runs sections. Charts have units, labels and explanations. Compare only comparable runs. Include route replay if telemetry supports it.

## Visual direction
Professional campus operations tool: calm, precise, human-designed, map/data first, not sci-fi. Preserve known visual identity unless a redesign is justified: warm ivory #f6f4ee, forest green #1f4d3a, charcoal #1e2728, muted orange #d97724; Manrope, DM Sans, DM Mono.

Avoid neon gradients, glowing borders, glassmorphism everywhere, futuristic stock illustrations, decorative blobs/particles, excessive shadows, oversized headings, generic card grids and inconsistent page styles.

Responsive and accessible: no horizontal overflow; visible keyboard focus; adequate contrast; color not sole status cue; clear loading, empty, success and error states. Review at 1440×900 and 768×900.
