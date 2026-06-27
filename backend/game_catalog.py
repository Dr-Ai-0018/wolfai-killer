"""game_catalog.py 的兼容 shim；正式实现已迁至 app.domain.catalog。新代码请直接 import 新路径。"""

from app.domain.catalog import (
    normalize_model_ids,
    Role,
    Camp,
    Personality,
    PERSONALITIES,
    PERSONALITY_MAP,
    DEFAULT_MODEL_POOL,
    WOLF_ROLES,
    ROLE_CODE_MAP,
    get_role_camp,
    build_roles_from_config,
)
