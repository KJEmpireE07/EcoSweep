"""Phase 2.2 — Reward Calculator for EcoSweep Q-learning training.

Maps actual `CampusEnvironment` transition outcomes (`move`, `collect`, `charge`)
and terminal statuses (`COMPLETED`, `BATTERY_DEPLETED`, `FAILED`) to scalar
rewards without modifying Phase 1B environment mechanics.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.environment.campus_env import battery_category
from backend.reinforcement_learning.state_encoder import Action, is_terminal_state


@dataclass(frozen=True)
class RewardConfig:
    """Centralized, configurable reward values (Phase 2.2 + Charging Amendment V1)."""

    collect_bin: float = 20.0
    final_bin_bonus: float = 30.0
    move_success: float = -1.0
    move_failed: float = -3.0
    battery_depleted: float = -50.0
    safe_charger_low_battery: float = 5.0
    unnecessary_charge_high_battery: float = -3.0
    incomplete_task: float = -30.0
    max_steps_reached: float = -30.0
    necessary_charge: float = 0.0
    charge_critical: float = 4.0
    charge_low: float = 2.0
    charge_medium: float = 0.0
    charge_high: float = 0.0
    charge_very_high: float = -3.0


@dataclass
class EpisodeRewardTracker:
    """Per-episode state preventing duplicate collection, charger, or terminal rewards."""

    rewarded_bins: set[str] = field(default_factory=set)
    charger_visit_rewarded: bool = False
    terminal_penalty_applied: bool = False


class RewardCalculator:
    """Computes step rewards strictly from actual environment outcomes."""

    def __init__(self, config: RewardConfig | None = None) -> None:
        self.config = config or RewardConfig()

    @staticmethod
    def _all_bins_collected(state: dict[str, Any]) -> bool:
        if 'remaining_bins_count' in state and state['remaining_bins_count'] is not None:
            return int(state['remaining_bins_count']) == 0
        if 'bins' in state and state['bins']:
            return all(
                float(b.get('remaining_waste', 0.0)) <= 0.0
                and b.get('status') != 'pending'
                for b in state['bins']
            )
        return state.get('robot', {}).get('status') == 'COMPLETED'

    def compute_terminal_penalty(
        self,
        next_state: dict[str, Any],
        tracker: EpisodeRewardTracker,
    ) -> float:
        """Apply terminal failure penalty at most once per episode."""
        if not is_terminal_state(next_state) or tracker.terminal_penalty_applied:
            return 0.0
        status = next_state['robot']['status']
        reason = next_state['robot'].get('termination_reason')
        if status == 'BATTERY_DEPLETED':
            tracker.terminal_penalty_applied = True
            return round(self.config.battery_depleted, 6)
        if status == 'FAILED':
            tracker.terminal_penalty_applied = True
            if reason == 'max_steps_reached':
                return round(self.config.max_steps_reached, 6)
            return round(self.config.incomplete_task, 6)
        return 0.0

    def compute_reward(
        self,
        prev_state: dict[str, Any],
        action: Action,
        result: dict[str, Any],
        next_state: dict[str, Any],
        tracker: EpisodeRewardTracker,
    ) -> float:
        """Calculate reward from actual outcome.

        Movement outcome mapping from Phase 1B `CampusEnvironment.move()`:
        - `'success'`: robot reached intended neighbour -> `move_success` (-1.0)
        - `'divert'`: stochastic slip diverted robot to another neighbour -> `move_failed` (-3.0)
        - `'stay'`: intended movement failed and robot stayed in place -> `move_failed` (-3.0)
        """
        reward = 0.0
        action_type = action[0]
        charger_node = next_state['charging_station']['node_id']
        prev_node = prev_state['robot']['current_node_id']
        next_node = next_state['robot']['current_node_id']
        prev_battery = float(prev_state['robot']['battery'])
        next_battery = float(next_state['robot']['battery'])
        low_thresh = float(prev_state['robot'].get('battery_max', 100.0)) * 0.30

        # Reset charger-visit flag once the robot leaves the charging station.
        if next_node != charger_node:
            tracker.charger_visit_rewarded = False

        if action_type == 'MOVE':
            outcome = result.get('outcome')
            if outcome == 'success':
                reward += self.config.move_success
            else:
                # Both 'divert' and 'stay' represent failed intended movement.
                reward += self.config.move_failed

            # Award +5 once per charger visit when arriving with LOW battery (0 < batt < 30%).
            if (
                prev_node != charger_node
                and next_node == charger_node
                and 0.0 < next_battery < low_thresh
                and not tracker.charger_visit_rewarded
            ):
                reward += self.config.safe_charger_low_battery
                tracker.charger_visit_rewarded = True

        elif action_type == 'COLLECT':
            bin_id = result.get('bin_id')
            collected = float(result.get('collected_amount', 0.0))
            if bin_id and collected > 0.0 and bin_id not in tracker.rewarded_bins:
                tracker.rewarded_bins.add(str(bin_id))
                reward += self.config.collect_bin
                if self._all_bins_collected(next_state):
                    reward += self.config.final_bin_bonus

        elif action_type == 'CHARGE':
            # Charging rewards depend on pre-charge battery category and only apply
            # when charging succeeds at the charging station and increases battery.
            charged_amount = float(result.get('charged_amount', 0.0))
            already_full = bool(result.get('already_full', False))
            if (
                prev_node == charger_node
                and next_node == charger_node
                and not already_full
                and prev_battery > 0.0
                and charged_amount > 0.0
                and next_battery > prev_battery
            ):
                cat = battery_category(prev_battery)
                charge_rewards = {
                    'CRITICAL': self.config.charge_critical,
                    'LOW': self.config.charge_low,
                    'MEDIUM': self.config.charge_medium,
                    'HIGH': self.config.charge_high,
                    'VERY_HIGH': self.config.charge_very_high,
                }
                reward += charge_rewards.get(cat, 0.0)

        # Apply terminal failure penalty at most once per episode.
        reward += self.compute_terminal_penalty(next_state, tracker)

        return round(reward, 6)
