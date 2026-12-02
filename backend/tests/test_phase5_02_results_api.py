"""PHASE5-02 tests for read-only GET /api/rl/policies/{policy_id}/training-history endpoint."""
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
from backend.reinforcement_learning.policy_registry import POLICY_STATUS_TRAINED, PolicyRegistry
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import RETURN_SAFE
from backend.reinforcement_learning.training_manager import TrainingJobManager


class TestPhase502ResultsAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.fp = compute_env_fingerprint(self.graph, self.cfg)
        self.compat = current_policy_compatibility()

    def _register_policy(self, root: Path, reg: PolicyRegistry, policy_id: str) -> Path:
        p_dir = root / 'policies' / policy_id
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
            'training_config': {'episodes': 4, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
            'status': POLICY_STATUS_TRAINED,
            'training_status': 'completed',
        })
        return p_dir

    def test_training_history_returns_bucketed_series_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reg = PolicyRegistry(root / 'policies' / 'registry.json', allowed_models_dir=root / 'policies')
            p_dir = self._register_policy(root, reg, 'pol_ok')
            (p_dir / 'training_history.json').write_text(
                json.dumps({
                    'training_config': {'episodes': 4, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
                    'episodes': [
                        {'episode': 1, 'total_reward': -10.0, 'status': 'BATTERY_DEPLETED', 'battery_depleted': True, 'steps': 40},
                        {'episode': 2, 'total_reward': 20.0, 'status': 'COMPLETED', 'battery_depleted': False, 'steps': 30},
                        {'episode': 3, 'total_reward': 25.0, 'status': 'COMPLETED', 'battery_depleted': False, 'steps': 25},
                        {'episode': 4, 'total_reward': 30.0, 'status': 'COMPLETED', 'battery_depleted': False, 'steps': 20},
                    ],
                }),
                encoding='utf-8',
            )
            tm = type('TMStub', (), {'registry': reg})()
            with patch.object(api_main, 'get_training_manager', return_value=tm):
                out = api_main.rl_policy_training_history('pol_ok')

            self.assertEqual(out['policy_id'], 'pol_ok')
            self.assertEqual(out['episodes_count'], 4)
            self.assertEqual(len(out['series']), 4)
            self.assertEqual(out['series'][0]['avg_reward'], -10.0)
            self.assertEqual(out['series'][0]['depletion_rate'], 1.0)
            self.assertEqual(out['series'][1]['completion_rate'], 1.0)

    def test_training_history_missing_corrupt_and_traversal_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reg = PolicyRegistry(root / 'policies' / 'registry.json', allowed_models_dir=root / 'policies')
            p_dir = self._register_policy(root, reg, 'pol_nopath')
            tm = type('TMStub', (), {'registry': reg})()

            with patch.object(api_main, 'get_training_manager', return_value=tm):
                # Path traversal rejected with 422
                with self.assertRaises(HTTPException) as ctx_trav:
                    api_main.rl_policy_training_history('../escape')
                self.assertEqual(ctx_trav.exception.status_code, 422)

                # Unknown policy -> 404
                with self.assertRaises(HTTPException) as ctx_unknown:
                    api_main.rl_policy_training_history('pol_missing')
                self.assertEqual(ctx_unknown.exception.status_code, 404)

                # Missing training_history.json -> 404
                with self.assertRaises(HTTPException) as ctx_nofile:
                    api_main.rl_policy_training_history('pol_nopath')
                self.assertEqual(ctx_nofile.exception.status_code, 404)

                # Corrupt training_history.json -> 422
                (p_dir / 'training_history.json').write_text('{bad json', encoding='utf-8')
                with self.assertRaises(HTTPException) as ctx_corrupt:
                    api_main.rl_policy_training_history('pol_nopath')
                self.assertEqual(ctx_corrupt.exception.status_code, 422)


if __name__ == '__main__':
    unittest.main()
