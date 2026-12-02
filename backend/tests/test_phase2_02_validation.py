"""PHASE2-02 isolated tests for read-only plain-language environment validation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.api import main as api_main
from backend.environment import config_store


class TestPhase202EnvironmentValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config_path = self.root / 'simulation_sites.json'
        self.base_config = config_store.default_config()
        self.config_path.write_text(json.dumps(self.base_config, indent=2), encoding='utf-8')
        self.patcher = patch.object(config_store, 'CONFIG_PATH', self.config_path)
        self.patcher.start()

    def tearDown(self) -> None:
        self.patcher.stop()
        self.tmp.cleanup()

    def test_valid_active_environment_reports_ready_with_no_side_effects(self) -> None:
        before_bytes = self.config_path.read_bytes()
        before_hash = hashlib.sha256(before_bytes).hexdigest()

        res = api_main.validate_active_environment()
        self.assertTrue(res['ready'])
        self.assertEqual(res['status'], 'ready')
        self.assertEqual(res['errors'], [])
        self.assertIn('ready for training and autonomous simulation', res['summary'].lower())
        self.assertTrue(res['checks']['charging_station_reachable'])
        self.assertEqual(
            res['checks']['reachable_collection_points'],
            res['checks']['active_collection_points'],
        )
        # Read-only guarantee: config file bytes unchanged
        self.assertEqual(hashlib.sha256(self.config_path.read_bytes()).hexdigest(), before_hash)

    def test_blocked_edges_making_bin_unreachable_reported_in_plain_language(self) -> None:
        graph = config_store.load_graph()
        cfg = config_store.load_config()
        target_bin = cfg['collection_points'][0]
        target_node = target_bin['node_id']

        # Block every incident edge to target_bin
        for e in graph['edges']:
            if e['from'] == target_node or e['to'] == target_node:
                cfg['edge_conditions'][config_store.edge_key(e['from'], e['to'])] = 'blocked'
        self.config_path.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
        before_bytes = self.config_path.read_bytes()

        res = api_main.validate_active_environment()
        self.assertFalse(res['ready'])
        self.assertEqual(res['status'], 'not_ready')
        codes = {e['code'] for e in res['errors']}
        self.assertIn('unreachable_collection_point', codes)
        msg = next(e['message'] for e in res['errors'] if e['code'] == 'unreachable_collection_point')
        self.assertIn(target_bin['label'], msg)
        self.assertIn('blocked pathways', msg)
        self.assertEqual(len(res['checks']['unreachable_collection_points']), 1)
        # Config was not silently repaired
        self.assertEqual(self.config_path.read_bytes(), before_bytes)

    def test_blocked_edges_making_charger_unreachable_reported(self) -> None:
        graph = config_store.load_graph()
        cfg = config_store.load_config()
        nodes = [n['id'] for n in graph['nodes']]
        charger_node = cfg['charging_station']['node_id']
        # Move robot start away from charger, then block all incident edges to charger
        cfg['robot_start_node'] = next(n for n in nodes if n != charger_node)
        for e in graph['edges']:
            if e['from'] == charger_node or e['to'] == charger_node:
                cfg['edge_conditions'][config_store.edge_key(e['from'], e['to'])] = 'blocked'
        self.config_path.write_text(json.dumps(cfg, indent=2), encoding='utf-8')

        res = api_main.validate_active_environment()
        self.assertFalse(res['ready'])
        self.assertFalse(res['checks']['charging_station_reachable'])
        codes = {e['code'] for e in res['errors']}
        self.assertIn('unreachable_charger', codes)

    def test_disconnected_graph_node_and_missing_placements_reported(self) -> None:
        # Synthetic graph with an isolated disconnected node
        synthetic_graph = {
            'nodes': [
                {'id': 'A'},
                {'id': 'B'},
                {'id': 'ISLAND'},
            ],
            'edges': [
                {'from': 'A', 'to': 'B', 'length': 10.0},
            ],
        }
        disconnected_cfg = {
            'robot_start_node': 'A',
            'charging_station': {'node_id': 'B', 'label': 'Main Charger'},
            'collection_points': [{'id': 'bin_1', 'node_id': 'ISLAND', 'label': 'Island Bin', 'active': True}],
            'edge_conditions': {},
        }
        res_disc = config_store.validate_environment_readiness(config=disconnected_cfg, graph=synthetic_graph)
        self.assertFalse(res_disc['ready'])
        self.assertEqual(res_disc['errors'][0]['code'], 'unreachable_collection_point')
        self.assertIn('no connecting path', res_disc['errors'][0]['message'])

        # Missing start, charger, and bins
        missing_cfg = {
            'robot_start_node': '',
            'charging_station': {},
            'collection_points': [],
            'edge_conditions': {},
        }
        res_missing = config_store.validate_environment_readiness(config=missing_cfg, graph=synthetic_graph)
        self.assertFalse(res_missing['ready'])
        codes = {e['code'] for e in res_missing['errors']}
        self.assertIn('missing_or_invalid_robot_start', codes)
        self.assertIn('missing_or_invalid_charger', codes)
        self.assertIn('no_active_collection_points', codes)


if __name__ == '__main__':
    unittest.main()
