"""Phase 1B — EcoSweep Campus Simulation Environment Core.

Provides a deterministic, React-independent Python simulation of one autonomous
waste-collection robot navigating the 1-component active KIET campus graph.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field, asdict
from enum import Enum
import random
from typing import Any

from backend.environment.config_store import (
    edge_key,
    load_config,
    load_graph,
    validate_config,
)


class SimulationStatus(str, Enum):
    READY = 'READY'
    RUNNING = 'RUNNING'
    PAUSED = 'PAUSED'
    COMPLETED = 'COMPLETED'
    BATTERY_DEPLETED = 'BATTERY_DEPLETED'
    FAILED = 'FAILED'


TERMINAL_STATUSES = {
    SimulationStatus.COMPLETED,
    SimulationStatus.BATTERY_DEPLETED,
    SimulationStatus.FAILED,
}


def battery_category(battery: float) -> str:
    """Discretized six-category battery state representation."""
    if battery >= 80.0:
        return 'VERY_HIGH'
    if battery >= 60.0:
        return 'HIGH'
    if battery >= 40.0:
        return 'MEDIUM'
    if battery >= 20.0:
        return 'LOW'
    if battery > 0.0:
        return 'CRITICAL'
    return 'EMPTY'


@dataclass
class CollectionBinState:
    id: str
    node_id: str
    label: str
    capacity: float
    initial_waste: float
    remaining_waste: float
    collected_quantity: float = 0.0

    @property
    def fill_percentage(self) -> float:
        if self.capacity <= 0:
            return 0.0
        return round(100.0 * self.remaining_waste / self.capacity, 2)

    @property
    def status(self) -> str:
        return 'pending' if self.remaining_waste > 0.0 else 'collected'

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'node_id': self.node_id,
            'label': self.label,
            'capacity': round(self.capacity, 3),
            'initial_waste': round(self.initial_waste, 3),
            'remaining_waste': round(self.remaining_waste, 3),
            'collected_quantity': round(self.collected_quantity, 3),
            'fill_percentage': self.fill_percentage,
            'status': self.status,
        }


@dataclass
class RobotState:
    current_node_id: str
    battery: float
    battery_max: float
    low_battery_threshold: float
    total_waste_collected: float = 0.0
    current_task: str = 'idle'
    status: SimulationStatus = SimulationStatus.READY
    step_count: int = 0
    max_steps: int = 250
    movement_count: int = 0
    total_distance_m: float = 0.0
    charging_count: int = 0
    termination_reason: str | None = None
    collection_history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'current_node_id': self.current_node_id,
            'battery': round(self.battery, 3),
            'battery_max': round(self.battery_max, 3),
            'battery_category': battery_category(self.battery),
            'low_battery': self.battery < self.low_battery_threshold,
            'total_waste_collected': round(self.total_waste_collected, 3),
            'current_task': self.current_task,
            'status': self.status.value,
            'termination_reason': self.termination_reason,
            'step_count': self.step_count,
            'max_steps': self.max_steps,
            'movement_count': self.movement_count,
            'total_distance_m': round(self.total_distance_m, 3),
            'charging_count': self.charging_count,
            'collection_history': deepcopy(self.collection_history),
        }


class CampusEnvironment:
    """Standalone graph-based simulation environment for EcoSweep."""

    def __init__(
        self,
        graph_data: dict[str, Any] | None = None,
        config_data: dict[str, Any] | None = None,
        seed: int | None = 42,
    ) -> None:
        self._graph = deepcopy(graph_data) if graph_data is not None else load_graph()
        raw_cfg = deepcopy(config_data) if config_data is not None else load_config()
        self._config = validate_config(raw_cfg) if config_data is None else raw_cfg
        self._validate_active_graph()

        self._nodes: dict[str, dict[str, Any]] = {
            n['id']: n for n in self._graph['nodes']
        }
        self._adjacency: dict[str, dict[str, dict[str, Any]]] = {
            nid: {} for nid in self._nodes
        }
        self._build_adjacency()

        self._seed = seed
        self._rng = random.Random(seed)
        self._robot: RobotState
        self._bins: dict[str, CollectionBinState] = {}
        self._bin_by_node: dict[str, str] = {}
        self._events: list[dict[str, Any]] = []
        self.reset(seed=seed)

    def _validate_active_graph(self) -> None:
        comps = self._graph.get('components', [])
        if len(comps) != 1:
            raise ValueError(
                f'Active simulation graph must have exactly 1 connected component, got {len(comps)}.'
            )

    def _build_adjacency(self) -> None:
        edge_conditions = self._config.get('edge_conditions', {})
        for e in self._graph['edges']:
            u, v = e['from'], e['to']
            if u not in self._nodes or v not in self._nodes:
                continue
            key = edge_key(u, v)
            condition = edge_conditions.get(key, e.get('surface', 'normal'))
            if e.get('blocked'):
                condition = 'blocked'
            info = {
                'edge_key': key,
                'length_m': float(e['length_m']),
                'condition': condition,
            }
            self._adjacency[u][v] = dict(info, neighbor=v)
            self._adjacency[v][u] = dict(info, neighbor=u)

    def _params(self) -> dict[str, Any]:
        return self._config['simulation_params']

    def _edge_battery_cost(self, edge_info: dict[str, Any]) -> float:
        p = self._params()
        cost = edge_info['length_m'] * float(p['battery_cost_per_meter'])
        if edge_info['condition'] == 'slippery':
            cost *= float(p['slippery_battery_multiplier'])
        return round(cost, 4)

    def _ensure_not_terminal_or_paused(self) -> None:
        if self._robot.status in TERMINAL_STATUSES:
            raise ValueError(
                f'Simulation is in terminal status {self._robot.status.value}. Reset to continue.'
            )
        if self._robot.status == SimulationStatus.PAUSED:
            raise ValueError('Simulation is paused. Resume before stepping.')

    def _check_step_limit_or_stranded(self) -> None:
        if self._robot.status in TERMINAL_STATUSES:
            return
        if self._robot.battery <= 0.0:
            self._robot.battery = 0.0
            self._robot.status = SimulationStatus.BATTERY_DEPLETED
            self._robot.current_task = 'battery_depleted'
            self._robot.termination_reason = 'battery_depleted'
            return

        # If robot is not at charger and cannot afford any non-blocked neighbour move, it is stranded.
        charger_node = self._config['charging_station']['node_id']
        if self._robot.current_node_id != charger_node:
            can_move_anywhere = any(
                info['condition'] != 'blocked'
                and self._robot.battery >= self._edge_battery_cost(info)
                for info in self._adjacency[self._robot.current_node_id].values()
            )
            if not can_move_anywhere:
                self._robot.status = SimulationStatus.BATTERY_DEPLETED
                self._robot.current_task = 'battery_depleted'
                self._robot.termination_reason = 'battery_depleted'
                return

        if self._robot.step_count >= self._robot.max_steps:
            self._robot.status = SimulationStatus.FAILED
            self._robot.current_task = 'max_steps_reached'
            self._robot.termination_reason = 'max_steps_reached'

    def _record_event(self, event_type: str, **details: Any) -> dict[str, Any]:
        event = {
            'step': self._robot.step_count,
            'type': event_type,
            **details,
        }
        self._events.append(event)
        return event

    def reset(
        self,
        seed: int | None = None,
        reload_config: bool = False,
    ) -> dict[str, Any]:
        if reload_config:
            self._config = validate_config(load_config())
            self._adjacency = {nid: {} for nid in self._nodes}
            self._build_adjacency()

        if seed is not None:
            self._seed = seed
        self._rng = random.Random(self._seed)

        p = self._params()
        start_node = self._config['robot_start_node']
        if start_node not in self._nodes:
            raise ValueError(f'Robot start node {start_node} not in active graph.')

        self._robot = RobotState(
            current_node_id=start_node,
            battery=float(p['initial_battery']),
            battery_max=float(p['battery_max']),
            low_battery_threshold=float(p['low_battery_threshold']),
            max_steps=int(p['max_steps']),
            status=SimulationStatus.READY,
            current_task='idle',
        )

        self._bins = {}
        self._bin_by_node = {}
        for item in self._config['collection_points']:
            cap = float(item.get('capacity', p['default_bin_capacity']))
            waste = float(item.get('waste_quantity', cap))
            waste = max(0.0, min(cap, waste))
            b = CollectionBinState(
                id=item['id'],
                node_id=item['node_id'],
                label=item['label'],
                capacity=cap,
                initial_waste=waste,
                remaining_waste=waste,
                collected_quantity=0.0,
            )
            self._bins[b.id] = b
            self._bin_by_node[b.node_id] = b.id

        self._events = []
        self._record_event(
            'reset',
            node_id=start_node,
            battery=self._robot.battery,
            seed=self._seed,
        )
        return self.get_state()

    def pause(self) -> dict[str, Any]:
        if self._robot.status in TERMINAL_STATUSES:
            raise ValueError(f'Cannot pause terminal simulation ({self._robot.status.value}).')
        self._robot.status = SimulationStatus.PAUSED
        self._record_event('pause', node_id=self._robot.current_node_id)
        return self.get_state()

    def resume(self) -> dict[str, Any]:
        if self._robot.status != SimulationStatus.PAUSED:
            raise ValueError('Simulation is not paused.')
        self._robot.status = SimulationStatus.RUNNING
        self._record_event('resume', node_id=self._robot.current_node_id)
        return self.get_state()

    def terminate(self, status: SimulationStatus, reason: str) -> dict[str, Any]:
        """Explicitly transition a non-terminal simulation to a terminal status with reason."""
        if status not in TERMINAL_STATUSES:
            raise ValueError(f'Status {status} is not a terminal status.')
        if self._robot.status not in TERMINAL_STATUSES:
            self._robot.status = status
            self._robot.current_task = reason
            self._robot.termination_reason = reason
            self._record_event(
                'terminate',
                status=status.value,
                reason=reason,
                node_id=self._robot.current_node_id,
                battery=round(self._robot.battery, 3),
            )
        return self.get_state()

    def get_state(self) -> dict[str, Any]:
        bins_list = [b.to_dict() for b in self._bins.values()]
        remaining_bins = sum(1 for b in self._bins.values() if b.remaining_waste > 0.0)
        total_remaining_waste = round(
            sum(b.remaining_waste for b in self._bins.values()), 3
        )
        return {
            'robot': self._robot.to_dict(),
            'bins': bins_list,
            'charging_station': deepcopy(self._config['charging_station']),
            'seed': self._seed,
            'remaining_bins_count': remaining_bins,
            'total_remaining_waste': total_remaining_waste,
        }

    def get_valid_actions(self) -> dict[str, Any]:
        cur = self._robot.current_node_id
        neighbors = []
        for nid, info in self._adjacency[cur].items():
            cost = self._edge_battery_cost(info)
            is_blocked = info['condition'] == 'blocked'
            neighbors.append({
                'node_id': nid,
                'edge_key': info['edge_key'],
                'length_m': round(info['length_m'], 3),
                'condition': info['condition'],
                'blocked': is_blocked,
                'estimated_battery_cost': round(cost, 3),
                'affordable': (not is_blocked) and (self._robot.battery >= cost),
            })

        bin_id = self._bin_by_node.get(cur)
        can_collect = bool(bin_id and self._bins[bin_id].remaining_waste > 0.0)
        at_charger = cur == self._config['charging_station']['node_id']
        return {
            'current_node_id': cur,
            'neighbors': neighbors,
            'can_collect': can_collect,
            'collectible_bin_id': bin_id if can_collect else None,
            'can_charge': at_charger,
            'already_full_battery': self._robot.battery >= self._robot.battery_max,
        }

    def move(self, target_node_id: str) -> dict[str, Any]:
        self._ensure_not_terminal_or_paused()
        if target_node_id not in self._nodes:
            raise ValueError(f'Invalid target node: {target_node_id}')

        cur = self._robot.current_node_id
        if target_node_id == cur:
            raise ValueError('Target node must be a neighbouring node, not the current node.')
        edge_info = self._adjacency[cur].get(target_node_id)
        if edge_info is None:
            raise ValueError(f'No pathway edge exists between {cur} and {target_node_id}.')
        if edge_info['condition'] == 'blocked':
            raise ValueError(f'Pathway edge {edge_info["edge_key"]} is blocked.')

        intended_cost = self._edge_battery_cost(edge_info)
        if self._robot.battery < intended_cost:
            self._check_step_limit_or_stranded()
            raise ValueError(
                f'Insufficient battery ({self._robot.battery:.2f}%) for move costing {intended_cost:.2f}%.'
            )

        self._robot.status = SimulationStatus.RUNNING
        self._robot.current_task = 'navigating'
        self._robot.step_count += 1
        self._robot.movement_count += 1

        p = self._params()
        probs = (
            p['slippery_transition_probs']
            if edge_info['condition'] == 'slippery'
            else p['normal_transition_probs']
        )
        u = self._rng.random()
        p_success = float(probs['success'])
        p_divert = float(probs['divert'])

        if u < p_success:
            outcome = 'success'
            actual_node = target_node_id
            actual_cost = intended_cost
            actual_dist = edge_info['length_m']
        elif u < p_success + p_divert:
            # Divert only to another valid, non-blocked connected neighbour.
            alternatives = [
                info
                for nid, info in self._adjacency[cur].items()
                if nid != target_node_id and info['condition'] != 'blocked'
            ]
            affordable_alts = [
                info for info in alternatives if self._robot.battery >= self._edge_battery_cost(info)
            ]
            pool = affordable_alts or alternatives
            if pool:
                chosen = self._rng.choice(sorted(pool, key=lambda x: x['neighbor']))
                outcome = 'divert'
                actual_node = chosen['neighbor']
                actual_cost = min(self._robot.battery, self._edge_battery_cost(chosen))
                actual_dist = chosen['length_m']
            else:
                outcome = 'stay'
                actual_node = cur
                actual_cost = min(self._robot.battery, float(p['failed_move_battery_cost']))
                actual_dist = 0.0
        else:
            outcome = 'stay'
            actual_node = cur
            actual_cost = min(self._robot.battery, float(p['failed_move_battery_cost']))
            actual_dist = 0.0

        self._robot.current_node_id = actual_node
        self._robot.battery = max(0.0, round(self._robot.battery - actual_cost, 4))
        self._robot.total_distance_m = round(self._robot.total_distance_m + actual_dist, 4)

        self._check_step_limit_or_stranded()
        event = self._record_event(
            'move',
            from_node=cur,
            intended_node=target_node_id,
            actual_node=actual_node,
            edge_condition=edge_info['condition'],
            outcome=outcome,
            distance_m=round(actual_dist, 3),
            battery_used=round(actual_cost, 3),
            battery_after=round(self._robot.battery, 3),
        )
        return {
            'outcome': outcome,
            'from_node': cur,
            'intended_node': target_node_id,
            'actual_node': actual_node,
            'distance_m': round(actual_dist, 3),
            'battery_used': round(actual_cost, 3),
            'event': event,
            'state': self.get_state(),
        }

    def collect(self) -> dict[str, Any]:
        self._ensure_not_terminal_or_paused()
        cur = self._robot.current_node_id
        bin_id = self._bin_by_node.get(cur)
        if bin_id is None:
            raise ValueError(f'No collection point is located at node {cur}.')
        bin_state = self._bins[bin_id]
        if bin_state.remaining_waste <= 0.0:
            raise ValueError(f'Collection point {bin_id} is already empty.')

        self._robot.status = SimulationStatus.RUNNING
        self._robot.current_task = 'collecting'
        self._robot.step_count += 1

        collected = bin_state.remaining_waste
        bin_state.remaining_waste = 0.0
        bin_state.collected_quantity = round(bin_state.collected_quantity + collected, 3)
        self._robot.total_waste_collected = round(
            self._robot.total_waste_collected + collected, 3
        )

        record = {
            'step': self._robot.step_count,
            'bin_id': bin_state.id,
            'node_id': cur,
            'label': bin_state.label,
            'quantity': round(collected, 3),
        }
        self._robot.collection_history.append(record)

        if all(b.remaining_waste <= 0.0 for b in self._bins.values()):
            self._robot.status = SimulationStatus.COMPLETED
            self._robot.current_task = 'completed'
            self._robot.termination_reason = 'all_bins_collected'
        else:
            self._check_step_limit_or_stranded()

        event = self._record_event(
            'collect',
            bin_id=bin_state.id,
            node_id=cur,
            quantity=round(collected, 3),
            total_waste_collected=self._robot.total_waste_collected,
        )
        return {
            'bin_id': bin_state.id,
            'collected_amount': round(collected, 3),
            'event': event,
            'state': self.get_state(),
        }

    def charge(self) -> dict[str, Any]:
        self._ensure_not_terminal_or_paused()
        cur = self._robot.current_node_id
        charger_node = self._config['charging_station']['node_id']
        if cur != charger_node:
            raise ValueError(
                f'Robot is at {cur}; charging is only possible at charging station {charger_node}.'
            )

        self._robot.status = SimulationStatus.RUNNING
        self._robot.current_task = 'charging'
        self._robot.step_count += 1
        self._robot.charging_count += 1

        p = self._params()
        already_full = self._robot.battery >= self._robot.battery_max
        added = min(float(p['charge_amount_per_step']), self._robot.battery_max - self._robot.battery)
        added = max(0.0, round(added, 4))
        self._robot.battery = min(self._robot.battery_max, round(self._robot.battery + added, 4))

        self._check_step_limit_or_stranded()
        event = self._record_event(
            'charge',
            node_id=cur,
            charged_amount=round(added, 3),
            battery_after=round(self._robot.battery, 3),
            already_full=already_full,
        )
        return {
            'charged_amount': round(added, 3),
            'already_full': already_full,
            'battery': round(self._robot.battery, 3),
            'event': event,
            'state': self.get_state(),
        }

    def get_events(self, limit: int = 50) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        return deepcopy(self._events[-limit:])

    def get_config(self) -> dict[str, Any]:
        return deepcopy(self._config)
