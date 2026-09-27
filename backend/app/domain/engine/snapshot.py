"""GameEngine 快照序列化 mixin。"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from typing import Any, Callable, Dict, Optional

from app.domain.catalog import PERSONALITY_MAP
from app.domain.log_audience import LogAudienceType, normalize_log_entry
from .state import GamePhase, Player


def _datetime_to_snapshot(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    return value.isoformat().replace("+00:00", "Z")


def _datetime_from_snapshot(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(text)


def _int_dict(data: Dict[Any, Any]) -> Dict[int, Any]:
    return {int(k): v for k, v in (data or {}).items()}


class _SnapshotMixin:
    async def _maybe_snapshot(self) -> None:
        if self.snapshot_repo is None:
            return
        try:
            result = self.snapshot_repo.save_snapshot(self.game_id, self.to_snapshot(), datetime.now(UTC))
            if inspect.isawaitable(result):
                await result
        except Exception as exc:
            self.add_log(
                "snapshot_failure",
                f"保存对局快照失败：{type(exc).__name__}",
                audience=LogAudienceType.GOD,
                meta={"error": type(exc).__name__, "error_type": type(exc).__name__},
            )

    def to_snapshot(self) -> Dict[str, Any]:
        return {
            "game_id": self.game_id,
            "phase": self.phase.value,
            "day_count": self.day_count,
            "night_count": self.night_count,
            "paused": self.paused,
            "task_failed": self.task_failed,
            "winner": self.winner,
            "end_reason": self.end_reason,
            "day_aborted": self.day_aborted,
            "powers_disabled": self.powers_disabled,
            "angel_victory_seat": self.angel_victory_seat,
            "current_action_role": self.current_action_role,
            "current_action_message": self.current_action_message,
            "waiting_for_human": self.waiting_for_human,
            "human_action_type": self.human_action_type,
            "human_action_options": self.human_action_options,
            "human_action_phase_id": self.human_action_phase_id,
            "human_action_sequence": self.human_action_sequence,
            "automatic_action_sequence": self.automatic_action_sequence,
            "players": {seat: player.to_snapshot_dict() for seat, player in self.players.items()},
            "logs": list(self.logs),
            "takeover_log": list(self.takeover_log),
            "observer_dead_seats": sorted(self.observer_dead_seats),
            "log_sequence": self.log_sequence,
            "phantom_actions": list(self.phantom_actions),
            "day_summary": dict(self.day_summary),
            "current_votes": dict(self.current_votes),
            "vote_counts": dict(self.vote_counts),
            "total_players": self.total_players,
            "num_wolves": self.num_wolves,
            "start_time": _datetime_to_snapshot(self.start_time),
            "restricted_voters_next_day": (
                sorted(self.restricted_voters_next_day)
                if self.restricted_voters_next_day is not None
                else None
            ),
            "cupid_paired": self.cupid_paired,
            "human_response": self.human_response,
            "night_kill_target": self.night_kill_target,
            "night_healed": self.night_healed,
            "night_poisoned": self.night_poisoned,
            "night_guarded": self.night_guarded,
            "seat_secrets": dict(self.seat_secrets),
        }

    @classmethod
    def from_snapshot(
        cls,
        snap: Dict[str, Any],
        config: Dict[str, Any],
        broadcast: Optional[Callable] = None,
    ):
        engine = cls(
            snap["game_id"],
            config,
        )
        if broadcast is not None:
            engine.set_broadcast(broadcast)

        engine.phase = GamePhase(snap.get("phase", GamePhase.WAITING.value))
        engine.day_count = int(snap.get("day_count") or 0)
        engine.night_count = int(snap.get("night_count") or 0)
        engine.paused = bool(snap.get("paused", False))
        engine.task_failed = bool(snap.get("task_failed", False))
        engine.winner = snap.get("winner")
        engine.end_reason = snap.get("end_reason")
        engine.day_aborted = bool(snap.get("day_aborted", False))
        engine.powers_disabled = bool(snap.get("powers_disabled", False))
        engine.angel_victory_seat = snap.get("angel_victory_seat")
        engine.current_action_role = snap.get("current_action_role")
        engine.current_action_message = snap.get("current_action_message")
        engine.waiting_for_human = snap.get("waiting_for_human")
        engine.human_action_type = snap.get("human_action_type")
        engine.human_action_options = dict(snap.get("human_action_options") or {})
        engine.human_action_phase_id = snap.get("human_action_phase_id")
        engine.human_action_sequence = int(snap.get("human_action_sequence") or 0)
        engine.automatic_action_sequence = int(snap.get("automatic_action_sequence") or 0)
        engine.players = {
            int(seat): Player.from_snapshot_dict(player_data, PERSONALITY_MAP)
            for seat, player_data in (snap.get("players") or {}).items()
        }
        engine.logs = [normalize_log_entry(log) for log in (snap.get("logs") or [])]
        engine.takeover_log = list(snap.get("takeover_log") or [])
        engine.observer_dead_seats = {int(seat) for seat in (snap.get("observer_dead_seats") or [])}
        engine.log_sequence = int(snap.get("log_sequence") or len(engine.logs))
        engine.phantom_actions = list(snap.get("phantom_actions") or [])
        engine.day_summary = dict(snap.get("day_summary") or {})
        engine.current_votes = _int_dict(snap.get("current_votes") or {})
        engine.vote_counts = _int_dict(snap.get("vote_counts") or {})
        engine.total_players = int(snap.get("total_players") or len(engine.players))
        engine.num_wolves = int(snap.get("num_wolves") or 0)
        engine.start_time = _datetime_from_snapshot(snap.get("start_time"))
        restricted = snap.get("restricted_voters_next_day")
        engine.restricted_voters_next_day = set(restricted) if restricted is not None else None
        engine.cupid_paired = bool(snap.get("cupid_paired", False))
        engine.human_response = snap.get("human_response")
        engine.night_kill_target = snap.get("night_kill_target")
        engine.night_healed = bool(snap.get("night_healed", False))
        engine.night_poisoned = snap.get("night_poisoned")
        engine.night_guarded = snap.get("night_guarded")
        engine.seat_secrets = _int_dict(snap.get("seat_secrets") or {})
        return engine
