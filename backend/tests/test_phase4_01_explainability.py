"""PHASE4-01 tests for V4 safety intervention telemetry (raw_selected_action & intervention_reason)."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from backend.environment.config_store import default_config
from backend.reinforcement_learning.autonomous_controller import AutonomousSimulationManager
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.policy_registry import POLICY_STATUS_TRAINED, PolicyRegistry
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_AT_RISK, RETURN_SAFE


class TestPhase401Explainability(unittest.TestCase):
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
        self.syn_cfg = deepcopy(default_config())
        self.syn_cfg['charging_station'] = {'node_id': 'CHG', 'label': 'Charger'}
        self.syn_cfg['robot_start_node'] = 'A'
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

    def _make_approved_manager(
        self,
        tmp_dir: Path,
        cfg: dict,
        q_entries: dict,
        safety_version: str,
    ) -> tuple[AutonomousSimulationManager, str]:
        p_dir = tmp_dir / 'policies' / 'pol_test'
        p_dir.mkdir(parents=True, exist_ok=True)
        cm = CheckpointManager(p_dir)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
        agent.Q_table.update(q_entries)
        ckpt = cm.save_final(agent, completed_episodes=10)

        reg = PolicyRegistry(
            registry_path=tmp_dir / 'registry.json',
            allowed_models_dir=tmp_dir,
        )
        fp = compute_env_fingerprint(self.syn_graph, cfg)
        compat = current_policy_compatibility(safety_supervision_version=safety_version)
        reg.register_policy({
            'policy_id': 'pol_test',
            'env_fingerprint': fp,
            **compat,
            'checkpoint_path': str(ckpt),
            'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
            'status': POLICY_STATUS_TRAINED,
            'training_status': 'completed',
        })
        reg.record_evaluation(
            'pol_test',
            evaluation_metrics={
                'completion_rate': 1.0,
                'battery_depletion_rate': 0.0,
                'avg_reward': 40.0,
                'avg_steps': 2.0,
            },
            evaluation_status='completed',
            evaluated_env_fingerprint=fp,
            criteria_passed=True,
        )
        reg.approve_policy('pol_test', active_env_fingerprint=fp)
        mgr = AutonomousSimulationManager(
            registry=reg,
            graph_loader=lambda: deepcopy(self.syn_graph),
            config_loader=lambda: deepcopy(cfg),
        )
        started = mgr.start_session(policy_id='pol_test', seed=42)
        return mgr, started['session_id']

    def test_pure_q_learning_exposes_raw_action_and_null_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr, sid = self._make_approved_manager(
                Path(tmp),
                self.syn_cfg,
                {(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B')): 25.0},
                safety_version='none',
            )
            step_out = mgr.step_session(sid)
            dec = step_out['last_decision']
            self.assertFalse(dec['safety_intervened'])
            self.assertIsNone(dec['intervention_reason'])
            self.assertEqual(dec['raw_selected_action'], {'type': 'MOVE', 'target_node_id': 'B'})
            self.assertEqual(dec['selected_action'], dec['raw_selected_action'])

    def test_v4_return_safety_guard_exposes_proposed_applied_and_reason(self) -> None:
        low_bat_cfg = deepcopy(self.syn_cfg)
        # Cost A->CHG is 10 * 0.08 = 0.8%, safety margin 1.25 -> 1.0%.
        # With initial_battery=0.9% (CRITICAL), state is RETURN_AT_RISK, but both CHG and B are affordable (0.8%).
        low_bat_cfg['simulation_params']['initial_battery'] = 0.9
        with tempfile.TemporaryDirectory() as tmp:
            mgr, sid = self._make_approved_manager(
                Path(tmp),
                low_bat_cfg,
                {
                    (('A', 'CRITICAL', '1', RETURN_AT_RISK), ('MOVE', 'B')): 50.0,
                    (('A', 'CRITICAL', '1', RETURN_AT_RISK), ('MOVE', 'CHG')): 1.0,
                },
                safety_version='v4_conservative',
            )
            step_out = mgr.step_session(sid)
            dec = step_out['last_decision']
            self.assertTrue(dec['safety_intervened'])
            self.assertEqual(dec['intervention_reason'], 'return_safety_guard')
            self.assertEqual(dec['raw_selected_action'], {'type': 'MOVE', 'target_node_id': 'B'})
            self.assertEqual(dec['selected_action'], {'type': 'MOVE', 'target_node_id': 'CHG'})

    def test_v4_loop_breaker_exposes_proposed_applied_and_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr, sid = self._make_approved_manager(
                Path(tmp),
                self.syn_cfg,
                {
                    (('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'CHG')): 40.0,
                    (('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B')): 10.0,
                },
                safety_version='v4_conservative',
            )
            # Simulate 6 recent oscillating moves between A and CHG
            with mgr._lock:
                sess = mgr._sessions[sid]
                for pair in [('A', 'CHG'), ('CHG', 'A'), ('A', 'CHG'), ('CHG', 'A'), ('A', 'CHG'), ('CHG', 'A')]:
                    sess['recent_moves'].append(pair)

            step_out = mgr.step_session(sid)
            dec = step_out['last_decision']
            self.assertTrue(dec['safety_intervened'])
            self.assertEqual(dec['intervention_reason'], 'loop_breaker')
            self.assertEqual(dec['raw_selected_action'], {'type': 'MOVE', 'target_node_id': 'CHG'})
            self.assertEqual(dec['selected_action'], {'type': 'MOVE', 'target_node_id': 'B'})


if __name__ == '__main__':
    unittest.main()
