"""Isolated unit & API tests for Phase 1 configuration reliability (P1-A)."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import main as api_main
from backend.environment import config_store


class TestPhase1ConfigAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.graph = config_store.load_graph()
        self.base_cfg = config_store.default_config()

    def test_save_config_preserves_previous_valid_file_on_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = Path(tmp) / 'simulation_sites.json'
            with patch.object(config_store, 'CONFIG_PATH', tmp_cfg):
                config_store.save_config(self.base_cfg)
                original_text = tmp_cfg.read_text(encoding='utf-8')

                bad_cfg = deepcopy(self.base_cfg)
                bad_cfg['robot_start_node'] = self.graph['nodes'][0]['id']
                with patch.object(config_store.os, 'replace', side_effect=OSError('disk full')):
                    with self.assertRaises(OSError):
                        config_store.save_config(bad_cfg)

                self.assertEqual(tmp_cfg.read_text(encoding='utf-8'), original_text)
                leftovers = [p for p in Path(tmp).iterdir() if p.name != 'simulation_sites.json']
                self.assertEqual(leftovers, [])

    def test_concurrent_update_config_transactions_do_not_lose_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = Path(tmp) / 'simulation_sites.json'
            with patch.object(config_store, 'CONFIG_PATH', tmp_cfg):
                config_store.save_config(self.base_cfg)
                existing = {b['node_id'] for b in self.base_cfg['collection_points']}
                candidates = [n['id'] for n in self.graph['nodes'] if n['id'] not in existing][:8]
                errors: list[Exception] = []

                def add_bin(nid: str) -> None:
                    try:
                        api_main.add_collection_point(api_main.Placement(node_id=nid))
                    except Exception as exc:  # pragma: no cover
                        errors.append(exc)

                threads = [threading.Thread(target=add_bin, args=(nid,)) for nid in candidates]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

                self.assertEqual(errors, [])
                final_cfg = config_store.load_config()
                self.assertEqual(len(final_cfg['collection_points']), 5 + len(candidates))

    def test_editor_endpoints_validation_and_edge_condition_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = Path(tmp) / 'simulation_sites.json'
            with patch.object(config_store, 'CONFIG_PATH', tmp_cfg):
                config_store.save_config(self.base_cfg)

                # Invalid put_config -> 422
                bad_payload = deepcopy(self.base_cfg)
                bad_payload['collection_points'] = []
                with self.assertRaises(HTTPException) as ctx_put:
                    api_main.put_config(bad_payload)
                self.assertEqual(ctx_put.exception.status_code, 422)

                # Valid edge condition -> 200; invalid edge -> 422
                e0 = self.graph['edges'][0]
                updated = api_main.set_edge_condition(
                    api_main.EdgeCondition(from_node=e0['from'], to_node=e0['to'], condition='slippery')
                )
                ek = config_store.edge_key(e0['from'], e0['to'])
                self.assertEqual(updated['edge_conditions'][ek], 'slippery')
                with self.assertRaises(HTTPException) as ctx_edge:
                    api_main.set_edge_condition(
                        api_main.EdgeCondition(from_node='bad_a', to_node='bad_b', condition='blocked')
                    )
                self.assertEqual(ctx_edge.exception.status_code, 422)

                # set_edge_condition validates full config before saving
                corrupt = deepcopy(self.base_cfg)
                corrupt['robot_start_node'] = 'missing_node'
                tmp_cfg.write_text(json.dumps(corrupt), encoding='utf-8')
                with self.assertRaises(HTTPException) as ctx_val:
                    api_main.set_edge_condition(
                        api_main.EdgeCondition(from_node=e0['from'], to_node=e0['to'], condition='normal')
                    )
                self.assertEqual(ctx_val.exception.status_code, 422)

                # Reset restores canonical Layout B
                reset_cfg = api_main.reset()
                self.assertEqual(reset_cfg['edge_conditions'], {})
                self.assertEqual(len(reset_cfg['collection_points']), 5)

                # Remove bin -> 200, missing bin -> 404, duplicate add -> 409
                after_del = api_main.remove_collection_point('bin_1')
                self.assertEqual(len(after_del['collection_points']), 4)
                with self.assertRaises(HTTPException) as ctx_404:
                    api_main.remove_collection_point('bin_999')
                self.assertEqual(ctx_404.exception.status_code, 404)
                with self.assertRaises(HTTPException) as ctx_409:
                    api_main.add_collection_point(
                        api_main.Placement(node_id=after_del['collection_points'][0]['node_id'])
                    )
                self.assertEqual(ctx_409.exception.status_code, 409)


if __name__ == '__main__':
    unittest.main()
