"""真人座位私密视角的凭据签发与校验。"""

from __future__ import annotations

import secrets
from typing import Any, Dict, Iterable

from fastapi import HTTPException


_SEAT_SECRET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_SEAT_SECRET_LENGTH = 6


def generate_seat_secrets(human_seats: Iterable[int]) -> Dict[int, str]:
    """为本局每个真人座位签发互不相同的短凭据。"""
    result: Dict[int, str] = {}
    used: set[str] = set()
    for seat in sorted({int(value) for value in human_seats}):
        while True:
            value = "".join(secrets.choice(_SEAT_SECRET_ALPHABET) for _ in range(_SEAT_SECRET_LENGTH))
            if value not in used:
                used.add(value)
                result[seat] = value
                break
    return result


def verify_player_view_access(
    engine: Any,
    seat: int,
    seat_secret: str = "",
    god_password: str = "",
) -> None:
    """只允许座位本人或持有效上帝密码者读取私密视角。"""
    if god_password and engine.god_mode_password and secrets.compare_digest(
        god_password,
        engine.god_mode_password,
    ):
        return

    expected = (getattr(engine, "seat_secrets", None) or {}).get(seat)
    if not seat_secret and not god_password:
        raise HTTPException(status_code=401, detail="缺少座位凭据")
    if expected and seat_secret and secrets.compare_digest(seat_secret, expected):
        return
    raise HTTPException(status_code=403, detail="座位凭据无效")
