import importlib
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class AppSkeletonTests(unittest.TestCase):
    def test_backend_app_package_points_to_main_entry(self):
        package = importlib.import_module("app")
        self.assertIn("app.main", package.__doc__ or "")
        self.assertIn("uvicorn app.main:app", package.__doc__ or "")

    def test_router_package_does_not_autoload_routers(self):
        # 约定：app.routers 包本身不 re-export router 对象，避免导入即拉起全部子模块。
        # 装载 router 是 app.main 的职责。
        routers = importlib.import_module("app.routers")

        for name in ("admin_router", "game_router", "stats_router", "ws_router", "meta_router"):
            self.assertFalse(
                hasattr(routers, name),
                f"app.routers 不应该在 __init__ 里 re-export {name}，请在 app.main 里 include_router",
            )

    def test_routers_can_be_imported_individually(self):
        # 反面：每个 router 子模块本身必须能单独 import 出 router。
        for module_name in ("admin", "game", "stats", "ws", "meta"):
            module = importlib.import_module(f"app.routers.{module_name}")
            self.assertTrue(
                hasattr(module, "router"),
                f"app.routers.{module_name} 必须暴露名为 router 的 APIRouter 实例",
            )
