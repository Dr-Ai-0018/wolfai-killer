"""
对局主循环流程辅助。
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from app.services.visible_state import build_private_player_view


def build_public_role_setup_text(engine: Any) -> str:
    """Build a public table composition summary without revealing seats."""
    counts = Counter(player.role.value for player in engine.players.values())
    parts = [f"{role}x{count}" for role, count in sorted(counts.items())]
    return "本局公开板子：" + "，".join(parts)


async def emit_initial_roles(engine: Any) -> None:
    engine.add_log("system", build_public_role_setup_text(engine))
    await engine.emit_state()
    for seat in engine.players:
        await engine.emit("your_role", build_private_player_view(engine, seat), to_seat=seat)


async def wait_if_paused(engine: Any) -> None:
    while engine.paused:
        await asyncio.sleep(1)


async def run_game_round(engine: Any) -> bool:
    await wait_if_paused(engine)
    await engine.run_night()

    winner = engine.check_winner()
    if winner:
        await engine.end_game(winner)
        return True

    await wait_if_paused(engine)
    await engine.run_day()

    winner = engine.check_winner()
    if winner:
        await engine.end_game(winner)
        return True

    return False
