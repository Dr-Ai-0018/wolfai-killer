"""
夜晚结算辅助逻辑。
"""

from typing import Any, Dict, List, Optional

from app.domain.catalog import Role
from app.domain.elimination import SettlementEvent


def should_apply_wolf_kill(target: Optional[int], healed: bool, guarded: Optional[int]) -> bool:
    """判断狼刀是否应当进入实际淘汰结算。"""
    return bool(target) and not healed and guarded != target


def append_unique_deaths(deaths: List[int], eliminated: List[int]) -> None:
    """将淘汰链中的座位追加到夜晚死亡列表，避免重复。"""
    for seat in eliminated:
        if seat not in deaths:
            deaths.append(seat)


def build_night_settlement_events(engine: Any) -> List[SettlementEvent]:
    """集中应用守卫/解药对狼刀的抵消，并构建当夜全部死亡事件。"""

    events: List[SettlementEvent] = []
    if should_apply_wolf_kill(engine.night_kill_target, engine.night_healed, engine.night_guarded):
        events.append(
            SettlementEvent(
                target=engine.night_kill_target,
                reason="wolf_kill",
                source_role=Role.WOLF.value,
                context={
                    "healed": bool(engine.night_healed),
                    "guarded": engine.night_guarded,
                },
            )
        )

    if engine.night_poisoned:
        witch = engine.get_player_by_role_any(Role.WITCH)
        events.append(
            SettlementEvent(
                target=engine.night_poisoned,
                reason="poison",
                source_seat=witch.seat if witch else None,
                source_role=Role.WITCH.value,
                context={"night": engine.night_count},
            )
        )
    return events


def build_night_announcement(day_count: int, deaths: List[int]) -> Dict[str, Any]:
    """构建天亮公告日志载荷。"""
    ordered_deaths = sorted(deaths)
    if ordered_deaths:
        death_str = "、".join(str(seat) for seat in ordered_deaths)
        return {
            "type": "death",
            "content": f"第{day_count}天：天亮了，昨晚{death_str}号死亡",
            "meta": {"deaths": ordered_deaths},
        }
    return {
        "type": "phase",
        "content": f"第{day_count}天：天亮了，昨晚是平安夜",
        "meta": None,
    }
