"""Rule-based graph-pathfinding baseline controller for testing Phase 1B.

Uses NetworkX shortest paths weighted by exact environment battery cost
(including the 1.25x slippery-edge multiplier) on the non-blocked active
campus graph. Guarantees every journey terminates in a terminal status with
an explicit termination reason. No Q-learning or learned policy is used here.
"""
from __future__ import annotations

from typing import Any
import networkx as nx

from backend.environment.campus_env import (
    CampusEnvironment,
    SimulationStatus,
    TERMINAL_STATUSES,
)


def _build_walkable_nx(env: CampusEnvironment) -> nx.Graph:
    cfg = env.get_config()
    edge_conditions = cfg.get('edge_conditions', {})
    params = cfg['simulation_params']
    cost_per_m = float(params['battery_cost_per_meter'])
    slippery_mult = float(params['slippery_battery_multiplier'])

    g = nx.Graph()
    for n in env._graph['nodes']:
        g.add_node(n['id'])
    for e in env._graph['edges']:
        u, v = e['from'], e['to']
        key = '|'.join(sorted((u, v)))
        cond = edge_conditions.get(key, e.get('surface', 'normal'))
        if e.get('blocked') or cond == 'blocked':
            continue
        length_m = float(e['length_m'])
        battery_cost = length_m * cost_per_m * (slippery_mult if cond == 'slippery' else 1.0)
        g.add_edge(
            u,
            v,
            length_m=length_m,
            battery_cost=round(battery_cost, 4),
            condition=cond,
        )
    return g


def _route_battery_cost(
    walkable: nx.Graph, source: str, target: str
) -> tuple[list[str], float] | tuple[None, None]:
    try:
        path = nx.shortest_path(walkable, source, target, weight='battery_cost')
        cost = nx.path_weight(walkable, path, weight='battery_cost')
        return path, float(cost)
    except nx.NetworkXNoPath:
        return None, None


def run_rule_based_journey(
    env: CampusEnvironment,
    safety_margin: float = 1.25,
) -> dict[str, Any]:
    """Execute a rule-based collection & recharge journey with safe termination."""
    walkable = _build_walkable_nx(env)
    cfg = env.get_config()
    charger_node = cfg['charging_station']['node_id']
    params = cfg['simulation_params']
    low_thresh = float(params['low_battery_threshold'])
    terminal_names = {s.value for s in TERMINAL_STATUSES}

    while True:
        state = env.get_state()
        robot = state['robot']
        if robot['status'] in terminal_names:
            break

        cur = robot['current_node_id']
        actions = env.get_valid_actions()

        # 1. Collect immediately if standing at a pending bin.
        if actions['can_collect']:
            env.collect()
            continue

        # 2. Identify pending bins and plan battery-optimal routes.
        pending_bins = [b for b in state['bins'] if b['status'] == 'pending']
        if not pending_bins:
            env.terminate(SimulationStatus.COMPLETED, 'all_bins_collected')
            break

        reachable_bins = []
        for b in pending_bins:
            path_to_bin, batt_to_bin = _route_battery_cost(walkable, cur, b['node_id'])
            if path_to_bin is None or batt_to_bin is None:
                continue
            _, batt_bin_to_charger = _route_battery_cost(walkable, b['node_id'], charger_node)
            reachable_bins.append((batt_to_bin, batt_bin_to_charger, path_to_bin, b))

        if not reachable_bins:
            env.terminate(SimulationStatus.FAILED, 'unreachable_bins_remaining')
            break

        reachable_bins.sort(key=lambda x: x[0])
        batt_to_bin, batt_bin_to_charger, path_to_bin, _ = reachable_bins[0]

        # Estimate battery needed for bin + safe return to charger (accounting for slippery edges).
        if batt_bin_to_charger is not None:
            needed_battery = (batt_to_bin + batt_bin_to_charger) * safety_margin
        else:
            needed_battery = batt_to_bin * safety_margin

        # 3. Charge at charger if needed before departing.
        if cur == charger_node and robot['battery'] < robot['battery_max'] and (
            robot['battery'] < needed_battery or robot['battery'] < low_thresh
        ):
            env.charge()
            continue

        # 4. Return to charger if battery is below required round-trip or low threshold.
        path_to_charger, batt_to_charger = _route_battery_cost(walkable, cur, charger_node)
        should_recharge = robot['battery'] < needed_battery or robot['battery'] < low_thresh

        if should_recharge and cur != charger_node:
            if path_to_charger is not None and len(path_to_charger) >= 2:
                next_chg = path_to_charger[1]
                step_cost = walkable[cur][next_chg]['battery_cost']
                if robot['battery'] >= step_cost:
                    env.move(next_chg)
                    continue
                # Cannot afford step along cheapest path to charger; check if any move is affordable.
                if not any(n['affordable'] for n in actions['neighbors']):
                    env.terminate(SimulationStatus.BATTERY_DEPLETED, 'battery_depleted')
                    break
                env.terminate(SimulationStatus.FAILED, 'insufficient_battery_for_safe_return')
                break
            # Charger is unreachable; only continue toward bin if we can afford it without charger.
            if robot['battery'] < batt_to_bin:
                env.terminate(SimulationStatus.FAILED, 'charger_unreachable_and_low_battery')
                break

        # 5. Move toward nearest reachable pending bin only if next step leaves safe return margin.
        if len(path_to_bin) >= 2:
            next_node = path_to_bin[1]
            step_cost = walkable[cur][next_node]['battery_cost']
            _, return_from_next = _route_battery_cost(walkable, next_node, charger_node)
            safe_after_step = (
                return_from_next is None
                or (robot['battery'] - step_cost) >= return_from_next * safety_margin
            )

            if not safe_after_step and cur != charger_node and path_to_charger is not None and len(path_to_charger) >= 2:
                next_chg = path_to_charger[1]
                chg_step_cost = walkable[cur][next_chg]['battery_cost']
                if robot['battery'] >= chg_step_cost:
                    env.move(next_chg)
                    continue
                env.terminate(SimulationStatus.FAILED, 'insufficient_battery_for_safe_return')
                break

            try:
                env.move(next_node)
            except ValueError:
                # Could not afford step toward bin; try returning to charger if possible.
                if cur != charger_node and path_to_charger is not None and len(path_to_charger) >= 2:
                    try:
                        env.move(path_to_charger[1])
                        continue
                    except ValueError:
                        pass
                env.terminate(SimulationStatus.FAILED, 'no_safe_action_available')
                break
        else:
            env.terminate(SimulationStatus.FAILED, 'no_safe_action_available')
            break

    final_state = env.get_state()
    final_robot = final_state['robot']
    return {
        'status': final_robot['status'],
        'termination_reason': final_robot['termination_reason'],
        'steps': final_robot['step_count'],
        'movements': final_robot['movement_count'],
        'charging_count': final_robot['charging_count'],
        'total_distance_m': final_robot['total_distance_m'],
        'total_waste_collected': final_robot['total_waste_collected'],
        'bins_collected': sum(1 for b in final_state['bins'] if b['status'] == 'collected'),
        'total_bins': len(final_state['bins']),
        'final_battery': final_robot['battery'],
        'events_count': len(env.get_events(limit=1000)),
    }
