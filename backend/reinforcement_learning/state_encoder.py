"""State encoder and action-masking utilities for Phase 2.1 Q-learning.

Derives discrete Q-learning states and valid masked actions directly from
`CampusEnvironment.get_state()` and `CampusEnvironment.get_valid_actions()`,
reusing Phase 1B `battery_category()` and `TERMINAL_STATUSES`.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence
import networkx as nx

from backend.environment.campus_env import SimulationStatus, TERMINAL_STATUSES, battery_category
from backend.environment.config_store import edge_key

State = tuple[str, str, str, str]
Action = tuple[str, ...]

RETURN_SAFE = 'RETURN_SAFE'
RETURN_AT_RISK = 'RETURN_AT_RISK'
VALID_RETURN_FEASIBILITY = frozenset({RETURN_SAFE, RETURN_AT_RISK})
DEFAULT_RETURN_SAFETY_MARGIN = 1.25

TERMINAL_STATUS_NAMES = {s.value for s in TERMINAL_STATUSES}


def compute_return_battery_costs(
    graph: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, float | None]:
    """Precompute minimum battery cost from every graph node to the charging station."""
    nodes = {str(n['id']) for n in graph['nodes']}
    params = config['simulation_params']
    cost_per_m = float(params['battery_cost_per_meter'])
    slippery_mult = float(params['slippery_battery_multiplier'])
    edge_conditions = config.get('edge_conditions', {})

    walkable = nx.Graph()
    for nid in nodes:
        walkable.add_node(nid)

    for e in graph['edges']:
        u, v = str(e['from']), str(e['to'])
        if u not in nodes or v not in nodes:
            continue
        key = edge_key(u, v)
        condition = edge_conditions.get(key, e.get('surface', 'normal'))
        if e.get('blocked') or condition == 'blocked':
            continue
        cost = float(e['length_m']) * cost_per_m
        if condition == 'slippery':
            cost *= slippery_mult
        walkable.add_edge(u, v, weight=round(cost, 4))

    charger_node = str(config['charging_station']['node_id'])
    if charger_node not in walkable:
        return {nid: None for nid in nodes}

    dists = nx.single_source_dijkstra_path_length(walkable, charger_node, weight='weight')
    return {
        nid: (float(dists[nid]) if nid in dists else None)
        for nid in nodes
    }


def classify_return_feasibility(
    current_node: str,
    actual_battery: float,
    return_costs: Mapping[str, float | None],
    safety_margin: float = DEFAULT_RETURN_SAFETY_MARGIN,
) -> str:
    """Classify whether continuous battery covers return cost to charger with safety margin."""
    if current_node not in return_costs:
        raise ValueError(f'Missing return-cost entry for node: {current_node}')
    cost = return_costs[current_node]
    if cost is None:
        return RETURN_AT_RISK
    if cost <= 0.0:
        return RETURN_SAFE
    required_battery = float(cost) * float(safety_margin)
    return RETURN_SAFE if float(actual_battery) >= required_battery else RETURN_AT_RISK


def get_bin_order(bins: Sequence[dict[str, Any]]) -> tuple[str, ...]:
    """Return a deterministic, sorted tuple of configured collection-bin IDs."""
    ids = [str(b['id']) for b in bins]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate bin IDs found while deriving bin order.')
    return tuple(sorted(ids))


def encode_remaining_bins_mask(
    bins: Sequence[dict[str, Any]],
    bin_order: Sequence[str],
) -> str:
    """Encode pending (1) vs collected (0) bins using a fixed bin_order."""
    if len(bin_order) != len(set(bin_order)):
        raise ValueError('bin_order must not contain duplicate bin IDs.')

    by_id: dict[str, dict[str, Any]] = {}
    for b in bins:
        bid = str(b['id'])
        if bid in by_id:
            raise ValueError(f'Duplicate bin ID in environment state: {bid}')
        by_id[bid] = b

    expected = set(bin_order)
    actual = set(by_id.keys())
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing or unexpected:
        raise ValueError(
            f'Bin ID mismatch for bitmask encoding (missing={missing}, unexpected={unexpected}).'
        )

    return ''.join(
        '1' if float(by_id[bid]['remaining_waste']) > 0.0 else '0'
        for bid in bin_order
    )


def encode_state(
    state: dict[str, Any],
    bin_order: Sequence[str] | None = None,
    return_costs: Mapping[str, float | None] | None = None,
    safety_margin: float = DEFAULT_RETURN_SAFETY_MARGIN,
) -> State:
    """Encode CampusEnvironment state dict into (position, battery_category, remaining_bins_mask, return_feasibility)."""
    if return_costs is None:
        raise ValueError('return_costs lookup is required to encode V2 state.')
    robot = state['robot']
    position = str(robot['current_node_id'])
    actual_battery = float(robot['battery'])
    bat_cat = battery_category(actual_battery)
    bins = state['bins']
    order = tuple(bin_order) if bin_order is not None else get_bin_order(bins)
    mask = encode_remaining_bins_mask(bins, order)
    return_feasibility = classify_return_feasibility(
        current_node=position,
        actual_battery=actual_battery,
        return_costs=return_costs,
        safety_margin=safety_margin,
    )
    return (position, bat_cat, mask, return_feasibility)


def is_terminal_state(state: dict[str, Any]) -> bool:
    """Return True if the environment robot status is terminal."""
    raw_status = state['robot']['status']
    status_name = raw_status.value if isinstance(raw_status, SimulationStatus) else str(raw_status)
    return status_name in TERMINAL_STATUS_NAMES


def get_valid_agent_actions(
    state: dict[str, Any],
    actions_dict: dict[str, Any],
) -> list[Action]:
    """Generate masked valid actions permitted by CampusEnvironment."""
    if is_terminal_state(state):
        return []

    valid: list[Action] = []
    neighbors = sorted(
        actions_dict.get('neighbors', []),
        key=lambda n: str(n['node_id']),
    )
    for nbr in neighbors:
        if not nbr.get('blocked', False) and nbr.get('affordable', False):
            valid.append(('MOVE', str(nbr['node_id'])))

    if actions_dict.get('can_collect', False):
        valid.append(('COLLECT',))

    if actions_dict.get('can_charge', False) and not actions_dict.get(
        'already_full_battery', False
    ):
        valid.append(('CHARGE',))

    return valid


def apply_return_safety_guard(
    state: State,
    valid_actions: Sequence[Action],
    return_costs: Mapping[str, float | None],
    charger_node: str | None = None,
) -> list[Action]:
    """Prioritize charger-progress MOVE actions when RETURN_AT_RISK and away from charger.

    Preserves COLLECT (0% battery cost at current node) and CHARGE actions.
    Falls back to `valid_actions` unchanged if no charger-progress MOVE exists.
    """
    actions = list(valid_actions)
    if not actions or state[3] != RETURN_AT_RISK:
        return actions

    cur_node = state[0]
    if charger_node is not None and cur_node == charger_node:
        return actions
    cur_cost = return_costs.get(cur_node)
    if cur_cost is None or cur_cost <= 0.0:
        return actions

    progress_moves = [
        a for a in actions
        if a[0] == 'MOVE'
        and return_costs.get(a[1]) is not None
        and float(return_costs[a[1]]) < float(cur_cost)  # type: ignore[arg-type]
    ]
    if not progress_moves:
        return actions

    non_moves = [a for a in actions if a[0] != 'MOVE']
    return progress_moves + non_moves
