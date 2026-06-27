"""app_requests.py 的兼容 shim；正式实现已迁至 app.schemas.requests。新代码请直接 import 新路径。"""

from app.schemas.requests import (
    GodModeConfig,
    CreateGameRequest,
    ActionRequest,
    GodModeVerifyRequest,
    AdminConfigUpdate,
    FetchModelsRequest,
    AdminLoginRequest,
    validate_role_balance,
)
