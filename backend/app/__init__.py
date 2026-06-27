"""
后端应用包。

正式入口在 [app.main](app/main.py)。生产用 `uvicorn app.main:app` 启动；
backend/app.py 现在只是个兼容 shim，保留是为了 `python backend/app.py` 本地启动还能用。

子包职责（Phase 1A 落地后的最终结构）：
- core/     —— 全局配置、JWT 认证、运行期依赖注入
- routers/  —— FastAPI APIRouter 集合（admin / game / stats / ws / meta）
- services/ —— 跨域共享的客户端 / 适配器（如 llm_client）
- storage/  —— SQLModel 表 + Repository
- models/   —— Pydantic 请求/响应 schema（域 dataclass 唯一来源是 game_catalog.py / game_engine.py，不在这里）

剩下的 game_*.py / app_*.py / admin_*.py 仍在 backend/ 根目录，
按 [docs/backend-migration-map.md] 批次 4 计划逐步搬入 app/domain/ 与 app/services/。
"""
