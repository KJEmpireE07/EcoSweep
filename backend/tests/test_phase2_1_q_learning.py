"""Automated unit & integration tests for Phase 2.1 — Q-Learning Core."""
from __future__ import annotations

from copy import deepcopy
import random
import unittest

from backend.environment.campus_env import (
    CampusEnvironment,
    SimulationStatus,
    battery_category,
)
from backend.environment.config_store import default_config, edge_key, load_graph
from backend.reinforcement_learning import (
    QLearningAgent,
    encode_remaining_bins_mask,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
)
from backend.reinforcement_learning.state_encoder import (
    RETURN_AT_RISK,
    RETURN_SAFE,
    apply_return_safety_guard,
    classify_return_feasibility,
    compute_return_battery_costs,
)


class TestPhase21QLearningCore(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.env = CampusEnvironment(self.graph, self.cfg, seed=42)
        self.bin_order = get_bin_order(self.env.get_state()['bins'])
        self.return_costs = compute_return_battery_costs(self.graph, self.cfg)

    # 1. Battery categorization at exact boundaries (six categories)
    def test_battery_categorization_boundaries(self) -> None:
        self.assertEqual(battery_category(100.0), 'VERY_HIGH')
        self.assertEqual(battery_category(80.0), 'VERY_HIGH')
        self.assertEqual(battery_category(79.999), 'HIGH')
        self.assertEqual(battery_category(60.0), 'HIGH')
        self.assertEqual(battery_category(59.999), 'MEDIUM')
        self.assertEqual(battery_category(40.0), 'MEDIUM')
        self.assertEqual(battery_category(39.999), 'LOW')
        self.assertEqual(battery_category(20.0), 'LOW')
        self.assertEqual(battery_category(19.999), 'CRITICAL')
        self.assertEqual(battery_category(0.001), 'CRITICAL')
        self.assertEqual(battery_category(0.0), 'EMPTY')
        self.assertEqual(battery_category(-0.1), 'EMPTY')

    # 2–4. Bitmask encoding: all pending, partial, all collected
    def test_remaining_bins_bitmask_all_partial_empty(self) -> None:
        bins = self.env.get_state()['bins']
        self.assertEqual(encode_remaining_bins_mask(bins, self.bin_order), '11111')

        partial = deepcopy(bins)
        partial[1]['remaining_waste'] = 0.0
        partial[3]['remaining_waste'] = 0.0
        self.assertEqual(encode_remaining_bins_mask(partial, self.bin_order), '10101')

        empty = deepcopy(bins)
        for b in empty:
            b['remaining_waste'] = 0.0
        self.assertEqual(encode_remaining_bins_mask(empty, self.bin_order), '00000')

    # 5. Stable bitmask when bin input order is shuffled
    def test_bitmask_stable_when_bins_shuffled(self) -> None:
        bins = deepcopy(self.env.get_state()['bins'])
        bins[0]['remaining_waste'] = 0.0  # bin_1 collected
        bins[2]['remaining_waste'] = 0.0  # bin_3 collected
        expected = encode_remaining_bins_mask(bins, self.bin_order)
        self.assertEqual(expected, '01011')

        shuffled = deepcopy(bins)
        random.Random(99).shuffle(shuffled)
        self.assertEqual(encode_remaining_bins_mask(shuffled, self.bin_order), expected)

    def test_bitmask_rejects_missing_unexpected_and_duplicate_bin_ids(self) -> None:
        bins = deepcopy(self.env.get_state()['bins'])
        with self.assertRaises(ValueError):
            encode_remaining_bins_mask(bins[:-1], self.bin_order)
        extra = deepcopy(bins)
        extra.append({'id': 'bin_99', 'remaining_waste': 10.0})
        with self.assertRaises(ValueError):
            encode_remaining_bins_mask(extra, self.bin_order)

        # Duplicate IDs in get_bin_order()
        dup_bins = deepcopy(bins)
        dup_bins[1]['id'] = dup_bins[0]['id']
        with self.assertRaises(ValueError):
            get_bin_order(dup_bins)

        # Duplicate IDs in bins passed to encode_remaining_bins_mask()
        with self.assertRaises(ValueError):
            encode_remaining_bins_mask(dup_bins, self.bin_order)

        # Duplicate IDs in bin_order
        dup_order = (self.bin_order[0], self.bin_order[0], *self.bin_order[2:])
        with self.assertRaises(ValueError):
            encode_remaining_bins_mask(bins, dup_order)

    # 6. State encoding from actual environment state across all six categories (V2 4-tuple)
    def test_encode_state_from_environment(self) -> None:
        state = self.env.get_state()
        encoded = encode_state(state, self.bin_order, self.return_costs)
        self.assertEqual(
            encoded,
            (self.cfg['robot_start_node'], 'VERY_HIGH', '11111', RETURN_SAFE),
        )
        for batt, expected_cat in (
            (95.0, 'VERY_HIGH'),
            (65.0, 'HIGH'),
            (45.0, 'MEDIUM'),
            (25.0, 'LOW'),
            (5.0, 'CRITICAL'),
            (0.0, 'EMPTY'),
        ):
            st = deepcopy(state)
            st['robot']['battery'] = batt
            enc = encode_state(st, self.bin_order, self.return_costs)
            self.assertEqual(enc[1], expected_cat)
            self.assertEqual(enc[3], RETURN_SAFE)  # At charger, return cost is 0.0

        # Missing return_costs must be rejected rather than silently defaulting
        with self.assertRaises(ValueError):
            encode_state(state, self.bin_order)
        with self.assertRaises(ValueError):
            encode_state(state, self.bin_order, {})

    # 7. MOVE masking excludes blocked edge while keeping affordable neighbours
    def test_move_masking_excludes_blocked_edge_with_sufficient_battery(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['initial_battery'] = 100.0
        start = cfg['robot_start_node']
        nbrs = sorted(
            self.env.get_valid_actions()['neighbors'],
            key=lambda x: x['length_m'],
        )
        self.assertGreaterEqual(len(nbrs), 2)
        blocked_nbr = nbrs[0]['node_id']
        open_nbr = nbrs[1]['node_id']
        cfg['edge_conditions'][edge_key(start, blocked_nbr)] = 'blocked'
        env = CampusEnvironment(self.graph, cfg, seed=1)
        valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
        move_targets = [a[1] for a in valid if a[0] == 'MOVE']
        self.assertNotIn(blocked_nbr, move_targets)
        self.assertIn(open_nbr, move_targets)

    # 8. MOVE masking excludes unblocked but unaffordable edge
    def test_move_masking_excludes_unaffordable_edge(self) -> None:
        cfg = deepcopy(self.cfg)
        nbrs = sorted(
            self.env.get_valid_actions()['neighbors'],
            key=lambda x: x['estimated_battery_cost'],
        )
        self.assertGreaterEqual(len(nbrs), 2)
        cheapest = nbrs[0]
        priciest = nbrs[-1]
        if priciest['estimated_battery_cost'] > cheapest['estimated_battery_cost']:
            cfg['simulation_params']['initial_battery'] = (
                cheapest['estimated_battery_cost'] + priciest['estimated_battery_cost']
            ) / 2.0
            env = CampusEnvironment(self.graph, cfg, seed=1)
            valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
            move_targets = [a[1] for a in valid if a[0] == 'MOVE']
            self.assertIn(cheapest['node_id'], move_targets)
            self.assertNotIn(priciest['node_id'], move_targets)
        else:
            cfg['simulation_params']['initial_battery'] = 0.01
            env = CampusEnvironment(self.graph, cfg, seed=1)
            valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
            move_targets = [a[1] for a in valid if a[0] == 'MOVE']
            self.assertNotIn(priciest['node_id'], move_targets)

    # 9. COLLECT only available at non-empty bin nodes
    def test_collect_action_masking(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['collection_points'][0]['node_id'] = cfg['robot_start_node']
        env = CampusEnvironment(self.graph, cfg, seed=1)
        valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
        self.assertIn(('COLLECT',), valid)
        env.collect()
        valid_after = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
        self.assertNotIn(('COLLECT',), valid_after)

    # 10. CHARGE only available at charger when battery < 100%
    def test_charge_action_masking(self) -> None:
        # At charger with 100% battery -> CHARGE must NOT be offered
        valid_full = get_valid_agent_actions(self.env.get_state(), self.env.get_valid_actions())
        self.assertNotIn(('CHARGE',), valid_full)

        # At charger with 80% battery -> both MOVE and CHARGE available
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['initial_battery'] = 80.0
        env = CampusEnvironment(self.graph, cfg, seed=1)
        valid_80 = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
        self.assertIn(('CHARGE',), valid_80)
        self.assertTrue(any(a[0] == 'MOVE' for a in valid_80))

        # Away from charger with 80% battery -> CHARGE must NOT be offered
        move_action = next(a for a in valid_80 if a[0] == 'MOVE')
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }
        env2 = CampusEnvironment(self.graph, cfg, seed=1)
        env2.move(move_action[1])
        valid_away = get_valid_agent_actions(env2.get_state(), env2.get_valid_actions())
        self.assertNotIn(('CHARGE',), valid_away)

    # 11. Terminal state produces no valid actions
    def test_terminal_state_produces_no_valid_actions(self) -> None:
        self.env.terminate(SimulationStatus.FAILED, 'test_terminal')
        valid = get_valid_agent_actions(self.env.get_state(), self.env.get_valid_actions())
        self.assertEqual(valid, [])

    # 12–14. Exploration, greedy selection, and seeded tie-breaking
    def test_exploration_never_selects_invalid_and_greedy_picks_max(self) -> None:
        state = ('N1', 'HIGH', '11111')
        valid = [('MOVE', 'N2'), ('COLLECT',)]
        agent_explore = QLearningAgent(epsilon=1.0, seed=7)
        for _ in range(30):
            chosen = agent_explore.select_action(state, valid)
            self.assertIn(chosen, valid)

        agent_greedy = QLearningAgent(epsilon=0.0, seed=7)
        agent_greedy.Q_table[(state, ('MOVE', 'N2'))] = 1.5
        agent_greedy.Q_table[(state, ('COLLECT',))] = 12.0
        self.assertEqual(agent_greedy.select_action(state, valid), ('COLLECT',))

    def test_seeded_tie_breaking_reproducible(self) -> None:
        state = ('N1', 'HIGH', '11111')
        valid = [('MOVE', 'N2'), ('MOVE', 'N3'), ('COLLECT',)]
        a1 = QLearningAgent(epsilon=0.0, seed=123)
        a2 = QLearningAgent(epsilon=0.0, seed=123)
        seq1 = [a1.select_action(state, valid) for _ in range(15)]
        seq2 = [a2.select_action(state, valid) for _ in range(15)]
        self.assertEqual(seq1, seq2)

    # 15–18. Bellman updates (non-terminal, terminal, empty next actions, empty select)
    def test_bellman_updates_and_empty_action_handling(self) -> None:
        agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.0, seed=42)
        s = ('N1', 'HIGH', '11111', RETURN_SAFE)
        a = ('MOVE', 'N2')
        s_next = ('N2', 'HIGH', '11111', RETURN_SAFE)
        next_valid = [('MOVE', 'N3'), ('COLLECT',)]
        agent.Q_table[(s_next, ('COLLECT',))] = 20.0
        agent.Q_table[(s_next, ('MOVE', 'N99_BLOCKED'))] = 999.0  # Not in next_valid

        # Non-terminal update: 0 + 0.1 * (-1 + 0.9 * 20 - 0) = 1.7
        new_q = agent.update(s, a, reward=-1.0, next_state=s_next, next_valid_actions=next_valid, done=False)
        self.assertAlmostEqual(new_q, 1.7, places=6)

        # Terminal update does NOT bootstrap from s_next
        s_term = ('N3', 'LOW', '00000', RETURN_AT_RISK)
        agent.Q_table[(s_term, ('COLLECT',))] = 50.0
        term_q = agent.update(
            s, a, reward=30.0, next_state=s_term, next_valid_actions=[('COLLECT',)], done=True
        )
        # 1.7 + 0.1 * (30.0 - 1.7) = 1.7 + 2.83 = 4.53
        self.assertAlmostEqual(term_q, 4.53, places=6)

        # Empty next_valid_actions uses 0.0 future Q
        empty_next_q = agent.update(
            ('N9', 'LOW', '10000', RETURN_AT_RISK), ('MOVE', 'N10'), reward=-5.0, next_state=('N10', 'EMPTY', '10000', RETURN_AT_RISK), next_valid_actions=[], done=False
        )
        self.assertAlmostEqual(empty_next_q, -0.5, places=6)

        # Empty valid_actions in select_action returns None safely
        self.assertIsNone(agent.select_action(s, []))

    # 19. Stochastic diversion uses actual destination for next state
    def test_stochastic_diversion_encodes_actual_destination(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 0.0,
            'divert': 1.0,
            'stay': 0.0,
        }
        env = CampusEnvironment(self.graph, cfg, seed=123)
        s = encode_state(env.get_state(), self.bin_order, self.return_costs)
        valid = get_valid_agent_actions(env.get_state(), env.get_valid_actions())
        move_actions = [a for a in valid if a[0] == 'MOVE']
        self.assertGreaterEqual(len(move_actions), 2)

        intended_action = move_actions[0]
        intended_target = intended_action[1]
        result = env.move(intended_target)
        self.assertEqual(result['outcome'], 'divert')
        self.assertNotEqual(result['actual_node'], intended_target)

        next_s = encode_state(result['state'], self.bin_order, self.return_costs)
        self.assertEqual(next_s[0], result['actual_node'])
        self.assertNotEqual(next_s[0], intended_target)

        agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.0, seed=42)
        next_valid = get_valid_agent_actions(result['state'], env.get_valid_actions())
        updated = agent.update(s, intended_action, reward=-1.0, next_state=next_s, next_valid_actions=next_valid, done=False)
        self.assertAlmostEqual(updated, -0.1, places=6)

    # 20. V2 return-cost calculation & return-feasibility classification
    def test_v2_return_cost_and_feasibility_classification(self) -> None:
        syn_graph = {
            'nodes': [{'id': 'CHG'}, {'id': 'A'}, {'id': 'B'}, {'id': 'ISO'}],
            'edges': [
                {'from': 'CHG', 'to': 'A', 'length_m': 100.0},  # normal cost = 8.0
                {'from': 'CHG', 'to': 'B', 'length_m': 100.0},  # normal=8.0, slippery=10.0
                {'from': 'A', 'to': 'B', 'length_m': 50.0},     # normal cost = 4.0
                {'from': 'B', 'to': 'ISO', 'length_m': 20.0},   # blocked below
            ],
        }
        syn_cfg = {
            'charging_station': {'node_id': 'CHG'},
            'edge_conditions': {
                edge_key('CHG', 'B'): 'slippery',
                edge_key('B', 'ISO'): 'blocked',
            },
            'simulation_params': {
                'battery_cost_per_meter': 0.08,
                'slippery_battery_multiplier': 1.25,
            },
        }
        costs = compute_return_battery_costs(syn_graph, syn_cfg)
        self.assertEqual(costs['CHG'], 0.0)
        self.assertAlmostEqual(costs['A'], 8.0, places=4)
        self.assertAlmostEqual(costs['B'], 10.0, places=4)  # min(10.0 direct slippery, 8.0+4.0=12.0 via A)
        self.assertIsNone(costs['ISO'])

        # Exact 1.25 safety-margin boundary: A requires 8.0 * 1.25 = 10.0
        self.assertEqual(classify_return_feasibility('CHG', 0.01, costs), RETURN_SAFE)
        self.assertEqual(classify_return_feasibility('A', 10.0, costs), RETURN_SAFE)
        self.assertEqual(classify_return_feasibility('A', 9.9999, costs), RETURN_AT_RISK)
        self.assertEqual(classify_return_feasibility('A', 0.001, costs), RETURN_AT_RISK)
        self.assertEqual(classify_return_feasibility('ISO', 100.0, costs), RETURN_AT_RISK)

        # Continuous comparison distinguishes states inside same coarse CRITICAL category (1..19%)
        st_safe = deepcopy(self.env.get_state())
        # Pick a node with ~8-12% return cost (or use syn costs via mock state)
        mock_a_safe = {
            'robot': {'current_node_id': 'A', 'battery': 15.0, 'status': 'RUNNING'},
            'bins': st_safe['bins'],
        }
        mock_a_risk = {
            'robot': {'current_node_id': 'A', 'battery': 5.0, 'status': 'RUNNING'},
            'bins': st_safe['bins'],
        }
        enc_safe = encode_state(mock_a_safe, self.bin_order, costs)
        enc_risk = encode_state(mock_a_risk, self.bin_order, costs)
        self.assertEqual(enc_safe[1], 'CRITICAL')
        self.assertEqual(enc_risk[1], 'CRITICAL')
        self.assertEqual(enc_safe[3], RETURN_SAFE)
        self.assertEqual(enc_risk[3], RETURN_AT_RISK)
        self.assertEqual(encode_state(mock_a_safe, self.bin_order, costs), enc_safe)  # deterministic

    # 21. V3 greedy loop-breaker and RETURN_AT_RISK charger-progress guard
    def test_v3_greedy_loop_breaker_and_return_safety_guard(self) -> None:
        agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.0, seed=42)
        s_risk = ('B', 'CRITICAL', '11111', RETURN_AT_RISK)
        s_safe = ('B', 'LOW', '11111', RETURN_SAFE)
        valid_moves = [('MOVE', 'A'), ('MOVE', 'C')]

        # Normal greedy behavior unchanged when no intervention needed
        agent.Q_table[(s_safe, ('MOVE', 'A'))] = 5.0
        agent.Q_table[(s_safe, ('MOVE', 'C'))] = 1.0
        self.assertEqual(agent.select_greedy_safe_action(s_safe, valid_moves), ('MOVE', 'A'))

        # Greedy cycle broken when alternative exists
        self.assertEqual(
            agent.select_greedy_safe_action(s_safe, valid_moves, avoid_actions={('MOVE', 'A')}),
            ('MOVE', 'C'),
        )

        # Backtracking remains allowed when it is the only valid action
        self.assertEqual(
            agent.select_greedy_safe_action(s_safe, [('MOVE', 'A')], avoid_actions={('MOVE', 'A')}),
            ('MOVE', 'A'),
        )

        # RETURN_AT_RISK prioritizes charger-progress neighbor; RETURN_SAFE preserves all
        costs = {'CHG': 0.0, 'A': 5.0, 'B': 10.0, 'C': 15.0}
        self.assertEqual(
            apply_return_safety_guard(s_risk, valid_moves, costs, charger_node='CHG'),
            [('MOVE', 'A')],
        )
        self.assertEqual(
            apply_return_safety_guard(s_safe, valid_moves, costs, charger_node='CHG'),
            valid_moves,
        )

        # Fallback when no charger-progress neighbor exists remains non-empty and valid
        worse_only = [('MOVE', 'C')]
        self.assertEqual(
            apply_return_safety_guard(s_risk, worse_only, costs, charger_node='CHG'),
            worse_only,
        )

        # Never creates invalid/blocked/unaffordable actions (only subsets valid_actions)
        blocked_cfg = deepcopy(self.cfg)
        start = blocked_cfg['robot_start_node']
        nbrs = [e['to'] if e['from'] == start else e['from'] for e in self.graph['edges'] if e['from'] == start or e['to'] == start]
        if len(nbrs) >= 2:
            blocked_cfg['edge_conditions'][edge_key(start, nbrs[0])] = 'blocked'
            b_env = CampusEnvironment(self.graph, blocked_cfg, seed=42)
            masked = get_valid_agent_actions(b_env.get_state(), b_env.get_valid_actions())
            guarded = apply_return_safety_guard((nbrs[1], 'CRITICAL', '11111', RETURN_AT_RISK), masked, costs, charger_node='CHG')
            self.assertTrue(all(a in masked for a in guarded))


if __name__ == '__main__':
    unittest.main()
