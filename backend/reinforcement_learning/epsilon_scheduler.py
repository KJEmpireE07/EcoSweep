"""Phase 2.2 — Linear Epsilon Decay Scheduler."""
from __future__ import annotations


class LinearEpsilonScheduler:
    """Linearly decays epsilon from initial_epsilon to min_epsilon over decay_episodes.

    Epsilon is computed before each 0-indexed episode `episode_idx`:
    - episode 0 -> initial_epsilon (1.0000)
    - episode 400 -> 0.7625
    - episode 800 -> 0.5250
    - episode 1200 -> 0.2875
    - episode >= 1600 -> min_epsilon (0.0500)
    """

    def __init__(
        self,
        initial_epsilon: float = 1.0,
        min_epsilon: float = 0.05,
        decay_episodes: int = 1600,
    ) -> None:
        if not (0.0 <= min_epsilon <= initial_epsilon <= 1.0):
            raise ValueError('Must satisfy 0.0 <= min_epsilon <= initial_epsilon <= 1.0.')
        if decay_episodes < 1:
            raise ValueError('decay_episodes must be at least 1.')
        self.initial_epsilon = float(initial_epsilon)
        self.min_epsilon = float(min_epsilon)
        self.decay_episodes = int(decay_episodes)

    def get_epsilon(self, episode_idx: int) -> float:
        if episode_idx < 0:
            raise ValueError('episode_idx must be non-negative.')
        if episode_idx >= self.decay_episodes:
            return self.min_epsilon
        fraction = episode_idx / self.decay_episodes
        eps = self.initial_epsilon - (self.initial_epsilon - self.min_epsilon) * fraction
        return round(max(self.min_epsilon, eps), 6)
