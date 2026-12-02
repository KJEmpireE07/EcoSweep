"""Phase C1 — Backend Autonomous Simulation Controller & Session Manager."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import threading
import time
from typing import Any, Callable
import uuid

from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import load_config, load_graph
from backend.reinforcement_learning.checkpoint_manager import CheckpointError, CheckpointManager
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    PolicyRegistry,
    PolicyRegistryError,
    _validate_compatibility,
)
from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import (
    Action,
    apply_return_safety_guard,
    compute_return_battery_costs,
    encode_state,
    get_bin_order,
    get_valid_agent_actions,
    is_terminal_state,
)

SESSION_STATUS_READY = 'READY'
SESSION_STATUS_RUNNING = 'RUNNING'
SESSION_STATUS_PAUSED = 'PAUSED'
SESSION_STATUS_COMPLETED = 'COMPLETED'
SESSION_STATUS_FAILED = 'FAILED'
SESSION_STATUS_STOPPED = 'STOPPED'

ACTIVE_SESSION_STATUSES = frozenset({
    SESSION_STATUS_READY,
    SESSION_STATUS_RUNNING,
    SESSION_STATUS_PAUSED,
})
TERMINAL_SESSION_STATUSES = frozenset({
    SESSION_STATUS_COMPLETED,
    SESSION_STATUS_FAILED,
    SESSION_STATUS_STOPPED,
})


class AutonomousConflictError(RuntimeError):
    """Raised on policy lifecycle/compatibility conflicts or illegal session state transitions."""


class AutonomousNotFoundError(KeyError):
    """Raised when a requested policy ID or session ID does not exist."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_action_key(action: Action) -> str:
    return ':'.join(action)


def _format_action_obj(action: Action) -> dict[str, Any]:
    if action[0] == 'MOVE':
        return {'type': 'MOVE', 'target_node_id': action[1]}
    return {'type': action[0]}


def _policy_type_label(safety_version: str) -> str:
    if safety_version == 'none':
        return 'pure_q_learning'
    if safety_version == 'v4_conservative':
        return 'v4_conservative_safety_supervised'
    if safety_version == 'v3_aggressive':
        return 'v3_safety_supervised'
    return str(safety_version)


