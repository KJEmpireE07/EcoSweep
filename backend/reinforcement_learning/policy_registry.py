"""Phase A — Persistent Policy Registry & Lifecycle Management."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import threading
from typing import Any

from backend.reinforcement_learning.env_fingerprint import (
    ACTION_SCHEMA_VERSION,
    REWARD_VERSION,
    STATE_SCHEMA_VERSION,
    SUPPORTED_SAFETY_SUPERVISION_VERSIONS,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS_DIR = ROOT / 'backend' / 'models'


class PolicyRegistryError(ValueError):
    """Raised on invalid policy metadata, missing records, or illegal lifecycle transitions."""


POLICY_STATUS_TRAINING = 'TRAINING'
POLICY_STATUS_TRAINED = 'TRAINED'
POLICY_STATUS_EVALUATING = 'EVALUATING'
POLICY_STATUS_APPROVED = 'APPROVED'
POLICY_STATUS_REJECTED = 'REJECTED'
POLICY_STATUS_STALE = 'STALE'
POLICY_STATUS_FAILED = 'FAILED'

VALID_POLICY_STATUSES = frozenset({
    POLICY_STATUS_TRAINING,
    POLICY_STATUS_TRAINED,
    POLICY_STATUS_EVALUATING,
    POLICY_STATUS_APPROVED,
    POLICY_STATUS_REJECTED,
    POLICY_STATUS_STALE,
    POLICY_STATUS_FAILED,
})

SUPPORTED_EVALUATION_STATUSES = frozenset({
    'completed',
    'passed',
})

REQUIRED_POLICY_FIELDS = (
    'policy_id',
    'env_fingerprint',
    'state_schema_version',
    'action_schema_version',
    'reward_version',
    'safety_supervision_version',
    'checkpoint_path',
    'training_config',
)

_REGISTRY_LOCKS_GUARD = threading.Lock()
_REGISTRY_LOCKS: dict[Path, threading.Lock] = {}


def _get_registry_lock(path: Path) -> threading.Lock:
    resolved = path.resolve()
    with _REGISTRY_LOCKS_GUARD:
        lock = _REGISTRY_LOCKS.get(resolved)
        if lock is None:
            lock = threading.Lock()
            _REGISTRY_LOCKS[resolved] = lock
        return lock


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_valid_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    try:
        int(value, 16)
        return True
    except ValueError:
        return False


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_eval_evidence(record: dict[str, Any]) -> None:
    eval_status = record.get('evaluation_status')
    metrics = record.get('evaluation_metrics')
    eval_ts = record.get('evaluation_timestamp')
    if not isinstance(eval_status, str) or eval_status not in SUPPORTED_EVALUATION_STATUSES:
        raise PolicyRegistryError(
            f'Cannot approve policy with evaluation_status={eval_status!r}; '
            f'expected one of {sorted(SUPPORTED_EVALUATION_STATUSES)}.'
        )
    if not isinstance(metrics, dict) or not metrics:
        raise PolicyRegistryError('Cannot approve policy without non-empty evaluation_metrics.')
    for req_key in ('completion_rate', 'battery_depletion_rate'):
        if req_key not in metrics:
            raise PolicyRegistryError(f'Missing required evaluation metric for approval: {req_key}')
        val = metrics[req_key]
        if (
            not isinstance(val, (int, float))
            or isinstance(val, bool)
            or not math.isfinite(float(val))
            or not (0.0 <= float(val) <= 1.0)
        ):
            raise PolicyRegistryError(
                f'Invalid evaluation metric {req_key}={val!r}: must be finite and in [0.0, 1.0].'
            )
    if not isinstance(eval_ts, str) or not eval_ts.strip():
        raise PolicyRegistryError('Cannot approve policy without evaluation_timestamp.')
    if record.get('criteria_passed') is False:
        raise PolicyRegistryError('Cannot approve policy that failed evaluation acceptance criteria.')


def _validate_compatibility(record: dict[str, Any]) -> None:
    if record.get('state_schema_version') != STATE_SCHEMA_VERSION:
        raise PolicyRegistryError(
            f"Incompatible state_schema_version: expected {STATE_SCHEMA_VERSION}, got {record.get('state_schema_version')}"
        )
    if record.get('action_schema_version') != ACTION_SCHEMA_VERSION:
        raise PolicyRegistryError(
            f"Incompatible action_schema_version: expected {ACTION_SCHEMA_VERSION}, got {record.get('action_schema_version')}"
        )
    if record.get('reward_version') != REWARD_VERSION:
        raise PolicyRegistryError(
            f"Incompatible reward_version: expected {REWARD_VERSION}, got {record.get('reward_version')}"
        )
    sup = record.get('safety_supervision_version')
    if sup not in SUPPORTED_SAFETY_SUPERVISION_VERSIONS:
        raise PolicyRegistryError(
            f'Unsupported safety_supervision_version: {sup!r}; '
            f'expected one of {sorted(SUPPORTED_SAFETY_SUPERVISION_VERSIONS)}.'
        )


def _compat_snapshot(record: dict[str, Any]) -> dict[str, str]:
    return {
        'state_schema_version': str(record['state_schema_version']),
        'action_schema_version': str(record['action_schema_version']),
        'reward_version': str(record['reward_version']),
        'safety_supervision_version': str(record['safety_supervision_version']),
    }


class PolicyRegistry:
    """Thread-safe atomic JSON registry mapping environment fingerprints to trained RL policies.

    Note: Uses an in-process per-path threading.Lock plus atomic temporary-file
    replacement. This protects concurrent threads in one process, not concurrent
    external OS processes.
    """

    def __init__(
        self,
        registry_path: str | Path,
        allowed_models_dir: str | Path | None = None,
    ) -> None:
        self.registry_path = Path(registry_path)
        self.allowed_models_dir = (
            Path(allowed_models_dir) if allowed_models_dir is not None else DEFAULT_MODELS_DIR
        ).resolve()
        self._lock = _get_registry_lock(self.registry_path)

    def _validate_checkpoint_path(self, raw_path: Any) -> tuple[Path, str]:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise PolicyRegistryError('checkpoint_path must be a non-empty string.')
        try:
            resolved = Path(raw_path).resolve()
        except OSError as exc:
            raise PolicyRegistryError(f'Invalid checkpoint_path {raw_path!r}: {exc}') from exc
        if not resolved.is_relative_to(self.allowed_models_dir):
            raise PolicyRegistryError(
                f'checkpoint_path {resolved} escapes allowed_models_dir {self.allowed_models_dir}.'
            )
        if not resolved.exists():
            raise PolicyRegistryError(f'Checkpoint file not found: {resolved}')
        if not resolved.is_file():
            raise PolicyRegistryError(f'Checkpoint path is not a regular file: {resolved}')
        return resolved, _file_sha256(resolved)

    def _load_raw(self) -> dict[str, Any]:
        if not self.registry_path.exists():
            return {'version': 1, 'policies': {}}
        try:
            data = json.loads(self.registry_path.read_text(encoding='utf-8'))
        except json.JSONDecodeError as exc:
            raise PolicyRegistryError(f'Corrupt policy registry JSON: {exc}') from exc
        if not isinstance(data, dict) or not isinstance(data.get('policies'), dict):
            raise PolicyRegistryError('Invalid policy registry schema.')
        return data

    def _save_raw(self, data: dict[str, Any]) -> None:
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.registry_path.with_suffix(self.registry_path.suffix + '.tmp')
        tmp_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding='utf-8')
        tmp_path.replace(self.registry_path)

    def register_policy(self, metadata: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(metadata, dict):
            raise PolicyRegistryError('Policy metadata must be a dict.')
        for field in REQUIRED_POLICY_FIELDS:
            if field not in metadata or metadata[field] is None:
                raise PolicyRegistryError(f'Missing required policy field: {field}')
            if field != 'training_config' and (not isinstance(metadata[field], str) or not metadata[field].strip()):
                raise PolicyRegistryError(f'Field {field} must be a non-empty string.')
        if not _is_valid_sha256(metadata['env_fingerprint']):
            raise PolicyRegistryError('env_fingerprint must be a 64-character SHA-256 hex string.')
        if not isinstance(metadata['training_config'], dict):
            raise PolicyRegistryError('training_config must be a dict.')
        _validate_compatibility(metadata)

        # Validate checkpoint path confinement on registration as well (must stay inside allowed_models_dir).
        try:
            resolved_ckpt = Path(metadata['checkpoint_path']).resolve()
        except OSError as exc:
            raise PolicyRegistryError(f"Invalid checkpoint_path: {exc}") from exc
        if not resolved_ckpt.is_relative_to(self.allowed_models_dir):
            raise PolicyRegistryError(
                f"checkpoint_path {resolved_ckpt} escapes allowed_models_dir {self.allowed_models_dir}."
            )

        status = str(metadata.get('status', POLICY_STATUS_TRAINING))
        if status not in VALID_POLICY_STATUSES:
            raise PolicyRegistryError(f'Invalid lifecycle status: {status}')
        if status == POLICY_STATUS_APPROVED:
            raise PolicyRegistryError('Policies cannot be registered directly as APPROVED without evaluation.')

        with self._lock:
            data = self._load_raw()
            pid = metadata['policy_id']
            if pid in data['policies']:
                raise PolicyRegistryError(f'Policy already registered: {pid}')

            now = _utc_now_iso()
            record = {
                'policy_id': pid,
                'env_fingerprint': metadata['env_fingerprint'],
                'state_schema_version': metadata['state_schema_version'],
                'action_schema_version': metadata['action_schema_version'],
                'reward_version': metadata['reward_version'],
                'safety_supervision_version': metadata['safety_supervision_version'],
                'checkpoint_path': str(resolved_ckpt),
                'training_config': deepcopy(metadata['training_config']),
                'status': status,
                'training_status': str(metadata.get('training_status', 'in_progress')),
                'evaluation_status': str(metadata.get('evaluation_status', 'not_evaluated')),
                'evaluation_metrics': deepcopy(metadata.get('evaluation_metrics')),
                'evaluation_timestamp': metadata.get('evaluation_timestamp'),
                'evaluated_checkpoint_sha256': None,
                'evaluated_env_fingerprint': None,
                'evaluated_compatibility': None,
                'criteria_passed': None,
                'criteria_failures': [],
                'latest_result_dir': None,
                'evaluation_history': [],
                'rejection_reason': None,
                'rejected_at': None,
                'created_at': metadata.get('created_at') or now,
                'updated_at': now,
            }
            data['policies'][pid] = record
            self._save_raw(data)
            return deepcopy(record)

    def get_policy(self, policy_id: str) -> dict[str, Any]:
        with self._lock:
            data = self._load_raw()
            if policy_id not in data['policies']:
                raise PolicyRegistryError(f'Policy not found: {policy_id}')
            return deepcopy(data['policies'][policy_id])

    def list_policies(
        self,
        active_env_fingerprint: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            data = self._load_raw()
            items = [deepcopy(v) for v in data['policies'].values()]
        items.sort(key=lambda r: (r.get('created_at', ''), r['policy_id']))
        if active_env_fingerprint is not None:
            for item in items:
                item['is_stale'] = item['env_fingerprint'] != active_env_fingerprint
                item['effective_status'] = (
                    POLICY_STATUS_STALE if item['is_stale'] else item['status']
                )
        return items

    def update_status(
        self,
        policy_id: str,
        status: str,
        training_status: str | None = None,
        evaluation_status: str | None = None,
    ) -> dict[str, Any]:
        if status not in VALID_POLICY_STATUSES:
            raise PolicyRegistryError(f'Invalid lifecycle status: {status}')
        if status == POLICY_STATUS_APPROVED:
            raise PolicyRegistryError(
                'Direct APPROVED status update is forbidden; use approve_policy(policy_id, active_env_fingerprint).'
            )
        with self._lock:
            data = self._load_raw()
            if policy_id not in data['policies']:
                raise PolicyRegistryError(f'Policy not found: {policy_id}')
            record = data['policies'][policy_id]
            if record['status'] == POLICY_STATUS_REJECTED:
                raise PolicyRegistryError(
                    f'Policy {policy_id} is REJECTED and cannot transition to {status}; train a new policy instead.'
                )
            if record['status'] == POLICY_STATUS_FAILED and status == POLICY_STATUS_TRAINED:
                raise PolicyRegistryError(
                    f'Policy {policy_id} is FAILED and cannot transition to TRAINED; train a new policy instead.'
                )
            record['status'] = status
            if training_status is not None:
                record['training_status'] = str(training_status)
            if evaluation_status is not None:
                record['evaluation_status'] = str(evaluation_status)
            record['updated_at'] = _utc_now_iso()
            self._save_raw(data)
            return deepcopy(record)

    def record_evaluation(
        self,
        policy_id: str,
        evaluation_metrics: dict[str, Any],
        evaluation_status: str = 'completed',
        evaluation_timestamp: str | None = None,
        evaluated_env_fingerprint: str | None = None,
        criteria_passed: bool | None = None,
        criteria_failures: list[str] | None = None,
        result_dir: str | None = None,
        evaluation_job_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(evaluation_metrics, dict) or not evaluation_metrics:
            raise PolicyRegistryError('evaluation_metrics must be a non-empty dict.')
        with self._lock:
            data = self._load_raw()
            if policy_id not in data['policies']:
                raise PolicyRegistryError(f'Policy not found: {policy_id}')
            record = data['policies'][policy_id]
            _, ckpt_sha256 = self._validate_checkpoint_path(record['checkpoint_path'])
            eval_fp = evaluated_env_fingerprint or record['env_fingerprint']
            if not _is_valid_sha256(eval_fp):
                raise PolicyRegistryError('evaluated_env_fingerprint must be a valid SHA-256 hex string.')

            ts = evaluation_timestamp or _utc_now_iso()
            record['evaluation_metrics'] = deepcopy(evaluation_metrics)
            record['evaluation_status'] = str(evaluation_status)
            record['evaluation_timestamp'] = ts
            record['evaluated_checkpoint_sha256'] = ckpt_sha256
            record['evaluated_env_fingerprint'] = eval_fp
            record['evaluated_compatibility'] = _compat_snapshot(record)
            record['criteria_passed'] = criteria_passed
            record['criteria_failures'] = list(criteria_failures or [])
            record['latest_result_dir'] = result_dir
            record.setdefault('evaluation_history', []).append({
                'evaluation_job_id': evaluation_job_id,
                'evaluation_status': str(evaluation_status),
                'evaluation_timestamp': ts,
                'evaluated_env_fingerprint': eval_fp,
                'evaluated_checkpoint_sha256': ckpt_sha256,
                'criteria_passed': criteria_passed,
                'criteria_failures': list(criteria_failures or []),
                'evaluation_metrics': deepcopy(evaluation_metrics),
                'result_dir': result_dir,
            })
            if record['status'] == POLICY_STATUS_EVALUATING:
                record['status'] = POLICY_STATUS_TRAINED
            record['updated_at'] = _utc_now_iso()
            self._save_raw(data)
            return deepcopy(record)

    def approve_policy(
        self,
        policy_id: str,
        active_env_fingerprint: str,
    ) -> dict[str, Any]:
        if not _is_valid_sha256(active_env_fingerprint):
            raise PolicyRegistryError('active_env_fingerprint must be a valid SHA-256 hex string.')
        with self._lock:
            data = self._load_raw()
            if policy_id not in data['policies']:
                raise PolicyRegistryError(f'Policy not found: {policy_id}')
            record = data['policies'][policy_id]
            if record['status'] in {
                POLICY_STATUS_REJECTED,
                POLICY_STATUS_FAILED,
                POLICY_STATUS_TRAINING,
                POLICY_STATUS_EVALUATING,
                POLICY_STATUS_STALE,
            }:
                raise PolicyRegistryError(
                    f"Policy {policy_id} has status {record['status']} and cannot be approved."
                )
            if record['env_fingerprint'] != active_env_fingerprint:
                record['status'] = POLICY_STATUS_STALE
                record['updated_at'] = _utc_now_iso()
                self._save_raw(data)
                raise PolicyRegistryError(
                    f'Policy {policy_id} is STALE and cannot be approved for the active environment.'
                )
            if record['status'] != POLICY_STATUS_TRAINED:
                raise PolicyRegistryError(
                    f"Policy {policy_id} has status {record['status']}; only TRAINED policies can be approved."
                )
            _validate_compatibility(record)
            _validate_eval_evidence(record)

            _, current_sha256 = self._validate_checkpoint_path(record['checkpoint_path'])
            if record.get('evaluated_checkpoint_sha256') != current_sha256:
                raise PolicyRegistryError(
                    f'Checkpoint hash mismatch since evaluation for {policy_id}; re-evaluation required.'
                )
            if record.get('evaluated_env_fingerprint') != active_env_fingerprint:
                raise PolicyRegistryError(
                    f'Evaluated env_fingerprint mismatch for {policy_id}; re-evaluation required.'
                )
            if record.get('evaluated_compatibility') != _compat_snapshot(record):
                raise PolicyRegistryError(
                    f'Compatibility metadata changed since evaluation for {policy_id}; re-evaluation required.'
                )

            record['status'] = POLICY_STATUS_APPROVED
            record['updated_at'] = _utc_now_iso()
            self._save_raw(data)
            return deepcopy(record)

    def reject_policy(self, policy_id: str, reason: str | None = None) -> dict[str, Any]:
        with self._lock:
            data = self._load_raw()
            if policy_id not in data['policies']:
                raise PolicyRegistryError(f'Policy not found: {policy_id}')
            record = data['policies'][policy_id]
            if record['status'] in {POLICY_STATUS_TRAINING, POLICY_STATUS_EVALUATING}:
                raise PolicyRegistryError(
                    f"Cannot reject policy {policy_id} while status is {record['status']}."
                )
            now = _utc_now_iso()
            record['status'] = POLICY_STATUS_REJECTED
            record['rejected_at'] = now
            if reason is not None:
                record['rejection_reason'] = str(reason)
            record['updated_at'] = now
            self._save_raw(data)
            return deepcopy(record)

    def check_policy_staleness(
        self,
        policy_id: str,
        active_env_fingerprint: str,
    ) -> dict[str, Any]:
        record = self.get_policy(policy_id)
        is_stale = record['env_fingerprint'] != active_env_fingerprint
        effective_status = POLICY_STATUS_STALE if is_stale else record['status']
        eligible = (not is_stale) and (record['status'] == POLICY_STATUS_APPROVED)
        return {
            'policy_id': policy_id,
            'recorded_env_fingerprint': record['env_fingerprint'],
            'active_env_fingerprint': active_env_fingerprint,
            'is_stale': is_stale,
            'recorded_status': record['status'],
            'effective_status': effective_status,
            'eligible_for_autonomous': eligible,
        }
