"""Focused unit & API tests for Phase B1 — Training Manager & API Endpoints."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.api import main as api_main
from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    POLICY_STATUS_FAILED,
    POLICY_STATUS_TRAINED,
)
from backend.reinforcement_learning.training_manager import (
    JOB_STATUS_CANCELLED,
    JOB_STATUS_CANCEL_REQUESTED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    TrainingJobManager,
)


class TestPhaseB1TrainingAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()

    def _wait_for_terminal(self, mgr: TrainingJobManager, job_id: str, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            j = mgr.get_job(job_id)
            if j['status'] in {JOB_STATUS_COMPLETED, JOB_STATUS_CANCELLED, JOB_STATUS_FAILED}:
                return j
            time.sleep(0.02)
        self.fail(f'Job {job_id} did not finish within {timeout}s; last={mgr.get_job(job_id)}')

    def test_start_progress_completion_isolation_and_second_job_conflict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mutable_cfg = deepcopy(self.cfg)
            expected_fp = compute_env_fingerprint(self.graph, mutable_cfg)

            mgr = TrainingJobManager(
                registry_path=tmp_dir / 'registry.json',
                policies_dir=tmp_dir / 'policies',
                graph_loader=lambda: self.graph,
                config_loader=lambda: mutable_cfg,
            )

            with patch.object(api_main, 'get_training_manager', return_value=mgr):
                req = api_main.TrainRequestBody(
                    episodes=12,
                    decay_episodes=8,
                    checkpoint_interval=6,
                    rolling_window=4,
                    seed=42,
                )
                started = api_main.rl_start_training(req)
                job_id = started['job_id']
                policy_id = started['policy_id']
                self.assertEqual(started['env_fingerprint'], expected_fp)

                # Mutate config_loader source while job is running; snapshot must remain isolated
                mutable_cfg['robot_start_node'] = mutable_cfg['collection_points'][1]['node_id']

                # Second simultaneous job must raise HTTP 409 (or if fast, still test conflict explicitly below)
                try:
                    api_main.rl_start_training(req)
                except HTTPException as exc:
                    self.assertEqual(exc.status_code, 409)

                done = self._wait_for_terminal(mgr, job_id)
                self.assertEqual(done['status'], JOB_STATUS_COMPLETED)
                self.assertEqual(done['current_episode'], 12)
                self.assertEqual(done['progress_percentage'], 100.0)
                self.assertEqual(done['env_fingerprint'], expected_fp)

                # Verify isolated directory and files
                p_dir = Path(done['checkpoint_dir'])
                self.assertTrue((p_dir / 'q_table_final.json').exists())
                self.assertTrue((p_dir / 'training_history.json').exists())

                # Verify policy registered as TRAINED, never APPROVED
                pol = mgr.registry.get_policy(policy_id)
                self.assertEqual(pol['status'], POLICY_STATUS_TRAINED)
                self.assertNotEqual(pol['status'], POLICY_STATUS_APPROVED)
                self.assertEqual(pol['evaluation_status'], 'not_evaluated')
                self.assertEqual(pol['env_fingerprint'], expected_fp)

                # Start a second job after completion -> gets a distinct policy_id and directory
                started2 = api_main.rl_start_training(req)
                self.assertNotEqual(started2['policy_id'], policy_id)
                done2 = self._wait_for_terminal(mgr, started2['job_id'])
                self.assertEqual(done2['status'], JOB_STATUS_COMPLETED)
                self.assertNotEqual(done2['checkpoint_dir'], done['checkpoint_dir'])

                # Status endpoint reflects latest job
                st = api_main.rl_training_status()
                self.assertEqual(st['job']['job_id'], started2['job_id'])

    def test_explicit_conflict_when_worker_active(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mgr = TrainingJobManager(
                registry_path=tmp_dir / 'registry.json',
                policies_dir=tmp_dir / 'policies',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            # Run a slightly larger episode count so conflict is deterministic
            with patch.object(api_main, 'get_training_manager', return_value=mgr):
                req = api_main.TrainRequestBody(episodes=200, decay_episodes=150, checkpoint_interval=100, rolling_window=50)
                started = api_main.rl_start_training(req)
                with self.assertRaises(HTTPException) as ctx:
                    api_main.rl_start_training(req)
                self.assertEqual(ctx.exception.status_code, 409)
                api_main.rl_cancel_training(started['job_id'])
                self._wait_for_terminal(mgr, started['job_id'])

    def test_cancellation_is_cooperative_and_never_marks_trained(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mgr = TrainingJobManager(
                registry_path=tmp_dir / 'registry.json',
                policies_dir=tmp_dir / 'policies',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            with patch.object(api_main, 'get_training_manager', return_value=mgr):
                req = api_main.TrainRequestBody(episodes=400, decay_episodes=300, checkpoint_interval=100, rolling_window=50)
                started = api_main.rl_start_training(req)
                cancel_resp = api_main.rl_cancel_training(started['job_id'])
                self.assertIn(cancel_resp['status'], {JOB_STATUS_CANCEL_REQUESTED, JOB_STATUS_CANCELLED})

                done = self._wait_for_terminal(mgr, started['job_id'])
                self.assertEqual(done['status'], JOB_STATUS_CANCELLED)
                pol = mgr.registry.get_policy(started['policy_id'])
                self.assertEqual(pol['status'], POLICY_STATUS_FAILED)
                self.assertEqual(pol['training_status'], 'cancelled')
                self.assertNotEqual(pol['status'], POLICY_STATUS_TRAINED)

    def test_failed_training_marks_job_and_policy_failed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mgr = TrainingJobManager(
                registry_path=tmp_dir / 'registry.json',
                policies_dir=tmp_dir / 'policies',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            with patch.object(api_main, 'get_training_manager', return_value=mgr), patch(
                'backend.reinforcement_learning.training_manager.TrainingEngine.train',
                side_effect=RuntimeError('simulated worker failure'),
            ):
                req = api_main.TrainRequestBody(episodes=10, decay_episodes=8)
                started = api_main.rl_start_training(req)
                done = self._wait_for_terminal(mgr, started['job_id'])
                self.assertEqual(done['status'], JOB_STATUS_FAILED)
                self.assertIn('simulated worker failure', done['error_message'])
                pol = mgr.registry.get_policy(started['policy_id'])
                self.assertEqual(pol['status'], POLICY_STATUS_FAILED)

    def test_404_and_422_and_policy_listing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mgr = TrainingJobManager(
                registry_path=tmp_dir / 'registry.json',
                policies_dir=tmp_dir / 'policies',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            with patch.object(api_main, 'get_training_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx404:
                    api_main.rl_training_job('missing_job')
                self.assertEqual(ctx404.exception.status_code, 404)

                with self.assertRaises(HTTPException) as ctx_cancel_404:
                    api_main.rl_cancel_training('missing_job')
                self.assertEqual(ctx_cancel_404.exception.status_code, 404)

                # Invalid decay_episodes > episodes -> 422
                bad_req = api_main.TrainRequestBody(episodes=10, decay_episodes=20)
                with self.assertRaises(HTTPException) as ctx422:
                    api_main.rl_start_training(bad_req)
                self.assertEqual(ctx422.exception.status_code, 422)

                # Invalid min_epsilon > initial_epsilon -> 422
                bad_eps = api_main.TrainRequestBody(episodes=10, decay_episodes=5, initial_epsilon=0.1, min_epsilon=0.5)
                with self.assertRaises(HTTPException) as ctx422_eps:
                    api_main.rl_start_training(bad_eps)
                self.assertEqual(ctx422_eps.exception.status_code, 422)

                # Invalid Pydantic bounds
                with self.assertRaises(ValidationError):
                    api_main.TrainRequestBody(episodes=0)

                listed = api_main.rl_list_policies()
                self.assertIn('active_env_fingerprint', listed)
                self.assertEqual(listed['policies'], [])


if __name__ == '__main__':
    unittest.main()