class AutonomousSimulationManager:
    """Manages isolated autonomous Q-learning simulation sessions.

    Note: Uses an in-process threading.Lock and supports one active session at a time.
    """

    def __init__(
        self,
        registry: PolicyRegistry,
        graph_loader: Callable[[], dict[str, Any]] = load_graph,
        config_loader: Callable[[], dict[str, Any]] = load_config,
    ) -> None:
        self.registry = registry
        self._graph_loader = graph_loader
        self._config_loader = config_loader
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _build_telemetry(sess: dict[str, Any]) -> dict[str, Any]:
        env: CampusEnvironment = sess['env']
        state = env.get_state()
        robot = state['robot']
        collected_bins = [b['id'] for b in state['bins'] if b['status'] == 'collected']
        remaining_bins = [b['id'] for b in state['bins'] if b['status'] == 'pending']
        total_bins = len(state['bins'])
        return {
            'session_id': sess['session_id'],
            'policy_id': sess['policy_id'],
            'env_fingerprint': sess['env_fingerprint'],
            'policy_type': _policy_type_label(sess['safety_supervision_version']),
            'safety_supervision_version': sess['safety_supervision_version'],
            'status': sess['status'],
            'started_at': sess['started_at'],
            'updated_at': sess['updated_at'],
            'current_state': state,
            'current_node': robot['current_node_id'],
            'robot_position': robot['current_node_id'],
            'battery_percentage': robot['battery'],
            'battery_category': robot['battery_category'],
            'collected_bins': collected_bins,
            'remaining_bins': remaining_bins,
            'mission_progress': round(len(collected_bins) / total_bins, 4) if total_bins else 0.0,
            'steps': robot['step_count'],
            'total_distance_m': robot['total_distance_m'],
            'charging_actions': robot['charging_count'],
            'last_outcome': sess['last_outcome'],
            'terminal_reason': robot.get('termination_reason') or sess.get('terminal_reason'),
            'last_decision': deepcopy(sess['last_decision']),
            'path_history': list(sess['path_history']),
            'safety_interventions_count': int(sess['safety_interventions_count']),
            'edge_conditions': deepcopy(env.get_config().get('edge_conditions', {})),
        }

    def start_session(self, policy_id: str, seed: int = 42) -> dict[str, Any]:
        with self._lock:
            for s in self._sessions.values():
                if s['status'] in ACTIVE_SESSION_STATUSES:
                    raise AutonomousConflictError(
                        f"Autonomous session {s['session_id']} is already active ({s['status']})."
                    )

            try:
                policy = self.registry.get_policy(policy_id)
            except PolicyRegistryError as exc:
                raise AutonomousNotFoundError(str(exc)) from exc

            graph_snapshot = deepcopy(self._graph_loader())
            config_snapshot = deepcopy(self._config_loader())
            active_fp = compute_env_fingerprint(graph_snapshot, config_snapshot)

            staleness = self.registry.check_policy_staleness(policy_id, active_fp)
            if staleness['is_stale']:
                raise AutonomousConflictError(
                    f'Policy {policy_id} is STALE for the active environment.'
                )
            if policy['status'] != POLICY_STATUS_APPROVED or not staleness['eligible_for_autonomous']:
                raise AutonomousConflictError(
                    f"Policy {policy_id} has status {policy['status']} and is not APPROVED for autonomous use."
                )

            try:
                _validate_compatibility(policy)
                ckpt_path, current_sha256 = self.registry._validate_checkpoint_path(
                    policy['checkpoint_path']
                )
            except PolicyRegistryError as exc:
                raise AutonomousConflictError(str(exc)) from exc

            if policy.get('evaluated_checkpoint_sha256') != current_sha256:
                raise AutonomousConflictError(
                    f'Checkpoint SHA-256 mismatch for policy {policy_id}; re-evaluation required.'
                )

            try:
                loaded = CheckpointManager(ckpt_path.parent).load_checkpoint(ckpt_path)
            except CheckpointError as exc:
                raise AutonomousConflictError(f'Invalid checkpoint for {policy_id}: {exc}') from exc

            agent = QLearningAgent(
                alpha=float((loaded.get('agent_params') or {}).get('alpha', 0.1)),
                gamma=float((loaded.get('agent_params') or {}).get('gamma', 0.98)),
                epsilon=0.0,
                min_epsilon=0.0,
                seed=int(seed),
            )
            agent.epsilon = 0.0
            agent.Q_table = dict(loaded['q_table'])
            q_snapshot = dict(agent.Q_table)

            env = CampusEnvironment(
                graph_data=graph_snapshot,
                config_data=config_snapshot,
                seed=int(seed),
            )
            return_costs = compute_return_battery_costs(graph_snapshot, config_snapshot)
            init_state = env.get_state()
            bin_order = get_bin_order(init_state['bins'])
            init_node = str(init_state['robot']['current_node_id'])

            stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
            session_id = f'auto_{stamp}_{uuid.uuid4().hex[:6]}'
            now = _utc_now_iso()
            sess = {
                'session_id': session_id,
                'policy_id': policy_id,
                'env_fingerprint': active_fp,
                'safety_supervision_version': policy['safety_supervision_version'],
                'status': SESSION_STATUS_READY,
                'started_at': now,
                'updated_at': now,
                'seed': int(seed),
                'env': env,
                'agent': agent,
                'q_snapshot': q_snapshot,
                'return_costs': return_costs,
                'bin_order': bin_order,
                'charger_node': str(config_snapshot['charging_station']['node_id']),
                'recent_moves': deque(maxlen=6),
                'path_history': [init_node],
                'safety_interventions_count': 0,
                'exec_lock': threading.Lock(),
                'last_outcome': None,
                'terminal_reason': None,
                'last_decision': None,
            }
            self._sessions[session_id] = sess
            return self._build_telemetry(sess)

    def _select_action(
        self,
        sess: dict[str, Any],
        state_key: tuple[str, str, str, str],
        valid_actions: list[Action],
    ) -> tuple[Action, bool, dict[str, float], Action, str | None]:
        agent: QLearningAgent = sess['agent']
        q_values = {_format_action_key(a): agent.get_q(state_key, a) for a in valid_actions}
        raw_choice = agent.select_action(state_key, valid_actions)
        assert raw_choice is not None

        sup = sess['safety_supervision_version']
        if sup == 'none':
            return raw_choice, False, q_values, raw_choice, None

        safe_actions = apply_return_safety_guard(
            state_key,
            valid_actions,
            sess['return_costs'],
            charger_node=sess['charger_node'],
        )
        if sup == 'v4_conservative':
            recent_moves: deque[tuple[str, str]] = sess['recent_moves']
            raw_safe = agent.select_action(state_key, safe_actions)
            avoid_actions: set[Action] = set()
            if raw_safe is not None and raw_safe[0] == 'MOVE' and len(recent_moves) == 6:
                loop_nodes = {n for edge in recent_moves for n in edge}
                if len(loop_nodes) == 2 and raw_safe[1] in loop_nodes:
                    avoid_actions.add(raw_safe)
            chosen = (
                agent.select_greedy_safe_action(state_key, safe_actions, avoid_actions=avoid_actions)
                if avoid_actions
                else raw_safe
            )
            assert chosen is not None
            loop_broken = bool(avoid_actions and chosen != raw_safe)
            if loop_broken:
                recent_moves.clear()
            intervened = chosen != raw_choice
            if not intervened:
                reason = None
            else:
                reasons: list[str] = []
                if raw_safe != raw_choice:
                    reasons.append('return_safety_guard')
                if loop_broken:
                    reasons.append('loop_breaker')
                reason = '+'.join(reasons) if reasons else 'return_safety_guard'
            return chosen, intervened, q_values, raw_choice, reason

        # v3_aggressive fallback if registered
        chosen = agent.select_action(state_key, safe_actions)
        assert chosen is not None
        intervened = chosen != raw_choice
        return chosen, intervened, q_values, raw_choice, ('return_safety_guard' if intervened else None)

    def _step_unlocked(self, sess: dict[str, Any]) -> dict[str, Any]:
        env: CampusEnvironment = sess['env']
        if sess['status'] in TERMINAL_SESSION_STATUSES or is_terminal_state(env.get_state()):
            if env.get_state()['robot']['status'] == SimulationStatus.COMPLETED.value:
                sess['status'] = SESSION_STATUS_COMPLETED
            elif sess['status'] not in TERMINAL_SESSION_STATUSES:
                sess['status'] = SESSION_STATUS_FAILED
            telem = self._build_telemetry(sess)
            telem['terminal'] = True
            telem['message'] = f"Session is already in terminal status {sess['status']}."
            return telem

        if sess['status'] == SESSION_STATUS_PAUSED:
            raise AutonomousConflictError('Session is PAUSED; resume before stepping.')

        sess['status'] = SESSION_STATUS_RUNNING
        env_state = env.get_state()
        s = encode_state(env_state, sess['bin_order'], sess['return_costs'])
        valid_actions = get_valid_agent_actions(env_state, env.get_valid_actions())

        if not valid_actions:
            env.terminate(SimulationStatus.FAILED, 'no_valid_actions')
            sess['status'] = SESSION_STATUS_FAILED
            sess['terminal_reason'] = 'no_valid_actions'
            sess['updated_at'] = _utc_now_iso()
            telem = self._build_telemetry(sess)
            telem['terminal'] = True
            return telem

        action, intervened, q_values, raw_choice, intervention_reason = self._select_action(
            sess, s, valid_actions
        )
        prev_node = env_state['robot']['current_node_id']

        try:
            if action[0] == 'MOVE':
                result = env.move(action[1])
            elif action[0] == 'COLLECT':
                result = env.collect()
            elif action[0] == 'CHARGE':
                result = env.charge()
            else:
                raise ValueError(f'Unsupported action: {action}')
        except Exception as exc:
            env.terminate(SimulationStatus.FAILED, f'execution_error: {exc}')
            sess['status'] = SESSION_STATUS_FAILED
            sess['terminal_reason'] = str(exc)
            sess['updated_at'] = _utc_now_iso()
            raise AutonomousConflictError(f'Autonomous step failed: {exc}') from exc

        agent: QLearningAgent = sess['agent']
        if agent.Q_table != sess['q_snapshot'] or agent.epsilon != 0.0:
            raise RuntimeError('Q-table or epsilon mutated during autonomous step.')

        next_state = result['state']
        next_node = str(next_state['robot']['current_node_id'])
        outcome = result.get('outcome', action[0])
        sess['last_outcome'] = outcome

        if intervened:
            sess['safety_interventions_count'] += 1
        if not sess['path_history'] or sess['path_history'][-1] != next_node:
            sess['path_history'].append(next_node)

        if action[0] == 'MOVE':
            if outcome == 'success' and next_node != prev_node:
                sess['recent_moves'].append((prev_node, next_node))
        else:
            sess['recent_moves'].clear()

        sess['last_decision'] = {
            'state_key': list(s),
            'valid_actions': [_format_action_obj(a) for a in valid_actions],
            'q_values': q_values,
            'raw_selected_action': _format_action_obj(raw_choice),
            'selected_action': _format_action_obj(action),
            'epsilon': 0.0,
            'safety_intervened': intervened,
            'intervention_reason': intervention_reason,
            'policy_type': _policy_type_label(sess['safety_supervision_version']),
        }

        robot_status = next_state['robot']['status']
        if robot_status == SimulationStatus.COMPLETED.value:
            sess['status'] = SESSION_STATUS_COMPLETED
        elif robot_status in {SimulationStatus.BATTERY_DEPLETED.value, SimulationStatus.FAILED.value}:
            sess['status'] = SESSION_STATUS_FAILED
        sess['updated_at'] = _utc_now_iso()
        telem = self._build_telemetry(sess)
        telem['terminal'] = sess['status'] in TERMINAL_SESSION_STATUSES
        telem['last_transition'] = {
            'step': next_state['robot']['step_count'],
            'from_node': prev_node,
            'to_node': next_node,
            'intended_action': _format_action_obj(action),
            'actual_outcome': outcome,
            'safety_intervened': intervened,
        }
        return telem

    def step_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
        with sess['exec_lock']:
            with self._lock:
                return self._step_unlocked(sess)

    def run_session(self, session_id: str, max_steps: int = 25) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
        with sess['exec_lock']:
            with self._lock:
                if sess['status'] == SESSION_STATUS_PAUSED:
                    raise AutonomousConflictError('Session is PAUSED; resume before running.')
                steps_executed = 0
                transitions: list[dict[str, Any]] = []
                telem = self._build_telemetry(sess)

            for _ in range(max_steps):
                with self._lock:
                    if sess['status'] in TERMINAL_SESSION_STATUSES or sess['status'] == SESSION_STATUS_PAUSED:
                        telem = self._build_telemetry(sess)
                        telem['terminal'] = sess['status'] in TERMINAL_SESSION_STATUSES
                        break
                    telem = self._step_unlocked(sess)
                    if telem.get('terminal') and steps_executed == 0 and sess['last_decision'] is None:
                        break
                    transition = telem.pop('last_transition', None)
                    if transition is not None:
                        transitions.append(transition)
                    steps_executed += 1
                    if sess['status'] in TERMINAL_SESSION_STATUSES:
                        break
                # Yield between steps so concurrent /pause or /stop can acquire self._lock.
                time.sleep(0)

            telem.pop('last_transition', None)
            telem['steps_executed_in_batch'] = steps_executed
            telem['steps_executed'] = steps_executed
            telem['batch_safety_interventions_count'] = sum(
                1 for t in transitions if t.get('safety_intervened')
            )
            telem['transitions'] = transitions
            telem['final_state'] = telem.get('current_state')
            return telem

    def pause_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
            if sess['status'] in TERMINAL_SESSION_STATUSES:
                raise AutonomousConflictError(f"Cannot pause terminal session ({sess['status']}).")
            if sess['status'] != SESSION_STATUS_PAUSED:
                sess['env'].pause()
                sess['status'] = SESSION_STATUS_PAUSED
                sess['updated_at'] = _utc_now_iso()
            return self._build_telemetry(sess)

    def resume_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
            if sess['status'] != SESSION_STATUS_PAUSED:
                raise AutonomousConflictError(f"Session is not PAUSED ({sess['status']}).")
            sess['env'].resume()
            sess['status'] = SESSION_STATUS_RUNNING
            sess['updated_at'] = _utc_now_iso()
            return self._build_telemetry(sess)

    def stop_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
            if sess['status'] not in TERMINAL_SESSION_STATUSES:
                sess['env'].terminate(SimulationStatus.FAILED, 'stopped_by_user')
                sess['status'] = SESSION_STATUS_STOPPED
                sess['terminal_reason'] = 'stopped_by_user'
                sess['updated_at'] = _utc_now_iso()
            return self._build_telemetry(sess)

    def reset_session(self, session_id: str, seed: int | None = None) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            sess = self._sessions[session_id]
        with sess['exec_lock']:
            with self._lock:
                new_seed = int(seed) if seed is not None else sess['seed']
                sess['seed'] = new_seed
                reset_state = sess['env'].reset(seed=new_seed, reload_config=False)
                sess['recent_moves'].clear()
                sess['path_history'] = [str(reset_state['robot']['current_node_id'])]
                sess['safety_interventions_count'] = 0
                sess['status'] = SESSION_STATUS_READY
                sess['last_outcome'] = None
                sess['terminal_reason'] = None
                sess['last_decision'] = None
                sess['updated_at'] = _utc_now_iso()
                return self._build_telemetry(sess)

    def get_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            if session_id not in self._sessions:
                raise AutonomousNotFoundError(f'Autonomous session not found: {session_id}')
            return self._build_telemetry(self._sessions[session_id])

    def get_active_session(self) -> dict[str, Any]:
        with self._lock:
            for sess in self._sessions.values():
                if sess['status'] in ACTIVE_SESSION_STATUSES:
                    telem = self._build_telemetry(sess)
                    return {
                        'active': True,
                        'session_id': telem['session_id'],
                        'session': telem,
                    }
            return {'active': False, 'session': None}
