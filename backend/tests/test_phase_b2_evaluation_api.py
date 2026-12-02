"""Focused unit & API tests for Phase B2 — Evaluation Manager & Policy Approval Gate."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.api import main as api_main
from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.evaluation_manager import (
    EVAL_JOB_COMPLETED,
    EVAL_JOB_FAILED,
    EvaluationAcceptanceCriteria,
    EvaluationJobManager,
)
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    POLICY_STATUS_FAILED,
    POLICY_STATUS_REJECTED,
    POLICY_STATUS_STALE,
    POLICY_STATUS_TRAINED,
    PolicyRegistry,
    PolicyRegistryError,
)
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_SAFE


class TestPhaseB2EvaluationAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.fp = compute_env_fingerprint(self.graph, self.cfg)
        self.compat = current_policy_compatibility()

    def _create_trained_policy(
        self,
        tmp_dir: Path,
        reg: PolicyRegistry,
        policy_id: str,
        episodes: int = 10,
        fp: str | None = None,
        state_schema: str | None = None,
        ckpt_override: Path | None = None,
    ) -> Path:
        p_dir = tmp_dir / 'policies' / policy_id
        p_dir.mkdir(parents=True, exist_ok=True)
        cm = CheckpointManager(p_dir)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
        start = self.cfg['robot_start_node']
        agent.Q_table[(start, 'VERY_HIGH', '11111', RETURN_SAFE), ('COLLECT',)] = 50.0
        ckpt_path = cm.save_final(agent, completed_episodes=episodes)

        compat = dict(self.compat)
        if state_schema is not None:
            compat['state_schema_version'] = state_schema

        reg.register_policy({
            'policy_id': policy_id,
            'env_fingerprint': fp or self.fp,
            **compat,
            'checkpoint_path': str(ckpt_override or ckpt_path),
            'training_config': {'episodes': episodes, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
            'status': POLICY_STATUS_TRAINED,
            'training_status': 'completed',
        })
        return ckpt_path

    def _wait_eval(self, mgr: EvaluationJobManager, eval_job_id: str, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            j = mgr.get_job(eval_job_id)
            if j['status'] in {EVAL_JOB_COMPLETED, EVAL_JOB_FAILED}:
                return j
            time.sleep(0.02)
        self.fail(f'Evaluation job {eval_job_id} did not finish within {timeout}s')

    def test_successful_evaluation_criteria_pass_and_manual_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            ckpt = self._create_trained_policy(tmp_dir, reg, 'pol_pass')
            sha_before = hashlib.sha256(ckpt.read_bytes()).hexdigest()

            # Use permissive criteria (min_completion_rate=0.0, max_battery_depletion_rate=1.0) to test criteria_passed=True
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
                criteria=EvaluationAcceptanceCriteria(min_completion_rate=0.0, max_battery_depletion_rate=1.0),
            )

            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                started = api_main.rl_start_evaluation(
                    api_main.EvaluateRequestBody(policy_id='pol_pass', episodes=2, seed_start=10000)
                )
                done = self._wait_eval(mgr, started['evaluation_job_id'])
                self.assertEqual(done['status'], EVAL_JOB_COMPLETED)
                self.assertTrue(done['criteria_passed'])
                self.assertEqual(done['checkpoint_sha256'], sha_before)
                self.assertEqual(done['env_fingerprint'], self.fp)
                self.assertEqual(hashlib.sha256(ckpt.read_bytes()).hexdigest(), sha_before)

                # Result files persisted in isolated directory
                r_dir = Path(done['result_dir'])
                self.assertTrue((r_dir / 'evaluation_results.json').exists())
                self.assertTrue((r_dir / 'episode_metrics.csv').exists())
                self.assertTrue((r_dir / 'comparison_summary.txt').exists())

                # Not auto-approved! Requires explicit approve call
                self.assertEqual(reg.get_policy('pol_pass')['status'], POLICY_STATUS_TRAINED)
                approved = api_main.rl_approve_policy('pol_pass')
                self.assertEqual(approved['status'], POLICY_STATUS_APPROVED)

                hist = api_main.rl_policy_evaluations('pol_pass')
                self.assertEqual(len(hist['evaluation_history']), 1)

    def test_criteria_failure_blocks_approval_and_rejection_preserves_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            ckpt = self._create_trained_policy(tmp_dir, reg, 'pol_fail_crit')

            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
                criteria=EvaluationAcceptanceCriteria(min_completion_rate=0.99, max_battery_depletion_rate=0.0),
            )
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                started = api_main.rl_start_evaluation(
                    api_main.EvaluateRequestBody(policy_id='pol_fail_crit', episodes=2, seed_start=10000)
                )
                done = self._wait_eval(mgr, started['evaluation_job_id'])
                self.assertEqual(done['status'], EVAL_JOB_COMPLETED)
                self.assertFalse(done['criteria_passed'])
                self.assertTrue(len(done['criteria_failures']) > 0)

                # Criteria-failing policy cannot be approved (409)
                with self.assertRaises(HTTPException) as ctx:
                    api_main.rl_approve_policy('pol_fail_crit')
                self.assertEqual(ctx.exception.status_code, 409)

                # Explicit rejection preserves checkpoint & evaluation history
                rej = api_main.rl_reject_policy('pol_fail_crit', api_main.RejectRequestBody(reason='below threshold'))
                self.assertEqual(rej['status'], POLICY_STATUS_REJECTED)
                self.assertTrue(ckpt.exists())
                self.assertEqual(len(rej['evaluation_history']), 1)

    def test_stale_incompatible_missing_outside_tampered_and_failed_eval_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )

            # 1. Stale policy rejected (409)
            c_other = deepcopy(self.cfg)
            c_other['robot_start_node'] = c_other['collection_points'][1]['node_id']
            other_fp = compute_env_fingerprint(self.graph, c_other)
            self._create_trained_policy(tmp_dir, reg, 'pol_stale', fp=other_fp)
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx_stale:
                    api_main.rl_start_evaluation(api_main.EvaluateRequestBody(policy_id='pol_stale', episodes=2))
                self.assertEqual(ctx_stale.exception.status_code, 409)
                self.assertEqual(reg.get_policy('pol_stale')['status'], POLICY_STATUS_STALE)

            # 2. Incompatible state schema in stored registry rejected (409)
            self._create_trained_policy(tmp_dir, reg, 'pol_incompat')
            raw_reg = json.loads((tmp_dir / 'registry.json').read_text(encoding='utf-8'))
            raw_reg['policies']['pol_incompat']['state_schema_version'] = 'v1_legacy'
            (tmp_dir / 'registry.json').write_text(json.dumps(raw_reg), encoding='utf-8')
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx_inc:
                    api_main.rl_start_evaluation(api_main.EvaluateRequestBody(policy_id='pol_incompat', episodes=2))
                self.assertEqual(ctx_inc.exception.status_code, 409)

            # 3. Missing checkpoint rejected (409)
            ckpt_miss = self._create_trained_policy(tmp_dir, reg, 'pol_miss')
            ckpt_miss.unlink()
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx_miss:
                    api_main.rl_start_evaluation(api_main.EvaluateRequestBody(policy_id='pol_miss', episodes=2))
                self.assertEqual(ctx_miss.exception.status_code, 409)

            # 4. Outside allowed_models_dir rejected at registration
            out_ckpt = Path(outside) / 'out.json'
            out_ckpt.write_text('{}', encoding='utf-8')
            with self.assertRaises(Exception):
                self._create_trained_policy(tmp_dir, reg, 'pol_out', ckpt_override=out_ckpt)

            # 5. Failed evaluation cannot be approved; tampered checkpoint rejected
            ckpt_tamper = self._create_trained_policy(tmp_dir, reg, 'pol_tamper')
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr), patch(
                'backend.reinforcement_learning.evaluation_manager.EvaluationEngine.evaluate',
                side_effect=RuntimeError('eval crash'),
            ):
                st_fail = api_main.rl_start_evaluation(api_main.EvaluateRequestBody(policy_id='pol_tamper', episodes=2))
                done_fail = self._wait_eval(mgr, st_fail['evaluation_job_id'])
                self.assertEqual(done_fail['status'], EVAL_JOB_FAILED)
                self.assertEqual(reg.get_policy('pol_tamper')['status'], POLICY_STATUS_FAILED)
                with self.assertRaises(HTTPException) as ctx_app_fail:
                    api_main.rl_approve_policy('pol_tamper')
                self.assertEqual(ctx_app_fail.exception.status_code, 409)

            # Tamper after valid eval
            ckpt_t2 = self._create_trained_policy(tmp_dir, reg, 'pol_t2')
            mgr_perm = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results2',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
                criteria=EvaluationAcceptanceCriteria(min_completion_rate=0.0, max_battery_depletion_rate=1.0),
            )
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr_perm):
                st_ok = api_main.rl_start_evaluation(api_main.EvaluateRequestBody(policy_id='pol_t2', episodes=2))
                self._wait_eval(mgr_perm, st_ok['evaluation_job_id'])
                ckpt_t2.write_text('{"tampered": true}', encoding='utf-8')
                with self.assertRaises(HTTPException) as ctx_tamper:
                    api_main.rl_approve_policy('pol_t2')
                self.assertEqual(ctx_tamper.exception.status_code, 409)

    def test_404_422_and_concurrent_evaluation_409(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._create_trained_policy(tmp_dir, reg, 'pol_conc')
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx404:
                    api_main.rl_evaluation_job('missing_eval')
                self.assertEqual(ctx404.exception.status_code, 404)

                with self.assertRaises(ValidationError):
                    api_main.EvaluateRequestBody(policy_id='pol_conc', episodes=0)

                started = api_main.rl_start_evaluation(
                    api_main.EvaluateRequestBody(policy_id='pol_conc', episodes=20, seed_start=10000)
                )
                with self.assertRaises(HTTPException) as ctx409:
                    api_main.rl_start_evaluation(
                        api_main.EvaluateRequestBody(policy_id='pol_conc', episodes=2, seed_start=10000)
                    )
                self.assertEqual(ctx409.exception.status_code, 409)
                self._wait_eval(mgr, started['evaluation_job_id'])

    def test_rejected_and_failed_lifecycle_blocks_and_criteria_validation(self) -> None:
        # Criteria validation: reject NaN, +/-inf, <0, >1, bools
        for bad_val in (math.nan, math.inf, -math.inf, -0.01, 1.01, True, False):
            with self.assertRaises(ValueError):
                EvaluationAcceptanceCriteria(min_completion_rate=bad_val)
            with self.assertRaises(ValueError):
                EvaluationAcceptanceCriteria(max_battery_depletion_rate=bad_val)

        valid_crit = EvaluationAcceptanceCriteria(min_completion_rate=0.0, max_battery_depletion_rate=1.0)
        self.assertEqual(valid_crit.min_completion_rate, 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir / 'policies')
            self._create_trained_policy(tmp_dir, reg, 'pol_rej_after_eval')
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=tmp_dir / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
                criteria=valid_crit,
            )

            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                # Evaluate successfully, then reject
                st = api_main.rl_start_evaluation(
                    api_main.EvaluateRequestBody(policy_id='pol_rej_after_eval', episodes=2, seed_start=10000)
                )
                done = self._wait_eval(mgr, st['evaluation_job_id'])
                self.assertEqual(done['status'], EVAL_JOB_COMPLETED)

                rej = api_main.rl_reject_policy('pol_rej_after_eval', api_main.RejectRequestBody(reason='rejected'))
                self.assertEqual(rej['status'], POLICY_STATUS_REJECTED)
                self.assertEqual(len(rej['evaluation_history']), 1)

                # Rejected policy cannot be approved (409) or transitioned back to TRAINED
                with self.assertRaises(HTTPException) as ctx_rej_app:
                    api_main.rl_approve_policy('pol_rej_after_eval')
                self.assertEqual(ctx_rej_app.exception.status_code, 409)
                with self.assertRaises(PolicyRegistryError):
                    reg.update_status('pol_rej_after_eval', POLICY_STATUS_TRAINED)

                # Failed policy cannot transition back to TRAINED or be approved
                self._create_trained_policy(tmp_dir, reg, 'pol_fail_life')
                reg.update_status('pol_fail_life', POLICY_STATUS_FAILED, training_status='failed')
                with self.assertRaises(PolicyRegistryError):
                    reg.update_status('pol_fail_life', POLICY_STATUS_TRAINED)
                with self.assertRaises(HTTPException) as ctx_fail_app:
                    api_main.rl_approve_policy('pol_fail_life')
                self.assertEqual(ctx_fail_app.exception.status_code, 409)

                # Post-eval checkpoint tamper must NOT promote staging reports to out_dir
                ckpt_tamper = self._create_trained_policy(tmp_dir, reg, 'pol_mid_tamper')
                with patch.object(
                    EvaluationJobManager,
                    '_run_worker',
                    wraps=mgr._run_worker,
                ):
                    pass
                # Simulate mid-eval tamper by wrapping evaluate()
                from backend.reinforcement_learning.evaluation_engine import EvaluationEngine
                orig_eval = EvaluationEngine.evaluate
                def tamper_eval(self_eng, *args, **kwargs):
                    res = orig_eval(self_eng, *args, **kwargs)
                    ckpt_tamper.write_text('{"tampered_mid_eval": true}', encoding='utf-8')
                    return res
                with patch.object(EvaluationEngine, 'evaluate', tamper_eval):
                    st_t = api_main.rl_start_evaluation(
                        api_main.EvaluateRequestBody(policy_id='pol_mid_tamper', episodes=2, seed_start=10000)
                    )
                    done_t = self._wait_eval(mgr, st_t['evaluation_job_id'])
                    self.assertEqual(done_t['status'], EVAL_JOB_FAILED)
                    self.assertFalse(Path(done_t['result_dir']).exists())


if __name__ == '__main__':
    unittest.main()
