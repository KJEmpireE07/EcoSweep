"""Phase B1 — Background Training Job Manager with Immutable Snapshots & Registry Integration."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import threading
from typing import Any, Callable
import uuid

from backend.environment.campus_env import CampusEnvironment, SimulationStatus
from backend.environment.config_store import load_config, load_graph
from backend.reinforcement_learning.env_fingerprint import (
    compute_env_fingerprint,
    current_policy_compatibility,
)
from backend.reinforcement_learning.policy_registry import (
    DEFAULT_MODELS_DIR,
    POLICY_STATUS_FAILED,
    POLICY_STATUS_TRAINED,
    POLICY_STATUS_TRAINING,
    PolicyRegistry,
)
from backend.reinforcement_learning.training_engine import TrainingConfig, TrainingEngine

DEFAULT_POLICIES_DIR = DEFAULT_MODELS_DIR / 'policies'
DEFAULT_REGISTRY_PATH = DEFAULT_POLICIES_DIR / 'registry.json'

JOB_STATUS_QUEUED = 'QUEUED'
JOB_STATUS_RUNNING = 'RUNNING'
JOB_STATUS_COMPLETED = 'COMPLETED'
JOB_STATUS_CANCEL_REQUESTED = 'CANCEL_REQUESTED'
JOB_STATUS_CANCELLED = 'CANCELLED'
JOB_STATUS_FAILED = 'FAILED'
ACTIVE_JOB_STATUSES = frozenset({
    JOB_STATUS_QUEUED,
    JOB_STATUS_RUNNING,
    JOB_STATUS_CANCEL_REQUESTED,
})


class TrainingConflictError(RuntimeError):
    """Raised when attempting to start a training job while another is active."""


class TrainingNotFoundError(KeyError):
    """Raised when a requested training job ID does not exist."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TrainingJobManager:
    """Manages isolated single-process background Q-learning training jobs.

    Note: Uses an in-process threading.Lock; not safe across multiple OS worker processes.
    """

    def __init__(
        self,
        registry_path: str | Path = DEFAULT_REGISTRY_PATH,
        policies_dir: str | Path = DEFAULT_POLICIES_DIR,
        graph_loader: Callable[[], dict[str, Any]] = load_graph,
        config_loader: Callable[[], dict[str, Any]] = load_config,
    ) -> None:
        self.policies_dir = Path(policies_dir).resolve()
        self.registry = PolicyRegistry(registry_path, allowed_models_dir=self.policies_dir)
        self._graph_loader = graph_loader
        self._config_loader = config_loader
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._cancel_flags: dict[str, threading.Event] = {}
        self._latest_job_id: str | None = None
        self._workers: dict[str, threading.Thread] = {}
        self._interrupted_policies: list[dict[str, Any]] = []
        self.reconcile_interrupted_jobs()

    def reconcile_interrupted_jobs(self) -> list[dict[str, Any]]:
        """Idempotently mark orphaned TRAINING policies as FAILED (interrupted_by_restart)."""
        reconciled: list[dict[str, Any]] = []
        for p in self.registry.list_policies():
            if p.get('status') == POLICY_STATUS_TRAINING:
                updated = self.registry.update_status(
                    p['policy_id'],
                    POLICY_STATUS_FAILED,
                    training_status='interrupted_by_restart',
                )
                reconciled.append({
                    'policy_id': updated['policy_id'],
                    'status': updated['status'],
                    'training_status': updated.get('training_status'),
                    'reason': 'Training was interrupted before completion (worker state lost on restart).',
                })
        if reconciled:
            with self._lock:
                self._interrupted_policies.extend(reconciled)
        return reconciled

    def start_training(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg_params = dict(params or {})
        episodes = int(cfg_params.get('episodes', 8000))
        alpha = float(cfg_params.get('alpha', 0.1))
        gamma = float(cfg_params.get('gamma', 0.98))
        initial_epsilon = float(cfg_params.get('initial_epsilon', 1.0))
        min_epsilon = float(cfg_params.get('min_epsilon', 0.05))
        decay_episodes = int(cfg_params.get('decay_episodes', min(6400, episodes)))
        seed = int(cfg_params.get('seed', 42))
        checkpoint_interval = int(cfg_params.get('checkpoint_interval', 100))
        rolling_window = int(cfg_params.get('rolling_window', 100))

        with self._lock:
            for j in self._jobs.values():
                if j['status'] in ACTIVE_JOB_STATUSES:
                    raise TrainingConflictError(
                        f"Training job {j['job_id']} is already active ({j['status']})."
                    )

            graph_snapshot = deepcopy(self._graph_loader())
            config_snapshot = deepcopy(self._config_loader())
            env_fp = compute_env_fingerprint(graph_snapshot, config_snapshot)

            stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
            job_id = f'job_{stamp}_{uuid.uuid4().hex[:6]}'
            policy_id = f'pol_{stamp}_{env_fp[:8]}_{uuid.uuid4().hex[:4]}'
            policy_dir = self.policies_dir / policy_id
            policy_dir.mkdir(parents=True, exist_ok=True)
            final_ckpt_path = policy_dir / 'q_table_final.json'

            train_cfg = TrainingConfig(
                episodes=episodes,
                alpha=alpha,
                gamma=gamma,
                initial_epsilon=initial_epsilon,
                min_epsilon=min_epsilon,
                decay_episodes=decay_episodes,
                checkpoint_interval=checkpoint_interval,
                rolling_window=rolling_window,
                seed=seed,
                checkpoint_dir=str(policy_dir),
            )
            train_cfg_dict = {
                'episodes': episodes,
                'alpha': alpha,
                'gamma': gamma,
                'initial_epsilon': initial_epsilon,
                'min_epsilon': min_epsilon,
                'decay_episodes': decay_episodes,
                'checkpoint_interval': checkpoint_interval,
                'rolling_window': rolling_window,
                'seed': seed,
            }

            compat = current_policy_compatibility()
            self.registry.register_policy({
                'policy_id': policy_id,
                'env_fingerprint': env_fp,
                **compat,
                'checkpoint_path': str(final_ckpt_path),
                'training_config': train_cfg_dict,
                'status': POLICY_STATUS_TRAINING,
                'training_status': 'in_progress',
                'evaluation_status': 'not_evaluated',
            })

            job_record = {
                'job_id': job_id,
                'policy_id': policy_id,
                'env_fingerprint': env_fp,
                'status': JOB_STATUS_QUEUED,
                'current_episode': 0,
                'total_episodes': episodes,
                'progress_percentage': 0.0,
                'current_epsilon': initial_epsilon,
                'recent_rolling_reward': None,
                'completed_episodes_count': 0,
                'battery_depleted_count': 0,
                'started_at': _utc_now_iso(),
                'completed_at': None,
                'error_message': None,
                'training_config': train_cfg_dict,
                'result_summary': None,
                'checkpoint_dir': str(policy_dir),
            }
            cancel_ev = threading.Event()
            self._jobs[job_id] = job_record
            self._cancel_flags[job_id] = cancel_ev
            self._latest_job_id = job_id

            worker = threading.Thread(
                target=self._run_worker,
                args=(job_id, policy_id, graph_snapshot, config_snapshot, train_cfg, cancel_ev),
                daemon=True,
            )
            self._workers[job_id] = worker
            worker.start()
            return deepcopy(job_record)

    def _run_worker(
        self,
        job_id: str,
        policy_id: str,
        graph_snapshot: dict[str, Any],
        config_snapshot: dict[str, Any],
        train_cfg: TrainingConfig,
        cancel_ev: threading.Event,
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job['status'] == JOB_STATUS_QUEUED:
                job['status'] = JOB_STATUS_RUNNING

        win = train_cfg.rolling_window
        rolling_key = f'rolling_avg_reward_{win}'

        def on_progress(rec: dict[str, Any]) -> None:
            with self._lock:
                j = self._jobs[job_id]
                ep_num = int(rec['episode'])
                j['current_episode'] = ep_num
                j['progress_percentage'] = round(100.0 * ep_num / j['total_episodes'], 2)
                j['current_epsilon'] = rec.get('epsilon')
                j['recent_rolling_reward'] = rec.get(rolling_key)
                if rec.get('status') == SimulationStatus.COMPLETED.value:
                    j['completed_episodes_count'] += 1
                if rec.get('battery_depleted'):
                    j['battery_depleted_count'] += 1

        try:
            env = CampusEnvironment(
                graph_data=graph_snapshot,
                config_data=config_snapshot,
                seed=train_cfg.seed,
            )
            engine = TrainingEngine(env=env, config=train_cfg)
            summary = engine.train(
                save_outputs=True,
                progress_callback=on_progress,
                should_cancel=cancel_ev.is_set,
            )
            if summary.get('cancelled'):
                self.registry.update_status(
                    policy_id,
                    POLICY_STATUS_FAILED,
                    training_status='cancelled',
                )
                with self._lock:
                    j = self._jobs[job_id]
                    j['status'] = JOB_STATUS_CANCELLED
                    j['completed_at'] = _utc_now_iso()
                    j['result_summary'] = summary
            else:
                self.registry.update_status(
                    policy_id,
                    POLICY_STATUS_TRAINED,
                    training_status='completed',
                )
                with self._lock:
                    j = self._jobs[job_id]
                    j['status'] = JOB_STATUS_COMPLETED
                    j['current_episode'] = train_cfg.episodes
                    j['progress_percentage'] = 100.0
                    j['completed_at'] = _utc_now_iso()
                    j['result_summary'] = summary
        except Exception as exc:
            try:
                self.registry.update_status(
                    policy_id,
                    POLICY_STATUS_FAILED,
                    training_status='failed',
                )
            except Exception:
                pass
            with self._lock:
                j = self._jobs[job_id]
                j['status'] = JOB_STATUS_FAILED
                j['error_message'] = str(exc)
                j['completed_at'] = _utc_now_iso()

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

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise TrainingNotFoundError(f'Training job not found: {job_id}')
            return deepcopy(self._jobs[job_id])

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise TrainingNotFoundError(f'Training job not found: {job_id}')
            job = self._jobs[job_id]
            if job['status'] in {JOB_STATUS_QUEUED, JOB_STATUS_RUNNING}:
                self._cancel_flags[job_id].set()
                job['status'] = JOB_STATUS_CANCEL_REQUESTED
            return deepcopy(job)
