"""运行时广播与日志 mixin。"""

import asyncio
from typing import Any, Callable, Dict, Optional

from app.domain.review import ROLE_CLAIM_KEYWORDS, extract_speech_meta as extract_public_speech_meta
from .state import _utc_now_iso


class _WsGatewayMixin:
    def set_broadcast(self, callback: Callable):
        """Set WebSocket broadcast callback"""
        self.broadcast = callback

    async def emit(self, event: str, data: Dict[str, Any], to_seat: Optional[int] = None):
        """Emit event via WebSocket"""
        if self.broadcast:
            await self.broadcast(event, data, to_seat)

    async def emit_state(self):
        """Broadcast full game state to all clients"""
        state = {
            "game_id": self.game_id,
            "phase": self.phase.value,
            "day_count": self.day_count,
            "night_count": self.night_count,
            "paused": self.paused,
            "winner": self.winner,
            "players": [p.to_public_dict() for p in self.players.values()],
            "alive_seats": [s for s, p in self.players.items() if p.alive],
            "logs": [log for log in self.logs if log.get("is_public", True)][-50:],
            "waiting_for_human": self.waiting_for_human,
            "human_action_type": self.human_action_type,
            "human_action_options": self.human_action_options,
            "human_action_phase_id": self.human_action_phase_id,
            # 角色行动提示
            "current_action_role": self.current_action_role,
            "current_action_message": self.current_action_message,
            "day_summary": self.build_day_summary(),
        }
        await self.emit("state", state)

    async def emit_private_role_update(self, seat: int):
        """向单个座位重推完整私密身份，供运行时秘密状态刷新。"""
        player = self.players.get(seat)
        if player:
            await self.emit("private_role_update", player.to_private_dict(self.players), to_seat=seat)


class _LoggingMixin:
    async def announce_role_action(self, role_name: str, message: str, duration: float = 2.0):
        """广播角色行动提示（例如 '预言家请睁眼'）"""
        self.current_action_role = role_name
        self.current_action_message = message
        await self.emit_state()
        await asyncio.sleep(duration)

    async def clear_role_announcement(self):
        """清除角色行动提示"""
        self.current_action_role = None
        self.current_action_message = None
        await self.emit_state()

    def add_phantom_action(self, role: str, seat: int, action_type: str, 
                           target: Optional[int], decision: Optional[str], night: int):
        """记录死亡角色的虚拟行动（仅用于冥界复盘，不影响游戏）"""
        self.phantom_actions.append({
            "night": night,
            "role": role,
            "seat": seat,
            "action_type": action_type,
            "target": target,
            "decision": decision,
            "timestamp": _utc_now_iso(),
        })

    def add_log(
        self,
        log_type: str,
        content: str,
        seat: Optional[int] = None,
        is_public: bool = True,
        meta: Optional[Dict[str, Any]] = None,
    ):
        """Add log entry"""
        self.log_sequence += 1
        entry = {
            "seq": self.log_sequence,
            "type": log_type,
            "content": content,
            "seat": seat,
            "phase": self.phase.value,
            "day": self.day_count,
            "night": self.night_count,
            "time": _utc_now_iso(),
            "is_public": is_public,
            "visibility": "public" if is_public else "private",
            "meta": meta or {},
        }
        self.logs.append(entry)
        return entry

    @staticmethod
    def extract_speech_meta(speech: str) -> Dict[str, Any]:
        return extract_public_speech_meta(speech, ROLE_CLAIM_KEYWORDS)
