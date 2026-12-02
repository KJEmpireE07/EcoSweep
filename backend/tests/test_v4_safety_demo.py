"""Controlled V4 inference-time safety supervisor demonstration (read-only over approved policy)."""
from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import unittest

from backend.environment.campus_env import CampusEnvironment
from backend.environment.config_store import edge_key, load_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import (
    RETURN_AT_RISK,
    apply_return_safety_guard,
    compute_return_battery_costs,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
)

APPROVED_POLICY_CKPT = Path(
    'backend/models/policies/pol_20261129_212634_9bf97bdd_1cfe/q_table_final.json'
)
CANONICAL_LAYOUT_B_FP = '9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f'
APPROVED_CKPT_SHA256 = '9d940506f569b7c9a429cb220e6cf8be5015cc436c2e6cb95b6c3c8d0c4445e8'


class TestV4SafetyDemo(unittest.TestCase):
    def test_slippery_edge_physics_and_v4_return_at_risk_intervention(self) -> None:
        graph_before = load_graph()
        cfg_before = load_config()
        fp_before = compute_env_fingerprint(graph_before, cfg_before)
        sha_before = hashlib.sha256(APPROVED_POLICY_CKPT.read_bytes()).hexdigest()

        self.assertEqual(fp_before, CANONICAL_LAYOUT_B_FP)
        self.assertEqual(sha_before, APPROVED_CKPT_SHA256)

        # Isolated in-memory copy with slippery edges around C Block
        graph = deepcopy(graph_before)
        cfg = deepcopy(cfg_before)
        c_block_node = 'n_157967.34_3185574.60'
        slippery_edges: list[str] = []
        for e in graph['edges']:
            if e['from'] == c_block_node or e['to'] == c_block_node:
                k = edge_key(e['from'], e['to'])
                cfg['edge_conditions'][k] = 'slippery'
                slippery_edges.append(k)
        self.assertTrue(slippery_edges)

        # Verify slippery-edge transition probabilities and 1.25x battery multiplier
        sim_params = cfg['simulation_params']
        self.assertEqual(
            sim_params['slippery_transition_probs'],
            {'success': 0.55, 'divert': 0.3, 'stay': 0.15},
        )
        self.assertEqual(sim_params['slippery_battery_multiplier'], 1.25)

        normal_rc = compute_return_battery_costs(graph, cfg_before)
        slippery_rc = compute_return_battery_costs(graph, cfg)
        self.assertGreater(slippery_rc[c_block_node], normal_rc[c_block_node])

        # Load approved Q-table read-only (epsilon = 0.0)
        loaded = CheckpointManager(APPROVED_POLICY_CKPT.parent).load_checkpoint(APPROVED_POLICY_CKPT)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.0, min_epsilon=0.0, seed=42)
        agent.Q_table = dict(loaded['q_table'])
        q_snapshot = dict(agent.Q_table)

        env = CampusEnvironment(graph_data=graph, config_data=cfg, seed=42)
        s0 = env.reset(seed=42)
        bin_order = get_bin_order(s0['bins'])
        charger_node = cfg['charging_station']['node_id']

        # Controlled reproducible RETURN_AT_RISK state on isolated env
        target_node = 'n_157874.72_3185681.03'
        env._robot.current_node_id = target_node
        env._robot.battery = 12.0
        state_dict = env.get_state()
        state_key = encode_state(state_dict, bin_order, slippery_rc)
        self.assertEqual(
            state_key,
            ('n_157874.72_3185681.03', 'CRITICAL', '11111', RETURN_AT_RISK),
        )

        valid_actions = get_valid_agent_actions(state_dict, env.get_valid_actions())
        q_values = {a: agent.get_q(state_key, a) for a in valid_actions}
        raw_greedy = agent.select_action(state_key, valid_actions)

        safe_actions = apply_return_safety_guard(
            state_key, valid_actions, slippery_rc, charger_node=charger_node
        )
        v4_action = agent.select_action(state_key, safe_actions)
        safety_intervened = v4_action != raw_greedy

        self.assertEqual(raw_greedy, ('MOVE', 'n_157874.77_3185671.62'))
        self.assertEqual(v4_action, ('MOVE', 'n_157880.90_3185686.83'))
        self.assertTrue(safety_intervened)
        self.assertLess(slippery_rc['n_157880.90_3185686.83'], slippery_rc[target_node])
        self.assertGreater(q_values[raw_greedy], q_values[v4_action])

        # Execute V4 supervised action in isolated CampusEnvironment
        step_result = env.move(v4_action[1])
        self.assertIn(step_result['outcome'], ('success', 'divert', 'stay'))
        self.assertEqual(agent.Q_table, q_snapshot)

        # Verify canonical environment & approved checkpoint remain completely untouched
        fp_after = compute_env_fingerprint(load_graph(), load_config())
        sha_after = hashlib.sha256(APPROVED_POLICY_CKPT.read_bytes()).hexdigest()
        self.assertEqual(fp_after, CANONICAL_LAYOUT_B_FP)
        self.assertEqual(sha_after, APPROVED_CKPT_SHA256)


if __name__ == '__main__':
    unittest.main()
