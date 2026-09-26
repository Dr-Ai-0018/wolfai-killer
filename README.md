# 月夜狼人杀

基于 `FastAPI + Vue 3 + WebSocket` 的 AI 狼人杀，支持真人混玩、多角色扩展、SQLite 持久化、上帝模式与崩溃恢复。

## 功能概览

- 12+ 玩家局，20 种角色（含狼王 / 白狼王 / 狼美人 / 丘比特 / 狐狸 / 长老 / 受祝福者 / 被诅咒者 / 野孩子 / 共济会 / 圣徒 / 替罪羊 / 白痴 / 天使等扩展角色）
- 全部 AI 决策（夜间技能、白天发言、投票、扩展角色的开枪/魅惑/自爆等）通过 LLM 推理，失败时显式记 `llm_failure` 日志而**不静默 random 兜底**
- WebSocket 实时推送对局状态；前端按座位订阅，支持多真人各自一个浏览器选座
- 上帝模式查看全局信息（密码走 `X-God-Password` header，不再走 query）
- 真人座位使用独立 `seat_secret` 保护 HTTP 私密视图与 WebSocket；死亡真人可秘密接管存活 AI，松手后由 AI 无缝接回
- 对局统计 + 历史归档（SQLite 主库 + 原始 JSON 备份）
- 后端崩溃后自动从最近相位边界快照恢复在进行中的对局（Phase 1B 子项）
- 管理员后台：JWT 登录、API 网关/模型池、角色与人格目录、Prompt/规则/预设、立绘图库与异步生图接口

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | FastAPI（单 worker） |
| 前端 | Vue 3 + Vite |
| 实时 | WebSocket（同进程内存广播） |
| 持久化 | SQLite + SQLModel（Repository 抽象，PG schema 兼容） |
| LLM | 兼容 OpenAI Responses API 的流式接口（`/v1/responses`） |
| 鉴权 | JWT（管理员后台） |
| 测试 | unittest / pytest，2026-09-23 基线 496 passed + 16 subtests；前端以生产构建为基础门禁 |

## 项目结构

```text
AI Wolves Killer/
├── backend/
│   ├── app.py                       # 7 行入口 shim（保留 `python app.py` 启动路径）
│   ├── app/
│   │   ├── main.py                  # FastAPI 工厂：实例化 / 中间件 / lifespan / include_router
│   │   ├── core/
│   │   │   ├── auth.py              # JWT 工具
│   │   │   ├── config.py            # 全局 settings
│   │   │   └── runtime.py           # GameManager 单例 + DI 提供者
│   │   ├── routers/
│   │   │   ├── admin.py             # /api/admin/*  （JWT 鉴权）
│   │   │   ├── game.py              # /api/game/*   （含 god-mode 子路由）
│   │   │   ├── stats.py             # /api/stats/*
│   │   │   ├── ws.py                # /ws/{game_id}/{seat}
│   │   │   └── meta.py              # / 与 /api/config/*
│   │   ├── services/
│   │   │   ├── llm_client.py        # 抽出的 LLM 客户端 + 3 次指数退避
│   │   │   ├── game_manager.py      # GameEngine 字典管理 + 崩溃恢复
│   │   │   ├── game_creation.py     # 创建对局
│   │   │   ├── game_control.py      # 启动/暂停/恢复/动作提交
│   │   │   ├── game_read.py         # 状态/玩家/日志只读视图
│   │   │   ├── god_mode.py          # 上帝视角访问校验
│   │   │   ├── stats_facade.py      # GameStatsManager（薄门面委托 Repository）
│   │   │   ├── ws_messages.py       # WebSocket 入站消息分发 + schema 校验
│   │   │   ├── lookups.py / control.py / admin_config.py
│   │   ├── domain/
│   │   │   ├── engine/              # GameEngine 拆分为 mixin
│   │   │   │   ├── state.py         # Player + GameEngineBase（字段定义）
│   │   │   │   ├── runtime.py       # _WsGatewayMixin + _LoggingMixin
│   │   │   │   ├── queries.py       # 只读查询 mixin
│   │   │   │   ├── llm.py           # LLM 调用 + 12 个 generate_ai_* mixin
│   │   │   │   ├── actions.py       # eliminate_player + 各角色开枪/魅惑等
│   │   │   │   ├── orchestration.py # setup / run_day / run_night / end_game
│   │   │   │   └── snapshot.py      # 相位边界快照 + from_snapshot 恢复
│   │   │   ├── catalog.py           # 角色 / 阵营 / 人格枚举
│   │   │   ├── night/               # 夜间相位 (flow / roles / ai / actions / resolution)
│   │   │   ├── day.py / day_ai.py / vote.py / vote_flow.py / resolution.py / elimination.py
│   │   │   ├── presets.py / phantom.py / special_roles.py / first_night.py
│   │   │   └── ai_context.py
│   │   ├── schemas/
│   │   │   └── requests.py          # Pydantic 请求/响应模型
│   │   └── storage/
│   │       ├── db.py                # SQLAlchemy engine + WAL
│   │       ├── models.py            # users / games / game_players / game_logs 表
│   │       ├── repository.py        # SqliteGameRepository（PG 可平替）
│   │       └── paths.py             # 路径解析（runtime data dir）
│   ├── data/                        # 角色 / 人格 / 预设静态目录 + 运行期 SQLite (gitignored)
│   ├── Emojis/                      # 头像素材
│   ├── scripts/                     # 一次性脚本（migrate_json_to_sqlite / validate_*）
│   ├── tests/                       # pytest 测试集
│   ├── config.yaml                  # 模型池 + 超时配置
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/                     # axios 客户端 + WebSocket 包装
│   │   ├── views/                   # Home / GameSetup / GamePlay / History / Admin
│   │   ├── components/              # 通用交互 + IdentityNotes / DeathTakeoverModal
│   │   ├── router/                  # vue-router 配置（含 /game/:gameId/:seat?）
│   │   ├── timezone.js              # 时区 picker（localStorage 持久化）
│   │   └── game*.js / admin*.js     # 业务 helper
│   ├── .env.example
│   ├── package.json
│   └── vite.config.js
└── docs/                            # 设计与路线图（gitignored，本地维护）
```

