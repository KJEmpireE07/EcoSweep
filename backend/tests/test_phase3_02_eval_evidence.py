"""PHASE3-02 isolated fixed-seed evaluation, obstacle masking, and charging evidence tests."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import default_config, edge_key, load_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.evaluation_engine import EvaluationConfig, EvaluationEngine
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_SAFE, get_valid_agent_actions

PROTECTED_FILES = (
    Path('backend/data/simulation_sites.json'),
    Path('backend/data/navigation_graph.json'),
    Path('backend/models/policies/registry.json'),
    Path('backend/models/policies/pol_20261129_212634_9bf97bdd_1cfe/q_table_final.json'),
)
APPROVED_CKPT = Path('backend/models/policies/pol_20261129_212634_9bf97bdd_1cfe/q_table_final.json')


def _hash_map() -> dict[Path, str]:
    return {p: hashlib.sha256(p.read_bytes()).hexdigest().upper() for p in PROTECTED_FILES}


class TestPhase302EvaluationEvidence(unittest.TestCase):
    def test_controlled_fixed_seed_layout_b_evaluation_and_reproducibility(self) -> None:
        hashes_before = _hash_map()
        graph_copy = deepcopy(load_graph())
        cfg_copy = deepcopy(load_config())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ckpt_copy = tmp_dir / 'q_table_final.json'
            shutil.copy2(APPROVED_CKPT, ckpt_copy)

            eval_cfg = EvaluationConfig(
                eval_episodes=20,
                eval_seed_start=10000,
                checkpoint_path=str(ckpt_copy),
                output_dir=str(tmp_dir / 'eval_out'),
                required_training_episodes=8000,
            )
            run1 = EvaluationEngine(eval_cfg, deepcopy(graph_copy), deepcopy(cfg_copy)).evaluate(save_reports=False)
            run2 = EvaluationEngine(eval_cfg, deepcopy(graph_copy), deepcopy(cfg_copy)).evaluate(save_reports=False)

            self.assertEqual(run1['q_learning'], run2['q_learning'])
            self.assertEqual(run1['baseline'], run2['baseline'])
            self.assertEqual(run1['comparison'], run2['comparison'])
            self.assertEqual(run1['episodes'], run2['episodes'])

            q_agg = run1['q_learning']
            b_agg = run1['baseline']
            self.assertEqual(q_agg['episodes'], 20)
            self.assertEqual(b_agg['episodes'], 20)
            self.assertGreaterEqual(q_agg['completion_rate'], 0.75)
            self.assertLessEqual(q_agg['battery_depletion_rate'], 0.20)
            self.assertGreaterEqual(b_agg['completion_rate'], 0.0)
            self.assertLessEqual(b_agg['battery_depletion_rate'], 1.0)

        self.assertEqual(_hash_map(), hashes_before)

    def test_blocked_edges_never_traversed_under_stochastic_diversion_and_paired_eval_reproducible(self) -> None:
        hashes_before = _hash_map()
        syn_graph = {
            'nodes': [
                {'id': 'CHG', 'x_m': 0.0, 'y_m': 0.0},
                {'id': 'A', 'x_m': 10.0, 'y_m': 0.0},
                {'id': 'B', 'x_m': 20.0, 'y_m': 0.0},
                {'id': 'C', 'x_m': 10.0, 'y_m': 10.0},
            ],
            'edges': [
                {'from': 'CHG', 'to': 'A', 'length_m': 10.0, 'surface': 'normal'},
                {'from': 'A', 'to': 'B', 'length_m': 10.0, 'surface': 'normal'},
                {'from': 'A', 'to': 'C', 'length_m': 10.0, 'surface': 'normal'},
            ],
            'components': [['CHG', 'A', 'B', 'C']],
        }
        syn_cfg = deepcopy(default_config())
        syn_cfg['charging_station'] = {'node_id': 'CHG', 'label': 'Charger'}
        syn_cfg['robot_start_node'] = 'A'
        syn_cfg['collection_points'] = [{
            'id': 'bin_1',
            'node_id': 'B',
            'label': 'Bin 1',
            'active': True,
            'status': 'pending',
            'capacity': 20.0,
            'waste_quantity': 20.0,
        }]
        # Block A<->C and make A<->B slippery with forced diversion (divert=0.7, stay=0.3)
        syn_cfg['edge_conditions'] = {
            edge_key('A', 'C'): 'blocked',
            edge_key('A', 'B'): 'slippery',
        }
        syn_cfg['simulation_params']['slippery_transition_probs'] = {
            'success': 0.0,
            'divert': 0.7,
            'stay': 0.3,
        }

        # Verify blocked edge C is masked out and never entered even when diversion is forced
        for seed in range(10):
            env = CampusEnvironment(graph_data=deepcopy(syn_graph), config_data=deepcopy(syn_cfg), seed=seed)
            valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
            self.assertNotIn(('MOVE', 'C'), valid)
            res = env.move('B')
            self.assertNotEqual(res['state']['robot']['current_node_id'], 'C')

        # Paired-seed EvaluationEngine reproducibility on synthetic obstacle scenario
        syn_cfg['robot_start_node'] = 'CHG'
        syn_cfg['simulation_params']['slippery_transition_probs'] = {
            'success': 0.55,
            'divert': 0.30,
            'stay': 0.15,
        }
        with tempfile.TemporaryDirectory() as tmp:
            cm = CheckpointManager(tmp)
            agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
            agent.Q_table[(('CHG', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'A'))] = 10.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B'))] = 20.0
            agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
            ckpt = cm.save_final(agent, completed_episodes=2000)

            eval_cfg = EvaluationConfig(
                eval_episodes=5,
                eval_seed_start=20000,
                checkpoint_path=str(ckpt),
                output_dir=str(Path(tmp) / 'out'),
                required_training_episodes=2000,
            )
            r1 = EvaluationEngine(eval_cfg, deepcopy(syn_graph), deepcopy(syn_cfg)).evaluate(save_reports=False)
            r2 = EvaluationEngine(eval_cfg, deepcopy(syn_graph), deepcopy(syn_cfg)).evaluate(save_reports=False)
            self.assertEqual(r1['q_learning'], r2['q_learning'])
            self.assertEqual(r1['baseline'], r2['baseline'])
            self.assertEqual(r1['episodes'], r2['episodes'])

        self.assertEqual(_hash_map(), hashes_before)

    def test_charging_increases_battery_only_at_charger_and_depletion_terminates(self) -> None:
        hashes_before = _hash_map()
        syn_graph = {
            'nodes': [
                {'id': 'CHG', 'x_m': 0.0, 'y_m': 0.0},
                {'id': 'A', 'x_m': 100.0, 'y_m': 0.0},
            ],
            'edges': [
                {'from': 'CHG', 'to': 'A', 'length_m': 100.0, 'surface': 'normal'},
            ],
            'components': [['CHG', 'A']],
        }
        syn_cfg = deepcopy(default_config())
        syn_cfg['charging_station'] = {'node_id': 'CHG', 'label': 'Charger'}
        syn_cfg['robot_start_node'] = 'A'
        syn_cfg['collection_points'] = [{
            'id': 'bin_1',
            'node_id': 'A',
            'label': 'Bin 1',
            'active': True,
            'status': 'pending',
            'capacity': 20.0,
            'waste_quantity': 20.0,
        }]
        syn_cfg['edge_conditions'] = {}
        syn_cfg['simulation_params']['normal_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }
        syn_cfg['simulation_params']['initial_battery'] = 60.0
        syn_cfg['simulation_params']['battery_max'] = 100.0
        syn_cfg['simulation_params']['charge_amount_per_step'] = 25.0

        env = CampusEnvironment(graph_data=deepcopy(syn_graph), config_data=deepcopy(syn_cfg), seed=1)
        # Cannot charge away from charger
        with self.assertRaises(ValueError):
            env.charge()

        # Move to charger (100m * 0.08 = 8.0% drain -> 52.0% remaining)
        env.move('CHG')
        self.assertAlmostEqual(env.get_state()['robot']['battery'], 52.0, places=4)

        # Charge twice: 52 -> 77 -> 100 (capped at battery_max)
        c1 = env.charge()
        self.assertAlmostEqual(c1['state']['robot']['battery'], 77.0, places=4)
        c2 = env.charge()
        self.assertAlmostEqual(c2['state']['robot']['battery'], 100.0, places=4)

        # Depletion scenario: initial_battery=8.0, move 100m (costs 8.0%) -> BATTERY_DEPLETED with 0.0%
        dep_cfg = deepcopy(syn_cfg)
        dep_cfg['robot_start_node'] = 'CHG'
        dep_cfg['simulation_params']['initial_battery'] = 8.0
        dep_env = CampusEnvironment(graph_data=deepcopy(syn_graph), config_data=dep_cfg, seed=1)
        dep_res = dep_env.move('A')
        self.assertEqual(dep_res['state']['robot']['status'], SimulationStatus.BATTERY_DEPLETED.value)
        self.assertEqual(dep_res['state']['robot']['battery'], 0.0)

        self.assertEqual(_hash_map(), hashes_before)


if __name__ == '__main__':
    unittest.main()
