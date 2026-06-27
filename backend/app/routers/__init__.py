"""FastAPI 路由层。

子模块各自定义 `router = APIRouter(...)`，由 [app.main](../main.py) 用 include_router 装载。
本包**不在 __init__.py 里 re-export router 对象**——避免导入 `app.routers` 时把所有
子模块都拽进来；测试用 [test_app_skeleton.py](../../tests/test_app_skeleton.py) 守住这一点。
"""
