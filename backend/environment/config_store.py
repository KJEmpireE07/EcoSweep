"""Persistent, editable EcoSweep environment configuration."""
from __future__ import annotations
from datetime import datetime, timezone
import json
import os
import re
import tempfile
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
GRAPH_PATH = ROOT / 'backend' / 'data' / 'navigation_graph.json'
CONFIG_PATH = ROOT / 'backend' / 'data' / 'simulation_sites.json'
ENVIRONMENTS_DIR = ROOT / 'backend' / 'data' / 'environments'
# Protects single-process FastAPI threads; not safe across multiple OS worker processes.
_CONFIG_LOCK = threading.RLock()
_PRESET_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$')
_PRESET_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')


class PresetConflictError(ValueError):
    """Raised when saving a preset that already exists without overwrite=True."""


class PresetNotFoundError(FileNotFoundError):
    """Raised when a requested environment preset does not exist."""


def default_simulation_params() -> dict[str, Any]:
    """Provisional simulation parameters (units and assumptions documented in AGENT.md)."""
    return {
        'battery_max': 100.0,                 # %
        'initial_battery': 100.0,             # %
        'battery_cost_per_meter': 0.08,       # % per meter (provisional: ~1,250 m max range)
        'slippery_battery_multiplier': 1.25,  # multiplier on slippery edges (provisional)
        'failed_move_battery_cost': 0.5,      # % consumed on stay/slip-in-place (provisional)
        'low_battery_threshold': 30.0,        # % (matches LOW < 30% in AGENT.md)
        'charge_amount_per_step': 25.0,       # % per charge action, capped at battery_max
        'default_bin_capacity': 20.0,         # finite waste units per bin (provisional)
        'default_bin_waste': 20.0,            # initial waste units per bin (provisional)
        'max_steps': 250,                     # maximum episode steps
        'normal_transition_probs': {
            'success': 0.80,
            'divert': 0.10,
            'stay': 0.10,
        },
        'slippery_transition_probs': {
            'success': 0.55,
            'divert': 0.30,
            'stay': 0.15,
        },
    }


def load_graph() -> dict[str, Any]:
    return json.loads(GRAPH_PATH.read_text(encoding='utf-8'))


def graph_index(graph: dict[str, Any] | None = None):
    graph = graph or load_graph()
    nodes = {n['id']: n for n in graph['nodes']}
    edges = {}
    for e in graph['edges']:
        key = edge_key(e['from'], e['to'])
        edges[key] = e
    return nodes, edges


def edge_key(a: str, b: str) -> str:
    return '|'.join(sorted((a, b)))


def _merge_simulation_params(raw_params: dict[str, Any] | None) -> dict[str, Any]:
    merged = default_simulation_params()
    if not raw_params:
        return merged
    for k, v in raw_params.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = {**merged[k], **v}
        else:
            merged[k] = v
    return merged


def default_config() -> dict[str, Any]:
    """Return a fresh canonical KIET Campus Layout B configuration."""
    graph = load_graph()
    nodes, _ = graph_index(graph)
    canonical_bins = (
        ('bin_1', 'n_157928.05_3185697.50', 'Admin'),
        ('bin_2', 'n_157967.34_3185574.60', 'C Block'),
        ('bin_3', 'n_158051.19_3185594.14', 'Amul / Central Walkway'),
        ('bin_4', 'n_158144.15_3185551.64', 'Auditorium'),
        ('bin_5', 'n_158052.33_3185486.91', 'F Block / KSOP'),
    )
    charger_node = 'n_158021.91_3185600.08'
    for _, nid, _ in canonical_bins:
        if nid not in nodes:
            raise ValueError(f'Canonical Layout B bin node {nid} missing from navigation graph.')
    if charger_node not in nodes:
        raise ValueError(f'Canonical Layout B charger node {charger_node} missing from navigation graph.')

    params = default_simulation_params()
    return {
        'version': 1,
        'collection_points': [
            {
                'id': bid,
                'node_id': nid,
                'label': label,
                'active': True,
                'status': 'pending',
                'capacity': params['default_bin_capacity'],
                'waste_quantity': params['default_bin_waste'],
            }
            for bid, nid, label in canonical_bins
        ],
        'charging_station': {'node_id': charger_node, 'label': 'Charging station'},
        'edge_conditions': {},
        'robot_start_node': charger_node,
        'simulation_params': params,
        'notes': [
            'Initial demo positions are automatically suggested from the largest connected component.',
            'Confirm every collection and charging location against the real campus before presenting them as real bins or infrastructure.',
        ],
    }


