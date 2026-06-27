"""game_storage.py 的兼容 shim；正式实现已迁至 app.storage.paths。新代码请直接 import 新路径。"""

from app.storage.paths import (
    BASE_DIR,
    resolve_runtime_data_dir,
    get_default_data_dir,
    GameStoragePaths,
    build_storage_paths,
    ensure_storage_dirs,
)
