"""Focused unit & API tests for Phase 2-A read-only evaluation comparison report endpoint."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import main as api_main
from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.evaluation_manager import EvaluationJobManager
from backend.reinforcement_learning.policy_registry import POLICY_STATUS_TRAINED, PolicyRegistry
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_SAFE


class TestPhase2AEvalReportAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.fp = compute_env_fingerprint(self.graph, self.cfg)
        self.compat = current_policy_compatibility()

    def _register_policy(self, tmp_dir: Path, reg: PolicyRegistry, policy_id: str) -> None:
        p_dir = tmp_dir / 'policies' / policy_id
        p_dir.mkdir(parents=True, exist_ok=True)
        cm = CheckpointManager(p_dir)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
        start = self.cfg['robot_start_node']
        agent.Q_table[(start, 'VERY_HIGH', '11111', RETURN_SAFE), ('COLLECT',)] = 50.0
        ckpt_path = cm.save_final(agent, completed_episodes=10)
        reg.register_policy({
            'policy_id': policy_id,
            'env_fingerprint': self.fp,
            **self.compat,
            'checkpoint_path': str(ckpt_path),
            'training_config': {'episodes': 10, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
            'status': POLICY_STATUS_TRAINED,
            'training_status': 'completed',
        })

    def test_report_returns_q_learning_baseline_comparison_and_avg_bins(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reg = PolicyRegistry(root / 'policies' / 'registry.json', allowed_models_dir=root / 'policies')
            results_dir = root / 'results'
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=results_dir,
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            self._register_policy(root, reg, 'pol_report_ok')
            out_dir = results_dir / 'pol_report_ok' / 'eval_1'
            out_dir.mkdir(parents=True, exist_ok=True)

            sample_report = {
                'config': {'eval_episodes': 2, 'eval_seed_start': 10000},
                'q_learning': {'episodes': 2, 'completion_rate': 1.0, 'battery_depletion_rate': 0.0, 'avg_reward': 50.0},
                'baseline': {'episodes': 2, 'completion_rate': 0.5, 'battery_depletion_rate': 0.5, 'avg_reward': 10.0},
                'comparison': {'completion_rate_delta': 0.5, 'avg_reward_delta': 40.0},
                'episodes': [
                    {'policy': 'q_learning', 'bins_collected': 5},
                    {'policy': 'q_learning', 'bins_collected': 4},
                    {'policy': 'baseline', 'bins_collected': 3},
                    {'policy': 'baseline', 'bins_collected': 2},
                ],
            }
            (out_dir / 'evaluation_results.json').write_text(json.dumps(sample_report), encoding='utf-8')
            reg.record_evaluation(
                policy_id='pol_report_ok',
                evaluation_metrics=sample_report['q_learning'],
                evaluation_status='completed',
                evaluated_env_fingerprint=self.fp,
                criteria_passed=True,
                result_dir=str(out_dir),
                evaluation_job_id='eval_1',
            )

            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                res = api_main.rl_policy_latest_evaluation_report('pol_report_ok')
                self.assertEqual(res['policy_id'], 'pol_report_ok')
                self.assertEqual(res['q_learning']['avg_bins_collected'], 4.5)
                self.assertEqual(res['baseline']['avg_bins_collected'], 2.5)
                self.assertEqual(res['comparison']['completion_rate_delta'], 0.5)

    def test_report_missing_or_escaped_or_corrupt_raises_expected_http(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reg = PolicyRegistry(root / 'policies' / 'registry.json', allowed_models_dir=root / 'policies')
            results_dir = root / 'results'
            mgr = EvaluationJobManager(
                registry=reg,
                results_dir=results_dir,
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            self._register_policy(root, reg, 'pol_edge')

            with patch.object(api_main, 'get_evaluation_manager', return_value=mgr):
                with self.assertRaises(HTTPException) as ctx_missing_pol:
                    api_main.rl_policy_latest_evaluation_report('nonexistent')
                self.assertEqual(ctx_missing_pol.exception.status_code, 404)

                with self.assertRaises(HTTPException) as ctx_no_dir:
                    api_main.rl_policy_latest_evaluation_report('pol_edge')
                self.assertEqual(ctx_no_dir.exception.status_code, 404)

                # Path confinement escape
                outside = root / 'outside'
                outside.mkdir(parents=True, exist_ok=True)
                (outside / 'evaluation_results.json').write_text('{}', encoding='utf-8')
                reg.record_evaluation(
                    policy_id='pol_edge',
                    evaluation_metrics={'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                    evaluation_status='completed',
                    evaluated_env_fingerprint=self.fp,
                    criteria_passed=True,
                    result_dir=str(outside),
                    evaluation_job_id='eval_escape',
                )
                with self.assertRaises(HTTPException) as ctx_escape:
                    api_main.rl_policy_latest_evaluation_report('pol_edge')
                self.assertEqual(ctx_escape.exception.status_code, 422)

                # Corrupt JSON inside results_dir
                inside = results_dir / 'pol_edge' / 'eval_corrupt'
                inside.mkdir(parents=True, exist_ok=True)
                (inside / 'evaluation_results.json').write_text('{not valid json', encoding='utf-8')
                reg.record_evaluation(
                    policy_id='pol_edge',
                    evaluation_metrics={'completion_rate': 1.0, 'battery_depletion_rate': 0.0},
                    evaluation_status='completed',
                    evaluated_env_fingerprint=self.fp,
                    criteria_passed=True,
                    result_dir=str(inside),
                    evaluation_job_id='eval_corrupt',
                )
                with self.assertRaises(HTTPException) as ctx_corrupt:
                    api_main.rl_policy_latest_evaluation_report('pol_edge')
                self.assertEqual(ctx_corrupt.exception.status_code, 422)


if __name__ == '__main__':
    unittest.main()
