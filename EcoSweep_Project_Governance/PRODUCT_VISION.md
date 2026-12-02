# Product Vision

EcoSweep is a visual simulator where a user designs a campus waste-collection environment, trains a Q-learning agent in that environment, watches the trained agent complete a collection mission, and understands its performance through clear results.

## Four-step promise
1. Build environment: place start, charger, waste bins and obstacles.
2. Train agent: train Q-learning in that exact environment.
3. Run simulation: execute the learned policy in the same environment.
4. View results: inspect training quality and mission performance separately.

## Success means
- Users can create a valid custom environment.
- The agent trains against that exact environment.
- Q-table values genuinely update through Q-learning.
- Mission execution uses the trained Q-table.
- Obstacles, battery, collection and charging have real consequences.
- Results reflect recorded events and measured metrics.
- The UI is understandable to an exhibition visitor.
- Repeated runs do not corrupt state or historical data.

## Principles
Understandable first; real learning; same environment; evidence over claims; recoverable workflows; small coherent scope; user-controlled training and missions; no feature drift.

## Out of scope unless explicitly approved
Physical robot/hardware, GPS, live sensors, computer vision, LLM chatbot, multi-robot fleet, cloud accounts, social features, leaderboards, arbitrary gamification, hardcoded routes disguised as learning.
