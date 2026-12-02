from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
import sys
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.environment.config_store import (
    PresetConflictError,
    PresetNotFoundError,
    default_config,
    edge_key,
    list_environment_presets,
    load_config,
    load_environment_preset,
    load_graph,
    save_config,
    save_environment_preset,
    update_config,
    validate_config,
    validate_environment_readiness,
)
from backend.environment.campus_env import CampusEnvironment
from backend.reinforcement_learning.autonomous_controller import (
    AutonomousConflictError,
    AutonomousNotFoundError,
    AutonomousSimulationManager,
)
from backend.reinforcement_learning.env_fingerprint import compute_env_fingerprint
from backend.reinforcement_learning.evaluation_manager import (
    EvaluationConflictError,
    EvaluationJobManager,
    EvaluationNotFoundError,
)
from backend.reinforcement_learning.policy_registry import (
    POLICY_STATUS_APPROVED,
    PolicyRegistryError,
)
from backend.reinforcement_learning.training_manager import (
    TrainingConflictError,
    TrainingJobManager,
    TrainingNotFoundError,
)

app = FastAPI(title='EcoSweep Environment API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

_sim_env: CampusEnvironment | None = None
_training_manager: TrainingJobManager | None = None
_evaluation_manager: EvaluationJobManager | None = None
_autonomous_manager: AutonomousSimulationManager | None = None


def get_sim_env() -> CampusEnvironment:
    global _sim_env
    if _sim_env is None:
        _sim_env = CampusEnvironment()
    return _sim_env


def get_training_manager() -> TrainingJobManager:
    global _training_manager
    if _training_manager is None:
        _training_manager = TrainingJobManager()
    return _training_manager


def get_evaluation_manager() -> EvaluationJobManager:
    global _evaluation_manager
    if _evaluation_manager is None:
        _evaluation_manager = EvaluationJobManager(registry=get_training_manager().registry)
    return _evaluation_manager


def get_autonomous_manager() -> AutonomousSimulationManager:
    global _autonomous_manager
    if _autonomous_manager is None:
        _autonomous_manager = AutonomousSimulationManager(
            registry=get_training_manager().registry
        )
    return _autonomous_manager


class AutonomousStartBody(BaseModel):
    policy_id: str = Field(min_length=1)
    seed: int = Field(default=42)


class AutonomousRunBody(BaseModel):
    max_steps: int = Field(default=25, ge=1, le=250)


class AutonomousResetBody(BaseModel):
    seed: int | None = None


class EvaluateRequestBody(BaseModel):
    policy_id: str = Field(min_length=1)
    episodes: int = Field(default=100, ge=1, le=2000)
    seed_start: int = Field(default=10000)


class RejectRequestBody(BaseModel):
    reason: str | None = None


class TrainRequestBody(BaseModel):
    episodes: int = Field(default=8000, ge=1, le=100000)
    alpha: float = Field(default=0.1, gt=0.0, le=1.0)
    gamma: float = Field(default=0.98, ge=0.0, le=1.0)
    initial_epsilon: float = Field(default=1.0, ge=0.0, le=1.0)
    min_epsilon: float = Field(default=0.05, ge=0.0, le=1.0)
    decay_episodes: int = Field(default=6400, ge=1)
    seed: int = Field(default=42)
    checkpoint_interval: int = Field(default=100, ge=1)
    rolling_window: int = Field(default=100, ge=1)


class SimulationResetBody(BaseModel):
    seed: int | None = 42


class MoveBody(BaseModel):
    target_node_id: str

class Placement(BaseModel):
    node_id: str
    label: str | None = None

class EdgeCondition(BaseModel):
    from_node: str
    to_node: str
    condition: str = Field(pattern='^(normal|blocked|slippery)$')


class SavePresetBody(BaseModel):
    name: str
    overwrite: bool = False


class LoadPresetBody(BaseModel):
    preset_id: str

@app.get('/api/health')
def health(): return {'status': 'ok', 'service': 'ecosweep-environment-api'}

@app.get('/api/graph')
def graph(): return load_graph()

@app.get('/api/config')
def config(): return load_config()

@app.put('/api/config')
def put_config(payload: dict):
    try:
        return update_config(lambda _cur: payload, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/collection-points')
def add_collection_point(body: Placement):
    valid = {n['id'] for n in load_graph()['nodes']}
    if body.node_id not in valid:
        raise HTTPException(422, 'Select a valid pathway node.')

    def mutate(cfg: dict) -> dict:
        if any(x['node_id'] == body.node_id for x in cfg['collection_points']):
            raise HTTPException(409, 'A collection point already exists at this node.')
        idx = 1
        used = {x['id'] for x in cfg['collection_points']}
        while f'bin_{idx}' in used:
            idx += 1
        cfg['collection_points'].append({
            'id': f'bin_{idx}',
            'node_id': body.node_id,
            'label': body.label or f'Collection {idx}',
            'active': True,
            'status': 'pending',
        })
        return cfg

    try:
        return update_config(mutate, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.delete('/api/collection-points/{point_id}')
def remove_collection_point(point_id: str):
    def mutate(cfg: dict) -> dict:
        old = len(cfg['collection_points'])
        cfg['collection_points'] = [x for x in cfg['collection_points'] if x['id'] != point_id]
        if len(cfg['collection_points']) == old:
            raise HTTPException(404, 'Collection point not found.')
        return cfg

    try:
        return update_config(mutate, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.put('/api/charging-station')
def set_charger(body: Placement):
    valid = {n['id'] for n in load_graph()['nodes']}
    if body.node_id not in valid:
        raise HTTPException(422, 'Select a valid pathway node.')

    def mutate(cfg: dict) -> dict:
        cfg['charging_station'] = {'node_id': body.node_id, 'label': body.label or 'Charging station'}
        return cfg

    try:
        return update_config(mutate, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.put('/api/edge-condition')
def set_edge_condition(body: EdgeCondition):
    known = {edge_key(e['from'], e['to']) for e in load_graph()['edges']}
    key = edge_key(body.from_node, body.to_node)
    if key not in known:
        raise HTTPException(422, 'Select an existing pathway segment.')

    def mutate(cfg: dict) -> dict:
        if body.condition == 'normal':
            cfg['edge_conditions'].pop(key, None)
        else:
            cfg['edge_conditions'][key] = body.condition
        return cfg

    try:
        return update_config(mutate, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/reset')
def reset():
    return update_config(lambda _cur: default_config(), validate=True)


@app.get('/api/environments')
def list_environments():
    presets = list_environment_presets()
    current = load_config()
    return {
        'presets': presets,
        'active_env_fingerprint': compute_env_fingerprint(load_graph(), current),
    }


@app.get('/api/environments/validate')
def validate_active_environment():
    return validate_environment_readiness()


@app.post('/api/environments/save-as')
def save_environment_as(body: SavePresetBody):
    try:
        current = validate_config(load_config())
        fp = compute_env_fingerprint(load_graph(), current)
        preset = save_environment_preset(body.name, overwrite=body.overwrite, env_fingerprint=fp)
        return {
            'preset': preset,
            'presets': list_environment_presets(),
            'active_env_fingerprint': fp,
        }
    except PresetConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/environments/load')
def load_environment(body: LoadPresetBody):
    try:
        loaded = load_environment_preset(body.preset_id)
        return {
            'preset': loaded['preset'],
            'config': loaded['config'],
            'presets': list_environment_presets(),
            'active_env_fingerprint': compute_env_fingerprint(load_graph(), loaded['config']),
        }
    except PresetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# --- Phase 1B Simulation Lifecycle Endpoints ---

@app.post('/api/simulation/reset')
def sim_reset(body: SimulationResetBody | None = None):
    env = get_sim_env()
    seed = body.seed if body is not None else 42
    try:
        state = env.reset(seed=seed, reload_config=True)
        return {'state': state, 'valid_actions': env.get_valid_actions()}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get('/api/simulation/state')
def sim_state():
    env = get_sim_env()
    return {'state': env.get_state(), 'valid_actions': env.get_valid_actions()}


@app.post('/api/simulation/move')
def sim_move(body: MoveBody):
    env = get_sim_env()
    try:
        return env.move(body.target_node_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/simulation/collect')
def sim_collect():
    env = get_sim_env()
    try:
        return env.collect()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/simulation/charge')
def sim_charge():
    env = get_sim_env()
    try:
        return env.charge()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get('/api/simulation/events')
def sim_events(limit: int = 50):
    if limit < 1 or limit > 1000:
        raise HTTPException(status_code=422, detail='limit must be between 1 and 1000.')
    env = get_sim_env()
    return {'events': env.get_events(limit=limit)}


# --- Phase B1 Training & Policy Listing Endpoints ---

@app.post('/api/rl/train')
def rl_start_training(body: TrainRequestBody | None = None):
    req = body or TrainRequestBody()
    if req.min_epsilon > req.initial_epsilon:
        raise HTTPException(status_code=422, detail='min_epsilon must be <= initial_epsilon.')
    if req.decay_episodes > req.episodes:
        raise HTTPException(status_code=422, detail='decay_episodes must be <= episodes.')
    try:
        return get_training_manager().start_training(req.model_dump())
    except TrainingConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get('/api/rl/train/status')
def rl_training_status():
    return get_training_manager().get_status()


@app.get('/api/rl/train/{job_id}')
def rl_training_job(job_id: str):
    try:
        return get_training_manager().get_job(job_id)
    except TrainingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post('/api/rl/train/{job_id}/cancel')
def rl_cancel_training(job_id: str):
    try:
        return get_training_manager().cancel_job(job_id)
    except TrainingNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/api/rl/policies')
def rl_list_policies():
    active_fp = compute_env_fingerprint(load_graph(), load_config())
    policies = get_training_manager().registry.list_policies(active_env_fingerprint=active_fp)
    for p in policies:
        p['eligible_for_autonomous'] = (not p.get('is_stale', False)) and (
            p.get('status') == POLICY_STATUS_APPROVED
        )
    return {'active_env_fingerprint': active_fp, 'policies': policies}


# --- Phase B2 Evaluation & Policy Approval Gate Endpoints ---

@app.post('/api/rl/evaluate')
def rl_start_evaluation(body: EvaluateRequestBody):
    try:
        return get_evaluation_manager().start_evaluation(
            policy_id=body.policy_id,
            episodes=body.episodes,
            seed_start=body.seed_start,
        )
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except EvaluationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get('/api/rl/evaluate/status')
def rl_evaluation_status():
    return get_evaluation_manager().get_status()


@app.get('/api/rl/evaluate/{evaluation_job_id}')
def rl_evaluation_job(evaluation_job_id: str):
    try:
        return get_evaluation_manager().get_job(evaluation_job_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/api/rl/policies/{policy_id}/evaluations')
def rl_policy_evaluations(policy_id: str):
    try:
        return get_evaluation_manager().get_policy_evaluations(policy_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/api/rl/policies/{policy_id}/evaluations/latest/report')
def rl_policy_latest_evaluation_report(policy_id: str):
    try:
        return get_evaluation_manager().get_policy_latest_evaluation_report(policy_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get('/api/rl/policies/{policy_id}/training-history')
def rl_policy_training_history(policy_id: str):
    if not policy_id or '..' in policy_id or '/' in policy_id or '\\' in policy_id:
        raise HTTPException(status_code=422, detail='Invalid policy_id.')
    reg = get_training_manager().registry
    try:
        policy = reg.get_policy(policy_id)
    except PolicyRegistryError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    raw_ckpt = policy.get('checkpoint_path')
    if not isinstance(raw_ckpt, str) or not raw_ckpt.strip():
        raise HTTPException(status_code=422, detail=f'Missing checkpoint_path for policy {policy_id}.')
    try:
        policy_dir = Path(raw_ckpt).resolve().parent
    except OSError as exc:
        raise HTTPException(status_code=422, detail=f'Invalid policy path for {policy_id}: {exc}')

    if not policy_dir.is_relative_to(reg.allowed_models_dir):
        raise HTTPException(
            status_code=422,
            detail=f'Policy directory for {policy_id} escapes allowed models directory.',
        )

    history_path = (policy_dir / 'training_history.json').resolve()
    if not history_path.is_relative_to(reg.allowed_models_dir):
        raise HTTPException(status_code=422, detail='Training history path escapes allowed models directory.')
    if not history_path.exists() or not history_path.is_file():
        raise HTTPException(status_code=404, detail=f'Training history not found for policy {policy_id}.')

    try:
        data = json.loads(history_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail=f'Corrupt training history for {policy_id}: {exc}')

    if not isinstance(data, dict) or not isinstance(data.get('episodes'), list):
        raise HTTPException(status_code=422, detail=f'Malformed training history schema for {policy_id}.')

    episodes = data['episodes']
    bucket_size = max(1, (len(episodes) + 99) // 100) if episodes else 1
    series: list[dict[str, float | int]] = []
    for idx in range(0, len(episodes), bucket_size):
        chunk = [ep for ep in episodes[idx : idx + bucket_size] if isinstance(ep, dict)]
        if not chunk:
            continue
        n = len(chunk)
        ep_start = int(chunk[0].get('episode', idx + 1))
        ep_end = int(chunk[-1].get('episode', idx + n))
        avg_reward = round(sum(float(ep.get('total_reward', 0.0)) for ep in chunk) / n, 4)
        comp_rate = round(sum(1 for ep in chunk if ep.get('status') == 'COMPLETED') / n, 4)
        dep_rate = round(sum(1 for ep in chunk if bool(ep.get('battery_depleted'))) / n, 4)
        avg_steps = round(sum(float(ep.get('steps', 0)) for ep in chunk) / n, 2)
        series.append({
            'episode_start': ep_start,
            'episode_end': ep_end,
            'avg_reward': avg_reward,
            'completion_rate': comp_rate,
            'depletion_rate': dep_rate,
            'avg_steps': avg_steps,
        })

    return {
        'policy_id': policy_id,
        'status': policy.get('status'),
        'env_fingerprint': policy.get('env_fingerprint'),
        'training_config': data.get('training_config') or policy.get('training_config'),
        'episodes_count': len(episodes),
        'bucket_size': bucket_size,
        'series': series,
    }


@app.post('/api/rl/policies/{policy_id}/approve')
def rl_approve_policy(policy_id: str):
    try:
        return get_evaluation_manager().approve_policy(policy_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except EvaluationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/rl/policies/{policy_id}/reject')
def rl_reject_policy(policy_id: str, body: RejectRequestBody | None = None):
    try:
        return get_evaluation_manager().reject_policy(
            policy_id,
            reason=body.reason if body is not None else None,
        )
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except EvaluationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# --- Phase C1 Autonomous Simulation Endpoints ---

@app.post('/api/simulation/autonomous/start')
def autonomous_start(body: AutonomousStartBody):
    try:
        return get_autonomous_manager().start_session(
            policy_id=body.policy_id,
            seed=body.seed,
        )
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/step')
def autonomous_step(session_id: str):
    try:
        return get_autonomous_manager().step_session(session_id)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/run')
def autonomous_run(session_id: str, body: AutonomousRunBody | None = None):
    req = body or AutonomousRunBody()
    try:
        return get_autonomous_manager().run_session(session_id, max_steps=req.max_steps)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/pause')
def autonomous_pause(session_id: str):
    try:
        return get_autonomous_manager().pause_session(session_id)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/resume')
def autonomous_resume(session_id: str):
    try:
        return get_autonomous_manager().resume_session(session_id)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/stop')
def autonomous_stop(session_id: str):
    try:
        return get_autonomous_manager().stop_session(session_id)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post('/api/simulation/autonomous/{session_id}/reset')
def autonomous_reset(session_id: str, body: AutonomousResetBody | None = None):
    req = body or AutonomousResetBody()
    try:
        return get_autonomous_manager().reset_session(session_id, seed=req.seed)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AutonomousConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get('/api/simulation/autonomous/active')
def autonomous_active():
    return get_autonomous_manager().get_active_session()


@app.get('/api/simulation/autonomous/{session_id}')
def autonomous_get(session_id: str):
    try:
        return get_autonomous_manager().get_session(session_id)
    except AutonomousNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
