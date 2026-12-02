"""Phase B2 — Background Evaluation Job Manager & Policy Approval Gate."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import shutil
import threading
from typing import Any, Callable
import uuid

from backend.environment.config_store import load_config, load_graph
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint
from backend.reinforcement_learning.evaluation_engine import EvaluationConfig, EvaluationEngine
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_EVALUATING,
    POLICY_STATUS_FAILED,
    POLICY_STATUS_STALE,
    POLICY_STATUS_TRAINED,
    PolicyRegistry,
    PolicyRegistryError,
    _file_sha256,
    _validate_compatibility,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVAL_RESULTS_DIR = ROOT / 'backend' / 'results' / 'policy_evaluations'

EVAL_JOB_QUEUED = 'QUEUED'
EVAL_JOB_RUNNING = 'RUNNING'
EVAL_JOB_COMPLETED = 'COMPLETED'
EVAL_JOB_FAILED = 'FAILED'
ACTIVE_EVAL_STATUSES = frozenset({EVAL_JOB_QUEUED, EVAL_JOB_RUNNING})


class EvaluationConflictError(RuntimeError):
    """Raised when evaluation cannot start due to active job, stale env, or ineligible policy."""


class EvaluationNotFoundError(KeyError):
    """Raised when a requested evaluation job ID or policy ID does not exist."""


@dataclass(frozen=True)
class EvaluationAcceptanceCriteria:
    """Configurable acceptance thresholds for manual policy approval."""

    min_completion_rate: float = 0.75
    max_battery_depletion_rate: float = 0.20

    def __post_init__(self) -> None:
        for name, val in (
            ('min_completion_rate', self.min_completion_rate),
            ('max_battery_depletion_rate', self.max_battery_depletion_rate),
        ):
            if (
                not isinstance(val, (int, float))
                or isinstance(val, bool)
                or not math.isfinite(float(val))
                or not (0.0 <= float(val) <= 1.0)
            ):
                raise ValueError(
                    f'{name} must be a finite number in [0.0, 1.0], got {val!r}.'
                )


def evaluate_acceptance_criteria(
    q_metrics: dict[str, Any],
    expected_episodes: int,
    criteria: EvaluationAcceptanceCriteria,
) -> tuple[bool, list[str]]:
    """Evaluate aggregate Q-learning metrics against configurable acceptance thresholds."""
    failures: list[str] = []
    if int(q_metrics.get('episodes', 0)) != int(expected_episodes):
        failures.append(
            f"Completed evaluation episodes ({q_metrics.get('episodes')}) != configured ({expected_episodes})."
        )
    comp = float(q_metrics.get('completion_rate', 0.0))
    if comp < criteria.min_completion_rate:
        failures.append(
            f'Completion rate {comp:.4f} < minimum required {criteria.min_completion_rate:.4f}.'
        )
    dep = float(q_metrics.get('battery_depletion_rate', 1.0))
    if dep > criteria.max_battery_depletion_rate:
        failures.append(
            f'Battery depletion rate {dep:.4f} > maximum allowed {criteria.max_battery_depletion_rate:.4f}.'
        )
    return len(failures) == 0, failures


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class EvaluationJobManager:
    """Manages isolated single-process background policy evaluations & approval gate.

    Note: Uses an in-process threading.Lock; not safe across multiple OS worker processes.
    """

    def __init__(
        self,
        registry: PolicyRegistry,
        results_dir: str | Path = DEFAULT_EVAL_RESULTS_DIR,
        graph_loader: Callable[[], dict[str, Any]] = load_graph,
        config_loader: Callable[[], dict[str, Any]] = load_config,
        criteria: EvaluationAcceptanceCriteria | None = None,
    ) -> None:
        self.registry = registry
        self.results_dir = Path(results_dir).resolve()
        self._graph_loader = graph_loader
        self._config_loader = config_loader
        self.criteria = criteria or EvaluationAcceptanceCriteria()
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._latest_job_id: str | None = None
        self._workers: dict[str, threading.Thread] = {}
        self._interrupted_policies: list[dict[str, Any]] = []
        self.reconcile_interrupted_jobs()

    def reconcile_interrupted_jobs(self) -> list[dict[str, Any]]:
        """Idempotently restore orphaned EVALUATING policies to TRAINED (interrupted_by_restart)."""
        reconciled: list[dict[str, Any]] = []
        for p in self.registry.list_policies():
            if p.get('status') == POLICY_STATUS_EVALUATING:
                updated = self.registry.update_status(
                    p['policy_id'],
                    POLICY_STATUS_TRAINED,
                    evaluation_status='interrupted_by_restart',
                )
                reconciled.append({
                    'policy_id': updated['policy_id'],
                    'status': updated['status'],
                    'evaluation_status': updated.get('evaluation_status'),
                    'reason': 'Evaluation was interrupted before completion (worker state lost on restart); policy restored to TRAINED for re-evaluation.',
                })
        if reconciled:
            with self._lock:
                self._interrupted_policies.extend(reconciled)
        return reconciled

    def start_evaluation(
        self,
        policy_id: str,
        episodes: int = 100,
        seed_start: int = 10000,
    ) -> dict[str, Any]:
        with self._lock:
            for j in self._jobs.values():
                if j['status'] in ACTIVE_EVAL_STATUSES:
                    raise EvaluationConflictError(
                        f"Evaluation job {j['evaluation_job_id']} is already active ({j['status']})."
                    )

            try:
                policy = self.registry.get_policy(policy_id)
            except PolicyRegistryError as exc:
                raise EvaluationNotFoundError(str(exc)) from exc

            if policy['status'] != POLICY_STATUS_TRAINED:
                raise EvaluationConflictError(
                    f"Policy {policy_id} has status {policy['status']}; only TRAINED policies can be evaluated."
                )

            graph_snapshot = deepcopy(self._graph_loader())
            config_snapshot = deepcopy(self._config_loader())
            active_fp = compute_env_fingerprint(graph_snapshot, config_snapshot)

            if policy['env_fingerprint'] != active_fp:
                self.registry.update_status(policy_id, POLICY_STATUS_STALE)
                raise EvaluationConflictError(
                    f'Policy {policy_id} is STALE (env_fingerprint mismatch with active environment).'
                )

            try:
                _validate_compatibility(policy)
                resolved_ckpt, ckpt_sha256 = self.registry._validate_checkpoint_path(
                    policy['checkpoint_path']
                )
            except PolicyRegistryError as exc:
                raise EvaluationConflictError(str(exc)) from exc

            stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
            eval_job_id = f'eval_{stamp}_{uuid.uuid4().hex[:6]}'
            out_dir = self.results_dir / policy_id / eval_job_id
            out_dir.parent.mkdir(parents=True, exist_ok=True)

            req_train_eps = policy.get('training_config', {}).get('episodes')
            self.registry.update_status(policy_id, POLICY_STATUS_EVALUATING)

            job_record = {
                'evaluation_job_id': eval_job_id,
                'policy_id': policy_id,
                'env_fingerprint': active_fp,
                'checkpoint_path': str(resolved_ckpt),
                'checkpoint_sha256': ckpt_sha256,
                'status': EVAL_JOB_QUEUED,
                'current_episode': 0,
                'total_episodes': int(episodes),
                'progress_percentage': 0.0,
                'started_at': _utc_now_iso(),
                'completed_at': None,
                'evaluation_metrics': None,
                'criteria_passed': None,
                'criteria_failures': [],
                'result_dir': str(out_dir),
                'error_message': None,
            }
            self._jobs[eval_job_id] = job_record
            self._latest_job_id = eval_job_id

            worker = threading.Thread(
                target=self._run_worker,
                args=(
                    eval_job_id,
                    policy_id,
                    resolved_ckpt,
                    ckpt_sha256,
                    active_fp,
                    graph_snapshot,
                    config_snapshot,
                    int(episodes),
                    int(seed_start),
                    int(req_train_eps) if req_train_eps is not None else None,
                    out_dir,
                ),
                daemon=True,
            )
            self._workers[eval_job_id] = worker
            worker.start()
            return deepcopy(job_record)

    def _run_worker(
        self,
        eval_job_id: str,
        policy_id: str,
        ckpt_path: Path,
        sha256_before: str,
        snapshot_fp: str,
        graph_snapshot: dict[str, Any],
        config_snapshot: dict[str, Any],
        episodes: int,
        seed_start: int,
        req_train_eps: int | None,
        out_dir: Path,
    ) -> None:
        with self._lock:
            j = self._jobs[eval_job_id]
            if j['status'] == EVAL_JOB_QUEUED:
                j['status'] = EVAL_JOB_RUNNING

        def on_progress(cur_ep: int, total_ep: int) -> None:
            with self._lock:
                job = self._jobs[eval_job_id]
                job['current_episode'] = cur_ep
                job['progress_percentage'] = round(100.0 * cur_ep / total_ep, 2)

        staging_dir = out_dir.parent / f'.{eval_job_id}.staging'
        try:
            eval_cfg = EvaluationConfig(
                eval_episodes=episodes,
                eval_seed_start=seed_start,
                checkpoint_path=str(ckpt_path),
                output_dir=str(staging_dir),
                required_training_episodes=req_train_eps,
            )
            engine = EvaluationEngine(
                config=eval_cfg,
                graph_data=graph_snapshot,
                env_config=config_snapshot,
            )
            report = engine.evaluate(save_reports=True, progress_callback=on_progress)

            # Post-evaluation integrity verification before promoting staged reports
            sha256_after = _file_sha256(ckpt_path)
            if sha256_after != sha256_before:
                raise RuntimeError('Checkpoint SHA-256 changed during evaluation.')
            fp_after = compute_env_fingerprint(graph_snapshot, config_snapshot)
            if fp_after != snapshot_fp:
                raise RuntimeError('Snapshot env_fingerprint mutated during evaluation.')

            if staging_dir.exists():
                staging_dir.replace(out_dir)

            q_metrics = report['q_learning']
            criteria_passed, criteria_failures = evaluate_acceptance_criteria(
                q_metrics, episodes, self.criteria
            )
            eval_ts = _utc_now_iso()

            self.registry.record_evaluation(
                policy_id=policy_id,
                evaluation_metrics=q_metrics,
                evaluation_status='completed',
                evaluation_timestamp=eval_ts,
                evaluated_env_fingerprint=snapshot_fp,
                criteria_passed=criteria_passed,
                criteria_failures=criteria_failures,
                result_dir=str(out_dir),
                evaluation_job_id=eval_job_id,
            )
            with self._lock:
                job = self._jobs[eval_job_id]
                job['status'] = EVAL_JOB_COMPLETED
                job['current_episode'] = episodes
                job['progress_percentage'] = 100.0
                job['completed_at'] = eval_ts
                job['evaluation_metrics'] = deepcopy(q_metrics)
                job['criteria_passed'] = criteria_passed
                job['criteria_failures'] = list(criteria_failures)
        except Exception as exc:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            try:
                self.registry.update_status(policy_id, POLICY_STATUS_FAILED)
            except Exception:
                pass
            with self._lock:
                job = self._jobs[eval_job_id]
                job['status'] = EVAL_JOB_FAILED
                job['error_message'] = str(exc)
                job['completed_at'] = _utc_now_iso()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            interrupted = deepcopy(self._interrupted_policies)
            if self._latest_job_id is None:
                return {
                    'status': 'IDLE',
                    'job': None,
                    'interrupted_policies': interrupted,
                }
            return {
                'status': self._jobs[self._latest_job_id]['status'],
                'job': deepcopy(self._jobs[self._latest_job_id]),
                'interrupted_policies': interrupted,
            }

    def get_job(self, eval_job_id: str) -> dict[str, Any]:
        with self._lock:
            if eval_job_id not in self._jobs:
                raise EvaluationNotFoundError(f'Evaluation job not found: {eval_job_id}')
            return deepcopy(self._jobs[eval_job_id])

    def approve_policy(self, policy_id: str) -> dict[str, Any]:
        active_fp = compute_env_fingerprint(self._graph_loader(), self._config_loader())
        try:
            return self.registry.approve_policy(policy_id, active_fp)
        except PolicyRegistryError as exc:
            msg = str(exc)
            if 'not found' in msg.lower():
                raise EvaluationNotFoundError(msg) from exc
            raise EvaluationConflictError(msg) from exc

    def reject_policy(self, policy_id: str, reason: str | None = None) -> dict[str, Any]:
        try:
            return self.registry.reject_policy(policy_id, reason=reason)
        except PolicyRegistryError as exc:
            msg = str(exc)
            if 'not found' in msg.lower():
                raise EvaluationNotFoundError(msg) from exc
            raise EvaluationConflictError(msg) from exc

    def get_policy_evaluations(self, policy_id: str) -> dict[str, Any]:
        try:
            policy = self.registry.get_policy(policy_id)
        except PolicyRegistryError as exc:
            raise EvaluationNotFoundError(str(exc)) from exc
        return {
            'policy_id': policy_id,
            'status': policy['status'],
            'evaluation_status': policy.get('evaluation_status'),
            'criteria_passed': policy.get('criteria_passed'),
            'criteria_failures': policy.get('criteria_failures', []),
            'latest_result_dir': policy.get('latest_result_dir'),
            'evaluation_history': policy.get('evaluation_history', []),
        }

    def get_policy_latest_evaluation_report(self, policy_id: str) -> dict[str, Any]:
        """Read-only loader for a policy's latest evaluation_results.json comparison report."""
        try:
            policy = self.registry.get_policy(policy_id)
        except PolicyRegistryError as exc:
            raise EvaluationNotFoundError(str(exc)) from exc

        raw_dir = policy.get('latest_result_dir')
        if not isinstance(raw_dir, str) or not raw_dir.strip():
            raise EvaluationNotFoundError(f'No evaluation report recorded for policy {policy_id}.')

        try:
            resolved_dir = Path(raw_dir).resolve()
        except OSError as exc:
            raise ValueError(f'Invalid evaluation result directory for {policy_id}: {exc}') from exc

        if not resolved_dir.is_relative_to(self.results_dir):
            raise ValueError(
                f'Evaluation result directory for {policy_id} escapes allowed results_dir.'
            )

        report_path = resolved_dir / 'evaluation_results.json'
        if not report_path.exists() or not report_path.is_file():
            raise EvaluationNotFoundError(
                f'Evaluation report file not found for policy {policy_id}.'
            )

        try:
            data = json.loads(report_path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f'Corrupt or unreadable evaluation report for {policy_id}: {exc}') from exc

        if (
            not isinstance(data, dict)
            or not isinstance(data.get('q_learning'), dict)
            or not isinstance(data.get('baseline'), dict)
            or not isinstance(data.get('comparison'), dict)
        ):
            raise ValueError(f'Malformed evaluation report schema for policy {policy_id}.')

        episodes = data.get('episodes')
        q_out = deepcopy(data['q_learning'])
        b_out = deepcopy(data['baseline'])

        if isinstance(episodes, list):
            for key, target in (('q_learning', q_out), ('baseline', b_out)):
                vals = [
                    float(ep['bins_collected'])
                    for ep in episodes
                    if isinstance(ep, dict)
                    and ep.get('policy') == key
                    and isinstance(ep.get('bins_collected'), (int, float))
                    and not isinstance(ep.get('bins_collected'), bool)
                ]
                if vals:
                    target['avg_bins_collected'] = round(sum(vals) / len(vals), 4)

        return {
            'policy_id': policy_id,
            'config': deepcopy(data.get('config', {})),
            'q_learning': q_out,
            'baseline': b_out,
            'comparison': deepcopy(data['comparison']),
        }