> 根目录之前散在 `backend/` 下的 35+ 个 `game_*.py` / `app_*.py` / `admin_*.py` 已在 Phase 1A 全数迁入 `backend/app/`。
> 现在 `backend/*.py` 只剩 `app.py` 一个入口 shim。

## 快速启动

### 1. 后端依赖

```bash
cd backend
# 用户的常驻 venv：
& "E:/project/full/Scripts/pip.exe" install -r requirements.txt
```

### 2. 后端环境变量

```bash
cp .env.example .env
```

最少必填：

```env
WEREWOLF_API_KEY=sk-...                      # LLM API key
WEREWOLF_API_BASE_URL=https://api.killerbest.com/v1
WEREWOLF_ADMIN_PASSWORD=set-a-strong-one     # 管理员后台密码
WEREWOLF_JWT_SECRET=                         # 留空会自动生成并写回 .env
# WEREWOLF_DATA_DIR=./data                   # 运行期数据目录，默认 backend/data/
```

### 3. 启动后端

在仓库根目录执行（推荐入口）：

```bash
& "E:/project/full/Scripts/python.exe" -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8101
```

**必须带 `--app-dir backend`**：在仓库根目录省略它时，Python 会解析到其它同名 `app` 包，服务照样能起来但 `/api/admin/*` 全部 404。当前必须保持单 worker。

备用方式（仅本地起步）：直接运行入口 shim，它导入同一个 `app.main:app`，并以相同的 host / port 启动单 worker。

```bash
& "E:/project/full/Scripts/python.exe" backend/app.py
```

默认地址：
- HTTP / WebSocket: `http://localhost:8101` / `ws://localhost:8101`
（用 8101 避开常见 8000 占用，与前端 `VITE_API_BASE` 一致）

### 4. 前端

```bash
cd frontend
pnpm install   # 或 npm install
pnpm dev       # 默认 http://localhost:3000
```

部署时通过 `.env` 覆盖 API 地址：

```env
VITE_API_BASE=https://api.example.com
# VITE_WS_BASE=                       # 不填会自动从 VITE_API_BASE 把 http→ws
```

## 测试

在仓库根目录执行：

```bash
& "E:/project/full/Scripts/python.exe" -B -m pytest backend/tests -p no:cacheprovider --tb=short -q
```

2026-09-23 基线为 496 passed + 16 subtests（含 LLM 客户端、SQLite Repository、座位/上帝模式鉴权、扩展角色、秘密接管、WebSocket schema、崩溃恢复和立绘任务）。

前端当前没有提交 Playwright 用例，基础门禁是生产构建：
```bash
cd frontend
pnpm build
```

## 管理员后台

- 登录：`POST /api/admin/login` → JWT
- 配置：API base / api_key / models 池
- 远程拉模型：`POST /api/admin/fetch-models`
- 鉴权：`Authorization: Bearer <token>` header（24h 有效，可 refresh）

上帝模式（per game）：
- 创建对局时传 `god_mode.password`
- 调 `/api/game/{id}/god-mode/{verify,logs,players}` 时 `X-God-Password: <password>` header

## 项目约定

- **AI 决策必须走 `call_llm`**，不准用 `random.choice` 当主路径。LLM 完全失败时允许 random 降级，但**每次降级前都会写一条 `llm_failure` 日志**——复盘时能一眼分辨"模型推理"还是"random 兜底"。
- **所有 datetime 用 UTC**：后端 `datetime.now(UTC)`，ISO 序列化带 `Z` 后缀。前端有时区 picker，按用户偏好渲染。
- **新代码进 `app/`**，不再往 `backend/` 根目录加 helper。新增路由进 `app/routers/`，新增服务进 `app/services/`，新增域逻辑进 `app/domain/`。
- **WebSocket 入站消息有 schema 校验**：malformed payload 返回 error 事件，不抛异常打断连接。

## 数据与运行期产物

- 主库：`backend/data/werewolf.db`（SQLite，gitignored）
- 原始对局归档：`backend/data/games/*.json`（每局一份，gitignored）
- 报告：`backend/data/reports/`（gitignored）
- 旧的 `game_history.json` / `game_stats.json` 已停用；老数据可用 `scripts/migrate_json_to_sqlite.py` 一次性灌入新库

## 安全说明

- `.env` / `.env.local` / `*.db` / 所有 SQLite 副产物全部 gitignored
- API Key、admin password、JWT secret 一律走环境变量
- 上传公开仓库前再确认 `git status --ignored` 没有泄漏

## 备注

- `docs/` 本地路线图 / 迁移图 / UI audit 等不进 git
- Phase 1A 后端目录重组、Phase 1B SQLite/快照/LLMClient、规则外化、角色目录 v3、座位密钥与秘密接管均已完成
- 当前仍是单进程状态模型；多 worker、Redis 广播、WS 增量补偿、普通玩家账号体系和前端 feature 重组尚未完成
- 当前进度以本地 `docs/`（不进 git）中的当前主线与状态文档为准；旧日期 brief 只保留历史背景，不再作为实时状态源
