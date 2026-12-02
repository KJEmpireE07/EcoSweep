"""PHASE3-01 tests proving genuine Q-learning updates, action masking, terminal rewards, and mission immutability."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import tempfile
import unittest

from backend.environment.campus_env import CampusEnvironment
from backend.environment.config_store import default_config, edge_key
from backend.reinforcement_learning.autonomous_controller import (
    AutonomousSimulationManager,
    SESSION_STATUS_COMPLETED,
)
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_TRAINED,
    PolicyRegistry,
)
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.reward_calculator import (
    EpisodeRewardTracker,
    RewardCalculator,
)
from backend.reinforcement_learning.state_encoder import (
    RETURN_SAFE,
    get_valid_agent_actions,
)
from backend.reinforcement_learning.training_engine import TrainingConfig, TrainingEngine


class TestPhase301QLearningEvidence(unittest.TestCase):
    def setUp(self) -> None:
        self.syn_graph = {
            'nodes': [
                {'id': 'CHG', 'x_m': 0.0, 'y_m': 0.0},
                {'id': 'A', 'x_m': 10.0, 'y_m': 0.0},
                {'id': 'B', 'x_m': 20.0, 'y_m': 0.0},
            ],
            'edges': [
                {'from': 'CHG', 'to': 'A', 'length_m': 10.0, 'surface': 'normal'},
                {'from': 'A', 'to': 'B', 'length_m': 10.0, 'surface': 'normal'},
            ],
            'components': [['CHG', 'A', 'B']],
        }
        base_cfg = default_config()
        self.syn_cfg = deepcopy(base_cfg)
        self.syn_cfg['charging_station'] = {'node_id': 'CHG', 'label': 'Charger'}
        self.syn_cfg['robot_start_node'] = 'CHG'
        self.syn_cfg['collection_points'] = [{
            'id': 'bin_1',
            'node_id': 'B',
            'label': 'Bin 1',
            'active': True,
            'status': 'pending',
            'capacity': 20.0,
            'waste_quantity': 20.0,
        }]
        self.syn_cfg['edge_conditions'] = {}
        self.syn_cfg['simulation_params']['normal_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }

    def test_q_values_change_after_valid_learning_transition_and_training_run(self) -> None:
        agent = QLearningAgent(alpha=0.25, gamma=0.9, epsilon=1.0, min_epsilon=0.1, seed=7)
        s = ('CHG', 'VERY_HIGH', '1', RETURN_SAFE)
        a = ('MOVE', 'A')
        s_next = ('A', 'VERY_HIGH', '1', RETURN_SAFE)
        next_collect = ('COLLECT',)
        agent.Q_table[(s_next, next_collect)] = 20.0

        self.assertEqual(agent.get_q(s, a), 0.0)
        new_q = agent.update(s, a, reward=-1.0, next_state=s_next, next_valid_actions=[next_collect], done=False)
        # 0.0 + 0.25 * (-1.0 + 0.9 * 20.0 - 0.0) = 4.25
        self.assertAlmostEqual(new_q, 4.25, places=6)
        self.assertAlmostEqual(agent.get_q(s, a), 4.25, places=6)

        # Also verify TrainingEngine populates non-zero Q-values over a synthetic training run
        with tempfile.TemporaryDirectory() as tmp:
            env = CampusEnvironment(graph_data=self.syn_graph, config_data=self.syn_cfg)
            trained_agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=1.0, min_epsilon=0.05, seed=42)
            cfg = TrainingConfig(
                episodes=5,
                initial_epsilon=1.0,
                min_epsilon=0.05,
                decay_episodes=4,
                seed=42,
                checkpoint_dir=tmp,
            )
            engine = TrainingEngine(env=env, agent=trained_agent, config=cfg)
            summary = engine.train()
            self.assertEqual(summary['episodes_completed'], 5)
            self.assertGreater(len(trained_agent.Q_table), 0)
            self.assertTrue(any(q != 0.0 for q in trained_agent.Q_table.values()))

    def test_blocked_and_invalid_actions_are_excluded_by_safety_masking(self) -> None:
        blocked_cfg = deepcopy(self.syn_cfg)
        blocked_cfg['robot_start_node'] = 'A'
        blocked_cfg['edge_conditions'] = {edge_key('A', 'B'): 'blocked'}

        env = CampusEnvironment(graph_data=self.syn_graph, config_data=blocked_cfg)
        env.reset(seed=42)
        valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())

        self.assertNotIn(('MOVE', 'B'), valid)
        self.assertIn(('MOVE', 'CHG'), valid)
        self.assertNotIn(('COLLECT',), valid)
        self.assertNotIn(('CHARGE',), valid)

    def test_terminal_rewards_and_penalties_applied_honestly_and_only_once(self) -> None:
        calc = RewardCalculator()
        tracker = EpisodeRewardTracker()
        prev_state = {
            'robot': {'current_node_id': 'B', 'battery': 50.0, 'battery_max': 100.0, 'status': 'RUNNING'},
            'charging_station': {'node_id': 'CHG'},
        }
        # Final bin collection awards collect_bin (+20) + final_bin_bonus (+30) = +50
        next_completed = {
            'robot': {'current_node_id': 'B', 'battery': 50.0, 'battery_max': 100.0, 'status': 'COMPLETED'},
            'charging_station': {'node_id': 'CHG'},
            'remaining_bins_count': 0,
        }
        r_collect = calc.compute_reward(
            prev_state,
            ('COLLECT',),
            {'bin_id': 'bin_1', 'collected_amount': 20.0},
            next_completed,
            tracker,
        )
        self.assertEqual(r_collect, 50.0)
        # Re-evaluating the same bin cannot award collect_bin or final_bin_bonus again
        r_repeat = calc.compute_reward(
            prev_state,
            ('COLLECT',),
            {'bin_id': 'bin_1', 'collected_amount': 20.0},
            next_completed,
            tracker,
        )
        self.assertEqual(r_repeat, 0.0)

        # Terminal penalty (BATTERY_DEPLETED = -50.0) applied once per episode
        dep_tracker = EpisodeRewardTracker()
        depleted_state = {
            'robot': {
                'current_node_id': 'A',
                'battery': 0.0,
                'battery_max': 100.0,
                'status': 'BATTERY_DEPLETED',
                'termination_reason': 'battery_depleted',
            },
            'charging_station': {'node_id': 'CHG'},
        }
        self.assertEqual(calc.compute_terminal_penalty(depleted_state, dep_tracker), -50.0)
        self.assertEqual(calc.compute_terminal_penalty(depleted_state, dep_tracker), 0.0)

    def test_autonomous_mission_uses_q_table_without_updating_or_mutating_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            p_dir = tmp_dir / 'policies' / 'pol_syn'
            p_dir.mkdir(parents=True, exist_ok=True)
            cm = CheckpointManager(p_dir)

            agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
            agent.Q_table[(('CHG', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'A'))] = 10.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B'))] = 20.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'CHG'))] = -5.0
            agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
            ckpt = cm.save_final(agent, completed_episodes=10)
            ckpt_sha_before = hashlib.sha256(ckpt.read_bytes()).hexdigest()

            reg = PolicyRegistry(
                registry_path=tmp_dir / 'registry.json',
                allowed_models_dir=tmp_dir,
            )
            fp = compute_env_fingerprint(self.syn_graph, self.syn_cfg)
            compat = current_policy_compatibility(safety_supervision_version='none')
            reg.register_policy({
                'policy_id': 'pol_syn',
                'env_fingerprint': fp,
                **compat,
                'checkpoint_path': str(ckpt),
                'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
                'status': POLICY_STATUS_TRAINED,
                'training_status': 'completed',
            })
            reg.record_evaluation(
                'pol_syn',
                evaluation_metrics={
                    'completion_rate': 1.0,
                    'battery_depletion_rate': 0.0,
                    'avg_reward': 48.0,
                    'avg_steps': 3.0,
                },
                evaluation_status='completed',
                evaluated_env_fingerprint=fp,
                criteria_passed=True,
            )
            reg.approve_policy('pol_syn', active_env_fingerprint=fp)

            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: deepcopy(self.syn_graph),
                config_loader=lambda: deepcopy(self.syn_cfg),
            )
            started = mgr.start_session(policy_id='pol_syn', seed=42)
            sid = started['session_id']
            with mgr._lock:
                q_before = dict(mgr._sessions[sid]['agent'].Q_table)

            run_out = mgr.run_session(sid, max_steps=10)
            self.assertEqual(run_out['status'], SESSION_STATUS_COMPLETED)
            with mgr._lock:
                q_after = dict(mgr._sessions[sid]['agent'].Q_table)

            self.assertEqual(q_after, q_before)
            self.assertEqual(hashlib.sha256(ckpt.read_bytes()).hexdigest(), ckpt_sha_before)


if __name__ == '__main__':
    unittest.main()
