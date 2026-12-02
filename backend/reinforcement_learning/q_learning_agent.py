"""Phase 2.1 — Tabular Q-Learning Agent Core for EcoSweep."""
from __future__ import annotations

import random
from typing import Sequence

from backend.reinforcement_learning.state_encoder import Action, State


class QLearningAgent:
    """Tabular Q-learning agent with action masking and seeded tie-breaking."""

    def __init__(
        self,
        alpha: float = 0.1,
        gamma: float = 0.9,
        epsilon: float = 1.0,
        min_epsilon: float = 0.05,
        seed: int | None = 42,
    ) -> None:
        if not (0.0 < alpha <= 1.0):
            raise ValueError('alpha must be in (0.0, 1.0].')
        if not (0.0 <= gamma <= 1.0):
            raise ValueError('gamma must be in [0.0, 1.0].')
        if not (0.0 <= min_epsilon <= 1.0):
            raise ValueError('min_epsilon must be in [0.0, 1.0].')
        if not (0.0 <= epsilon <= 1.0):
            raise ValueError('epsilon must be in [0.0, 1.0].')

        self.alpha = float(alpha)
        self.gamma = float(gamma)
        self.epsilon = float(epsilon)
        self.min_epsilon = float(min_epsilon)
        self.seed = seed
        self._rng = random.Random(seed)
        self.Q_table: dict[tuple[State, Action], float] = {}

    def get_q(self, state: State, action: Action) -> float:
        """Return Q(state, action), defaulting to 0.0 for unseen pairs."""
        return self.Q_table.get((state, action), 0.0)

    def select_action(
        self,
        state: State,
        valid_actions: Sequence[Action],
    ) -> Action | None:
        """Select a valid action using epsilon-greedy policy with seeded tie-breaking."""
        if not valid_actions:
            return None

        actions = list(valid_actions)
        if self._rng.random() < self.epsilon:
            return self._rng.choice(actions)

        q_values = [self.get_q(state, a) for a in actions]
        max_q = max(q_values)
        best_actions = [a for a, q in zip(actions, q_values) if q == max_q]
        return self._rng.choice(best_actions)

    def select_greedy_safe_action(
        self,
        state: State,
        valid_actions: Sequence[Action],
        avoid_actions: set[Action] | None = None,
    ) -> Action | None:
        """Select highest-Q valid action, avoiding loop actions if a valid alternative exists."""
        if not valid_actions:
            return None

        actions = list(valid_actions)
        if avoid_actions:
            filtered = [a for a in actions if a not in avoid_actions]
            if filtered:
                q_all = [self.get_q(state, a) for a in actions]
                max_all = max(q_all)
                best_all = [a for a, q in zip(actions, q_all) if q == max_all]
                # Only intervene when every top-Q action is in avoid_actions.
                if all(a in avoid_actions for a in best_all):
                    actions = filtered

        q_values = [self.get_q(state, a) for a in actions]
        max_q = max(q_values)
        best_actions = [a for a, q in zip(actions, q_values) if q == max_q]
        return self._rng.choice(best_actions)

    def update(
        self,
        state: State,
        action: Action,
        reward: float,
        next_state: State,
        next_valid_actions: Sequence[Action],
        done: bool = False,
    ) -> float:
        """Apply the Bellman Q-learning update without bootstrapping on terminal states."""
        current_q = self.get_q(state, action)
        if done or not next_valid_actions:
            max_future_q = 0.0
        else:
            max_future_q = max(self.get_q(next_state, a) for a in next_valid_actions)

        target = float(reward) + self.gamma * max_future_q
        new_q = current_q + self.alpha * (target - current_q)
        self.Q_table[(state, action)] = new_q
        return new_q
