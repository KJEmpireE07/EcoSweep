"""Phase 2.2 — Q-Learning Training Engine for EcoSweep."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import statistics
from typing import Any, Callable

from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.epsilon_scheduler import LinearEpsilonScheduler
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.reward_calculator import (
    EpisodeRewardTracker,
    RewardCalculator,
    RewardConfig,
)
from backend.reinforcement_learning.state_encoder import (
    compute_return_battery_costs,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
    is_terminal_state,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS_DIR = ROOT / 'backend' / 'models'


@dataclass
class TrainingConfig:
    episodes: int = 2000
    alpha: float = 0.1
    gamma: float = 0.9
    initial_epsilon: float = 1.0
    min_epsilon: float = 0.05
    decay_episodes: int = 1600
    checkpoint_interval: int = 100
    rolling_window: int = 100
    seed: int = 42
    checkpoint_dir: str = str(DEFAULT_MODELS_DIR)
    history_filename: str = 'training_history.json'


class TrainingEngine:
    """Coordinates CampusEnvironment, QLearningAgent, rewards, epsilon decay, and checkpoints."""

    def __init__(
        self,
        env: CampusEnvironment | None = None,
        agent: QLearningAgent | None = None,
        config: TrainingConfig | None = None,
        reward_config: RewardConfig | None = None,
    ) -> None:
        self.config = config or TrainingConfig()
        if self.config.episodes < 1:
            raise ValueError('episodes must be at least 1.')
        if self.config.checkpoint_interval < 1:
            raise ValueError('checkpoint_interval must be at least 1.')

        self.env = env or CampusEnvironment(seed=self.config.seed)
        self.agent = agent or QLearningAgent(
            alpha=self.config.alpha,
            gamma=self.config.gamma,
            epsilon=self.config.initial_epsilon,
            min_epsilon=self.config.min_epsilon,
            seed=self.config.seed,
        )
        self.scheduler = LinearEpsilonScheduler(
            initial_epsilon=self.config.initial_epsilon,
            min_epsilon=self.config.min_epsilon,
            decay_episodes=self.config.decay_episodes,
        )
        self.reward_calculator = RewardCalculator(reward_config)
        self.checkpoint_manager = CheckpointManager(self.config.checkpoint_dir)
        self.return_costs = compute_return_battery_costs(self.env._graph, self.env.get_config())
        self.history: list[dict[str, Any]] = []

    def _execute_action(self, action: tuple[str, ...]) -> dict[str, Any]:
        kind = action[0]
        if kind == 'MOVE':
            return self.env.move(action[1])
        if kind == 'COLLECT':
            return self.env.collect()
        if kind == 'CHARGE':
            return self.env.charge()
        raise ValueError(f'Unsupported action: {action}')

    def _compute_rolling(self, records: list[dict[str, Any]]) -> dict[str, float]:
        win = self.config.rolling_window
        w = min(len(records), win)
        recent = records[-w:]
        return {
            f'rolling_avg_reward_{win}': round(
                statistics.mean(r['total_reward'] for r in recent), 3
            ),
            f'rolling_completion_rate_{win}': round(
                statistics.mean(r['completion_rate'] for r in recent), 4
            ),
            f'rolling_avg_steps_{win}': round(
                statistics.mean(r['steps'] for r in recent), 2
            ),
            f'rolling_battery_depletion_rate_{win}': round(
                statistics.mean(1.0 if r['battery_depleted'] else 0.0 for r in recent), 4
            ),
        }

    def run_episode(self, episode_idx: int) -> dict[str, Any]:
        epsilon_used = self.scheduler.get_epsilon(episode_idx)
        self.agent.epsilon = epsilon_used

        ep_seed = self.config.seed + episode_idx
        env_state = self.env.reset(seed=ep_seed)
        bin_order = get_bin_order(env_state['bins'])
        tracker = EpisodeRewardTracker()

        s = encode_state(env_state, bin_order, self.return_costs)
        total_reward = 0.0
        valid_actions = (
            []
            if is_terminal_state(env_state)
            else get_valid_agent_actions(env_state, self.env.get_valid_actions())
        )

        # If initial state has no valid actions, terminate with penalty and no Q-table update.
        if not is_terminal_state(env_state) and not valid_actions:
            env_state = self.env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
            total_reward = round(
                total_reward + self.reward_calculator.compute_terminal_penalty(env_state, tracker),
                6,
            )

        while not is_terminal_state(env_state):
            action = self.agent.select_action(s, valid_actions)
            if action is None:
                env_state = self.env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
                total_reward = round(
                    total_reward + self.reward_calculator.compute_terminal_penalty(env_state, tracker),
                    6,
                )
                break

            result = self._execute_action(action)
            next_state_dict = result['state']
            done = is_terminal_state(next_state_dict)
            next_valid_actions = (
                []
                if done
                else get_valid_agent_actions(next_state_dict, self.env.get_valid_actions())
            )

            # If resulting state has no valid actions, terminate before computing reward & updating once.
            if not done and not next_valid_actions:
                next_state_dict = self.env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
                done = True

            next_s = encode_state(next_state_dict, bin_order, self.return_costs)
            reward = self.reward_calculator.compute_reward(
                prev_state=env_state,
                action=action,
                result=result,
                next_state=next_state_dict,
                tracker=tracker,
            )
            total_reward = round(total_reward + reward, 6)

            self.agent.update(
                state=s,
                action=action,
                reward=reward,
                next_state=next_s,
                next_valid_actions=next_valid_actions,
                done=done,
            )

            s = next_s
            env_state = next_state_dict
            valid_actions = next_valid_actions

        robot = env_state['robot']
        bins_collected = sum(1 for b in env_state['bins'] if b['status'] == 'collected')
        total_bins = len(env_state['bins'])
        completion_rate = round(bins_collected / total_bins, 4) if total_bins else 0.0

        record = {
            'episode': episode_idx + 1,
            'episode_index': episode_idx,
            'total_reward': round(total_reward, 3),
            'status': robot['status'],
            'termination_reason': robot.get('termination_reason'),
            'bins_collected': bins_collected,
            'total_bins': total_bins,
            'completion_rate': completion_rate,
            'steps': robot['step_count'],
            'distance_m': robot['total_distance_m'],
            'battery_depleted': robot['status'] == SimulationStatus.BATTERY_DEPLETED.value,
            'final_battery': robot['battery'],
            'charging_actions': robot['charging_count'],
            'epsilon': epsilon_used,
            'q_table_size': len(self.agent.Q_table),
        }
        return record

    def train(
        self,
        save_outputs: bool = True,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        self.history = []
        checkpoints_saved: list[str] = []
        cancelled = False

        for ep in range(self.config.episodes):
            if should_cancel is not None and should_cancel():
                cancelled = True
                break
            rec = self.run_episode(ep)
            self.history.append(rec)
            rec.update(self._compute_rolling(self.history))
            if progress_callback is not None:
                progress_callback(dict(rec))

            completed = ep + 1
            if save_outputs and completed % self.config.checkpoint_interval == 0:
                p = self.checkpoint_manager.save_checkpoint(
                    self.agent,
                    completed_episodes=completed,
                    metadata={'training_config': asdict(self.config)},
                )
                checkpoints_saved.append(str(p))

        history_path = Path(self.config.checkpoint_dir) / self.config.history_filename
        if save_outputs and not cancelled:
            final_path = self.checkpoint_manager.save_final(
                self.agent,
                completed_episodes=self.config.episodes,
                metadata={'training_config': asdict(self.config)},
            )
            checkpoints_saved.append(str(final_path))
            history_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_hist = history_path.with_suffix('.json.tmp')
            tmp_hist.write_text(
                json.dumps(
                    {
                        'training_config': asdict(self.config),
                        'reward_config': asdict(self.reward_calculator.config),
                        'episodes': self.history,
                    },
                    indent=2,
                ),
                encoding='utf-8',
            )
            tmp_hist.replace(history_path)

        win = self.config.rolling_window
        if not self.history:
            return {
                'episodes_completed': 0,
                'q_table_size': len(self.agent.Q_table),
                'final_epsilon': self.config.initial_epsilon,
                f'final_rolling_avg_reward_{win}': 0.0,
                f'final_rolling_completion_rate_{win}': 0.0,
                f'final_rolling_avg_steps_{win}': 0.0,
                f'final_rolling_battery_depletion_rate_{win}': 0.0,
                'checkpoints_saved': checkpoints_saved,
                'history_path': None,
                'cancelled': cancelled,
            }

        last = self.history[-1]
        return {
            'episodes_completed': len(self.history),
            'q_table_size': len(self.agent.Q_table),
            'final_epsilon': last['epsilon'],
            f'final_rolling_avg_reward_{win}': last[f'rolling_avg_reward_{win}'],
            f'final_rolling_completion_rate_{win}': last[f'rolling_completion_rate_{win}'],
            f'final_rolling_avg_steps_{win}': last[f'rolling_avg_steps_{win}'],
            f'final_rolling_battery_depletion_rate_{win}': last[f'rolling_battery_depletion_rate_{win}'],
            'checkpoints_saved': checkpoints_saved,
            'history_path': str(history_path) if (save_outputs and not cancelled) else None,
            'cancelled': cancelled,
        }
