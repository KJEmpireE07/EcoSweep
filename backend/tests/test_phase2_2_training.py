"""Automated unit & integration tests for Phase 2.2 — Training Engine."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.state_encoder import RETURN_AT_RISK, RETURN_SAFE
from backend.reinforcement_learning import (
    CheckpointError,
    CheckpointManager,
    EpisodeRewardTracker,
    LinearEpsilonScheduler,
    QLearningAgent,
    RewardCalculator,
    TrainingConfig,
    TrainingEngine,
)


def _mock_state(
    node_id: str,
    battery: float,
    charger_node: str,
    status: str = 'RUNNING',
    reason: str | None = None,
    remaining_bins: int = 5,
) -> dict:
    return {
        'robot': {
            'current_node_id': node_id,
            'battery': battery,
            'battery_max': 100.0,
            'status': status,
            'termination_reason': reason,
        },
        'charging_station': {'node_id': charger_node, 'label': 'Charging station'},
        'remaining_bins_count': remaining_bins,
    }


class TestPhase22TrainingEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.rc = RewardCalculator()
        self.charger = self.cfg['charging_station']['node_id']

    # 1–3. Collection rewards, final-bin bonus, no repeated collection reward
    def test_collection_rewards_and_no_repeat(self) -> None:
        tracker = EpisodeRewardTracker()
        s_prev = _mock_state('N1', 80.0, self.charger, remaining_bins=2)
        s_next_1 = _mock_state('N1', 80.0, self.charger, remaining_bins=1)
        r1 = self.rc.compute_reward(
            s_prev, ('COLLECT',), {'bin_id': 'bin_1', 'collected_amount': 20.0}, s_next_1, tracker
        )
        self.assertEqual(r1, 20.0)

        # Duplicate collection on same bin_id earns 0.0
        r_dup = self.rc.compute_reward(
            s_prev, ('COLLECT',), {'bin_id': 'bin_1', 'collected_amount': 20.0}, s_next_1, tracker
        )
        self.assertEqual(r_dup, 0.0)

        # Final pending bin earns +20 + 30 = +50
        s_next_final = _mock_state(
            'N2', 70.0, self.charger, status='COMPLETED', reason='all_bins_collected', remaining_bins=0
        )
        r_final = self.rc.compute_reward(
            s_next_1, ('COLLECT',), {'bin_id': 'bin_2', 'collected_amount': 20.0}, s_next_final, tracker
        )
        self.assertEqual(r_final, 50.0)

    # 4. Successful and failed movement rewards
    def test_movement_rewards(self) -> None:
        tracker = EpisodeRewardTracker()
        s_prev = _mock_state('N1', 80.0, self.charger)
        s_next = _mock_state('N2', 78.0, self.charger)
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'success'}, s_next, tracker),
            -1.0,
        )
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'divert'}, s_next, tracker),
            -3.0,
        )
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'stay'}, s_prev, tracker),
            -3.0,
        )

    # 5–7. Terminal penalties (battery depletion, unreachable, max steps) awarded once
    def test_terminal_penalties_awarded_once(self) -> None:
        t1 = EpisodeRewardTracker()
        s_prev = _mock_state('N1', 1.0, self.charger)
        s_dep = _mock_state('N2', 0.0, self.charger, status='BATTERY_DEPLETED', reason='battery_depleted')
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'success'}, s_dep, t1),
            -51.0,  # -1 move + -50 battery depletion
        )
        # Subsequent call in same episode must NOT stack another terminal penalty
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'success'}, s_dep, t1),
            -1.0,
        )

        t2 = EpisodeRewardTracker()
        s_max = _mock_state('N2', 40.0, self.charger, status='FAILED', reason='max_steps_reached')
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'success'}, s_max, t2),
            -31.0,  # -1 move + -30 max steps
        )

        t3 = EpisodeRewardTracker()
        s_inc = _mock_state('N2', 40.0, self.charger, status='FAILED', reason='unreachable_bins_remaining')
        self.assertEqual(
            self.rc.compute_reward(s_prev, ('MOVE', 'N2'), {'outcome': 'success'}, s_inc, t3),
            -31.0,  # -1 move + -30 incomplete task
        )

    # 8–10. Safe charger reward (+5 once per visit <30%) and 6-category charging rewards
    def test_charging_rewards_and_penalties(self) -> None:
        tracker = EpisodeRewardTracker()
        s_away_low = _mock_state('N_OTHER', 20.0, self.charger)
        s_at_low = _mock_state(self.charger, 18.0, self.charger)

        # Arriving at charger with LOW battery (< 30%) -> -1 move + 5 safe charger = +4
        r_arrive = self.rc.compute_reward(
            s_away_low, ('MOVE', self.charger), {'outcome': 'success'}, s_at_low, tracker
        )
        self.assertEqual(r_arrive, 4.0)

        # Staying at charger on failed move does NOT repeat +5
        r_stay = self.rc.compute_reward(
            s_at_low, ('MOVE', 'N_OTHER'), {'outcome': 'stay'}, s_at_low, tracker
        )
        self.assertEqual(r_stay, -3.0)

        # Category-dependent CHARGE rewards using pre-charge battery category:
        # CRITICAL (19.0% -> 44.0% MEDIUM) => +4.0
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 19.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 44.0, self.charger),
                tracker,
            ),
            4.0,
        )
        # LOW (20.0% -> 45.0% MEDIUM, and 39.0% -> 64.0% HIGH) => +2.0
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 20.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 45.0, self.charger),
                tracker,
            ),
            2.0,
        )
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 39.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 64.0, self.charger),
                tracker,
            ),
            2.0,
        )
        # MEDIUM (40.0% -> 65.0% HIGH) => 0.0
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 40.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 65.0, self.charger),
                tracker,
            ),
            0.0,
        )
        # HIGH (75.0% -> 100.0% VERY_HIGH) => 0.0 (uses pre-charge HIGH, not post-charge VERY_HIGH)
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 75.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 100.0, self.charger),
                tracker,
            ),
            0.0,
        )
        # VERY_HIGH (80.0% -> 100.0% VERY_HIGH) => -3.0
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 80.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 20.0, 'already_full': False},
                _mock_state(self.charger, 100.0, self.charger),
                tracker,
            ),
            -3.0,
        )

        # Failed, invalid, zero-gain, or away-from-charger CHARGE receives 0.0
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 100.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 0.0, 'already_full': True},
                _mock_state(self.charger, 100.0, self.charger),
                tracker,
            ),
            0.0,
        )
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 15.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 0.0, 'already_full': False},
                _mock_state(self.charger, 15.0, self.charger),
                tracker,
            ),
            0.0,
        )
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state('N_OTHER', 15.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state('N_OTHER', 40.0, self.charger),
                tracker,
            ),
            0.0,
        )
        self.assertEqual(
            self.rc.compute_reward(
                _mock_state(self.charger, 0.0, self.charger),
                ('CHARGE',),
                {'charged_amount': 25.0, 'already_full': False},
                _mock_state(self.charger, 25.0, self.charger),
                tracker,
            ),
            0.0,
        )

    # 11–12 & 17–20. TrainingEngine: Q-table retained, env reset, metrics, rolling, stochasticity, reproducibility
    def test_training_engine_preserves_q_table_resets_env_and_is_reproducible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            cfg1 = TrainingConfig(
                episodes=6,
                decay_episodes=4,
                checkpoint_interval=3,
                rolling_window=3,
                seed=42,
                checkpoint_dir=tmp1,
            )
            cfg2 = TrainingConfig(
                episodes=6,
                decay_episodes=4,
                checkpoint_interval=3,
                rolling_window=3,
                seed=42,
                checkpoint_dir=tmp2,
            )
            env1 = CampusEnvironment(self.graph, deepcopy(self.cfg), seed=42)
            env2 = CampusEnvironment(self.graph, deepcopy(self.cfg), seed=42)
            eng1 = TrainingEngine(env=env1, config=cfg1)
            eng2 = TrainingEngine(env=env2, config=cfg2)

            summary1 = eng1.train(save_outputs=True)
            summary2 = eng2.train(save_outputs=True)

            self.assertEqual(summary1['episodes_completed'], 6)
            self.assertGreater(summary1['q_table_size'], 0)
            self.assertEqual(eng1.agent.Q_table, eng2.agent.Q_table)
            self.assertEqual(eng1.history, eng2.history)
            for (state_key, _) in eng1.agent.Q_table:
                self.assertEqual(len(state_key), 4)
                self.assertIn(state_key[3], {RETURN_SAFE, RETURN_AT_RISK})

            # Verify every episode terminated and recorded rolling averages matching rolling_window=3
            for rec in eng1.history:
                self.assertIn(rec['status'], {'COMPLETED', 'BATTERY_DEPLETED', 'FAILED'})
                self.assertIn('rolling_avg_reward_3', rec)
                self.assertIn('rolling_completion_rate_3', rec)
                self.assertNotIn('rolling_avg_reward_100', rec)
                self.assertIn('epsilon', rec)
            self.assertIn('final_rolling_avg_reward_3', summary1)

            # Verify checkpoints and training_history.json were written
            self.assertTrue((Path(tmp1) / 'q_table_latest.json').exists())
            self.assertTrue((Path(tmp1) / 'q_table_final.json').exists())
            self.assertTrue((Path(tmp1) / 'training_history.json').exists())

    # 13. Epsilon decay reference values and minimum clamp
    def test_epsilon_scheduler_reference_values(self) -> None:
        sched = LinearEpsilonScheduler(initial_epsilon=1.0, min_epsilon=0.05, decay_episodes=1600)
        self.assertAlmostEqual(sched.get_epsilon(0), 1.0000, places=4)
        self.assertAlmostEqual(sched.get_epsilon(400), 0.7625, places=4)
        self.assertAlmostEqual(sched.get_epsilon(800), 0.5250, places=4)
        self.assertAlmostEqual(sched.get_epsilon(1200), 0.2875, places=4)
        self.assertAlmostEqual(sched.get_epsilon(1600), 0.0500, places=4)
        self.assertAlmostEqual(sched.get_epsilon(2000), 0.0500, places=4)

    # 14–16. Checkpoint save/load round trip, corrupt/missing handling, intervals
    def test_checkpoint_roundtrip_and_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cm = CheckpointManager(tmp)
            agent = QLearningAgent(alpha=0.1, gamma=0.9, epsilon=0.5, seed=7)
            agent.Q_table[(('N1', 'HIGH', '11111', RETURN_SAFE), ('MOVE', 'N2'))] = -1.25
            agent.Q_table[(('N2', 'LOW', '10101', RETURN_AT_RISK), ('COLLECT',))] = 19.75

            cm.save_final(agent, completed_episodes=200, metadata={'note': 'test'})
            loaded = cm.load_checkpoint(cm.final_path)
            self.assertEqual(loaded['completed_episodes'], 200)
            self.assertEqual(loaded['q_table'], agent.Q_table)

            # Deterministic serialization
            raw_text_1 = cm.final_path.read_text(encoding='utf-8')
            cm.save_final(agent, completed_episodes=200, metadata={'note': 'test'})
            self.assertEqual(cm.final_path.read_text(encoding='utf-8'), raw_text_1)

            # Legacy 3-element state tuple rejected
            legacy_path = Path(tmp) / 'legacy_v1.json'
            legacy_path.write_text(
                json.dumps({'completed_episodes': 1, 'q_table': [{'state': ['N1', 'HIGH', '11111'], 'action': ['COLLECT'], 'q_value': 1.0}]}),
                encoding='utf-8',
            )
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(legacy_path)

            # Invalid return_feasibility value rejected
            bad_rf_path = Path(tmp) / 'bad_rf.json'
            bad_rf_path.write_text(
                json.dumps({'completed_episodes': 1, 'q_table': [{'state': ['N1', 'HIGH', '11111', 'MAYBE_SAFE'], 'action': ['COLLECT'], 'q_value': 1.0}]}),
                encoding='utf-8',
            )
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(bad_rf_path)

            # Missing file raises CheckpointError
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(Path(tmp) / 'does_not_exist.json')

            # Corrupt JSON raises CheckpointError
            corrupt_path = Path(tmp) / 'corrupt.json'
            corrupt_path.write_text('{not valid json', encoding='utf-8')
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(corrupt_path)

            # Invalid schema raises CheckpointError
            bad_schema = Path(tmp) / 'bad_schema.json'
            bad_schema.write_text(json.dumps({'q_table': [{'state': ['bad'], 'action': [], 'q_value': 'x'}]}), encoding='utf-8')
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(bad_schema)

            # Non-finite Q-values (NaN, Infinity, -Infinity) raise CheckpointError
            for bad_val in ('NaN', 'Infinity', '-Infinity'):
                nf_path = Path(tmp) / f'nf_{bad_val}.json'
                nf_path.write_text(
                    f'{{"completed_episodes": 1, "q_table": [{{"state": ["N1", "HIGH", "11111", "RETURN_SAFE"], "action": ["COLLECT"], "q_value": {bad_val}}}]}}',
                    encoding='utf-8',
                )
                with self.assertRaises(CheckpointError):
                    cm.load_checkpoint(nf_path)

            # Duplicate state-action entries raise CheckpointError
            dup_path = Path(tmp) / 'dup.json'
            entry = {'state': ['N1', 'HIGH', '11111'], 'action': ['COLLECT'], 'q_value': 5.0}
            dup_path.write_text(json.dumps({'completed_episodes': 1, 'q_table': [entry, entry]}), encoding='utf-8')
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(dup_path)

            # Malformed completed_episodes raises CheckpointError
            bad_ep_path = Path(tmp) / 'bad_ep.json'
            bad_ep_path.write_text(json.dumps({'completed_episodes': 'oops', 'q_table': []}), encoding='utf-8')
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(bad_ep_path)

    # 18–19. Empty-action handling and stochastic diversion next state in TrainingEngine
    def test_training_engine_uses_actual_stochastic_destination(self) -> None:
        cfg = deepcopy(self.cfg)
        cfg['simulation_params']['normal_transition_probs'] = {
            'success': 0.0,
            'divert': 1.0,
            'stay': 0.0,
        }
        cfg['simulation_params']['max_steps'] = 1
        with tempfile.TemporaryDirectory() as tmp:
            env = CampusEnvironment(self.graph, cfg, seed=123)
            tcfg = TrainingConfig(episodes=1, seed=123, checkpoint_dir=tmp)
            eng = TrainingEngine(env=env, config=tcfg)
            rec = eng.run_episode(0)
            self.assertEqual(rec['status'], SimulationStatus.FAILED.value)
            self.assertEqual(rec['termination_reason'], 'max_steps_reached')
            self.assertEqual(len(eng.agent.Q_table), 1)

    def test_no_valid_actions_empty_list_and_select_none_paths(self) -> None:
        # Path 1: Initial state has no valid actions -> -30 penalty without fabricated Q-update
        cfg = deepcopy(self.cfg)
        start = cfg['collection_points'][1]['node_id']  # bin_2
        cfg['robot_start_node'] = start
        cfg['collection_points'] = [cfg['collection_points'][1]]
        for e in self.graph['edges']:
            if e['from'] == start or e['to'] == start:
                ek = '|'.join(sorted((e['from'], e['to'])))
                cfg['edge_conditions'][ek] = 'blocked'
        cfg['collection_points'][0]['waste_quantity'] = 0.0

        with tempfile.TemporaryDirectory() as tmp:
            env = CampusEnvironment(self.graph, cfg, seed=1)
            eng = TrainingEngine(env=env, config=TrainingConfig(episodes=1, seed=1, checkpoint_dir=tmp))
            rec = eng.run_episode(0)
            self.assertEqual(rec['status'], SimulationStatus.FAILED.value)
            self.assertEqual(rec['termination_reason'], 'no_valid_actions')
            self.assertEqual(rec['total_reward'], -30.0)
            self.assertEqual(len(eng.agent.Q_table), 0)

        # Path 2: A transition followed by no valid actions receives EXACTLY ONE update with done=True and -30 penalty
        class SpyAgent(QLearningAgent):
            def __init__(self) -> None:
                super().__init__(alpha=0.1, gamma=0.9, epsilon=0.0, seed=1)
                self.update_calls: list[dict] = []

            def select_action(self, state, valid_actions):
                return ('COLLECT',) if ('COLLECT',) in valid_actions else valid_actions[0]

            def update(self, state, action, reward, next_state, next_valid_actions, done=False):
                self.update_calls.append({
                    'state': state,
                    'action': action,
                    'reward': reward,
                    'next_valid_actions': list(next_valid_actions),
                    'done': done,
                })
                return super().update(state, action, reward, next_state, next_valid_actions, done=done)

        cfg_trap = deepcopy(self.cfg)
        trap_node = cfg_trap['charging_station']['node_id']  # at charger with 100% battery
        cfg_trap['robot_start_node'] = trap_node
        # Explicitly colocate bin_1 at charger + keep bin_2 elsewhere so collecting bin_1 does not COMPLETE episode
        cfg_trap['collection_points'][0]['node_id'] = trap_node
        cfg_trap['collection_points'] = [cfg_trap['collection_points'][0], cfg_trap['collection_points'][1]]
        for e in self.graph['edges']:
            if e['from'] == trap_node or e['to'] == trap_node:
                ek = '|'.join(sorted((e['from'], e['to'])))
                cfg_trap['edge_conditions'][ek] = 'blocked'

        with tempfile.TemporaryDirectory() as tmp:
            env_trap = CampusEnvironment(self.graph, cfg_trap, seed=1)
            spy = SpyAgent()
            eng_trap = TrainingEngine(
                env=env_trap,
                agent=spy,
                config=TrainingConfig(episodes=1, seed=1, checkpoint_dir=tmp),
            )
            rec_trap = eng_trap.run_episode(0)
            self.assertEqual(rec_trap['status'], SimulationStatus.FAILED.value)
            self.assertEqual(rec_trap['termination_reason'], 'no_valid_actions')
            self.assertEqual(len(spy.update_calls), 1)
            call = spy.update_calls[0]
            self.assertEqual(call['action'], ('COLLECT',))
            self.assertTrue(call['done'])
            self.assertEqual(call['next_valid_actions'], [])
            # +20 collect + -30 incomplete_task = -10.0
            self.assertEqual(call['reward'], -10.0)
            self.assertEqual(rec_trap['total_reward'], -10.0)

        # Path 3: select_action() returns None after 1 normal step -> terminates cleanly without double-update
        class NullAfterFirstAgent(QLearningAgent):
            def __init__(self) -> None:
                super().__init__(alpha=0.1, gamma=0.9, epsilon=0.0, seed=1)
                self.calls = 0
                self.update_calls = 0

            def select_action(self, state, valid_actions):
                self.calls += 1
                if self.calls == 1:
                    return valid_actions[0]
                return None

            def update(self, state, action, reward, next_state, next_valid_actions, done=False):
                self.update_calls += 1
                return super().update(state, action, reward, next_state, next_valid_actions, done=done)

        with tempfile.TemporaryDirectory() as tmp:
            env2 = CampusEnvironment(self.graph, deepcopy(self.cfg), seed=1)
            agent2 = NullAfterFirstAgent()
            eng2 = TrainingEngine(
                env=env2,
                agent=agent2,
                config=TrainingConfig(episodes=1, seed=1, checkpoint_dir=tmp),
            )
            rec2 = eng2.run_episode(0)
            self.assertEqual(rec2['status'], SimulationStatus.FAILED.value)
            self.assertEqual(rec2['termination_reason'], 'no_valid_actions')
            self.assertEqual(agent2.update_calls, 1)

    def test_checkpoint_agent_params_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cm = CheckpointManager(tmp)
            valid_params = {'alpha': 0.1, 'gamma': 0.9, 'epsilon': 0.5, 'min_epsilon': 0.05, 'seed': 42}
            # Valid version-1 checkpoint loads cleanly
            ok_path = Path(tmp) / 'ok_v1.json'
            ok_path.write_text(json.dumps({
                'version': 1,
                'completed_episodes': 10,
                'agent_params': valid_params,
                'metadata': {},
                'q_table': [],
            }), encoding='utf-8')
            self.assertEqual(cm.load_checkpoint(ok_path)['agent_params'], valid_params)

            # Invalid / non-finite / out-of-range agent_params rejected
            bad_cases = [
                {'alpha': 0.0, 'gamma': 0.9, 'epsilon': 0.5, 'min_epsilon': 0.05, 'seed': 42},
                {'alpha': 0.1, 'gamma': 1.5, 'epsilon': 0.5, 'min_epsilon': 0.05, 'seed': 42},
                {'alpha': 0.1, 'gamma': 0.9, 'epsilon': 'bad', 'min_epsilon': 0.05, 'seed': 42},
                {'alpha': 0.1, 'gamma': 0.9, 'epsilon': 0.5, 'min_epsilon': 0.05, 'seed': '42'},
                {'alpha': 0.1, 'gamma': 0.9, 'epsilon': 0.1, 'min_epsilon': 0.2, 'seed': 42},  # min_epsilon > epsilon
                {'alpha': 10 ** 500, 'gamma': 0.9, 'epsilon': 0.5, 'min_epsilon': 0.05, 'seed': 42},  # OverflowError guard
                {'alpha': 0.1, 'gamma': 0.9, 'epsilon': 0.5, 'seed': 42},  # missing min_epsilon
            ]
            for idx, bad_p in enumerate(bad_cases):
                p = Path(tmp) / f'bad_p_{idx}.json'
                p.write_text(json.dumps({'completed_episodes': 1, 'agent_params': bad_p, 'q_table': []}), encoding='utf-8')
                with self.assertRaises(CheckpointError):
                    cm.load_checkpoint(p)

            # Non-finite agent_params value (NaN)
            nan_p = Path(tmp) / 'nan_p.json'
            nan_p.write_text(
                '{"completed_episodes": 1, "agent_params": {"alpha": 0.1, "gamma": NaN, "epsilon": 0.5, "min_epsilon": 0.05, "seed": 42}, "q_table": []}',
                encoding='utf-8',
            )
            with self.assertRaises(CheckpointError):
                cm.load_checkpoint(nan_p)

    def test_final_bin_bonus_with_real_campus_env_and_fallback(self) -> None:
        # Real CampusEnvironment with 1 remaining bin
        cfg = deepcopy(self.cfg)
        cfg['collection_points'] = [cfg['collection_points'][0]]
        cfg['robot_start_node'] = cfg['collection_points'][0]['node_id']
        env = CampusEnvironment(self.graph, cfg, seed=1)
        prev_state = env.get_state()
        result = env.collect()
        next_state = result['state']
        tracker = EpisodeRewardTracker()
        r = self.rc.compute_reward(prev_state, ('COLLECT',), result, next_state, tracker)
        self.assertEqual(r, 50.0)

        # Also verify fallback when remaining_bins_count is omitted from state dict
        next_no_count = deepcopy(next_state)
        del next_no_count['remaining_bins_count']
        tracker2 = EpisodeRewardTracker()
        r2 = self.rc.compute_reward(prev_state, ('COLLECT',), result, next_no_count, tracker2)
        self.assertEqual(r2, 50.0)


if __name__ == '__main__':
    unittest.main()
