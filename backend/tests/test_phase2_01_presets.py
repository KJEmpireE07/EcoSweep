"""PHASE2-01 tests for named environment presets: Save As, List, Load, and staleness."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import main as api_main
from backend.environment import config_store
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint


class TestPhase201EnvironmentPresets(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config_path = self.root / 'simulation_sites.json'
        self.env_dir = self.root / 'environments'
        self.base_config = config_store.default_config()
        self.config_path.write_text(json.dumps(self.base_config, indent=2), encoding='utf-8')

        self.patchers = [
            patch.object(config_store, 'CONFIG_PATH', self.config_path),
            patch.object(config_store, 'ENVIRONMENTS_DIR', self.env_dir),
        ]
        for p in self.patchers:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self.patchers):
            p.stop()
        self.tmp.cleanup()

    def test_save_as_list_and_load_exact_restore(self) -> None:
        # Initially empty
        res_empty = api_main.list_environments()
        self.assertEqual(res_empty['presets'], [])

        # Save default as Campus Baseline
        res_save_a = api_main.save_environment_as(api_main.SavePresetBody(name='Campus Baseline'))
        preset_a = res_save_a['preset']
        self.assertEqual(preset_a['preset_id'], 'campus-baseline')
        self.assertEqual(preset_a['name'], 'Campus Baseline')

        # Modify active environment (robot start + edge condition) and save as Rainy Campus
        modified = config_store.load_config()
        graph = config_store.load_graph()
        nodes = [n['id'] for n in graph['nodes']]
        alt_start = next(n for n in nodes if n != modified['robot_start_node'])
        modified['robot_start_node'] = alt_start
        first_edge = config_store.edge_key(graph['edges'][0]['from'], graph['edges'][0]['to'])
        modified['edge_conditions'][first_edge] = 'slippery'
        api_main.put_config(modified)

        res_save_b = api_main.save_environment_as(api_main.SavePresetBody(name='Rainy Campus'))
        self.assertEqual(res_save_b['preset']['preset_id'], 'rainy-campus')

        # List both presets with metadata
        res_list = api_main.list_environments()
        ids = {p['preset_id'] for p in res_list['presets']}
        self.assertEqual(ids, {'campus-baseline', 'rainy-campus'})

        # Load Campus Baseline and verify exact restore of active config
        api_main.load_environment(api_main.LoadPresetBody(preset_id='campus-baseline'))
        restored = config_store.load_config()
        self.assertEqual(restored['robot_start_node'], self.base_config['robot_start_node'])
        self.assertEqual(restored['edge_conditions'], self.base_config['edge_conditions'])
        self.assertEqual(
            compute_env_fingerprint(graph, restored),
            compute_env_fingerprint(graph, self.base_config),
        )

    def test_duplicate_requires_overwrite_and_unsafe_names_rejected(self) -> None:
        api_main.save_environment_as(api_main.SavePresetBody(name='Exam Day'))

        # Duplicate without overwrite -> 409
        with self.assertRaises(HTTPException) as ctx_dup:
            api_main.save_environment_as(api_main.SavePresetBody(name='Exam Day'))
        self.assertEqual(ctx_dup.exception.status_code, 409)

        # Duplicate with overwrite=True -> succeeds
        res_ow = api_main.save_environment_as(api_main.SavePresetBody(name='Exam Day', overwrite=True))
        self.assertEqual(res_ow['preset']['preset_id'], 'exam-day')

        # Unsafe names rejected -> 422
        for bad_name in ['', '   ', '../escape', 'dir/name', 'bad\\name', 'a' * 65, 'bad@name!']:
            with self.assertRaises(HTTPException, msg=f'Expected 422 for {bad_name!r}') as ctx_bad:
                api_main.save_environment_as(api_main.SavePresetBody(name=bad_name))
            self.assertEqual(ctx_bad.exception.status_code, 422)

    def test_missing_or_corrupt_preset_fails_safely_without_changing_active(self) -> None:
        before = config_store.load_config()

        # Missing preset -> 404
        with self.assertRaises(HTTPException) as ctx_missing:
            api_main.load_environment(api_main.LoadPresetBody(preset_id='does-not-exist'))
        self.assertEqual(ctx_missing.exception.status_code, 404)

        # Malformed JSON preset -> 422
        self.env_dir.mkdir(parents=True, exist_ok=True)
        (self.env_dir / 'corrupt.json').write_text('{not valid json', encoding='utf-8')
        with self.assertRaises(HTTPException) as ctx_corrupt:
            api_main.load_environment(api_main.LoadPresetBody(preset_id='corrupt'))
        self.assertEqual(ctx_corrupt.exception.status_code, 422)

        # Invalid config inside preset -> 422
        bad_payload = {'preset_id': 'invalid-cfg', 'name': 'Invalid', 'config': {'robot_start_node': 'NOPE'}}
        (self.env_dir / 'invalid-cfg.json').write_text(json.dumps(bad_payload), encoding='utf-8')
        with self.assertRaises(HTTPException) as ctx_invalid:
            api_main.load_environment(api_main.LoadPresetBody(preset_id='invalid-cfg'))
        self.assertEqual(ctx_invalid.exception.status_code, 422)

        # Active config remains completely unchanged
        self.assertEqual(config_store.load_config(), before)

    def test_loading_modified_preset_marks_incompatible_policies_stale(self) -> None:
        # Create a modified preset and save it
        modified = config_store.load_config()
        graph = config_store.load_graph()
        first_edge = config_store.edge_key(graph['edges'][0]['from'], graph['edges'][0]['to'])
        modified['edge_conditions'][first_edge] = 'blocked'
        api_main.put_config(modified)
        api_main.save_environment_as(api_main.SavePresetBody(name='Blocked Gate'))

        # Restore baseline active environment
        api_main.reset()
        baseline_fp = compute_env_fingerprint(graph, config_store.load_config())

        # Verify policies endpoint reports active_env_fingerprint matching baseline
        policies_before = api_main.rl_list_policies()
        self.assertEqual(policies_before['active_env_fingerprint'], baseline_fp)

        # Load Blocked Gate preset -> active_env_fingerprint changes and prior-env policies are marked stale
        api_main.load_environment(api_main.LoadPresetBody(preset_id='blocked-gate'))
        policies_after = api_main.rl_list_policies()
        new_fp = policies_after['active_env_fingerprint']
        self.assertNotEqual(new_fp, baseline_fp)
        for policy in policies_after['policies']:
            if policy.get('env_fingerprint') == baseline_fp:
                self.assertTrue(policy.get('is_stale'))
                self.assertFalse(policy.get('eligible_for_autonomous'))


if __name__ == '__main__':
    unittest.main()
