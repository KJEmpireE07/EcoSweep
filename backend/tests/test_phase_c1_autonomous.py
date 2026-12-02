"""Focused unit & API tests for Phase C1 — Autonomous Simulation Controller."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import main as api_main
from backend.environment.campus_env import CampusEnvironment
from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.autonomous_controller import (
    AutonomousConflictError,
    AutonomousSimulationManager,
    SESSION_STATUS_COMPLETED,
    SESSION_STATUS_PAUSED,
    SESSION_STATUS_READY,
    SESSION_STATUS_RUNNING,
    SESSION_STATUS_STOPPED,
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
from backend.reinforcement_learning.state_encoder import RETURN_SAFE


class TestPhaseC1Autonomous(unittest.TestCase):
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
        self.fp = compute_env_fingerprint(self.syn_graph, self.syn_cfg)

    def _register_and_approve(
        self,
        tmp_dir: Path,
        reg: PolicyRegistry,
        policy_id: str,
        safety_version: str = 'none',
        approve: bool = True,
        fp_override: str | None = None,
    ) -> Path:
        p_dir = tmp_dir / 'policies' / policy_id
        p_dir.mkdir(parents=True, exist_ok=True)
        cm = CheckpointManager(p_dir)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
        agent.Q_table[(('CHG', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'A'))] = 10.0
        agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'B'))] = 20.0
        agent.Q_table[(('A', 'VERY_HIGH', '1', RETURN_SAFE), ('MOVE', 'CHG'))] = -5.0
        agent.Q_table[(('B', 'VERY_HIGH', '1', RETURN_SAFE), ('COLLECT',))] = 50.0
        ckpt = cm.save_final(agent, completed_episodes=10)

        compat = current_policy_compatibility(safety_supervision_version=safety_version)
        reg.register_policy({
            'policy_id': policy_id,
            'env_fingerprint': fp_override or self.fp,
            **compat,
            'checkpoint_path': str(ckpt),
            'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
            'status': POLICY_STATUS_TRAINED,
            'training_status': 'completed',
        })
        if approve:
            reg.record_evaluation(
                policy_id,
                {'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                evaluation_status='completed',
                criteria_passed=True,
            )
            reg.approve_policy(policy_id, fp_override or self.fp)
        return ckpt

    def test_validation_rejects_unapproved_stale_tampered_missing_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: self.syn_cfg,
            )

            with patch.object(api_main, 'get_autonomous_manager', return_value=mgr):
                # Unknown policy -> 404
                with self.assertRaises(HTTPException) as ctx404:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='missing'))
                self.assertEqual(ctx404.exception.status_code, 404)

                # TRAINED policy rejected -> 409
                self._register_and_approve(tmp_dir, reg, 'pol_trained', approve=False)
                with self.assertRaises(HTTPException) as ctx_tr:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_trained'))
                self.assertEqual(ctx_tr.exception.status_code, 409)

                # REJECTED policy rejected -> 409
                self._register_and_approve(tmp_dir, reg, 'pol_rej', approve=False)
                reg.reject_policy('pol_rej', reason='no')
                with self.assertRaises(HTTPException) as ctx_rj:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_rej'))
                self.assertEqual(ctx_rj.exception.status_code, 409)

                # STALE / wrong env fingerprint rejected -> 409
                other_cfg = deepcopy(self.syn_cfg)
                other_cfg['robot_start_node'] = 'A'
                other_fp = compute_env_fingerprint(self.syn_graph, other_cfg)
                self._register_and_approve(tmp_dir, reg, 'pol_stale', fp_override=other_fp)
                with self.assertRaises(HTTPException) as ctx_st:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_stale'))
                self.assertEqual(ctx_st.exception.status_code, 409)

                # Tampered checkpoint rejected -> 409
                ckpt_t = self._register_and_approve(tmp_dir, reg, 'pol_tamper')
                ckpt_t.write_text('{"tampered": true}', encoding='utf-8')
                with self.assertRaises(HTTPException) as ctx_tp:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_tamper'))
                self.assertEqual(ctx_tp.exception.status_code, 409)

                # Missing checkpoint rejected -> 409
                ckpt_m = self._register_and_approve(tmp_dir, reg, 'pol_miss')
                ckpt_m.unlink()
                with self.assertRaises(HTTPException) as ctx_ms:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_miss'))
                self.assertEqual(ctx_ms.exception.status_code, 409)

                # Corrupt Q-table rejected -> 409 (if hash also updated or corrupt before eval)
                ckpt_c = self._register_and_approve(tmp_dir, reg, 'pol_corrupt', approve=False)
                ckpt_c.write_text('{bad json', encoding='utf-8')
                reg.record_evaluation(
                    'pol_corrupt',
                    {'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                    evaluation_status='completed',
                    criteria_passed=True,
                )
                reg.approve_policy('pol_corrupt', self.fp)
                with self.assertRaises(HTTPException) as ctx_cr:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_corrupt'))
                self.assertEqual(ctx_cr.exception.status_code, 409)

    def test_lifecycle_step_run_pause_resume_stop_reset_and_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mutable_cfg = deepcopy(self.syn_cfg)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            ckpt = self._register_and_approve(tmp_dir, reg, 'pol_v2', safety_version='none')
            ckpt_sha_before = hashlib.sha256(ckpt.read_bytes()).hexdigest()

            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: mutable_cfg,
            )
            manual_env = CampusEnvironment(self.syn_graph, self.syn_cfg, seed=7)

            with patch.object(api_main, 'get_autonomous_manager', return_value=mgr), patch.object(
                api_main, 'get_sim_env', return_value=manual_env
            ):
                # Start session
                started = api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_v2', seed=42))
                sid = started['session_id']
                self.assertEqual(started['status'], SESSION_STATUS_READY)
                self.assertEqual(started['policy_type'], 'pure_q_learning')
                self.assertEqual(started['current_node'], 'CHG')

                # Concurrent start rejected (409)
                with self.assertRaises(HTTPException) as ctx_conc:
                    api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_v2', seed=42))
                self.assertEqual(ctx_conc.exception.status_code, 409)

                # Mutate config_loader after start -> active session snapshot unaffected
                mutable_cfg['robot_start_node'] = 'B'

                # Unknown session -> 404
                with self.assertRaises(HTTPException) as ctx_404:
                    api_main.autonomous_get('unknown_session')
                self.assertEqual(ctx_404.exception.status_code, 404)

                # Step 1: CHG -> A
                s1 = api_main.autonomous_step(sid)
                self.assertEqual(s1['current_node'], 'A')
                self.assertEqual(s1['steps'], 1)
                self.assertEqual(s1['last_decision']['epsilon'], 0.0)
                self.assertEqual(s1['last_decision']['selected_action'], {'type': 'MOVE', 'target_node_id': 'A'})
                self.assertEqual(s1['last_decision']['q_values']['MOVE:A'], 10.0)
                self.assertFalse(s1['last_decision']['safety_intervened'])

                # Pause blocks stepping (409); resume allows stepping
                paused = api_main.autonomous_pause(sid)
                self.assertEqual(paused['status'], SESSION_STATUS_PAUSED)
                with self.assertRaises(HTTPException) as ctx_pause:
                    api_main.autonomous_step(sid)
                self.assertEqual(ctx_pause.exception.status_code, 409)
                resumed = api_main.autonomous_resume(sid)
                self.assertEqual(resumed['status'], SESSION_STATUS_RUNNING)

                # Run remaining steps -> A -> B -> COLLECT -> COMPLETED
                done = api_main.autonomous_run(sid, api_main.AutonomousRunBody(max_steps=10))
                self.assertEqual(done['status'], SESSION_STATUS_COMPLETED)
                self.assertEqual(done['collected_bins'], ['bin_1'])
                self.assertEqual(done['remaining_bins'], [])
                self.assertEqual(done['steps'], 3)

                # Terminal step returns clear terminal response
                term_again = api_main.autonomous_step(sid)
                self.assertTrue(term_again['terminal'])
                self.assertEqual(term_again['status'], SESSION_STATUS_COMPLETED)

                # Reset restores session environment cleanly using original snapshot
                reset_s = api_main.autonomous_reset(sid)
                self.assertEqual(reset_s['status'], SESSION_STATUS_READY)
                self.assertEqual(reset_s['current_node'], 'CHG')
                self.assertEqual(reset_s['steps'], 0)

                # Stop prevents further execution
                stopped = api_main.autonomous_stop(sid)
                self.assertEqual(stopped['status'], SESSION_STATUS_STOPPED)
                after_stop = api_main.autonomous_step(sid)
                self.assertTrue(after_stop['terminal'])
                self.assertEqual(after_stop['status'], SESSION_STATUS_STOPPED)

                # Manual simulation state remained completely independent
                self.assertEqual(api_main.sim_state()['state']['robot']['step_count'], 0)

                # Q-table file on disk completely unchanged
                self.assertEqual(hashlib.sha256(ckpt.read_bytes()).hexdigest(), ckpt_sha_before)

    def test_stochastic_diversion_and_v4_label_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            div_cfg = deepcopy(self.syn_cfg)
            div_cfg['robot_start_node'] = 'A'
            div_cfg['simulation_params']['normal_transition_probs'] = {
                'success': 0.0,
                'divert': 1.0,
                'stay': 0.0,
            }
            div_fp = compute_env_fingerprint(self.syn_graph, div_cfg)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(
                tmp_dir,
                reg,
                'pol_v4_div',
                safety_version='v4_conservative',
                fp_override=div_fp,
            )
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: div_cfg,
            )
            with patch.object(api_main, 'get_autonomous_manager', return_value=mgr):
                started = api_main.autonomous_start(api_main.AutonomousStartBody(policy_id='pol_v4_div', seed=100))
                self.assertEqual(started['policy_type'], 'v4_conservative_safety_supervised')
                # At A, MOVE:B (20.0) is intended, but 100% divert sends robot to CHG
                step1 = api_main.autonomous_step(started['session_id'])
                self.assertEqual(step1['last_outcome'], 'divert')
                self.assertEqual(step1['current_node'], 'CHG')
                self.assertEqual(step1['last_decision']['selected_action'], {'type': 'MOVE', 'target_node_id': 'B'})

    def test_v2_never_uses_v4_supervision_and_v4_marks_safety_intervened(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            loop_cfg = deepcopy(self.syn_cfg)
            loop_cfg['robot_start_node'] = 'A'
            loop_cfg['simulation_params']['step_limit'] = 30
            loop_cfg['simulation_params']['battery_capacity'] = 200
            loop_fp = compute_env_fingerprint(self.syn_graph, loop_cfg)

            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            for pid, sup_ver in (('pol_v2_loop', 'none'), ('pol_v4_loop', 'v4_conservative')):
                p_dir = tmp_dir / 'policies' / pid
                p_dir.mkdir(parents=True, exist_ok=True)
                cm = CheckpointManager(p_dir)
                agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=7)
                # Force a 2-node loop A <-> B in greedy Q-values
                for b_level in ('HIGH', 'VERY_HIGH'):
                    agent.Q_table[(('A', b_level, '1', RETURN_SAFE), ('MOVE', 'B'))] = 100.0
                    agent.Q_table[(('A', b_level, '1', RETURN_SAFE), ('MOVE', 'CHG'))] = 1.0
                    agent.Q_table[(('B', b_level, '1', RETURN_SAFE), ('MOVE', 'A'))] = 100.0
                    agent.Q_table[(('B', b_level, '1', RETURN_SAFE), ('COLLECT',))] = 10.0
                ckpt = cm.save_final(agent, completed_episodes=10)
                compat = current_policy_compatibility(safety_supervision_version=sup_ver)
                reg.register_policy({
                    'policy_id': pid,
                    'env_fingerprint': loop_fp,
                    **compat,
                    'checkpoint_path': str(ckpt),
                    'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 7},
                    'status': POLICY_STATUS_TRAINED,
                    'training_status': 'completed',
                })
                reg.record_evaluation(
                    pid,
                    {'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                    evaluation_status='completed',
                    criteria_passed=True,
                )
                reg.approve_policy(pid, loop_fp)

            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: loop_cfg,
            )

            # V2 must never invoke V4 loop-breaker or safety supervision
            v2_sess = mgr.start_session('pol_v2_loop', seed=1)['session_id']
            for _ in range(8):
                t_v2 = mgr.step_session(v2_sess)
                self.assertEqual(t_v2['policy_type'], 'pure_q_learning')
                self.assertFalse(t_v2['last_decision']['safety_intervened'])
            mgr.stop_session(v2_sess)

            # V4 must trigger loop-breaker on the 7th move and report safety_intervened=True
            v4_sess = mgr.start_session('pol_v4_loop', seed=1)['session_id']
            intervened_steps = []
            for _ in range(8):
                t_v4 = mgr.step_session(v4_sess)
                self.assertEqual(t_v4['policy_type'], 'v4_conservative_safety_supervised')
                if t_v4['last_decision']['safety_intervened']:
                    intervened_steps.append(t_v4['steps'])
            self.assertTrue(intervened_steps, 'Expected V4 loop-breaker to intervene and set safety_intervened=True')

    def test_active_env_mutation_after_approval_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(tmp_dir, reg, 'pol_env_check', safety_version='none')

            active_cfg = deepcopy(self.syn_cfg)
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: active_cfg,
            )
            # Works while active env matches
            mgr.start_session('pol_env_check', seed=1)

            # Mutate active env without re-approving
            active_cfg['simulation_params']['step_limit'] = 999
            with self.assertRaises(AutonomousConflictError):
                mgr.start_session('pol_env_check', seed=1)

    def test_concurrent_pause_stop_and_serialized_steps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            long_cfg = deepcopy(self.syn_cfg)
            long_cfg['simulation_params']['step_limit'] = 100
            long_cfg['simulation_params']['battery_capacity'] = 500
            long_cfg['collection_points'].append({
                'id': 'bin_2',
                'node_id': 'A',
                'label': 'Bin 2',
                'active': True,
                'status': 'pending',
                'capacity': 20.0,
                'waste_quantity': 20.0,
            })
            long_fp = compute_env_fingerprint(self.syn_graph, long_cfg)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(tmp_dir, reg, 'pol_conc', safety_version='none', fp_override=long_fp)
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: long_cfg,
            )

            # 1. Simultaneous /step calls serialize on distinct states (never duplicate step counts)
            sid_step = mgr.start_session('pol_conc', seed=1)['session_id']
            step_results: list[int] = []
            step_lock = threading.Lock()

            def do_step() -> None:
                res = mgr.step_session(sid_step)
                with step_lock:
                    step_results.append(res['steps'])

            threads = [threading.Thread(target=do_step) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sorted(step_results), [1, 2, 3, 4])
            mgr.stop_session(sid_step)

            # 2. Concurrent /pause interrupts an active /run batch mid-execution
            sid_pause = mgr.start_session('pol_conc', seed=1)['session_id']
            first_step_done = threading.Event()
            orig_step = mgr._step_unlocked

            def slow_step(sess: dict) -> dict:
                res = orig_step(sess)
                first_step_done.set()
                time.sleep(0.05)
                return res

            run_out: dict = {}
            with patch.object(mgr, '_step_unlocked', side_effect=slow_step):
                t_run = threading.Thread(target=lambda: run_out.update(mgr.run_session(sid_pause, max_steps=40)))
                t_run.start()
                self.assertTrue(first_step_done.wait(timeout=2.0))
                mgr.pause_session(sid_pause)
                t_run.join(timeout=5.0)
                self.assertFalse(t_run.is_alive())
            self.assertEqual(mgr.get_session(sid_pause)['status'], SESSION_STATUS_PAUSED)
            self.assertLess(run_out['steps_executed_in_batch'], 40)
            self.assertEqual(len(run_out['transitions']), run_out['steps_executed'])
            self.assertEqual([t['step'] for t in run_out['transitions']], list(range(1, run_out['steps_executed'] + 1)))
            mgr.stop_session(sid_pause)

            # 3. Concurrent /stop interrupts an active /run batch mid-execution
            sid_stop = mgr.start_session('pol_conc', seed=1)['session_id']
            first_stop_step = threading.Event()

            def slow_step_stop(sess: dict) -> dict:
                res = orig_step(sess)
                first_stop_step.set()
                time.sleep(0.05)
                return res

            stop_out: dict = {}
            with patch.object(mgr, '_step_unlocked', side_effect=slow_step_stop):
                t_run = threading.Thread(target=lambda: stop_out.update(mgr.run_session(sid_stop, max_steps=40)))
                t_run.start()
                self.assertTrue(first_stop_step.wait(timeout=2.0))
                mgr.stop_session(sid_stop)
                t_run.join(timeout=5.0)
                self.assertFalse(t_run.is_alive())
            self.assertEqual(mgr.get_session(sid_stop)['status'], SESSION_STATUS_STOPPED)
            self.assertLess(stop_out['steps_executed_in_batch'], 40)
            self.assertEqual(len(stop_out['transitions']), stop_out['steps_executed'])

    def test_run_transitions_ordering_and_diversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(tmp_dir, reg, 'pol_run_ord', safety_version='none')
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: self.syn_cfg,
            )
            s = mgr.start_session('pol_run_ord', seed=42)
            out = mgr.run_session(s['session_id'], max_steps=10)
            self.assertEqual(out['status'], SESSION_STATUS_COMPLETED)
            self.assertEqual(out['steps_executed'], 3)
            self.assertEqual(len(out['transitions']), 3)
            self.assertEqual(
                [(t['step'], t['from_node'], t['to_node'], t['actual_outcome']) for t in out['transitions']],
                [
                    (1, 'CHG', 'A', 'success'),
                    (2, 'A', 'B', 'success'),
                    (3, 'B', 'B', 'COLLECT'),
                ],
            )
            self.assertEqual(out['final_state'], out['current_state'])
            mgr.stop_session(s['session_id'])

            # Stochastic diversion records actual destination (CHG), not intended (B)
            div_cfg = deepcopy(self.syn_cfg)
            div_cfg['robot_start_node'] = 'A'
            div_cfg['simulation_params']['normal_transition_probs'] = {
                'success': 0.0,
                'divert': 1.0,
                'stay': 0.0,
            }
            div_fp = compute_env_fingerprint(self.syn_graph, div_cfg)
            self._register_and_approve(tmp_dir, reg, 'pol_run_div', safety_version='none', fp_override=div_fp)
            div_mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: div_cfg,
            )
            sd = div_mgr.start_session('pol_run_div', seed=10)
            div_out = div_mgr.run_session(sd['session_id'], max_steps=1)
            self.assertEqual(len(div_out['transitions']), 1)
            t0 = div_out['transitions'][0]
            self.assertEqual(t0['from_node'], 'A')
            self.assertEqual(t0['to_node'], 'CHG')
            self.assertEqual(t0['intended_action'], {'type': 'MOVE', 'target_node_id': 'B'})
            self.assertEqual(t0['actual_outcome'], 'divert')

    def test_get_active_session_recovery_and_terminal_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(tmp_dir, reg, 'pol_rec', safety_version='none')
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: self.syn_cfg,
            )
            with patch.object(api_main, 'get_autonomous_manager', return_value=mgr):
                # No active session
                self.assertEqual(api_main.autonomous_active(), {'active': False, 'session': None})

                # READY session is recoverable without altering state
                s = mgr.start_session('pol_rec', seed=42)
                sid = s['session_id']
                rec_ready = api_main.autonomous_active()
                self.assertTrue(rec_ready['active'])
                self.assertEqual(rec_ready['session_id'], sid)
                self.assertEqual(rec_ready['session']['status'], SESSION_STATUS_READY)
                self.assertEqual(rec_ready['session']['steps'], 0)

                # RUNNING session is recoverable without altering steps
                mgr.step_session(sid)
                rec_run = api_main.autonomous_active()
                self.assertTrue(rec_run['active'])
                self.assertEqual(rec_run['session']['status'], SESSION_STATUS_RUNNING)
                self.assertEqual(rec_run['session']['steps'], 1)

                # PAUSED session is recoverable
                mgr.pause_session(sid)
                rec_paused = api_main.autonomous_active()
                self.assertTrue(rec_paused['active'])
                self.assertEqual(rec_paused['session']['status'], SESSION_STATUS_PAUSED)

                # Terminal (STOPPED / COMPLETED) sessions are not returned as active
                mgr.stop_session(sid)
                self.assertEqual(api_main.autonomous_active(), {'active': False, 'session': None})

    def test_path_history_and_safety_interventions_count_across_run_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            loop_cfg = deepcopy(self.syn_cfg)
            loop_cfg['robot_start_node'] = 'A'
            loop_cfg['simulation_params']['step_limit'] = 30
            loop_cfg['simulation_params']['battery_capacity'] = 200
            loop_fp = compute_env_fingerprint(self.syn_graph, loop_cfg)

            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            p_dir = tmp_dir / 'policies' / 'pol_v4_cnt'
            p_dir.mkdir(parents=True, exist_ok=True)
            cm = CheckpointManager(p_dir)
            agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=7)
            for b_level in ('HIGH', 'VERY_HIGH'):
                agent.Q_table[(('A', b_level, '1', RETURN_SAFE), ('MOVE', 'B'))] = 100.0
                agent.Q_table[(('A', b_level, '1', RETURN_SAFE), ('MOVE', 'CHG'))] = 1.0
                agent.Q_table[(('B', b_level, '1', RETURN_SAFE), ('MOVE', 'A'))] = 100.0
                agent.Q_table[(('B', b_level, '1', RETURN_SAFE), ('COLLECT',))] = 10.0
            ckpt = cm.save_final(agent, completed_episodes=10)
            compat = current_policy_compatibility(safety_supervision_version='v4_conservative')
            reg.register_policy({
                'policy_id': 'pol_v4_cnt',
                'env_fingerprint': loop_fp,
                **compat,
                'checkpoint_path': str(ckpt),
                'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 7},
                'status': POLICY_STATUS_TRAINED,
                'training_status': 'completed',
            })
            reg.record_evaluation(
                'pol_v4_cnt',
                {'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                evaluation_status='completed',
                criteria_passed=True,
            )
            reg.approve_policy('pol_v4_cnt', loop_fp)

            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: loop_cfg,
            )
            s = mgr.start_session('pol_v4_cnt', seed=1)
            sid = s['session_id']
            self.assertEqual(s['path_history'], ['A'])
            self.assertEqual(s['safety_interventions_count'], 0)

            # Run 4 steps first (no intervention yet), then run 4 more steps (loop-breaker triggers)
            r1 = mgr.run_session(sid, max_steps=4)
            self.assertEqual(r1['batch_safety_interventions_count'], 0)
            self.assertEqual(r1['safety_interventions_count'], 0)
            self.assertEqual(r1['path_history'], ['A', 'B', 'A', 'B', 'A'])

            r2 = mgr.run_session(sid, max_steps=4)
            self.assertGreaterEqual(r2['batch_safety_interventions_count'], 1)
            self.assertEqual(r2['safety_interventions_count'], r2['batch_safety_interventions_count'])
            # No duplicate consecutive nodes (COLLECT at B stays at B)
            for i in range(1, len(r2['path_history'])):
                self.assertNotEqual(r2['path_history'][i], r2['path_history'][i - 1])

            # Reset restores path_history and safety_interventions_count
            rst = mgr.reset_session(sid)
            self.assertEqual(rst['path_history'], ['A'])
            self.assertEqual(rst['safety_interventions_count'], 0)

    def test_active_session_telemetry_uses_snapshot_edge_conditions_after_live_config_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._register_and_approve(tmp_dir, reg, 'pol_snap', safety_version='none')

            live_cfg = deepcopy(self.syn_cfg)
            live_cfg['edge_conditions'] = {}
            mgr = AutonomousSimulationManager(
                registry=reg,
                graph_loader=lambda: self.syn_graph,
                config_loader=lambda: live_cfg,
            )
            started = mgr.start_session('pol_snap', seed=1)
            sid = started['session_id']
            self.assertEqual(started['edge_conditions'], {})

            # Mutate the live editable configuration after session start
            live_cfg['edge_conditions'] = {'A|B': 'blocked'}

            # Active session telemetry and execution must continue using its immutable snapshot
            fetched = mgr.get_session(sid)
            self.assertEqual(fetched['edge_conditions'], {})
            stepped = mgr.step_session(sid)
            self.assertEqual(stepped['edge_conditions'], {})


if __name__ == '__main__':
    unittest.main()
