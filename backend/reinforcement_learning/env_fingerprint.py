"""Phase A — Deterministic Environment Fingerprinting & Policy Compatibility Metadata."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.environment.config_store import _merge_simulation_params, edge_key

ENV_FINGERPRINT_SCHEMA_VERSION = 'env_fp_v1'
STATE_SCHEMA_VERSION = 'v2_6cat_return_safety'
ACTION_SCHEMA_VERSION = 'v1_move_collect_charge'
REWARD_VERSION = 'v1_charge_reward'
DEFAULT_SAFETY_SUPERVISION_VERSION = 'v4_conservative'
SUPPORTED_SAFETY_SUPERVISION_VERSIONS = frozenset({
    'none',
    'v3_aggressive',
    'v4_conservative',
})


def _round_num(value: Any, digits: int = 6) -> float:
    return round(float(value), digits)


def canonicalize_environment(
    graph_data: dict[str, Any],
    config_data: dict[str, Any],
) -> dict[str, Any]:
    """Build a canonical, deterministic representation of learning-relevant environment state.

    Includes:
    - Graph topology, node IDs & metric coordinates, edge endpoints, lengths, surfaces, blocked flags.
    - Non-normal edge conditions (blocked / slippery).
    - Collection point IDs, node locations, active flags, capacities, and waste quantities.
    - Charging station node ID and robot start node ID.
    - Normalized simulation_params (battery physics, transition probabilities, max_steps).

    Excludes cosmetic/non-behavioral fields:
    - `label`, `notes`, `version`, `buildings`, `surrounding_buildings`, legends, warnings.
    """
    sim_params = _merge_simulation_params(config_data.get('simulation_params'))

    nodes = sorted(
        (
            {
                'id': str(n['id']),
                'x_m': _round_num(n.get('x_m', 0.0), 6),
                'y_m': _round_num(n.get('y_m', 0.0), 6),
            }
            for n in graph_data.get('nodes', [])
        ),
        key=lambda item: item['id'],
    )

    edges = sorted(
        (
            {
                'edge_key': edge_key(str(e['from']), str(e['to'])),
                'length_m': _round_num(e['length_m'], 6),
                'surface': str(e.get('surface', 'normal')),
                'blocked': bool(e.get('blocked', False)),
            }
            for e in graph_data.get('edges', [])
        ),
        key=lambda item: item['edge_key'],
    )

    raw_conditions = config_data.get('edge_conditions', {}) or {}
    if not isinstance(raw_conditions, dict):
        raise ValueError('edge_conditions must be a dict.')
    edge_conditions: dict[str, str] = {}
    for k, v in sorted(raw_conditions.items()):
        if not isinstance(k, str) or '|' not in k:
            raise ValueError(f'Malformed edge_condition key: {k!r}')
        parts = k.split('|')
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise ValueError(f'Malformed edge_condition key: {k!r}')
        norm_k = edge_key(parts[0].strip(), parts[1].strip())
        cond = str(v)
        if norm_k in edge_conditions and edge_conditions[norm_k] != cond:
            raise ValueError(f'Conflicting edge_conditions for edge {norm_k}.')
        if cond != 'normal':
            edge_conditions[norm_k] = cond
    edge_conditions = dict(sorted(edge_conditions.items()))

    collection_points = sorted(
        (
            {
                'id': str(b['id']),
                'node_id': str(b['node_id']),
                'active': bool(b.get('active', True)),
                'capacity': _round_num(
                    b.get('capacity', sim_params['default_bin_capacity']), 6
                ),
                'waste_quantity': _round_num(
                    b.get('waste_quantity', sim_params['default_bin_waste']), 6
                ),
            }
            for b in config_data.get('collection_points', [])
        ),
        key=lambda item: item['id'],
    )

    norm_params = {
        'battery_max': _round_num(sim_params['battery_max'], 6),
        'initial_battery': _round_num(sim_params['initial_battery'], 6),
        'battery_cost_per_meter': _round_num(sim_params['battery_cost_per_meter'], 6),
        'slippery_battery_multiplier': _round_num(sim_params['slippery_battery_multiplier'], 6),
        'failed_move_battery_cost': _round_num(sim_params['failed_move_battery_cost'], 6),
        'low_battery_threshold': _round_num(sim_params['low_battery_threshold'], 6),
        'charge_amount_per_step': _round_num(sim_params['charge_amount_per_step'], 6),
        'default_bin_capacity': _round_num(sim_params['default_bin_capacity'], 6),
        'default_bin_waste': _round_num(sim_params['default_bin_waste'], 6),
        'max_steps': int(sim_params['max_steps']),
        'normal_transition_probs': {
            k: _round_num(sim_params['normal_transition_probs'][k], 6)
            for k in ('success', 'divert', 'stay')
        },
        'slippery_transition_probs': {
            k: _round_num(sim_params['slippery_transition_probs'][k], 6)
            for k in ('success', 'divert', 'stay')
        },
    }

    return {
        'fingerprint_schema_version': ENV_FINGERPRINT_SCHEMA_VERSION,
        'graph': {
            'nodes': nodes,
            'edges': edges,
        },
        'edge_conditions': edge_conditions,
        'collection_points': collection_points,
        'charging_station_node_id': str(config_data['charging_station']['node_id']),
        'robot_start_node': str(config_data['robot_start_node']),
        'simulation_params': norm_params,
    }


def compute_env_fingerprint(
    graph_data: dict[str, Any],
    config_data: dict[str, Any],
) -> str:
    """Compute full SHA-256 hex fingerprint of the canonical simulation environment."""
    canonical = canonicalize_environment(graph_data, config_data)
    payload = json.dumps(
        canonical,
        sort_keys=True,
        separators=(',', ':'),
        ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def current_policy_compatibility(
    safety_supervision_version: str = DEFAULT_SAFETY_SUPERVISION_VERSION,
) -> dict[str, str]:
    """Return the active RL policy compatibility metadata separate from env_fingerprint."""
    return {
        'state_schema_version': STATE_SCHEMA_VERSION,
        'action_schema_version': ACTION_SCHEMA_VERSION,
        'reward_version': REWARD_VERSION,
        'safety_supervision_version': str(safety_supervision_version),
    }
