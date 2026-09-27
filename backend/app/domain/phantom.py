"""
夜间真实行动与死亡虚拟行动辅助逻辑。
"""

import random
from typing import Any, Awaitable, Callable, Optional, Sequence, Tuple

from app.domain.cancellation import resumable_sleep


DEAD_HUMAN_DELAY_RANGE = (5.0, 30.0)


async def sleep_for_missing_role(engine: Any, delay_range: Tuple[float, float]) -> None:
    """在角色不存在时模拟等待时长。"""
    await resumable_sleep(engine, random.uniform(*delay_range))


async def sleep_for_dead_human(engine: Any, delay_range: Tuple[float, float]) -> None:
    """在人类玩家死亡时模拟等待时长。"""
    await resumable_sleep(engine, random.uniform(*delay_range))


async def run_phantom_role_action(
    engine: Any,
    role_player: Any,
    delay_range: Tuple[float, float],
    run_live_action: Callable[[], Awaitable[None]],
    run_dead_ai_phantom: Callable[[], Awaitable[None]],
) -> bool:
    """
    统一处理夜间角色的真实行动/死亡虚拟行动分支。

    返回值表示是否存在该角色。
    """
    if not role_player:
        await sleep_for_missing_role(engine, delay_range)
        return False

    if role_player.alive:
        await run_live_action()
        return True

    # 死亡后的真人转为 observer_dead，is_human 会变为 False；原始座位来源才是
    # 是否应模拟真人等待的稳定依据。旧测试桩仍可回退到 is_human。
    was_original_human = bool(
        getattr(role_player, "initial_is_human", getattr(role_player, "is_human", False))
    )
    if was_original_human:
        await sleep_for_dead_human(engine, DEAD_HUMAN_DELAY_RANGE)
        return True

    await run_dead_ai_phantom()
    return True


def pick_random_candidate(candidates: Sequence[int]) -> Optional[int]:
    """从候选列表中随机选取一个目标。"""
    return random.choice(list(candidates)) if candidates else None
