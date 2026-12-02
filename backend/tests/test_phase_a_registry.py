"""Focused unit tests for Phase A — Environment Fingerprint & Policy Registry."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import math
from pathlib import Path
import tempfile
import threading
import unittest

from backend.environment.config_store import default_config, edge_key, load_graph
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    POLICY_STATUS_EVALUATING,
    POLICY_STATUS_REJECTED,
    POLICY_STATUS_STALE,
    POLICY_STATUS_TRAINED,
    POLICY_STATUS_TRAINING,
    PolicyRegistry,
    PolicyRegistryError,
)


class TestPhaseAEnvFingerprint(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()

    def test_deterministic_fingerprint_and_key_order_invariance(self) -> None:
        fp1 = compute_env_fingerprint(self.graph, self.cfg)
        self.assertEqual(len(fp1), 64)

        reordered_cfg = {k: self.cfg[k] for k in reversed(list(self.cfg.keys()))}
        reordered_cfg['simulation_params'] = {
            k: self.cfg['simulation_params'][k]
            for k in reversed(list(self.cfg['simulation_params'].keys()))
        }
        fp2 = compute_env_fingerprint(self.graph, reordered_cfg)
        self.assertEqual(fp1, fp2)

    def test_node_and_edge_ordering_invariance(self) -> None:
        fp1 = compute_env_fingerprint(self.graph, self.cfg)
        g2 = deepcopy(self.graph)
        g2['nodes'] = list(reversed(g2['nodes']))
        g2['edges'] = list(reversed(g2['edges']))
        c2 = deepcopy(self.cfg)
        c2['collection_points'] = list(reversed(c2['collection_points']))
        fp2 = compute_env_fingerprint(g2, c2)
        self.assertEqual(fp1, fp2)

    def test_cosmetic_label_and_notes_invariance(self) -> None:
        fp1 = compute_env_fingerprint(self.graph, self.cfg)
        c2 = deepcopy(self.cfg)
        c2['collection_points'][0]['label'] = 'Renamed Bin Display Label'
        c2['charging_station']['label'] = 'Main Charger Display'
        c2['notes'] = ['Completely different notes']
        fp2 = compute_env_fingerprint(self.graph, c2)
        self.assertEqual(fp1, fp2)

    def test_bin_charger_start_edge_and_param_changes_alter_fingerprint(self) -> None:
        base_fp = compute_env_fingerprint(self.graph, self.cfg)

        used = {b['node_id'] for b in self.cfg['collection_points']}
        alt_node = next(n['id'] for n in self.graph['nodes'] if n['id'] not in used)

        c_bin = deepcopy(self.cfg)
        c_bin['collection_points'][0]['node_id'] = alt_node
        self.assertNotEqual(base_fp, compute_env_fingerprint(self.graph, c_bin))

        c_chg = deepcopy(self.cfg)
        c_chg['charging_station']['node_id'] = alt_node
        self.assertNotEqual(base_fp, compute_env_fingerprint(self.graph, c_chg))

        c_start = deepcopy(self.cfg)
        c_start['robot_start_node'] = alt_node
        self.assertNotEqual(base_fp, compute_env_fingerprint(self.graph, c_start))

        e0 = self.graph['edges'][0]
        ek = edge_key(e0['from'], e0['to'])
        c_blk = deepcopy(self.cfg)
        c_blk['edge_conditions'][ek] = 'blocked'
        fp_blk = compute_env_fingerprint(self.graph, c_blk)
        self.assertNotEqual(base_fp, fp_blk)

        c_slp = deepcopy(self.cfg)
        c_slp['edge_conditions'][ek] = 'slippery'
        fp_slp = compute_env_fingerprint(self.graph, c_slp)
        self.assertNotEqual(base_fp, fp_slp)
        self.assertNotEqual(fp_blk, fp_slp)

        c_batt = deepcopy(self.cfg)
        c_batt['simulation_params']['battery_cost_per_meter'] = 0.12
        self.assertNotEqual(base_fp, compute_env_fingerprint(self.graph, c_batt))

        c_prob = deepcopy(self.cfg)
        c_prob['simulation_params']['normal_transition_probs'] = {
            'success': 0.7,
            'divert': 0.2,
            'stay': 0.1,
        }
        self.assertNotEqual(base_fp, compute_env_fingerprint(self.graph, c_prob))

    def test_edge_condition_key_canonicalization_and_malformed_rejection(self) -> None:
        e0 = self.graph['edges'][0]
        fwd = f"{e0['from']}|{e0['to']}"
        rev = f"{e0['to']}|{e0['from']}"

        c1 = deepcopy(self.cfg)
        c1['edge_conditions'] = {fwd: 'slippery'}
        c2 = deepcopy(self.cfg)
        c2['edge_conditions'] = {rev: 'slippery'}
        self.assertEqual(compute_env_fingerprint(self.graph, c1), compute_env_fingerprint(self.graph, c2))

        for bad_key in ('no_pipe', 'A|', '|B', 'A|B|C'):
            cb = deepcopy(self.cfg)
            cb['edge_conditions'] = {bad_key: 'blocked'}
            with self.assertRaises(ValueError):
                compute_env_fingerprint(self.graph, cb)


class TestPhaseAPolicyRegistry(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = load_graph()
        self.cfg = default_config()
        self.fp = compute_env_fingerprint(self.graph, self.cfg)
        self.compat = current_policy_compatibility()

    def _make_meta(self, pid: str, ckpt_path: Path, fp: str | None = None, sup: str | None = None) -> dict:
        compat = dict(self.compat)
        if sup is not None:
            compat['safety_supervision_version'] = sup
        return {
            'policy_id': pid,
            'env_fingerprint': fp or self.fp,
            **compat,
            'checkpoint_path': str(ckpt_path),
            'training_config': {'episodes': 8000, 'alpha': 0.1, 'gamma': 0.98, 'seed': 42},
        }

    def test_register_list_lifecycle_evaluation_and_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ckpt1 = tmp_dir / 'ckpt1.json'
            ckpt1.write_text('{"dummy": 1}', encoding='utf-8')
            ckpt1_hash_before = hashlib.sha256(ckpt1.read_bytes()).hexdigest()

            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir)
            rec1 = reg.register_policy(self._make_meta('pol_1', ckpt1))
            self.assertEqual(rec1['status'], POLICY_STATUS_TRAINING)
            self.assertEqual(reg.get_policy('pol_1')['policy_id'], 'pol_1')

            ckpt2 = tmp_dir / 'ckpt2.json'
            ckpt2.write_text('{"dummy": 2}', encoding='utf-8')
            reg.register_policy(self._make_meta('pol_2', ckpt2))
            listed = reg.list_policies(active_env_fingerprint=self.fp)
            self.assertEqual([p['policy_id'] for p in listed], ['pol_1', 'pol_2'])
            self.assertTrue(all(not p['is_stale'] for p in listed))

            reg.update_status('pol_1', POLICY_STATUS_TRAINED, training_status='completed')
            with self.assertRaises(PolicyRegistryError):
                reg.approve_policy('pol_1', self.fp)
            with self.assertRaises(PolicyRegistryError):
                reg.update_status('pol_1', POLICY_STATUS_APPROVED)

            reg.update_status('pol_1', POLICY_STATUS_EVALUATING)
            after_eval = reg.record_evaluation(
                'pol_1',
                {'completion_rate': 0.84, 'battery_depletion_rate': 0.13, 'avg_reward': -14.45},
                evaluation_status='completed',
            )
            self.assertEqual(after_eval['status'], POLICY_STATUS_TRAINED)
            self.assertEqual(after_eval['evaluated_checkpoint_sha256'], ckpt1_hash_before)

            approved = reg.approve_policy('pol_1', self.fp)
            self.assertEqual(approved['status'], POLICY_STATUS_APPROVED)
            self.assertEqual(hashlib.sha256(ckpt1.read_bytes()).hexdigest(), ckpt1_hash_before)

            reg.update_status('pol_2', POLICY_STATUS_TRAINED, training_status='completed')
            rejected = reg.reject_policy('pol_2')
            self.assertEqual(rejected['status'], POLICY_STATUS_REJECTED)
            self.assertFalse((tmp_dir / 'registry.json.tmp').exists())

    def test_eval_status_metric_bounds_and_checkpoint_tamper_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ckpt = tmp_dir / 'ckpt.json'
            ckpt.write_text('{"dummy": 1}', encoding='utf-8')
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir)
            reg.register_policy(self._make_meta('pol_e', ckpt))

            # Unsupported evaluation statuses rejected
            for bad_status in ('failed', 'error', 'evaluating', 'not_evaluated', '', 'unknown'):
                reg.record_evaluation(
                    'pol_e',
                    {'completion_rate': 0.8, 'battery_depletion_rate': 0.1},
                    evaluation_status=bad_status,
                )
                with self.assertRaises(PolicyRegistryError):
                    reg.approve_policy('pol_e', self.fp)

            # Invalid metric values rejected
            for bad_val in (-0.1, 1.1, math.nan, math.inf, -math.inf, True, False):
                reg.record_evaluation(
                    'pol_e',
                    {'completion_rate': bad_val, 'battery_depletion_rate': 0.1},
                    evaluation_status='completed',
                )
                with self.assertRaises(PolicyRegistryError):
                    reg.approve_policy('pol_e', self.fp)

            # Valid eval, then tamper checkpoint -> approve_policy must reject
            reg.record_evaluation(
                'pol_e',
                {'completion_rate': 0.85, 'battery_depletion_rate': 0.10},
                evaluation_status='completed',
            )
            ckpt.write_text('{"dummy": 999}', encoding='utf-8')
            with self.assertRaises(PolicyRegistryError):
                reg.approve_policy('pol_e', self.fp)

    def test_checkpoint_path_and_safety_version_and_staleness_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside_tmp:
            tmp_dir = Path(tmp)
            models_dir = tmp_dir / 'models'
            models_dir.mkdir()
            outside_file = Path(outside_tmp) / 'outside.json'
            outside_file.write_text('{}', encoding='utf-8')

            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=models_dir)

            # Traversal / outside allowed_models_dir rejected
            traversal = models_dir / '..' / 'escape.json'
            with self.assertRaises(PolicyRegistryError):
                reg.register_policy(self._make_meta('esc', traversal))
            with self.assertRaises(PolicyRegistryError):
                reg.register_policy(self._make_meta('out', outside_file))

            # Unsupported safety_supervision_version rejected
            valid_ckpt = models_dir / 'ckpt.json'
            valid_ckpt.write_text('{"q": 1}', encoding='utf-8')
            with self.assertRaises(PolicyRegistryError):
                reg.register_policy(self._make_meta('bad_sup', valid_ckpt, sup='v99_unknown'))

            # Valid safety versions accepted; missing file or directory rejected at eval/approve
            missing_ckpt = models_dir / 'missing.json'
            reg.register_policy(self._make_meta('miss', missing_ckpt, sup='none'))
            with self.assertRaises(PolicyRegistryError):
                reg.record_evaluation('miss', {'completion_rate': 0.9, 'battery_depletion_rate': 0.0})

            sub_dir = models_dir / 'subdir'
            sub_dir.mkdir()
            reg.register_policy(self._make_meta('dir_p', sub_dir))
            with self.assertRaises(PolicyRegistryError):
                reg.record_evaluation('dir_p', {'completion_rate': 0.9, 'battery_depletion_rate': 0.0})

            # Valid policy -> approve -> change env -> direct update_status('APPROVED') blocked
            reg.register_policy(self._make_meta('pol_ok', valid_ckpt))
            reg.update_status('pol_ok', POLICY_STATUS_TRAINED, training_status='completed')
            reg.record_evaluation('pol_ok', {'completion_rate': 0.84, 'battery_depletion_rate': 0.13})
            reg.approve_policy('pol_ok', self.fp)

            c_changed = deepcopy(self.cfg)
            c_changed['robot_start_node'] = c_changed['collection_points'][1]['node_id']
            new_fp = compute_env_fingerprint(self.graph, c_changed)

            stale_info = reg.check_policy_staleness('pol_ok', new_fp)
            self.assertTrue(stale_info['is_stale'])
            self.assertEqual(stale_info['effective_status'], POLICY_STATUS_STALE)
            self.assertFalse(stale_info['eligible_for_autonomous'])

            with self.assertRaises(PolicyRegistryError):
                reg.approve_policy('pol_ok', new_fp)
            with self.assertRaises(PolicyRegistryError):
                reg.update_status('pol_ok', POLICY_STATUS_APPROVED)

    def test_concurrent_thread_registrations_do_not_lose_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ckpt = tmp_dir / 'ckpt.json'
            ckpt.write_text('{"q": 1}', encoding='utf-8')
            reg = PolicyRegistry(tmp_dir / 'registry.json', allowed_models_dir=tmp_dir)

            errors: list[Exception] = []
            def worker(idx: int) -> None:
                try:
                    reg.register_policy(self._make_meta(f'pol_t_{idx}', ckpt))
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(errors, [])
            self.assertEqual(len(reg.list_policies()), 12)

    def test_default_config_matches_canonical_layout_b_and_is_independent(self) -> None:
        c1 = default_config()
        c2 = default_config()
        self.assertEqual(
            compute_env_fingerprint(self.graph, c1),
            '9bf97bdd720a8a2647bc43be6af14111b8686a4977d230ddfa67974e31d8b70f',
        )
        c1['collection_points'][0]['waste_quantity'] = 1.0
        c1['edge_conditions']['a|b'] = 'blocked'
        self.assertEqual(c2['collection_points'][0]['waste_quantity'], 20.0)
        self.assertEqual(c2['edge_conditions'], {})


if __name__ == '__main__':
    unittest.main()
