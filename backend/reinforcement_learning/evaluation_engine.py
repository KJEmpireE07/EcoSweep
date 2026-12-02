"""Phase 2.3 — Evaluation Engine for EcoSweep.

Evaluates a trained greedy Q-learning policy (epsilon=0.0, Q-table frozen)
against the Phase 1B rule-based baseline across paired evaluation seeds.
Generates JSON, CSV, and TXT comparison reports without modifying frozen
Phase 1B, 2.1, or 2.2 modules.
"""
from __future__ import annotations

from collections import Counter, deque
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import statistics
from typing import Any, Callable

from backend.environment.baseline_journey import run_rule_based_journey
from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import load_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointError, CheckpointManager
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.reward_calculator import (
    EpisodeRewardTracker,
    RewardCalculator,
    RewardConfig,
)
from backend.reinforcement_learning.state_encoder import (
    apply_return_safety_guard,
    compute_return_battery_costs,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
    is_terminal_state,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHECKPOINT_PATH = ROOT / 'backend' / 'models' / 'q_table_final.json'
DEFAULT_EVAL_OUTPUT_DIR = ROOT / 'results' / 'evaluation'


@dataclass
class EvaluationConfig:
    eval_episodes: int = 100
    eval_seed_start: int = 10000
    checkpoint_path: str = str(DEFAULT_CHECKPOINT_PATH)
    output_dir: str = str(DEFAULT_EVAL_OUTPUT_DIR)
    baseline_safety_margin: float = 1.25
    required_training_episodes: int | None = 2000


class _RewardRecordingEnvProxy:
    """Forwards CampusEnvironment calls while recording RewardCalculator step rewards."""

    def __init__(
        self,
        env: CampusEnvironment,
        reward_calculator: RewardCalculator,
    ) -> None:
        self._env = env
        self._reward_calculator = reward_calculator
        self.tracker = EpisodeRewardTracker()
        self.total_reward = 0.0

    def reset(self, seed: int | None = None, reload_config: bool = False) -> dict[str, Any]:
        self.tracker = EpisodeRewardTracker()
        self.total_reward = 0.0
        return self._env.reset(seed=seed, reload_config=reload_config)

    def move(self, target_node_id: str) -> dict[str, Any]:
        prev_state = self._env.get_state()
        result = self._env.move(target_node_id)
        step_r = self._reward_calculator.compute_reward(
            prev_state=prev_state,
            action=('MOVE', target_node_id),
            result=result,
            next_state=result['state'],
            tracker=self.tracker,
        )
        self.total_reward = round(self.total_reward + step_r, 6)
        return result

    def collect(self) -> dict[str, Any]:
        prev_state = self._env.get_state()
        result = self._env.collect()
        step_r = self._reward_calculator.compute_reward(
            prev_state=prev_state,
            action=('COLLECT',),
            result=result,
            next_state=result['state'],
            tracker=self.tracker,
        )
        self.total_reward = round(self.total_reward + step_r, 6)
        return result

    def charge(self) -> dict[str, Any]:
        prev_state = self._env.get_state()
        result = self._env.charge()
        step_r = self._reward_calculator.compute_reward(
            prev_state=prev_state,
            action=('CHARGE',),
            result=result,
            next_state=result['state'],
            tracker=self.tracker,
        )
        self.total_reward = round(self.total_reward + step_r, 6)
        return result

    def terminate(self, status: SimulationStatus, reason: str) -> dict[str, Any]:
        next_state = self._env.terminate(status, reason)
        term_r = self._reward_calculator.compute_terminal_penalty(next_state, self.tracker)
        self.total_reward = round(self.total_reward + term_r, 6)
        return next_state

    def __getattr__(self, name: str) -> Any:
        return getattr(self._env, name)


def _pstdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    return round(statistics.pstdev(values), 4)


def compute_policy_aggregates(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggregate metrics and population standard deviations for one policy."""
    n = len(records)
    if n == 0:
        raise ValueError('Cannot compute aggregate metrics over zero episodes.')

    rewards = [float(r['total_reward']) for r in records]
    steps = [float(r['steps']) for r in records]
    distances = [float(r['distance_m']) for r in records]
    final_batts = [float(r['final_battery']) for r in records]
    charges = [float(r['charging_actions']) for r in records]

    status_counts = Counter(r['status'] for r in records)
    failure_reasons = Counter(
        r.get('termination_reason') or 'unknown'
        for r in records
        if r['status'] != SimulationStatus.COMPLETED.value
    )

    completed_count = status_counts.get(SimulationStatus.COMPLETED.value, 0)
    depleted_count = status_counts.get(SimulationStatus.BATTERY_DEPLETED.value, 0)

    return {
        'episodes': n,
        'completion_rate': round(completed_count / n, 4),
        'avg_reward': round(statistics.mean(rewards), 4),
        'std_reward': _pstdev(rewards),
        'avg_steps': round(statistics.mean(steps), 4),
        'std_steps': _pstdev(steps),
        'avg_distance_m': round(statistics.mean(distances), 4),
        'std_distance_m': _pstdev(distances),
        'battery_depletion_rate': round(depleted_count / n, 4),
        'avg_final_battery': round(statistics.mean(final_batts), 4),
        'std_final_battery': _pstdev(final_batts),
        'avg_charging_actions': round(statistics.mean(charges), 4),
        'std_charging_actions': _pstdev(charges),
        'status_counts': dict(status_counts),
        'failure_reason_breakdown': dict(failure_reasons),
    }


class EvaluationEngine:
    """Runs paired greedy Q-learning vs. baseline evaluation and writes reports."""

    def __init__(
        self,
        config: EvaluationConfig | None = None,
        graph_data: dict[str, Any] | None = None,
        env_config: dict[str, Any] | None = None,
        reward_config: RewardConfig | None = None,
    ) -> None:
        self.config = config or EvaluationConfig()
        if self.config.eval_episodes < 1:
            raise ValueError('eval_episodes must be at least 1.')

        self._graph = graph_data if graph_data is not None else load_graph()
        self._env_config = env_config if env_config is not None else load_config()
        self._return_costs = compute_return_battery_costs(self._graph, self._env_config)
        self.reward_calculator = RewardCalculator(reward_config)

    def _load_frozen_agent(self) -> tuple[QLearningAgent, dict[str, Any]]:
        ckpt_path = Path(self.config.checkpoint_path)
        cm = CheckpointManager(ckpt_path.parent)
        loaded = cm.load_checkpoint(ckpt_path)

        req_eps = self.config.required_training_episodes
        if req_eps is not None and loaded['completed_episodes'] != req_eps:
            raise CheckpointError(
                f'Incomplete training checkpoint {ckpt_path}: expected '
                f'completed_episodes={req_eps}, got {loaded["completed_episodes"]}.'
            )

        params = loaded.get('agent_params') or {}
        agent = QLearningAgent(
            alpha=float(params.get('alpha', 0.1)),
            gamma=float(params.get('gamma', 0.9)),
            epsilon=0.0,
            min_epsilon=float(params.get('min_epsilon', 0.05)),
            seed=self.config.eval_seed_start,
        )
        agent.epsilon = 0.0
        agent.Q_table = dict(loaded['q_table'])
        return agent, loaded

    def _run_q_episode(
        self,
        agent: QLearningAgent,
        episode_idx: int,
        seed: int,
    ) -> dict[str, Any]:
        env = CampusEnvironment(self._graph, self._env_config, seed=seed)
        env_state = env.reset(seed=seed)
        bin_order = get_bin_order(env_state['bins'])
        tracker = EpisodeRewardTracker()
        total_reward = 0.0

        s = encode_state(env_state, bin_order, self._return_costs)
        valid_actions = (
            []
            if is_terminal_state(env_state)
            else get_valid_agent_actions(env_state, env.get_valid_actions())
        )
        if not is_terminal_state(env_state) and not valid_actions:
            env_state = env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
            total_reward = round(
                total_reward + self.reward_calculator.compute_terminal_penalty(env_state, tracker),
                6,
            )

        charger_node = self._env_config['charging_station']['node_id']
        recent_moves: deque[tuple[str, str]] = deque(maxlen=6)

        while not is_terminal_state(env_state):
            safe_actions = apply_return_safety_guard(
                s, valid_actions, self._return_costs, charger_node=charger_node
            )
            raw_choice = agent.select_action(s, safe_actions)
            avoid_actions: set[Any] = set()
            if (
                raw_choice is not None
                and raw_choice[0] == 'MOVE'
                and len(recent_moves) == 6
            ):
                loop_nodes = {n for edge in recent_moves for n in edge}
                if len(loop_nodes) == 2 and raw_choice[1] in loop_nodes:
                    avoid_actions.add(raw_choice)

            action = (
                agent.select_greedy_safe_action(s, safe_actions, avoid_actions=avoid_actions)
                if avoid_actions
                else raw_choice
            )
            if action is None:
                env_state = env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
                total_reward = round(
                    total_reward + self.reward_calculator.compute_terminal_penalty(env_state, tracker),
                    6,
                )
                break

            if avoid_actions and action != raw_choice:
                recent_moves.clear()

            prev_node = env_state['robot']['current_node_id']
            if action[0] == 'MOVE':
                result = env.move(action[1])
            elif action[0] == 'COLLECT':
                result = env.collect()
            elif action[0] == 'CHARGE':
                result = env.charge()
            else:
                raise ValueError(f'Unsupported action: {action}')

            next_state_dict = result['state']
            next_node = next_state_dict['robot']['current_node_id']
            outcome = result.get('outcome')
            if action[0] == 'MOVE':
                if outcome == 'success' and next_node != prev_node:
                    recent_moves.append((prev_node, next_node))
            else:
                recent_moves.clear()
            done = is_terminal_state(next_state_dict)
            next_valid_actions = (
                []
                if done
                else get_valid_agent_actions(next_state_dict, env.get_valid_actions())
            )
            if not done and not next_valid_actions:
                next_state_dict = env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
                done = True

            step_r = self.reward_calculator.compute_reward(
                prev_state=env_state,
                action=action,
                result=result,
                next_state=next_state_dict,
                tracker=tracker,
            )
            total_reward = round(total_reward + step_r, 6)

            s = encode_state(next_state_dict, bin_order, self._return_costs)
            env_state = next_state_dict
            valid_actions = next_valid_actions

        robot = env_state['robot']
        bins_collected = sum(1 for b in env_state['bins'] if b['status'] == 'collected')
        total_bins = len(env_state['bins'])
        return {
            'episode_index': episode_idx,
            'seed': seed,
            'policy': 'q_learning',
            'status': robot['status'],
            'termination_reason': robot.get('termination_reason'),
            'total_reward': round(total_reward, 3),
            'bins_collected': bins_collected,
            'total_bins': total_bins,
            'bin_collection_rate': round(bins_collected / total_bins, 4) if total_bins else 0.0,
            'steps': robot['step_count'],
            'distance_m': robot['total_distance_m'],
            'battery_depleted': robot['status'] == SimulationStatus.BATTERY_DEPLETED.value,
            'final_battery': robot['battery'],
            'charging_actions': robot['charging_count'],
        }

    def _run_baseline_episode(self, episode_idx: int, seed: int) -> dict[str, Any]:
        raw_env = CampusEnvironment(self._graph, self._env_config, seed=seed)
        proxy = _RewardRecordingEnvProxy(raw_env, self.reward_calculator)
        proxy.reset(seed=seed)
        summary = run_rule_based_journey(
            proxy,
            safety_margin=self.config.baseline_safety_margin,
        )
        total_bins = summary['total_bins']
        bins_collected = summary['bins_collected']
        return {
            'episode_index': episode_idx,
            'seed': seed,
            'policy': 'baseline',
            'status': summary['status'],
            'termination_reason': summary.get('termination_reason'),
            'total_reward': round(proxy.total_reward, 3),
            'bins_collected': bins_collected,
            'total_bins': total_bins,
            'bin_collection_rate': round(bins_collected / total_bins, 4) if total_bins else 0.0,
            'steps': summary['steps'],
            'distance_m': summary['total_distance_m'],
            'battery_depleted': summary['status'] == SimulationStatus.BATTERY_DEPLETED.value,
            'final_battery': summary['final_battery'],
            'charging_actions': summary['charging_count'],
        }

    @staticmethod
    def _format_summary_txt(report: dict[str, Any]) -> str:
        q = report['q_learning']
        b = report['baseline']
        d = report['comparison']
        lines = [
            'EcoSweep Phase 2.3 Evaluation Comparison Summary',
            '=' * 52,
            f"Episodes per policy : {report['config']['eval_episodes']}",
            f"Paired seeds        : {report['config']['eval_seed_start']}..{report['config']['eval_seed_start'] + report['config']['eval_episodes'] - 1}",
            f"Checkpoint          : {report['config']['checkpoint_path']} (episodes={report['config']['checkpoint_completed_episodes']})",
            '',
            f"{'Metric':<26} {'Q-Learning':>12} {'Baseline':>12} {'Delta (Q-B)':>12}",
            '-' * 64,
            f"{'Completion rate':<26} {q['completion_rate']:>12.4f} {b['completion_rate']:>12.4f} {d['completion_rate_delta']:>+12.4f}",
            f"{'Avg reward':<26} {q['avg_reward']:>12.3f} {b['avg_reward']:>12.3f} {d['avg_reward_delta']:>+12.3f}",
            f"{'Std reward (pop)':<26} {q['std_reward']:>12.3f} {b['std_reward']:>12.3f} {'':>12}",
            f"{'Avg steps':<26} {q['avg_steps']:>12.2f} {b['avg_steps']:>12.2f} {d['avg_steps_delta']:>+12.2f}",
            f"{'Std steps (pop)':<26} {q['std_steps']:>12.2f} {b['std_steps']:>12.2f} {'':>12}",
            f"{'Avg distance (m)':<26} {q['avg_distance_m']:>12.2f} {b['avg_distance_m']:>12.2f} {d['avg_distance_m_delta']:>+12.2f}",
            f"{'Std distance (m, pop)':<26} {q['std_distance_m']:>12.2f} {b['std_distance_m']:>12.2f} {'':>12}",
            f"{'Battery depletion rate':<26} {q['battery_depletion_rate']:>12.4f} {b['battery_depletion_rate']:>12.4f} {d['battery_depletion_rate_delta']:>+12.4f}",
            f"{'Avg final battery (%)':<26} {q['avg_final_battery']:>12.2f} {b['avg_final_battery']:>12.2f} {d['avg_final_battery_delta']:>+12.2f}",
            f"{'Avg charging actions':<26} {q['avg_charging_actions']:>12.2f} {b['avg_charging_actions']:>12.2f} {d['avg_charging_actions_delta']:>+12.2f}",
            '',
            f"Q-Learning failure reasons : {q['failure_reason_breakdown']}",
            f"Baseline failure reasons   : {b['failure_reason_breakdown']}",
        ]
        return '\n'.join(lines) + '\n'

    def _write_reports(self, report: dict[str, Any]) -> dict[str, str]:
        out_dir = Path(self.config.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        json_path = out_dir / 'evaluation_results.json'
        csv_path = out_dir / 'episode_metrics.csv'
        txt_path = out_dir / 'comparison_summary.txt'

        tmp_json = json_path.with_suffix('.json.tmp')
        tmp_json.write_text(json.dumps(report, indent=2), encoding='utf-8')
        tmp_json.replace(json_path)

        fieldnames = [
            'episode_index',
            'seed',
            'policy',
            'status',
            'termination_reason',
            'total_reward',
            'bins_collected',
            'total_bins',
            'bin_collection_rate',
            'steps',
            'distance_m',
            'battery_depleted',
            'final_battery',
            'charging_actions',
        ]
        tmp_csv = csv_path.with_suffix('.csv.tmp')
        with tmp_csv.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in report['episodes']:
                writer.writerow(row)
        tmp_csv.replace(csv_path)

        tmp_txt = txt_path.with_suffix('.txt.tmp')
        tmp_txt.write_text(self._format_summary_txt(report), encoding='utf-8')
        tmp_txt.replace(txt_path)

        return {
            'json_path': str(json_path),
            'csv_path': str(csv_path),
            'txt_path': str(txt_path),
        }

    def evaluate(
        self,
        save_reports: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> dict[str, Any]:
        agent, loaded = self._load_frozen_agent()
        q_snapshot = dict(agent.Q_table)

        q_records: list[dict[str, Any]] = []
        b_records: list[dict[str, Any]] = []
        combined_episodes: list[dict[str, Any]] = []

        for idx in range(self.config.eval_episodes):
            seed = self.config.eval_seed_start + idx
            q_rec = self._run_q_episode(agent, episode_idx=idx, seed=seed)
            b_rec = self._run_baseline_episode(episode_idx=idx, seed=seed)
            q_records.append(q_rec)
            b_records.append(b_rec)
            combined_episodes.append(q_rec)
            combined_episodes.append(b_rec)
            if progress_callback is not None:
                progress_callback(idx + 1, self.config.eval_episodes)

        if agent.Q_table != q_snapshot or agent.epsilon != 0.0:
            raise RuntimeError('Q-table or epsilon mutated during evaluation.')

        q_agg = compute_policy_aggregates(q_records)
        b_agg = compute_policy_aggregates(b_records)
        comparison = {
            'completion_rate_delta': round(q_agg['completion_rate'] - b_agg['completion_rate'], 4),
            'avg_reward_delta': round(q_agg['avg_reward'] - b_agg['avg_reward'], 4),
            'avg_steps_delta': round(q_agg['avg_steps'] - b_agg['avg_steps'], 4),
            'avg_distance_m_delta': round(q_agg['avg_distance_m'] - b_agg['avg_distance_m'], 4),
            'battery_depletion_rate_delta': round(
                q_agg['battery_depletion_rate'] - b_agg['battery_depletion_rate'], 4
            ),
            'avg_final_battery_delta': round(
                q_agg['avg_final_battery'] - b_agg['avg_final_battery'], 4
            ),
            'avg_charging_actions_delta': round(
                q_agg['avg_charging_actions'] - b_agg['avg_charging_actions'], 4
            ),
        }

        report: dict[str, Any] = {
            'config': {
                **asdict(self.config),
                'checkpoint_completed_episodes': loaded['completed_episodes'],
                'q_table_size': len(q_snapshot),
            },
            'q_learning': q_agg,
            'baseline': b_agg,
            'comparison': comparison,
            'episodes': combined_episodes,
        }
        if save_reports:
            report['report_paths'] = self._write_reports(report)
        return report
