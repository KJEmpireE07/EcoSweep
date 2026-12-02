"""Automated unit & integration tests for Phase 2.3 — Evaluation Engine."""
from __future__ import annotations

from copy import deepcopy
import csv
import json
from pathlib import Path
import tempfile
import unittest

from backend.environment.baseline_journey import run_rule_based_journey
from backend.environment.campus_env import CampusEnvironment, SimulationStatus, battery_category
from backend.environment.config_store import default_config, edge_key, load_graph
from backend.reinforcement_learning import (
    CheckpointError,
    CheckpointManager,
    EvaluationConfig,
    EvaluationEngine,
    QLearningAgent,
    RewardCalculator,
    compute_policy_aggregates,
)
from backend.reinforcement_learning.evaluation_engine import _RewardRecordingEnvProxy
from backend.reinforcement_learning.state_encoder import (
    RETURN_SAFE,
    compute_return_battery_costs,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
)


class TestPhase23EvaluationEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()

    def _write_synthetic_checkpoint(self, directory: str) -> Path:
        cm = CheckpointManager(directory)
        agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.05, min_epsilon=0.05, seed=42)
        start = self.cfg['robot_start_node']
        agent.Q_table[(start, 'VERY_HIGH', '11111', RETURN_SAFE), ('COLLECT',)] = 50.0
        return cm.save_final(agent, completed_episodes=2000, metadata={'synthetic': True})

    def test_missing_and_corrupt_checkpoints_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_cfg = EvaluationConfig(
                eval_episodes=2,
                checkpoint_path=str(Path(tmp) / 'missing.json'),
                output_dir=tmp,
            )
            with self.assertRaises(CheckpointError):
                EvaluationEngine(missing_cfg, self.graph, self.cfg).evaluate(save_reports=False)

            corrupt_path = Path(tmp) / 'corrupt.json'
            corrupt_path.write_text('{bad json', encoding='utf-8')
            corrupt_cfg = EvaluationConfig(
                eval_episodes=2,
                checkpoint_path=str(corrupt_path),
                output_dir=tmp,
            )
            with self.assertRaises(CheckpointError):
                EvaluationEngine(corrupt_cfg, self.graph, self.cfg).evaluate(save_reports=False)

            # Incomplete training checkpoint (< 2000 episodes) rejected by default
            cm = CheckpointManager(tmp)
            agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.5, min_epsilon=0.05, seed=42)
            partial_ckpt = cm.save_final(agent, completed_episodes=500)
            partial_cfg = EvaluationConfig(
                eval_episodes=2,
                checkpoint_path=str(partial_ckpt),
                output_dir=tmp,
            )
            with self.assertRaises(CheckpointError):
                EvaluationEngine(partial_cfg, self.graph, self.cfg).evaluate(save_reports=False)

    def test_reproducibility_q_table_immutability_and_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            ckpt1 = self._write_synthetic_checkpoint(tmp1)
            ckpt2 = self._write_synthetic_checkpoint(tmp2)

            cfg1 = EvaluationConfig(
                eval_episodes=4,
                eval_seed_start=10000,
                checkpoint_path=str(ckpt1),
                output_dir=str(Path(tmp1) / 'out'),
            )
            cfg2 = EvaluationConfig(
                eval_episodes=4,
                eval_seed_start=10000,
                checkpoint_path=str(ckpt2),
                output_dir=str(Path(tmp2) / 'out'),
            )

            eng1 = EvaluationEngine(cfg1, self.graph, self.cfg)
            eng2 = EvaluationEngine(cfg2, self.graph, self.cfg)
            rep1 = eng1.evaluate(save_reports=True)
            rep2 = eng2.evaluate(save_reports=True)

            self.assertEqual(rep1['q_learning'], rep2['q_learning'])
            self.assertEqual(rep1['baseline'], rep2['baseline'])
            self.assertEqual(rep1['episodes'], rep2['episodes'])
            self.assertEqual(len(rep1['episodes']), 8)  # 4 paired episodes * 2 policies
            # Verify six-category keys round-trip cleanly through CheckpointManager
            cm_six = CheckpointManager(tmp1)
            loaded_six = cm_six.load_checkpoint(ckpt1)
            self.assertIn((self.cfg['robot_start_node'], 'VERY_HIGH', '11111', RETURN_SAFE), {k[0] for k in loaded_six['q_table']})

            # Verify RewardCalculator charging thresholds (<30% safe arrival, HIGH=0.0, VERY_HIGH=-3.0)
            rc = RewardCalculator()
            from backend.reinforcement_learning import EpisodeRewardTracker
            charger = self.cfg['charging_station']['node_id']
            tr = EpisodeRewardTracker()
            s_prev = {'robot': {'current_node_id': 'N_OTHER', 'battery': 28.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            s_arr = {'robot': {'current_node_id': charger, 'battery': 25.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            self.assertEqual(rc.compute_reward(s_prev, ('MOVE', charger), {'outcome': 'success'}, s_arr, tr), 4.0)
            s_high = {'robot': {'current_node_id': charger, 'battery': 70.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            s_high_after = {'robot': {'current_node_id': charger, 'battery': 95.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            self.assertEqual(rc.compute_reward(s_high, ('CHARGE',), {'charged_amount': 25.0}, s_high_after, tr), 0.0)
            s_vhigh = {'robot': {'current_node_id': charger, 'battery': 80.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            s_vhigh_after = {'robot': {'current_node_id': charger, 'battery': 100.0, 'battery_max': 100.0, 'status': 'RUNNING'}, 'charging_station': {'node_id': charger}}
            self.assertEqual(rc.compute_reward(s_vhigh, ('CHARGE',), {'charged_amount': 20.0}, s_vhigh_after, tr), -3.0)

            # Verify all three report artifacts exist and are valid
            json_path = Path(rep1['report_paths']['json_path'])
            csv_path = Path(rep1['report_paths']['csv_path'])
            txt_path = Path(rep1['report_paths']['txt_path'])
            self.assertTrue(json_path.exists())
            self.assertTrue(csv_path.exists())
            self.assertTrue(txt_path.exists())

            parsed_json = json.loads(json_path.read_text(encoding='utf-8'))
            self.assertEqual(len(parsed_json['episodes']), 8)
            with csv_path.open('r', encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 8)
            self.assertIn('bin_collection_rate', rows[0])
            self.assertNotIn('completion_rate', rows[0])
            txt_content = txt_path.read_text(encoding='utf-8')
            self.assertIn('EcoSweep Phase 2.3 Evaluation Comparison Summary', txt_content)
            self.assertIn('Q-Learning', txt_content)
            self.assertIn('Baseline', txt_content)

    def test_q_table_immutability_guard_detects_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = self._write_synthetic_checkpoint(tmp)
            cfg = EvaluationConfig(eval_episodes=2, checkpoint_path=str(ckpt), output_dir=tmp)
            eng = EvaluationEngine(cfg, self.graph, self.cfg)
            agent, _ = eng._load_frozen_agent()
            self.assertEqual(agent.epsilon, 0.0)
            before = dict(agent.Q_table)
            eng._run_q_episode(agent, episode_idx=0, seed=10000)
            self.assertEqual(agent.Q_table, before)
            self.assertEqual(agent.epsilon, 0.0)

    def test_greedy_action_selection_uses_highest_q(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cm = CheckpointManager(tmp)
            agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=1.0, min_epsilon=0.05, seed=42)
            cfg_local = deepcopy(self.cfg)
            cfg_local['collection_points'][0]['node_id'] = cfg_local['robot_start_node']
            env = CampusEnvironment(self.graph, cfg_local, seed=10000)
            st = env.get_state()
            return_costs = compute_return_battery_costs(self.graph, cfg_local)
            s0 = encode_state(st, get_bin_order(st['bins']), return_costs)
            valid_actions = get_valid_agent_actions(st, env.get_valid_actions())
            competing_move = next(a for a in valid_actions if a[0] == 'MOVE')

            agent.Q_table[(s0, competing_move)] = 5.0
            agent.Q_table[(s0, ('COLLECT',))] = 99.0
            ckpt = cm.save_final(agent, completed_episodes=2000)

            cfg = EvaluationConfig(eval_episodes=1, checkpoint_path=str(ckpt), output_dir=tmp)
            eng = EvaluationEngine(cfg, self.graph, cfg_local)
            loaded_agent, _ = eng._load_frozen_agent()
            self.assertEqual(loaded_agent.epsilon, 0.0)
            self.assertEqual(loaded_agent.select_action(s0, valid_actions), ('COLLECT',))

            rec = eng._run_q_episode(loaded_agent, episode_idx=0, seed=10000)
            self.assertGreaterEqual(rec['bins_collected'], 1)

    def test_aggregate_metrics_and_population_std(self) -> None:
        sample = [
            {
                'status': 'COMPLETED',
                'termination_reason': 'all_bins_collected',
                'total_reward': 10.0,
                'steps': 100,
                'distance_m': 1000.0,
                'final_battery': 40.0,
                'charging_actions': 2,
            },
            {
                'status': 'BATTERY_DEPLETED',
                'termination_reason': 'battery_depleted',
                'total_reward': -50.0,
                'steps': 60,
                'distance_m': 800.0,
                'final_battery': 0.0,
                'charging_actions': 0,
            },
        ]
        agg = compute_policy_aggregates(sample)
        self.assertEqual(agg['completion_rate'], 0.5)
        self.assertEqual(agg['battery_depletion_rate'], 0.5)
        self.assertEqual(agg['avg_reward'], -20.0)
        self.assertEqual(agg['std_reward'], 30.0)  # pstdev([10, -50]) == 30.0
        self.assertEqual(agg['std_steps'], 20.0)   # pstdev([100, 60]) == 20.0
        self.assertEqual(agg['failure_reason_breakdown'], {'battery_depleted': 1})

        # Single-episode edge case returns 0.0 for std
        agg_one = compute_policy_aggregates([sample[0]])
        self.assertEqual(agg_one['std_reward'], 0.0)
        self.assertEqual(agg_one['std_steps'], 0.0)

    def test_reward_proxy_parity_completed_depleted_and_failed(self) -> None:
        rc = RewardCalculator()

        # 1. COMPLETED episode (1 bin at start)
        cfg_ok = deepcopy(self.cfg)
        cfg_ok['collection_points'][0]['node_id'] = cfg_ok['robot_start_node']
        cfg_ok['collection_points'] = [cfg_ok['collection_points'][0]]
        proxy_ok = _RewardRecordingEnvProxy(CampusEnvironment(self.graph, cfg_ok, seed=1), rc)
        proxy_ok.reset(seed=1)
        res_ok = run_rule_based_journey(proxy_ok)
        self.assertEqual(res_ok['status'], SimulationStatus.COMPLETED.value)
        self.assertEqual(proxy_ok.total_reward, 50.0)

        # 2. BATTERY_DEPLETED episode
        cfg_dep = deepcopy(self.cfg)
        cfg_dep['robot_start_node'] = cfg_dep['collection_points'][1]['node_id']
        cfg_dep['simulation_params']['initial_battery'] = 0.05
        proxy_dep = _RewardRecordingEnvProxy(CampusEnvironment(self.graph, cfg_dep, seed=1), rc)
        proxy_dep.reset(seed=1)
        with self.assertRaises(ValueError):
            proxy_dep.move(proxy_dep.get_valid_actions()['neighbors'][0]['node_id'])
        # Force explicit terminate to verify exactly-once penalty via proxy
        proxy_dep.terminate(SimulationStatus.BATTERY_DEPLETED, 'battery_depleted')
        self.assertEqual(proxy_dep.total_reward, -50.0)
        proxy_dep.terminate(SimulationStatus.BATTERY_DEPLETED, 'battery_depleted')
        self.assertEqual(proxy_dep.total_reward, -50.0)

        # 3. FAILED (unreachable_bins_remaining) episode via baseline: exact parity with events
        cfg_fail = deepcopy(self.cfg)
        b2 = cfg_fail['collection_points'][1]['node_id']
        for e in self.graph['edges']:
            if e['from'] == b2 or e['to'] == b2:
                cfg_fail['edge_conditions'][edge_key(e['from'], e['to'])] = 'blocked'
        proxy_fail = _RewardRecordingEnvProxy(CampusEnvironment(self.graph, cfg_fail, seed=0), rc)
        proxy_fail.reset(seed=0)
        res_fail = run_rule_based_journey(proxy_fail)
        self.assertEqual(res_fail['status'], SimulationStatus.FAILED.value)
        self.assertEqual(res_fail['termination_reason'], 'unreachable_bins_remaining')

        expected_r = 0.0
        charger = cfg_fail['charging_station']['node_id']
        charger_rewarded = False
        for ev in proxy_fail.get_events(limit=1000):
            if ev['type'] == 'move':
                if ev['actual_node'] != charger:
                    charger_rewarded = False
                expected_r += rc.config.move_success if ev['outcome'] == 'success' else rc.config.move_failed
                if (
                    ev['from_node'] != charger
                    and ev['actual_node'] == charger
                    and 0.0 < ev['battery_after'] < 30.0
                    and not charger_rewarded
                ):
                    expected_r += rc.config.safe_charger_low_battery
                    charger_rewarded = True
            elif ev['type'] == 'collect':
                expected_r += rc.config.collect_bin
            elif ev['type'] == 'charge':
                pre_battery = round(float(ev['battery_after']) - float(ev['charged_amount']), 4)
                if (
                    ev['node_id'] == charger
                    and not ev.get('already_full', False)
                    and pre_battery > 0.0
                    and float(ev['charged_amount']) > 0.0
                    and float(ev['battery_after']) > pre_battery
                ):
                    expected_r += {
                        'CRITICAL': rc.config.charge_critical,
                        'LOW': rc.config.charge_low,
                        'MEDIUM': rc.config.charge_medium,
                        'HIGH': rc.config.charge_high,
                        'VERY_HIGH': rc.config.charge_very_high,
                    }.get(battery_category(pre_battery), 0.0)
        expected_r += rc.config.incomplete_task  # applied exactly once
        self.assertTrue(proxy_fail.tracker.terminal_penalty_applied)
        self.assertAlmostEqual(proxy_fail.total_reward, expected_r, places=6)

    def test_v4_conservative_loop_detection_branch_return_divert_and_reset(self) -> None:
        # Graph: CHG -- A -- B (bin_1), and A -- C (branch)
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
        syn_cfg = deepcopy(self.cfg)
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
        syn_cfg['edge_conditions'] = {}
        syn_cfg['simulation_params']['normal_transition_probs'] = {'success': 1.0, 'divert': 0.0, 'stay': 0.0}

        with tempfile.TemporaryDirectory() as tmp:
            cm = CheckpointManager(tmp)
            agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.0, min_epsilon=0.0, seed=42)
            # Persistent 2-node loop CHG <-> A (5.0 > 1.0) must be broken after 6 transitions,
            # allowing A -> B (1.0) -> COLLECT (50.0) to complete!
            agent.Q_table[(('CHG', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'A'))] = 5.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'CHG'))] = 5.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B'))] = 1.0
            agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'C'))] = 0.5
            agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
            ckpt = cm.save_final(agent, completed_episodes=2000)

            cfg = EvaluationConfig(eval_episodes=2, eval_seed_start=10000, checkpoint_path=str(ckpt), output_dir=tmp)
            eng = EvaluationEngine(cfg, syn_graph, syn_cfg)
            loaded, _ = eng._load_frozen_agent()

            rec1 = eng._run_q_episode(loaded, episode_idx=0, seed=10000)
            rec2 = eng._run_q_episode(loaded, episode_idx=1, seed=10000)
            self.assertEqual(rec1['status'], SimulationStatus.COMPLETED.value)
            # 6 intentional transitions (CHG<->A) + 1 break (A->B) + 1 COLLECT = 8 steps
            self.assertEqual(rec1['steps'], 8)
            self.assertEqual(rec1, {**rec2, 'episode_index': 0})

            # Single backtrack / branch return (C -> A -> C or A -> C -> A) is NOT blocked:
            # Start at C (HIGH), go C->A, A->C (1 backtrack, allowed at VERY_HIGH? Use MEDIUM vs HIGH):
            # Test directly with A->C (when HIGH) then C->A, then A->B (at CHG/hub)
            br_cfg = deepcopy(syn_cfg)
            br_cfg['robot_start_node'] = 'C'
            br_eng = EvaluationEngine(cfg, syn_graph, br_cfg)
            br_agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.0, min_epsilon=0.0, seed=42)
            # C -> A (5.0), A -> B (10.0), B -> COLLECT (50.0): single path, no intervention
            br_agent.Q_table[(('C', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'A'))] = 5.0
            br_agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B'))] = 10.0
            br_agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
            rec_br = br_eng._run_q_episode(br_agent, episode_idx=0, seed=10002)
            self.assertEqual(rec_br['status'], SimulationStatus.COMPLETED.value)
            self.assertEqual(rec_br['steps'], 3)

            # Stochastic diversion must NOT cause false loop detection or block returning
            div_cfg = deepcopy(syn_cfg)
            div_cfg['robot_start_node'] = 'A'
            div_cfg['simulation_params']['normal_transition_probs'] = {'success': 0.0, 'divert': 1.0, 'stay': 0.0}
            div_eng = EvaluationEngine(cfg, syn_graph, div_cfg)
            div_agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.0, min_epsilon=0.0, seed=42)
            div_agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'CHG'))] = 5.0
            div_agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
            rec_div = div_eng._run_q_episode(div_agent, episode_idx=0, seed=10001)
            self.assertEqual(rec_div['status'], SimulationStatus.COMPLETED.value)


if __name__ == '__main__':
    unittest.main()
