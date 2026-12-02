"""Automated unit and integration tests for Phase 1B — Environment Simulation Core."""
from __future__ import annotations

from copy import deepcopy
import json
import unittest

from fastapi import HTTPException

from backend.api.main import (
    MoveBody,
    SimulationResetBody,
    sim_charge,
    sim_collect,
    sim_events,
    sim_move,
    sim_reset,
    sim_state,
)
from backend.environment.baseline_journey import run_rule_based_journey
from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import default_config, edge_key, load_graph


class TestPhase1BSimulation(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.env = CampusEnvironment(self.graph, self.cfg, seed=42)

    # --- 1. Robot State & Lifecycle ---
    def test_initial_state_and_serialization(self) -> None:
        state = self.env.get_state()
        robot = state['robot']
        self.assertEqual(robot['status'], SimulationStatus.READY.value)
        self.assertEqual(robot['battery'], 100.0)
        self.assertEqual(robot['battery_max'], 100.0)
        self.assertEqual(robot['battery_category'], 'VERY_HIGH')
        self.assertFalse(robot['low_battery'])
        self.assertEqual(robot['total_waste_collected'], 0.0)
        self.assertEqual(robot['current_node_id'], self.cfg['robot_start_node'])
        self.assertEqual(len(state['bins']), 5)
        serialized = json.dumps(state)
        self.assertIn('current_node_id', serialized)

    def test_reset_and_pause_resume(self) -> None:
        actions = self.env.get_valid_actions()
        nbr = actions['neighbors'][0]['node_id']
        self.env.move(nbr)
        self.env.pause()
        self.assertEqual(self.env.get_state()['robot']['status'], SimulationStatus.PAUSED.value)
        with self.assertRaises(ValueError):
            self.env.move(nbr)
        self.env.resume()
        self.assertEqual(self.env.get_state()['robot']['status'], SimulationStatus.RUNNING.value)
        reset_state = self.env.reset(seed=42)
        self.assertEqual(reset_state['robot']['status'], SimulationStatus.READY.value)
        self.assertEqual(reset_state['robot']['step_count'], 0)
        self.assertEqual(reset_state['robot']['battery'], 100.0)

    def test_max_steps_terminal_status(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['max_steps'] = 2
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }
        env = CampusEnvironment(self.graph, cfg, seed=1)
        n1 = env.get_valid_actions()['neighbors'][0]['node_id']
        env.move(n1)
        env.move(cfg['robot_start_node'])
        self.assertEqual(env.get_state()['robot']['status'], SimulationStatus.FAILED.value)
        with self.assertRaises(ValueError):
            env.charge()

    # --- 2. Graph-Based Movement & Battery ---
    def test_valid_move_and_distance_based_battery(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }
        env = CampusEnvironment(self.graph, cfg, seed=1)
        nbr = env.get_valid_actions()['neighbors'][0]
        res = env.move(nbr['node_id'])
        self.assertEqual(res['outcome'], 'success')
        self.assertEqual(res['actual_node'], nbr['node_id'])
        expected_cost = round(nbr['length_m'] * cfg['simulation_params']['battery_cost_per_meter'], 3)
        self.assertAlmostEqual(res['battery_used'], expected_cost, places=2)
        self.assertGreaterEqual(res['state']['robot']['battery'], 0.0)
        self.assertAlmostEqual(res['state']['robot']['total_distance_m'], nbr['length_m'], places=2)

    def test_reject_invalid_and_nonexistent_edges(self) -> None:
        with self.assertRaises(ValueError):
            self.env.move('nonexistent_node_id')
        with self.assertRaises(ValueError):
            self.env.move(self.env.get_state()['robot']['current_node_id'])
        start = self.env.get_state()['robot']['current_node_id']
        nbrs = {n['node_id'] for n in self.env.get_valid_actions()['neighbors']}
        distant = next(n['id'] for n in self.graph['nodes'] if n['id'] != start and n['id'] not in nbrs)
        with self.assertRaises(ValueError):
            self.env.move(distant)

    def test_blocked_edge_rejected(self) -> None:
        cfg = deepcopy(self.cfg)
        start = cfg['robot_start_node']
        nbr = self.env.get_valid_actions()['neighbors'][0]['node_id']
        cfg['edge_conditions'][edge_key(start, nbr)] = 'blocked'
        env = CampusEnvironment(self.graph, cfg, seed=42)
        with self.assertRaises(ValueError):
            env.move(nbr)

    def test_insufficient_battery_stops_movement_and_never_negative(self) -> None:
        cfg = deepcopy(self.cfg)
        # Put start away from charger with tiny battery so it cannot afford any move.
        start_alt = next(
            b['node_id'] for b in cfg['collection_points'] if b['node_id'] != cfg['charging_station']['node_id']
        )
        cfg['robot_start_node'] = start_alt
        cfg['simulation_params']['initial_battery'] = 0.01
        env = CampusEnvironment(self.graph, cfg, seed=1)
        nbr = env.get_valid_actions()['neighbors'][0]['node_id']
        with self.assertRaises(ValueError):
            env.move(nbr)
        state = env.get_state()
        self.assertGreaterEqual(state['robot']['battery'], 0.0)
        self.assertEqual(state['robot']['status'], SimulationStatus.BATTERY_DEPLETED.value)

    # --- 3. Stochastic Transitions ---
    def test_deterministic_seed_and_valid_diversions_excluding_blocked(self) -> None:
        cfg = deepcopy(self.cfg)
        # Force 100% diversion on normal edge and block one neighbour to verify exclusion.
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 0.0,
            'divert': 1.0,
            'stay': 0.0,
        }
        start = cfg['robot_start_node']
        nbrs = self.env.get_valid_actions()['neighbors']
        self.assertGreaterEqual(len(nbrs), 2)
        intended = nbrs[0]['node_id']
        if len(nbrs) >= 3:
            blocked_alt = nbrs[1]['node_id']
            cfg['edge_conditions'][edge_key(start, blocked_alt)] = 'blocked'
        else:
            blocked_alt = None

        env1 = CampusEnvironment(self.graph, cfg, seed=123)
        env2 = CampusEnvironment(self.graph, cfg, seed=123)
        r1 = env1.move(intended)
        r2 = env2.move(intended)
        self.assertEqual(r1['actual_node'], r2['actual_node'])
        self.assertEqual(r1['outcome'], 'divert')
        self.assertNotEqual(r1['actual_node'], intended)
        if blocked_alt:
            self.assertNotEqual(r1['actual_node'], blocked_alt)

    def test_slippery_edge_probability_and_multiplier(self) -> None:
        cfg = deepcopy(self.cfg)
        start = cfg['robot_start_node']
        nbr = self.env.get_valid_actions()['neighbors'][0]
        cfg['edge_conditions'][edge_key(start, nbr['node_id'])] = 'slippery'
        cfg['simulation_params']['slippery_transition_probs'] = {
            'success': 1.0,
            'divert': 0.0,
            'stay': 0.0,
        }
        env = CampusEnvironment(self.graph, cfg, seed=7)
        res = env.move(nbr['node_id'])
        expected = round(
            nbr['length_m']
            * cfg['simulation_params']['battery_cost_per_meter']
            * cfg['simulation_params']['slippery_battery_multiplier'],
            3,
        )
        self.assertAlmostEqual(res['battery_used'], expected, places=2)

    # --- 4. Waste Collection ---
    def test_waste_collection_and_no_duplicate_collection(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['collection_points'][0]['node_id'] = cfg['robot_start_node']
        env = CampusEnvironment(self.graph, cfg, seed=1)
        res = env.collect()
        self.assertGreater(res['collected_amount'], 0.0)
        self.assertEqual(len(res['state']['robot']['collection_history']), 1)
        self.assertAlmostEqual(
            res['state']['robot']['total_waste_collected'], res['collected_amount'], places=3
        )
        # Empty bin cannot be collected again.
        with self.assertRaises(ValueError):
            env.collect()
        # Move off bin_1 and verify collection is rejected at non-bin node.
        bin_nodes = {b['node_id'] for b in cfg['collection_points']}
        non_bin_nbr = next(
            (n['node_id'] for n in env.get_valid_actions()['neighbors'] if n['node_id'] not in bin_nodes),
            None,
        )
        if non_bin_nbr:
            cfg_mv = deepcopy(cfg)
            cfg_mv['simulation_params']['normal_transition_probs'] = {'success': 1.0, 'divert': 0.0, 'stay': 0.0}
            env_mv = CampusEnvironment(self.graph, cfg_mv, seed=1)
            env_mv.move(non_bin_nbr)
            with self.assertRaises(ValueError):
                env_mv.collect()

    # --- 5. Charging ---
    def test_charging_only_at_charger_and_capped_at_max(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['initial_battery'] = 60.0
        cfg['simulation_params']['normal_transition_probs'] = {'success': 1.0, 'divert': 0.0, 'stay': 0.0}
        env = CampusEnvironment(self.graph, cfg, seed=1)
        c1 = env.charge()
        self.assertEqual(c1['charged_amount'], 25.0)
        self.assertEqual(c1['battery'], 85.0)
        c2 = env.charge()
        self.assertEqual(c2['charged_amount'], 15.0)
        self.assertEqual(c2['battery'], 100.0)
        c3 = env.charge()
        self.assertEqual(c3['charged_amount'], 0.0)
        self.assertTrue(c3['already_full'])

        # Move away from charger and verify charge is rejected.
        nbr = env.get_valid_actions()['neighbors'][0]['node_id']
        env.move(nbr)
        with self.assertRaises(ValueError):
            env.charge()

    # --- 6. Rule-Based Journey ---
    def test_rule_based_journey_completes_all_bins(self) -> None:
        env = CampusEnvironment(self.graph, self.cfg, seed=42)
        summary = run_rule_based_journey(env)
        self.assertEqual(summary['status'], SimulationStatus.COMPLETED.value)
        self.assertEqual(summary['termination_reason'], 'all_bins_collected')
        self.assertEqual(summary['bins_collected'], 5)
        self.assertEqual(summary['total_waste_collected'], 100.0)
        self.assertGreater(summary['charging_count'], 0)
        self.assertGreater(summary['total_distance_m'], 0.0)

    def test_rule_based_unreachable_bin_terminates_honestly(self) -> None:
        cfg = deepcopy(self.cfg)
        b2 = cfg['collection_points'][1]['node_id']
        for e in self.graph['edges']:
            if e['from'] == b2 or e['to'] == b2:
                cfg['edge_conditions'][edge_key(e['from'], e['to'])] = 'blocked'
        env = CampusEnvironment(self.graph, cfg, seed=0)
        summary = run_rule_based_journey(env)
        self.assertEqual(summary['status'], SimulationStatus.FAILED.value)
        self.assertEqual(summary['termination_reason'], 'unreachable_bins_remaining')
        self.assertEqual(summary['bins_collected'], 4)

    def test_slippery_battery_cost_estimation_includes_multiplier(self) -> None:
        from backend.environment.baseline_journey import _build_walkable_nx
        cfg = deepcopy(self.cfg)
        e0 = self.graph['edges'][0]
        cfg['edge_conditions'][edge_key(e0['from'], e0['to'])] = 'slippery'
        env = CampusEnvironment(self.graph, cfg, seed=0)
        walkable = _build_walkable_nx(env)
        expected = round(
            e0['length_m']
            * cfg['simulation_params']['battery_cost_per_meter']
            * cfg['simulation_params']['slippery_battery_multiplier'],
            4,
        )
        self.assertAlmostEqual(walkable[e0['from']][e0['to']]['battery_cost'], expected, places=4)

    # --- 7. Simulation API Endpoints ---
    def test_simulation_api_endpoints(self) -> None:
        reset_res = sim_reset(SimulationResetBody(seed=42))
        self.assertEqual(reset_res['state']['robot']['status'], 'READY')
        st = sim_state()
        self.assertGreaterEqual(len(st['state']['bins']), 1)
        # Collect: succeeds if at a bin, otherwise returns 422
        if st['valid_actions']['can_collect']:
            col = sim_collect()
            self.assertGreater(col['collected_amount'], 0.0)
        with self.assertRaises(HTTPException) as ctx:
            sim_collect()
        self.assertEqual(ctx.exception.status_code, 422)
        # Charge: succeeds if at charger, otherwise returns 422
        if st['valid_actions']['can_charge']:
            chg = sim_charge()
            self.assertEqual(chg['battery'], 100.0)
        else:
            with self.assertRaises(HTTPException) as ctx_chg:
                sim_charge()
            self.assertEqual(ctx_chg.exception.status_code, 422)
        # Move to valid neighbour, then reject invalid move
        nbr = sim_state()['valid_actions']['neighbors'][0]['node_id']
        mv = sim_move(MoveBody(target_node_id=nbr))
        self.assertIn(mv['outcome'], ('success', 'divert', 'stay'))
        with self.assertRaises(HTTPException) as ctx2:
            sim_move(MoveBody(target_node_id='bad_node'))
        self.assertEqual(ctx2.exception.status_code, 422)
        events = sim_events(limit=10)['events']
        self.assertGreaterEqual(len(events), 2)


if __name__ == '__main__':
    unittest.main()
