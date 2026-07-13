import pathlib
import sys
import unittest

from fastapi.staticfiles import StaticFiles


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import app
from app.storage.paths import get_default_data_dir


class PortraitStaticTests(unittest.TestCase):
    def test_portrait_candidates_are_mounted_from_runtime_data_dir(self):
        route = next(route for route in app.routes if getattr(route, "path", None) == "/portraits")

        self.assertIsInstance(route.app, StaticFiles)
        self.assertEqual(
            pathlib.Path(route.app.directory).resolve(),
            (pathlib.Path(get_default_data_dir()) / "portraits").resolve(),
        )


if __name__ == "__main__":
    unittest.main()
