"""Phase 2.2 — Q-Table JSON Checkpoint Manager."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from backend.reinforcement_learning.q_learning_agent import QLearningAgent
from backend.reinforcement_learning.state_encoder import (
    Action,
    State,
    VALID_RETURN_FEASIBILITY,
)


class CheckpointError(ValueError):
    """Raised when a Q-table checkpoint is missing or invalid."""


def serialize_q_table(q_table: dict[tuple[State, Action], float]) -> list[dict[str, Any]]:
    """Serialize tuple-keyed Q-table into JSON-safe records."""
    records = []
    for (state, action), q_val in sorted(q_table.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        records.append({
            'state': list(state),
            'action': list(action),
            'q_value': float(q_val),
        })
    return records


def deserialize_q_table(records: Any) -> dict[tuple[State, Action], float]:
    """Validate and reconstruct tuple-keyed Q-table from JSON records."""
    if not isinstance(records, list):
        raise CheckpointError('Checkpoint q_table must be a list.')
    q_table: dict[tuple[State, Action], float] = {}
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            raise CheckpointError(f'Invalid Q-table entry at index {idx}.')
        state_raw = rec.get('state')
        action_raw = rec.get('action')
        q_raw = rec.get('q_value')
        if (
            not isinstance(state_raw, list)
            or len(state_raw) != 4
            or not all(isinstance(x, str) for x in state_raw)
        ):
            raise CheckpointError(f'Invalid state tuple at index {idx}.')
        if state_raw[3] not in VALID_RETURN_FEASIBILITY:
            raise CheckpointError(
                f'Invalid return_feasibility in state at index {idx}: {state_raw[3]}'
            )
        if (
            not isinstance(action_raw, list)
            or len(action_raw) < 1
            or not all(isinstance(x, str) for x in action_raw)
        ):
            raise CheckpointError(f'Invalid action tuple at index {idx}.')
        if not isinstance(q_raw, (int, float)) or isinstance(q_raw, bool):
            raise CheckpointError(f'Invalid q_value at index {idx}.')
        try:
            q_val = float(q_raw)
        except OverflowError as exc:
            raise CheckpointError(f'Overflow in q_value at index {idx}: {q_raw}') from exc
        if not math.isfinite(q_val):
            raise CheckpointError(f'Non-finite q_value at index {idx}: {q_raw}')
        key = (tuple(state_raw), tuple(action_raw))
        if key in q_table:
            raise CheckpointError(f'Duplicate state-action entry in checkpoint at index {idx}: {key}')
        q_table[key] = q_val  # type: ignore[assignment]
    return q_table


class CheckpointManager:
    """Handles atomic JSON persistence and validated loading of Q-table checkpoints."""

    def __init__(self, checkpoint_dir: str | Path) -> None:
        self.checkpoint_dir = Path(checkpoint_dir)
        self.latest_path = self.checkpoint_dir / 'q_table_latest.json'
        self.final_path = self.checkpoint_dir / 'q_table_final.json'

    def save_checkpoint(
        self,
        agent: QLearningAgent,
        completed_episodes: int,
        metadata: dict[str, Any] | None = None,
        path: Path | None = None,
    ) -> Path:
        target = Path(path) if path is not None else self.latest_path
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            'version': 1,
            'completed_episodes': int(completed_episodes),
            'agent_params': {
                'alpha': agent.alpha,
                'gamma': agent.gamma,
                'epsilon': agent.epsilon,
                'min_epsilon': agent.min_epsilon,
                'seed': agent.seed,
            },
            'q_table_size': len(agent.Q_table),
            'metadata': metadata or {},
            'q_table': serialize_q_table(agent.Q_table),
        }
        tmp_path = target.with_suffix(target.suffix + '.tmp')
        tmp_path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
        tmp_path.replace(target)
        return target

    def save_final(
        self,
        agent: QLearningAgent,
        completed_episodes: int,
        metadata: dict[str, Any] | None = None,
    ) -> Path:
        self.save_checkpoint(agent, completed_episodes, metadata=metadata, path=self.latest_path)
        return self.save_checkpoint(agent, completed_episodes, metadata=metadata, path=self.final_path)

    def load_checkpoint(self, path: str | Path | None = None) -> dict[str, Any]:
        target = Path(path) if path is not None else self.latest_path
        if not target.exists():
            raise CheckpointError(f'Checkpoint file not found: {target}')
        try:
            data = json.loads(target.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise CheckpointError(f'Corrupt JSON in checkpoint {target}: {exc}') from exc
        if not isinstance(data, dict) or 'q_table' not in data:
            raise CheckpointError(f'Invalid checkpoint schema in {target}.')
        q_table = deserialize_q_table(data['q_table'])
        raw_ep = data.get('completed_episodes', 0)
        if not isinstance(raw_ep, int) or isinstance(raw_ep, bool) or raw_ep < 0:
            raise CheckpointError(f'Invalid completed_episodes in {target}: {raw_ep}')
        agent_params = data.get('agent_params', {})
        metadata = data.get('metadata', {})
        if not isinstance(agent_params, dict) or not isinstance(metadata, dict):
            raise CheckpointError(f'Invalid agent_params or metadata in {target}.')
        if 'agent_params' in data:
            self._validate_agent_params(agent_params, target)
        return {
            'completed_episodes': raw_ep,
            'agent_params': agent_params,
            'metadata': metadata,
            'q_table': q_table,
        }

    @staticmethod
    def _validate_agent_params(agent_params: dict[str, Any], target: Path) -> None:
        required = ('alpha', 'gamma', 'epsilon', 'min_epsilon', 'seed')
        missing = [k for k in required if k not in agent_params]
        if missing:
            raise CheckpointError(f'Missing agent_params fields {missing} in {target}.')

        def check_float(key: str, low: float, high: float, allow_low: bool = True) -> float:
            val = agent_params[key]
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise CheckpointError(f'Invalid agent_params.{key} type in {target}: {val}')
            try:
                fval = float(val)
            except OverflowError as exc:
                raise CheckpointError(f'Overflow in agent_params.{key} in {target}: {val}') from exc
            if not math.isfinite(fval):
                raise CheckpointError(f'Non-finite agent_params.{key} in {target}: {val}')
            if (fval < low if allow_low else fval <= low) or fval > high:
                raise CheckpointError(f'Out-of-range agent_params.{key} in {target}: {val}')
            return fval

        check_float('alpha', 0.0, 1.0, allow_low=False)
        check_float('gamma', 0.0, 1.0, allow_low=True)
        eps = check_float('epsilon', 0.0, 1.0, allow_low=True)
        min_eps = check_float('min_epsilon', 0.0, 1.0, allow_low=True)
        if min_eps > eps:
            raise CheckpointError(
                f'Invalid agent_params in {target}: min_epsilon ({min_eps}) > epsilon ({eps}).'
            )
        seed = agent_params['seed']
        if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
            raise CheckpointError(f'Invalid agent_params.seed in {target}: {seed}')
