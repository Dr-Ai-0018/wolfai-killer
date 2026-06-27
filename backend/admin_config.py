"""admin_config.py 的兼容 shim；正式实现已迁至 app.services.admin_config。新代码请直接 import 新路径。"""

from app.services.admin_config import (
    normalize_openai_v1_base_url,
    update_admin_config_state,
    extract_model_ids_from_payload,
    fetch_remote_model_ids,
)
