"""
app.py 请求模型与角色配置校验辅助。
"""

from typing import Any, Dict, List, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class GodModeConfig(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    enabled: bool = False
    password: str = ""


class CreateGameRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    preset_id: Optional[str] = None
    human_seats: List[int] = []
    total_players: int = 12
    num_wolves: int = 3
    role_config: Optional[Dict[str, int]] = None
    random_models: bool = True
    seat_model_map: Optional[Dict[int, str]] = None
    god_mode: Optional[GodModeConfig] = None


class ActionRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    actor_seat: Optional[int] = None
    action_type: str
    data: Dict[str, Any] = {}
    phase_id: Optional[str] = None


class GodModeVerifyRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    password: str


class TakeoverRequest(BaseModel):
    target_seat: int
    password: str = ""
    my_dead_seat: Optional[int] = None


class ReleaseRequest(BaseModel):
    seat: int


class AdminConfigUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    api_url: Optional[str] = None
    api_key: Optional[str] = None
    models: Optional[List[str]] = None
    model_ids: Optional[List[str]] = None


class FetchModelsRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    api_url: str
    api_key: str


class GatewayPrimaryUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    if_updated_at: Optional[str] = None


class GatewayFallbackUpsert(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: Optional[str] = None
    label: str
    base_url: str
    api_key: Optional[str] = None
    priority: int = 100
    active: bool = True
    if_updated_at: Optional[str] = None


class GatewayDiscoveryRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    if_updated_at: Optional[str] = None


class GatewayEndpointModelsUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    model_ids: List[str] = Field(default_factory=list)
    publish_new: bool = True
    if_updated_at: Optional[str] = None


class GatewayModelCatalogUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    models: List[Dict[str, Any]] = Field(default_factory=list)
    if_updated_at: Optional[str] = None


class GatewayModelChannelsUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    channels: List[Dict[str, Any]] = Field(default_factory=list)
    if_updated_at: Optional[str] = None


class RoleUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    if_updated_at: Optional[str] = None


class RoleCreateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    code: str
    name: str
    camp: str = "好人阵营"
    description: str = ""
    abilities: List[str] = []
    win_condition: str = ""
    icon: str = ""
    active: bool = True
    show_on_home: bool = True
    is_wolf_camp: bool = False
    night_action: str = "none"
    prompt_template: str = ""
    if_updated_at: Optional[str] = None


class RolePromptUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    prompt_template: str = ""
    if_updated_at: Optional[str] = None


class PortraitSelectRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    use_tag: str


class PortraitDeleteRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    confirm_selected: bool = False


class PortraitGenerateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    style_variant: str
    size: Optional[str] = None
    quality: Optional[str] = None
    subject_override: Optional[str] = None
    target_use_tag: Optional[str] = None


class TemperUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    if_updated_at: Optional[str] = None


class TemperCreateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    code: str
    name: str
    description: str = ""
    traits: List[str] = []
    speech_style: str = ""
    active: bool = True
    weight: int = 100
    if_updated_at: Optional[str] = None


class TemperPreviewRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    role_code: str
    scene: str = "白天发言"


class TacticUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    if_updated_at: Optional[str] = None


class TacticCreateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    id: str
    phase: str
    role_code: str = ""
    active: bool = True
    system_template: str = ""
    user_template: str = ""
    llm_params: Dict[str, Any] = {}
    if_updated_at: Optional[str] = None


class TacticPreviewRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    mock_context: Dict[str, Any] = {}
    model: Optional[str] = None


class RulesUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")
    if_updated_at: Optional[str] = None


class PresetCreateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    id: str
    name: str
    description: str = ""
    total_players: int
    num_wolves: int
    role_config: Dict[str, int]
    builtin: bool = False


class PresetUpdateRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), extra="allow")


class ArchiveTagRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    tags: List[str] = []
    if_updated_at: Optional[str] = None


class ArchiveDeleteRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    if_updated_at: Optional[str] = None


class ArchiveCleanupRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    older_than_days: Optional[int] = None
    keep_last_n: Optional[int] = None
    dry_run: bool = True
    if_updated_at: Optional[str] = None


class RecoveryMutationRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    reason: Optional[str] = None


class RecoveryBatchRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    action: Literal["pause", "resume", "abandon"]
    game_ids: List[str]
    reason: Optional[str] = None
    dry_run: bool = True
    preview_token: Optional[str] = None


class AdminLoginRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    password: str


def validate_role_balance(total_players: int, role_config: Optional[Dict[str, int]], num_wolves: int) -> None:
    """校验角色总数与狼人阵营数量是否合理。"""
    from app.domain.catalog import ROLE_CODE_MAP, WOLF_ROLES

    wolf_role_codes = {code for code, role in ROLE_CODE_MAP.items() if role in WOLF_ROLES}
    configured_wolves = num_wolves

    if role_config:
        configured_wolves = sum(int(role_config.get(code, 0) or 0) for code in wolf_role_codes)
        total_roles = sum(int(count or 0) for count in role_config.values())
        if total_roles != total_players:
            raise HTTPException(status_code=400, detail="角色数量必须与总人数一致")

    if configured_wolves < 1:
        raise HTTPException(status_code=400, detail="至少需要 1 个狼人阵营角色")

    max_wolves = max(1, total_players // 3)
    if configured_wolves > max_wolves:
        raise HTTPException(
            status_code=400,
            detail=f"当前 {total_players} 人局最多允许 {max_wolves} 个狼人阵营角色，避免出现人数过快持平的失衡配置",
        )
