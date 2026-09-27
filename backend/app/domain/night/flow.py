"""
夜晚阶段流程编排辅助。
"""

from __future__ import annotations

from typing import Any

from app.domain.cancellation import resumable_sleep, wait_if_paused_or_ended
from app.domain.catalog import Role, WOLF_ROLES


def has_role_in_setup(engine: Any, role: Role) -> bool:
    """Whether this role was part of the original table setup, alive or dead."""
    return any(player.role == role for player in getattr(engine, "players", {}).values())


def has_any_role_in_setup(engine: Any, roles: set[Role]) -> bool:
    """Whether any role from a role group was part of the original table setup."""
    return any(player.role in roles for player in getattr(engine, "players", {}).values())

async def prepare_night_phase(engine: Any) -> None:
    await wait_if_paused_or_ended(engine)
    engine.night_count += 1
    engine.phase = engine.phase.NIGHT if hasattr(engine.phase, "NIGHT") else engine.phase
    engine.night_kill_target = None
    engine.night_healed = False
    engine.night_poisoned = None
    engine.night_guarded = None
    engine.add_log("phase", f"第{engine.night_count}夜：天黑请闭眼")
    await engine.emit_state()
    await resumable_sleep(engine, 1.5)


async def run_night_role_sequence(engine: Any) -> None:
    await wait_if_paused_or_ended(engine)
    if engine.night_count == 1 and not engine.cupid_paired and has_role_in_setup(engine, Role.CUPID):
        await engine.announce_role_action("丘比特", "丘比特请睁眼，请选择两名玩家成为情侣")
        await engine.cupid_action()
        await engine.announce_role_action("丘比特", "丘比特请闭眼", 1.5)
        if engine.cupid_paired:
            await engine.announce_role_action("情侣", "情侣请睁眼，确认彼此")
            await engine.announce_role_action("情侣", "情侣请闭眼", 1.5)

    if engine.night_count == 1 and has_role_in_setup(engine, Role.WILD_CHILD):
        await engine.announce_role_action("野孩子", "野孩子请睁眼，请选择一名玩家作为你的榜样")
        await engine.wild_child_action()
        await engine.announce_role_action("野孩子", "野孩子请闭眼", 1.5)

    if not engine.powers_disabled and has_role_in_setup(engine, Role.GUARD):
        await engine.announce_role_action("守卫", "守卫请睁眼，请选择你要守护的人")
        await engine.guard_action_with_phantom()
        await engine.announce_role_action("守卫", "守卫请闭眼", 1.5)

    if has_any_role_in_setup(engine, WOLF_ROLES):
        await engine.announce_role_action("狼人", "狼人请睁眼，请讨论并选择你们的猎杀目标")
        await engine.wolf_action()
        await engine.announce_role_action("狼人", "狼人请闭眼", 1.5)

    if has_role_in_setup(engine, Role.BEAUTY):
        await engine.announce_role_action("狼美人", "狼美人请睁眼，请选择今晚要魅惑的玩家")
        await engine.beauty_action()
        await engine.announce_role_action("狼美人", "狼美人请闭眼", 1.5)

    if not engine.powers_disabled and has_role_in_setup(engine, Role.FOX):
        await engine.announce_role_action("狐狸", "狐狸请睁眼，请选择一名玩家进行邻座嗅探")
        await engine.fox_action_with_phantom()
        await engine.announce_role_action("狐狸", "狐狸请闭眼", 1.5)

    if not engine.powers_disabled and has_role_in_setup(engine, Role.SEER):
        await engine.announce_role_action("预言家", "预言家请睁眼，请选择你要查验的人")
        await engine.seer_action_with_phantom()
        await engine.announce_role_action("预言家", "预言家请闭眼", 1.5)

    if not engine.powers_disabled and has_role_in_setup(engine, Role.WITCH):
        await engine.announce_role_action("女巫", "女巫请睁眼")
        await engine.witch_action_with_phantom()
        await engine.announce_role_action("女巫", "女巫请闭眼", 1.5)

    await engine.clear_role_announcement()


async def execute_night_phase(engine: Any) -> None:
    await wait_if_paused_or_ended(engine)
    await prepare_night_phase(engine)
    await run_night_role_sequence(engine)
    await wait_if_paused_or_ended(engine)
    await engine.resolve_night()
