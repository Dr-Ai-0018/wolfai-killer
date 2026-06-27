"""game_review.py 的兼容 shim；正式实现已迁至 app.domain.review。新代码请直接 import 新路径。"""

from app.domain.review import (
    ROLE_CLAIM_KEYWORDS,
    extract_speech_meta,
    build_public_claim_summary,
    build_day_summary,
)