def load_config() -> dict[str, Any]:
    with _CONFIG_LOCK:
        if not CONFIG_PATH.exists():
            config = default_config()
            save_config(config)
            return config
        cfg = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        cfg['simulation_params'] = _merge_simulation_params(cfg.get('simulation_params'))
        return cfg


def _atomic_write_json(path: Path, data: dict[str, Any], *, prefix: str) -> None:
    """Atomically write JSON data to disk using temp file + fsync + replace."""
    payload = json.dumps(data, indent=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=path.parent,
            prefix=prefix,
            suffix='.tmp',
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            tf.write(payload)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def save_config(config: dict[str, Any]) -> None:
    with _CONFIG_LOCK:
        _atomic_write_json(CONFIG_PATH, config, prefix='.simulation_sites.')


def update_config(
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    validate: bool = True,
) -> dict[str, Any]:
    """Atomically execute read-modify-validate-save under the in-process config lock."""
    with _CONFIG_LOCK:
        current = load_config()
        updated = mutator(deepcopy(current))
        if validate:
            updated = validate_config(updated)
        save_config(updated)
        return updated


def _validate_probs(probs: dict[str, Any], name: str) -> None:
    keys = ('success', 'divert', 'stay')
    if not all(k in probs for k in keys):
        raise ValueError(f'{name} must define success, divert, and stay probabilities.')
    vals = [float(probs[k]) for k in keys]
    if any(v < 0 or v > 1 for v in vals):
        raise ValueError(f'{name} probabilities must be between 0 and 1.')
    if abs(sum(vals) - 1.0) > 1e-6:
        raise ValueError(f'{name} probabilities must sum to 1.0.')


def validate_config(config: dict[str, Any]) -> dict[str, Any]:
    clean = deepcopy(config)
    nodes, edges = graph_index()
    if clean.get('charging_station', {}).get('node_id') not in nodes:
        raise ValueError('Charging station must be placed on a valid navigation node.')
    if clean.get('robot_start_node') not in nodes:
        raise ValueError('Robot start must be a valid navigation node.')
    bins = clean.get('collection_points', [])
    if len(bins) < 1:
        raise ValueError('Add at least one collection point.')
    seen = set()
    for item in bins:
        if item.get('node_id') not in nodes:
            raise ValueError(f"Invalid collection point node: {item.get('node_id')}")
        if item['node_id'] in seen:
            raise ValueError('Two collection points cannot occupy the same node.')
        seen.add(item['node_id'])
    for key, condition in clean.get('edge_conditions', {}).items():
        if key not in edges:
            raise ValueError(f'Unknown pathway edge: {key}')
        if condition not in ('blocked', 'slippery', 'normal'):
            raise ValueError(f'Invalid pathway condition: {condition}')

    params = _merge_simulation_params(clean.get('simulation_params'))
    if float(params['battery_max']) <= 0:
        raise ValueError('battery_max must be positive.')
    if not (0 <= float(params['initial_battery']) <= float(params['battery_max'])):
        raise ValueError('initial_battery must be between 0 and battery_max.')
    if float(params['battery_cost_per_meter']) < 0:
        raise ValueError('battery_cost_per_meter must be non-negative.')
    if int(params['max_steps']) < 1:
        raise ValueError('max_steps must be at least 1.')
    _validate_probs(params['normal_transition_probs'], 'normal_transition_probs')
    _validate_probs(params['slippery_transition_probs'], 'slippery_transition_probs')
    clean['simulation_params'] = params
    return clean


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_preset_name(name: str) -> str:
    """Validate a user-provided preset name and return its trimmed form."""
    if not isinstance(name, str):
        raise ValueError('Preset name must be a string.')
    clean = name.strip()
    if not clean:
        raise ValueError('Preset name is required.')
    if len(clean) > 64:
        raise ValueError('Preset name must be 64 characters or fewer.')
    if '..' in clean or '/' in clean or '\\' in clean:
        raise ValueError('Preset name contains disallowed path characters.')
    if not _PRESET_NAME_RE.match(clean):
        raise ValueError('Preset name may only use letters, numbers, spaces, hyphens, and underscores.')
    return clean


def _preset_id_from_name(clean_name: str) -> str:
    slug = re.sub(r'[ _]+', '-', clean_name.lower()).strip('-')
    if not slug or not _PRESET_ID_RE.match(slug):
        raise ValueError('Preset name could not be converted to a safe identifier.')
    return slug


def _resolve_preset_path(preset_id: str) -> Path:
    if not isinstance(preset_id, str) or not preset_id.strip():
        raise ValueError('Preset identifier is required.')
    clean_id = preset_id.strip()
    if '..' in clean_id or '/' in clean_id or '\\' in clean_id or not _PRESET_ID_RE.match(clean_id):
        raise ValueError('Preset identifier contains disallowed characters.')
    base = ENVIRONMENTS_DIR.resolve()
    target = (base / f'{clean_id}.json').resolve()
    if target.parent != base:
        raise ValueError('Preset path escapes the environments directory.')
    return target


def _build_preset_summary(preset_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    cfg = payload.get('config', {})
    edge_conds = cfg.get('edge_conditions', {}) or {}
    blocked_count = sum(1 for v in edge_conds.values() if v == 'blocked')
    slippery_count = sum(1 for v in edge_conds.values() if v == 'slippery')
    return {
        'preset_id': preset_id,
        'name': str(payload.get('name') or preset_id),
        'saved_at': payload.get('saved_at'),
        'updated_at': payload.get('updated_at'),
        'env_fingerprint': payload.get('env_fingerprint'),
        'collection_point_count': len(cfg.get('collection_points', [])),
        'blocked_edge_count': blocked_count,
        'slippery_edge_count': slippery_count,
        'charging_station_node': (cfg.get('charging_station') or {}).get('node_id'),
        'robot_start_node': cfg.get('robot_start_node'),
    }


def list_environment_presets() -> list[dict[str, Any]]:
    """List valid saved environment presets with safe display metadata."""
    with _CONFIG_LOCK:
        if not ENVIRONMENTS_DIR.exists():
            return []
        presets: list[dict[str, Any]] = []
        for path in sorted(ENVIRONMENTS_DIR.glob('*.json')):
            if path.name.startswith('.'):
                continue
            try:
                raw = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(raw, dict) or not isinstance(raw.get('config'), dict):
                    continue
                validate_config(raw['config'])
                presets.append(_build_preset_summary(path.stem, raw))
            except Exception:
                continue
        presets.sort(key=lambda item: (item.get('updated_at') or '', item['name'].lower()), reverse=True)
        return presets


def save_environment_preset(
    name: str,
    *,
    overwrite: bool = False,
    env_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Save the current valid active environment under a user-provided preset name."""
    clean_name = validate_preset_name(name)
    preset_id = _preset_id_from_name(clean_name)
    with _CONFIG_LOCK:
        target = _resolve_preset_path(preset_id)
        existing_saved_at: str | None = None
        if target.exists():
            if not overwrite:
                raise PresetConflictError(f'Preset "{clean_name}" already exists.')
            try:
                existing = json.loads(target.read_text(encoding='utf-8'))
                if isinstance(existing, dict):
                    existing_saved_at = existing.get('saved_at')
            except Exception:
                existing_saved_at = None

        current_config = validate_config(load_config())
        now = _utc_now_iso()
        payload = {
            'preset_id': preset_id,
            'name': clean_name,
            'saved_at': existing_saved_at or now,
            'updated_at': now,
            'env_fingerprint': env_fingerprint,
            'config': current_config,
        }
        _atomic_write_json(target, payload, prefix=f'.{preset_id}.')
        return _build_preset_summary(preset_id, payload)


def load_environment_preset(preset_id: str) -> dict[str, Any]:
    """Load and validate a saved preset, replacing the active simulation_sites.json."""
    with _CONFIG_LOCK:
        target = _resolve_preset_path(preset_id)
        if not target.exists():
            raise PresetNotFoundError(f'Environment preset "{preset_id}" was not found.')
        try:
            raw = json.loads(target.read_text(encoding='utf-8'))
        except Exception as exc:
            raise ValueError(f'Environment preset "{preset_id}" is malformed JSON.') from exc
        if not isinstance(raw, dict) or not isinstance(raw.get('config'), dict):
            raise ValueError(f'Environment preset "{preset_id}" is missing a valid configuration.')
        validated = validate_config(raw['config'])
        save_config(validated)
        return {
            'preset': _build_preset_summary(target.stem, {**raw, 'config': validated}),
            'config': validated,
        }


def _bfs_reachable(start_node: str, edges: dict[str, dict[str, Any]], blocked_keys: set[str]) -> set[str]:
    """Return all node IDs reachable from start_node over non-blocked undirected edges."""
    adj: dict[str, list[str]] = {}
    for key, e in edges.items():
        if key in blocked_keys:
            continue
        u, v = e['from'], e['to']
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, []).append(u)
    visited = {start_node}
    queue = [start_node]
    idx = 0
    while idx < len(queue):
        cur = queue[idx]
        idx += 1
        for nxt in adj.get(cur, ()):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return visited


def validate_environment_readiness(
    config: dict[str, Any] | None = None,
    graph: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only check returning plain-language errors, warnings, and reachability telemetry."""
    with _CONFIG_LOCK:
        graph_data = graph if graph is not None else load_graph()
        cfg = deepcopy(config) if config is not None else load_config()

    nodes, edges = graph_index(graph_data)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    start_node = cfg.get('robot_start_node')
    start_valid = isinstance(start_node, str) and start_node in nodes
    if not start_valid:
        errors.append({
            'code': 'missing_or_invalid_robot_start',
            'message': 'Robot start position is missing or is not placed on a valid campus node.',
            'node_id': start_node,
        })

    charger = cfg.get('charging_station') or {}
    charger_node = charger.get('node_id') if isinstance(charger, dict) else None
    charger_label = (charger.get('label') if isinstance(charger, dict) else None) or 'Charging station'
    charger_valid = isinstance(charger_node, str) and charger_node in nodes
    if not charger_valid:
        errors.append({
            'code': 'missing_or_invalid_charger',
            'message': 'Charging station is missing or is not placed on a valid campus node.',
            'node_id': charger_node,
        })

    raw_bins = cfg.get('collection_points')
    bins = raw_bins if isinstance(raw_bins, list) else []
    active_bins = [b for b in bins if isinstance(b, dict) and b.get('active', True) is not False]
    inactive_bins = [b for b in bins if isinstance(b, dict) and b.get('active', True) is False]

    if len(active_bins) < 1:
        errors.append({
            'code': 'no_active_collection_points',
            'message': 'Add at least one active waste collection point before training or simulation.',
        })

    seen_bin_nodes: set[str] = set()
    valid_active_bins: list[dict[str, Any]] = []
    for idx, item in enumerate(active_bins):
        nid = item.get('node_id')
        bid = item.get('id') or f'bin_{idx + 1}'
        label = item.get('label') or bid
        if not isinstance(nid, str) or nid not in nodes:
            errors.append({
                'code': 'invalid_collection_point_node',
                'message': f'Collection point "{label}" is placed on an unknown navigation node ({nid}).',
                'target_id': bid,
                'node_id': nid,
            })
            continue
        if nid in seen_bin_nodes:
            errors.append({
                'code': 'duplicate_collection_point',
                'message': f'Multiple active collection points occupy the same node ({nid}).',
                'target_id': bid,
                'node_id': nid,
            })
            continue
        seen_bin_nodes.add(nid)
        valid_active_bins.append({**item, 'id': bid, 'label': label})

    raw_edge_conds = cfg.get('edge_conditions') or {}
    edge_conds = raw_edge_conds if isinstance(raw_edge_conds, dict) else {}
    blocked_keys: set[str] = set()
    slippery_count = 0
    for key, condition in edge_conds.items():
        if key not in edges:
            errors.append({
                'code': 'unknown_pathway_edge',
                'message': f'Pathway condition references an unknown edge ({key}).',
                'target_id': key,
            })
        elif condition not in ('blocked', 'slippery', 'normal'):
            errors.append({
                'code': 'invalid_pathway_condition',
                'message': f'Pathway {key} has an unsupported condition "{condition}".',
                'target_id': key,
            })
        elif condition == 'blocked':
            blocked_keys.add(key)
        elif condition == 'slippery':
            slippery_count += 1

    try:
        params = _merge_simulation_params(cfg.get('simulation_params'))
        if float(params['battery_max']) <= 0:
            raise ValueError('battery_max must be positive.')
        if not (0 <= float(params['initial_battery']) <= float(params['battery_max'])):
            raise ValueError('initial_battery must be between 0 and battery_max.')
        if float(params['battery_cost_per_meter']) < 0:
            raise ValueError('battery_cost_per_meter must be non-negative.')
        if int(params['max_steps']) < 1:
            raise ValueError('max_steps must be at least 1.')
        _validate_probs(params['normal_transition_probs'], 'normal_transition_probs')
        _validate_probs(params['slippery_transition_probs'], 'slippery_transition_probs')
    except Exception as exc:
        errors.append({
            'code': 'invalid_simulation_params',
            'message': f'Simulation parameters are invalid: {exc}',
        })

    reachable_nodes: set[str] = set()
    unblocked_nodes: set[str] = set()
    if start_valid:
        reachable_nodes = _bfs_reachable(start_node, edges, blocked_keys)
        unblocked_nodes = _bfs_reachable(start_node, edges, set()) if blocked_keys else reachable_nodes

    charger_reachable = bool(start_valid and charger_valid and charger_node in reachable_nodes)
    if start_valid and charger_valid and not charger_reachable:
        caused_by_blocks = charger_node in unblocked_nodes
        reason = (
            'because blocked pathways cut off the route'
            if caused_by_blocks
            else 'because the campus graph has no connecting path'
        )
        errors.append({
            'code': 'unreachable_charger',
            'message': f'{charger_label} ({charger_node}) cannot be reached from robot start ({start_node}) {reason}.',
            'node_id': charger_node,
        })

    unreachable_bins: list[dict[str, str]] = []
    for item in valid_active_bins:
        nid = item['node_id']
        if start_valid and nid not in reachable_nodes:
            caused_by_blocks = nid in unblocked_nodes
            reason = (
                'because blocked pathways cut off all routes'
                if caused_by_blocks
                else 'because the campus graph has no connecting path'
            )
            errors.append({
                'code': 'unreachable_collection_point',
                'message': f'Collection point "{item["label"]}" ({nid}) cannot be reached from robot start ({start_node}) {reason}.',
                'target_id': item['id'],
                'node_id': nid,
            })
            unreachable_bins.append({'id': item['id'], 'label': item['label'], 'node_id': nid})

    if blocked_keys:
        warnings.append({
            'code': 'blocked_pathways_present',
            'message': f'{len(blocked_keys)} pathway(s) are marked blocked.',
        })
    if slippery_count > 0:
        warnings.append({
            'code': 'slippery_pathways_present',
            'message': f'{slippery_count} pathway(s) are marked slippery (higher battery drain and diversion risk).',
        })
    if inactive_bins:
        warnings.append({
            'code': 'inactive_collection_points',
            'message': f'{len(inactive_bins)} collection point(s) are inactive and will be skipped.',
        })

    ready = len(errors) == 0
    return {
        'ready': ready,
        'status': 'ready' if ready else 'not_ready',
        'summary': (
            'Environment is valid and ready for training and autonomous simulation.'
            if ready
            else f'Environment is not ready: {len(errors)} issue(s) must be resolved before training or simulation.'
        ),
        'errors': errors,
        'warnings': warnings,
        'checks': {
            'robot_start_node': start_node,
            'charging_station_node': charger_node,
            'charging_station_reachable': charger_reachable,
            'active_collection_points': len(active_bins),
            'reachable_collection_points': len(valid_active_bins) - len(unreachable_bins) if start_valid else 0,
            'unreachable_collection_points': unreachable_bins,
            'blocked_edge_count': len(blocked_keys),
            'slippery_edge_count': slippery_count,
            'reachable_node_count': len(reachable_nodes),
            'total_node_count': len(nodes),
        },
    }
