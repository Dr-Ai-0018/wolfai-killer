"""
应用层配置与连接管理辅助。
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any, Callable, Coroutine, Dict, List, Optional

import yaml
from fastapi import WebSocket

from app.domain.engine import GameEngine, GamePhase
from app.domain.loop import run_game_round, wait_if_paused
from app.services.stats_facade import stats_manager
from app.services.task_runner import spawn_engine_task
from app.services.admin_config import ensure_gateway_config
from app.services.rules import ensure_rules_config
from app.services.seat_access import generate_seat_secrets


DEFAULT_RECOVERY_POLICY = {
    "auto_resume": True,
    "auto_resume_max_age_minutes": 30,
    "max_auto_resume_games": 1,
    "auto_resume_phases": ["day", "night", "vote"],
}


class RecoveryAction(str, Enum):
    LOAD_ONLY = "load_only"
    AUTO_RESUME = "auto_resume"
    PAUSED_STALE = "paused_stale"
    SKIP_ENDED = "skip_ended"
    REJECT_INVALID = "reject_invalid"


@dataclass(frozen=True)
class RecoveryDecision:
    action: RecoveryAction
    reason: str


def _recovery_age_seconds(snapshot_at: Optional[datetime], now: Optional[datetime] = None) -> Optional[int]:
    if snapshot_at is None:
        return None
    normalized_at = snapshot_at.replace(tzinfo=UTC) if snapshot_at.tzinfo is None else snapshot_at.astimezone(UTC)
    current = now or datetime.now(UTC)
    current = current.replace(tzinfo=UTC) if current.tzinfo is None else current.astimezone(UTC)
    return max(0, int((current - normalized_at).total_seconds()))


def _safe_recovery_log_value(value: Any, *, limit: int = 160) -> str:
    text = " ".join(str(value if value is not None else "unknown").split())
    return text[:limit]


def format_recovery_summary_lines(summary: Dict[str, Any]) -> List[str]:
    """Format a secret-free startup recovery summary for operator logs."""
    lines = [
        (
            "恢复扫描完成："
            f"扫描 {int(summary.get('scanned') or 0)}；"
            f"加载 {int(summary.get('loaded') or 0)}"
            f"（自动续跑 {int(summary.get('auto_resumed') or 0)}、"
            f"仅加载 {int(summary.get('load_only') or 0)}、"
            f"暂停待确认 {int(summary.get('paused') or 0)}）；"
            f"跳过 {int(summary.get('skipped') or 0)}；"
            f"失败 {int(summary.get('failed') or 0)}"
        )
    ]
    for item in summary.get("items") or []:
        age = item.get("snapshot_age_seconds")
        age_text = "unknown" if age is None else str(int(age))
        lines.append(
            "recovery "
            f"game_id={_safe_recovery_log_value(item.get('game_id'))} "
            f"phase={_safe_recovery_log_value(item.get('phase'))} "
            f"snapshot_age_seconds={age_text} "
            f"decision={_safe_recovery_log_value(item.get('decision'))} "
            f"reason={_safe_recovery_log_value(item.get('reason'))} "
            f"outcome={_safe_recovery_log_value(item.get('outcome'))}"
        )
    return lines


def normalize_recovery_policy(raw_policy: Any) -> Dict[str, Any]:
    """Normalize startup recovery settings into safe, bounded values."""
    source = raw_policy if isinstance(raw_policy, dict) else {}

    try:
        max_age_minutes = max(0, int(source.get(
            "auto_resume_max_age_minutes",
            DEFAULT_RECOVERY_POLICY["auto_resume_max_age_minutes"],
        )))
    except (TypeError, ValueError):
        max_age_minutes = DEFAULT_RECOVERY_POLICY["auto_resume_max_age_minutes"]

    try:
        max_auto_resume_games = max(0, int(source.get(
            "max_auto_resume_games",
            DEFAULT_RECOVERY_POLICY["max_auto_resume_games"],
        )))
    except (TypeError, ValueError):
        max_auto_resume_games = DEFAULT_RECOVERY_POLICY["max_auto_resume_games"]

    raw_phases = source.get("auto_resume_phases", DEFAULT_RECOVERY_POLICY["auto_resume_phases"])
    if not isinstance(raw_phases, list):
        raw_phases = DEFAULT_RECOVERY_POLICY["auto_resume_phases"]
    phases: List[str] = []
    for item in raw_phases:
        phase = str(item).strip().lower()
        if phase in {GamePhase.DAY.value, GamePhase.NIGHT.value, GamePhase.VOTE.value} and phase not in phases:
            phases.append(phase)

    return {
        "auto_resume": bool(source.get("auto_resume", DEFAULT_RECOVERY_POLICY["auto_resume"])),
        "auto_resume_max_age_minutes": max_age_minutes,
        "max_auto_resume_games": max_auto_resume_games,
        "auto_resume_phases": phases,
    }


def decide_recovery_action(
    snapshot: Any,
    snapshot_at: Optional[datetime],
    policy: Any,
    *,
    auto_resumed_count: int = 0,
    now: Optional[datetime] = None,
) -> RecoveryDecision:
    """Choose whether a persisted snapshot is loaded, resumed, paused, or rejected."""
    if not isinstance(snapshot, dict):
        return RecoveryDecision(RecoveryAction.REJECT_INVALID, "snapshot_not_object")

    raw_phase = snapshot.get("phase", GamePhase.WAITING.value)
    try:
        phase = GamePhase(str(raw_phase))
    except ValueError:
        return RecoveryDecision(RecoveryAction.REJECT_INVALID, f"invalid_phase:{raw_phase}")

    if phase == GamePhase.ENDED:
        return RecoveryDecision(RecoveryAction.SKIP_ENDED, "snapshot_ended")
    if phase == GamePhase.WAITING:
        return RecoveryDecision(RecoveryAction.LOAD_ONLY, "waiting_requires_explicit_start")
    if bool(snapshot.get("task_failed", False)):
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "task_failed")

    normalized = normalize_recovery_policy(policy)
    if bool(snapshot.get("paused", False)):
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "snapshot_already_paused")
    if not normalized["auto_resume"]:
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "auto_resume_disabled")
    if phase.value not in normalized["auto_resume_phases"]:
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "phase_not_auto_resumable")
    if snapshot_at is None:
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "missing_snapshot_at")

    normalized_at = snapshot_at.replace(tzinfo=UTC) if snapshot_at.tzinfo is None else snapshot_at.astimezone(UTC)
    current_time = now or datetime.now(UTC)
    current_time = current_time.replace(tzinfo=UTC) if current_time.tzinfo is None else current_time.astimezone(UTC)
    max_age = timedelta(minutes=normalized["auto_resume_max_age_minutes"])
    if current_time - normalized_at > max_age:
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "snapshot_too_old")
    if auto_resumed_count >= normalized["max_auto_resume_games"]:
        return RecoveryDecision(RecoveryAction.PAUSED_STALE, "auto_resume_limit_reached")

    return RecoveryDecision(RecoveryAction.AUTO_RESUME, "recent_active_snapshot")


def normalize_model_ids(raw_models: Any) -> List[str]:
    """Normalize configured models into a unique list of model ids."""
    if not isinstance(raw_models, list):
        return []

    model_ids: List[str] = []
    for item in raw_models:
        model_id = ""
        if isinstance(item, str):
            model_id = item.strip()
        elif isinstance(item, dict):
            candidate = item.get("id") or item.get("name") or item.get("model") or item.get("value")
            if isinstance(candidate, str):
                model_id = candidate.strip()

        if model_id and model_id not in model_ids:
            model_ids.append(model_id)

    return model_ids


def parse_model_timeout_overrides(raw: Optional[str]) -> Dict[str, int]:
    """Parse env overrides like 'gpt-5.4-mini=15,gpt-5.4=20'."""
    if not raw:
        return {}

    overrides: Dict[str, int] = {}
    for chunk in raw.split(","):
        item = chunk.strip()
        if not item or "=" not in item:
            continue
        model_name, timeout_value = item.split("=", 1)
        model_name = model_name.strip()
        timeout_value = timeout_value.strip()
        if not model_name or not timeout_value:
            continue
        try:
            overrides[model_name] = int(timeout_value)
        except ValueError:
            continue
    return overrides


def load_game_manager_config(base_dir: str) -> Dict[str, Any]:
    """Load config.yaml and merge supported environment overrides."""
    config_path = os.path.join(base_dir, "config.yaml")
    try:
        with open(config_path, "r", encoding="utf-8") as handle:
            config = yaml.safe_load(handle)
    except Exception as error:
        print(f"加载配置失败：{error}")
        config = {}

    if "api" not in config:
        config["api"] = {}
    ensure_gateway_config(config)
    rules = ensure_rules_config(config)
    game_config = config.get("game") if isinstance(config.get("game"), dict) else {}
    if "default_players" in game_config:
        rules["defaults"]["total_players"] = int(game_config.get("default_players") or rules["defaults"]["total_players"])
    if "default_wolves" in game_config:
        rules["defaults"]["num_wolves"] = int(game_config.get("default_wolves") or rules["defaults"]["num_wolves"])
    if "human_action_timeout" in game_config:
        rules["defaults"]["human_action_timeout"] = int(game_config.get("human_action_timeout") or rules["defaults"]["human_action_timeout"])

    api_key = os.getenv("WEREWOLF_API_KEY")
    if api_key:
        config["api"]["api_key"] = api_key
        config["api"]["primary"]["api_key_ref"] = "WEREWOLF_API_KEY"

    base_url = os.getenv("WEREWOLF_API_BASE_URL")
    if base_url:
        config["api"]["base_url"] = base_url
        config["api"]["primary"]["base_url"] = base_url

    default_timeout = os.getenv("WEREWOLF_API_DEFAULT_TIMEOUT")
    if default_timeout:
        try:
            config["api"]["default_timeout"] = int(default_timeout)
        except ValueError:
            pass

    model_timeout_overrides = parse_model_timeout_overrides(os.getenv("WEREWOLF_API_MODEL_TIMEOUTS"))
    if model_timeout_overrides:
        existing = config["api"].get("model_timeout_map", {})
        if not isinstance(existing, dict):
            existing = {}
        config["api"]["model_timeout_map"] = {**existing, **model_timeout_overrides}

    config["models"] = normalize_model_ids(config.get("models", []))
    config["recovery"] = normalize_recovery_policy(config.get("recovery"))
    ensure_gateway_config(config)
    ensure_rules_config(config)
    return config


def list_avatar_files(base_dir: str) -> List[str]:
    """Get available emoji avatar filenames under backend/Emojis."""
    emojis_dir = os.path.join(base_dir, "Emojis")
    if not os.path.exists(emojis_dir):
        return []
    return [name for name in os.listdir(emojis_dir) if name.endswith(".webp")]


class GameManager:
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.games: Dict[str, GameEngine] = {}
        self.connections: Dict[str, Dict[int, WebSocket]] = {}
        self.game_tasks: Dict[str, asyncio.Task] = {}
        self.config: Dict[str, Any] = {}
        self.stats_manager = stats_manager
        self.last_recovery_summary: Dict[str, Any] = {
            "scanned": 0,
            "loaded": 0,
            "auto_resumed": 0,
            "load_only": 0,
            "paused": 0,
            "skipped": 0,
            "failed": 0,
            "items": [],
        }

    def load_config(self):
        self.config = load_game_manager_config(self.base_dir)

    def get_rule(self, path: str, default: Any = None) -> Any:
        from app.services.rules import get_rule_from_config

        return get_rule_from_config(self.config, path, default)

    def get_avatars(self) -> List[str]:
        return list_avatar_files(self.base_dir)

    def create_game(
        self,
        human_seats: List[int],
        total_players: int = 12,
        num_wolves: int = 3,
        role_config: Dict[str, int] | None = None,
        god_mode_password: Optional[str] = None,
    ) -> GameEngine:
        from datetime import UTC, datetime
        import uuid

        game_id = f"game_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        engine = GameEngine(game_id, self.config, god_mode_password=god_mode_password)
        engine.seat_secrets = generate_seat_secrets(human_seats)
        engine.snapshot_repo = self.stats_manager.repo

        async def broadcast(event: str, data: Dict[str, Any], to_seat: Optional[int] = None):
            await self.broadcast_to_game(game_id, event, data, to_seat)

        engine.set_broadcast(broadcast)
        self.games[game_id] = engine
        self.connections[game_id] = {}
        return engine

    async def broadcast_to_game(self, game_id: str, event: str, data: Dict[str, Any], to_seat: Optional[int] = None):
        if game_id not in self.connections:
            return

        if to_seat is not None:
            ws = self.connections[game_id].get(to_seat)
            if not ws:
                return
            message = json.dumps({"event": event, "data": data})
            try:
                await ws.send_text(message)
            except Exception:
                pass
            return

        message = json.dumps({"event": event, "data": data})
        for ws in self.connections[game_id].values():
            try:
                await ws.send_text(message)
            except Exception:
                pass

    def get_game(self, game_id: str) -> Optional[GameEngine]:
        return self.games.get(game_id)

    def add_connection(self, game_id: str, seat: int, ws: WebSocket):
        if game_id not in self.connections:
            self.connections[game_id] = {}
        self.connections[game_id][seat] = ws

    def remove_connection(self, game_id: str, seat: int):
        if game_id in self.connections and seat in self.connections[game_id]:
            del self.connections[game_id][seat]

    def has_running_task(self, game_id: str) -> bool:
        task = self.game_tasks.get(game_id)
        return task is not None and not task.done()

    def _ensure_game_task(
        self,
        engine: GameEngine,
        *,
        label: str,
        coro_factory: Callable[[], Coroutine[Any, Any, Any]],
    ) -> bool:
        if self.has_running_task(engine.game_id):
            return False
        engine.task_failed = False
        task = spawn_engine_task(coro_factory(), engine, label=label)
        self.game_tasks[engine.game_id] = task
        task.add_done_callback(
            lambda completed, game_id=engine.game_id: self._clear_game_task(game_id, completed)
        )
        return True

    def _clear_game_task(self, game_id: str, completed: asyncio.Task) -> None:
        if self.game_tasks.get(game_id) is completed:
            self.game_tasks.pop(game_id, None)

    def start_engine(self, engine: GameEngine) -> bool:
        phase = getattr(engine.phase, "value", engine.phase)
        if phase != GamePhase.WAITING.value:
            return False
        return self._ensure_game_task(
            engine,
            label="game_start",
            coro_factory=engine.start,
        )

    def resume_engine(self, engine: GameEngine) -> bool:
        engine.resume()
        phase = getattr(engine.phase, "value", engine.phase)
        if phase in {GamePhase.WAITING.value, GamePhase.ENDED.value}:
            return False
        return self._ensure_game_task(
            engine,
            label="game_resume",
            coro_factory=lambda: self._resume_recovered_game(engine),
        )

    async def stop_engine_task(self, game_id: str) -> bool:
        task = self.game_tasks.get(game_id)
        if task is None:
            return False
        if task.done():
            self.game_tasks.pop(game_id, None)
            return False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if self.game_tasks.get(game_id) is task:
            self.game_tasks.pop(game_id, None)
        return True

    async def shutdown(self) -> None:
        tasks = [task for task in self.game_tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.game_tasks.clear()

    async def recover_active_games(self, broadcast: Optional[Callable] = None) -> Dict[str, Any]:
        items = list(self.stats_manager.repo.load_active_snapshots())
        summary: Dict[str, Any] = {
            "scanned": len(items),
            "loaded": 0,
            "auto_resumed": 0,
            "load_only": 0,
            "paused": 0,
            "skipped": 0,
            "failed": 0,
            "items": [],
        }
        auto_resumed = 0
        recovery_policy = normalize_recovery_policy(self.config.get("recovery"))
        recovery_now = datetime.now(UTC)
        for item in items:
            game_id = item["game_id"]
            snapshot = item.get("snapshot")
            phase = snapshot.get("phase") if isinstance(snapshot, dict) else None
            detail = {
                "game_id": game_id,
                "phase": phase,
                "snapshot_age_seconds": _recovery_age_seconds(item.get("at"), recovery_now),
                "decision": RecoveryAction.REJECT_INVALID.value,
                "reason": "unclassified",
                "outcome": "failed",
            }
            try:
                decision = decide_recovery_action(
                    snapshot,
                    item.get("at"),
                    recovery_policy,
                    auto_resumed_count=auto_resumed,
                    now=recovery_now,
                )
                detail["decision"] = decision.action.value
                detail["reason"] = decision.reason
                if decision.action == RecoveryAction.SKIP_ENDED:
                    detail["outcome"] = "skipped"
                    summary["skipped"] += 1
                    summary["items"].append(detail)
                    continue
                if decision.action == RecoveryAction.REJECT_INVALID:
                    raise ValueError(decision.reason)

                engine = GameEngine.from_snapshot(
                    snapshot,
                    self.config,
                    broadcast=broadcast,
                )
                engine.snapshot_repo = self.stats_manager.repo
                if broadcast is None:
                    async def recovered_broadcast(event: str, data: Dict[str, Any], to_seat: Optional[int] = None, *, gid=engine.game_id):
                        await self.broadcast_to_game(gid, event, data, to_seat)

                    engine.set_broadcast(recovered_broadcast)
                self.games[engine.game_id] = engine
                self.connections.setdefault(engine.game_id, {})
                if decision.action == RecoveryAction.PAUSED_STALE:
                    engine.paused = True
                    summary["paused"] += 1
                if decision.action == RecoveryAction.AUTO_RESUME:
                    self._ensure_game_task(
                        engine,
                        label="game_recover",
                        coro_factory=lambda recovered_engine=engine: self._resume_recovered_game(recovered_engine),
                    )
                if decision.action == RecoveryAction.AUTO_RESUME:
                    auto_resumed += 1
                    summary["auto_resumed"] += 1
                if decision.action == RecoveryAction.LOAD_ONLY:
                    summary["load_only"] += 1
                summary["loaded"] += 1
                detail["outcome"] = "loaded"
            except Exception as exc:
                self.stats_manager.repo.mark_recovery_failed(game_id, str(exc))
                summary["failed"] += 1
                detail["outcome"] = "failed"
                if detail["reason"] == "unclassified":
                    detail["reason"] = f"load_failed:{type(exc).__name__}"
            summary["items"].append(detail)
        self.last_recovery_summary = summary
        return summary

    async def _resume_recovered_game(self, engine: GameEngine) -> None:
        while engine.phase != GamePhase.ENDED:
            await wait_if_paused(engine)
            if engine.phase == GamePhase.ENDED:
                return
            if engine.phase == GamePhase.DAY:
                await engine.run_day()
                winner = engine.check_winner()
                if winner:
                    await engine.end_game(winner)
                    return
            else:
                if await run_game_round(engine):
                    return
