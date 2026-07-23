"""
FastAPI 应用入口。
"""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# 必须在导入任何业务模块之前加载 .env：
# app.services.stats_facade 等模块在 import 时就会通过 paths.get_default_data_dir()
# 读取 WEREWOLF_DATA_DIR，晚于此处的 load_dotenv() 会让 .env 配置形同虚设。
load_dotenv()

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.core.runtime import init_runtime  # noqa: E402
from app.routers.admin import router as admin_router  # noqa: E402
from app.routers.game import router as game_router  # noqa: E402
from app.routers.meta import router as meta_router  # noqa: E402
from app.routers.stats import router as stats_router  # noqa: E402
from app.routers.ws import router as ws_router  # noqa: E402
from app.services.game_manager import GameManager, format_recovery_summary_lines  # noqa: E402
from app.storage.paths import get_default_data_dir  # noqa: E402


BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
game_manager = GameManager(BACKEND_DIR)
init_runtime(game_manager)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("正在启动月夜狼人杀服务...")
    game_manager.load_config()
    print("配置已加载")
    recovery_summary = await game_manager.recover_active_games()
    for line in format_recovery_summary_lines(recovery_summary):
        print(line)
    print("月夜狼人杀服务已启动")
    try:
        yield
    finally:
        print("月夜狼人杀服务正在关闭...")
        await game_manager.shutdown()


app = FastAPI(
    title="月夜狼人杀接口",
    version="2.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

emojis_path = os.path.join(BACKEND_DIR, "Emojis")
if os.path.exists(emojis_path):
    app.mount("/emojis", StaticFiles(directory=emojis_path), name="emojis")

portraits_path = os.path.join(get_default_data_dir(), "portraits")
os.makedirs(portraits_path, exist_ok=True)
app.mount("/portraits", StaticFiles(directory=portraits_path), name="portraits")

app.include_router(admin_router)
app.include_router(game_router)
app.include_router(stats_router)
app.include_router(ws_router)
app.include_router(meta_router)
