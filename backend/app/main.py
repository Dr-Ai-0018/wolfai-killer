"""
FastAPI 应用入口。
"""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.runtime import init_runtime
from app.routers.admin import router as admin_router
from app.routers.game import router as game_router
from app.routers.meta import router as meta_router
from app.routers.stats import router as stats_router
from app.routers.ws import router as ws_router
from app.services.game_manager import GameManager


load_dotenv()
BACKEND_DIR = os.path.dirname(os.path.dirname(__file__))
game_manager = GameManager(BACKEND_DIR)
init_runtime(game_manager)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("正在启动月夜狼人杀服务...")
    game_manager.load_config()
    print("配置已加载")
    recovered = await game_manager.recover_active_games()
    print(f"恢复了 {recovered} 个对局")
    print("月夜狼人杀服务已启动")
    yield
    print("月夜狼人杀服务正在关闭...")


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

app.include_router(admin_router)
app.include_router(game_router)
app.include_router(stats_router)
app.include_router(ws_router)
app.include_router(meta_router)
