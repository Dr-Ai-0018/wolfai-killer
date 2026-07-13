"""真人座位私密视角的凭据签发与校验。"""

from __future__ import annotations

import secrets
from typing import Any, Dict, Iterable

from fastapi import HTTPException


_SEAT_SECRET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_SEAT_SECRET_LENGTH = 6


def mint_seat_secret(existing_secrets: Iterable[str] = ()) -> str:
    """签发一个不与本局现有凭据冲突的座位 secret。"""
    used = {str(value) for value in existing_secrets if value}
    while True:
        value = "".join(secrets.choice(_SEAT_SECRET_ALPHABET) for _ in range(_SEAT_SECRET_LENGTH))
        if value not in used:
            return value


def generate_seat_secrets(human_seats: Iterable[int]) -> Dict[int, str]:
    """为本局每个真人座位签发互不相同的短凭据。"""
    result: Dict[int, str] = {}
    for seat in sorted({int(value) for value in human_seats}):
        result[seat] = mint_seat_secret(result.values())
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
