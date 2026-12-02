"""Tests for PHASE1-02 — Honest Interrupted-Job Recovery & Idempotent Reconciliation."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.environment.config_store import default_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointManager
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.evaluation_manager import (
    EvaluationConflictError,
    EvaluationJobManager,
)
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    POLICY_STATUS_EVALUATING,
    POLICY_STATUS_FAILED,
    POLICY_STATUS_TRAINED,
    POLICY_STATUS_TRAINING,
    PolicyRegistry,
)
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_SAFE
from backend.reinforcement_learning.training_manager import TrainingJobManager


class TestPhase102InterruptedJobRecovery(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.fp = compute_env_fingerprint(self.graph, self.cfg)
        self.compat = current_policy_compatibility()

    def _create_ckpt(self, policy_dir: Path, episodes: int = 10) -> Path:
        policy_dir.mkdir(parents=True, exist_ok=True)
        cm = CheckpointManager(policy_dir)
        agent = QLearningAgent(alpha=0.1, gamma=0.98, epsilon=0.05, min_epsilon=0.05, seed=42)
        start = self.cfg['robot_start_node']
        agent.Q_table[(start, 'VERY_HIGH', '11111', RETURN_SAFE), ('COLLECT',)] = 50.0
        return cm.save_final(agent, completed_episodes=episodes)

    def test_orphaned_training_policy_reconciles_to_failed_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            policies_dir = root / 'policies'
            reg_path = policies_dir / 'registry.json'
            reg = PolicyRegistry(reg_path, allowed_models_dir=policies_dir)

            ckpt_train = self._create_ckpt(policies_dir / 'pol_orphan_train')
            ckpt_keep = self._create_ckpt(policies_dir / 'pol_keep_trained')

            reg.register_policy({
                'policy_id': 'pol_orphan_train',
                'env_fingerprint': self.fp,
                **self.compat,
                'checkpoint_path': str(ckpt_train),
                'training_config': {'episodes': 10},
                'status': POLICY_STATUS_TRAINING,
                'training_status': 'in_progress',
            })
            kept_before = reg.register_policy({
                'policy_id': 'pol_keep_trained',
                'env_fingerprint': self.fp,
                **self.compat,
                'checkpoint_path': str(ckpt_keep),
                'training_config': {'episodes': 10},
                'status': POLICY_STATUS_TRAINED,
                'training_status': 'completed',
            })

            mgr1 = TrainingJobManager(
                registry_path=reg_path,
                policies_dir=policies_dir,
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            st1 = mgr1.get_status()
            self.assertEqual(st1['status'], 'IDLE')
            self.assertIsNone(st1['job'])
            self.assertEqual(len(st1['interrupted_policies']), 1)
            self.assertEqual(st1['interrupted_policies'][0]['policy_id'], 'pol_orphan_train')

            reconciled = mgr1.registry.get_policy('pol_orphan_train')
            self.assertEqual(reconciled['status'], POLICY_STATUS_FAILED)
            self.assertEqual(reconciled['training_status'], 'interrupted_by_restart')
            self.assertEqual(mgr1.registry.get_policy('pol_keep_trained'), kept_before)

            # Second startup must be idempotent (does not re-reconcile or mutate updated_at)
            mgr2 = TrainingJobManager(
                registry_path=reg_path,
                policies_dir=policies_dir,
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            st2 = mgr2.get_status()
            self.assertEqual(st2['interrupted_policies'], [])
            self.assertEqual(mgr2.registry.get_policy('pol_orphan_train')['updated_at'], reconciled['updated_at'])

    def test_orphaned_evaluating_policy_restores_to_trained_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            policies_dir = root / 'policies'
            reg_path = policies_dir / 'registry.json'
            reg = PolicyRegistry(reg_path, allowed_models_dir=policies_dir)

            ckpt_eval = self._create_ckpt(policies_dir / 'pol_orphan_eval')
            reg.register_policy({
                'policy_id': 'pol_orphan_eval',
                'env_fingerprint': self.fp,
                **self.compat,
                'checkpoint_path': str(ckpt_eval),
                'training_config': {'episodes': 10},
                'status': POLICY_STATUS_EVALUATING,
                'training_status': 'completed',
                'evaluation_status': 'not_evaluated',
            })

            emgr1 = EvaluationJobManager(
                registry=reg,
                results_dir=root / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            est1 = emgr1.get_status()
            self.assertEqual(est1['status'], 'IDLE')
            self.assertIsNone(est1['job'])
            self.assertEqual(len(est1['interrupted_policies']), 1)
            self.assertEqual(est1['interrupted_policies'][0]['policy_id'], 'pol_orphan_eval')

            restored = reg.get_policy('pol_orphan_eval')
            self.assertEqual(restored['status'], POLICY_STATUS_TRAINED)
            self.assertEqual(restored['evaluation_status'], 'interrupted_by_restart')
            self.assertNotEqual(restored['status'], POLICY_STATUS_APPROVED)

            # Cannot be approved without re-evaluation
            with self.assertRaises(EvaluationConflictError):
                emgr1.approve_policy('pol_orphan_eval')

            # Second startup must be idempotent
            emgr2 = EvaluationJobManager(
                registry=reg,
                results_dir=root / 'results',
                graph_loader=lambda: self.graph,
                config_loader=lambda: self.cfg,
            )
            self.assertEqual(emgr2.get_status()['interrupted_policies'], [])
            self.assertEqual(reg.get_policy('pol_orphan_eval')['updated_at'], restored['updated_at'])


if __name__ == '__main__':
    unittest.main()
