"""验证 spawn_engine_task 异常路径：写 task_failure 私密日志 + 广播 task_error。"""

import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.task_runner import spawn_engine_task
from app.domain.log_audience import normalize_log_audience


class DummyEngine:
    def __init__(self):
        self.logs = []
        self.emitted = []
        self.snapshot_saves = 0

    async def _maybe_snapshot(self):
        self.snapshot_saves += 1

    def add_log(self, log_type, content, is_public=True, meta=None, seat=None, audience=None):
        scopes = normalize_log_audience(audience, is_public=is_public)
        self.logs.append(
            {
                "type": log_type,
                "content": content,
                "is_public": any(scope["type"] == "public" for scope in scopes),
                "audience": scopes,
                "meta": meta or {},
            }
        )

    async def emit(self, event, data, to_seat=None):
        self.emitted.append({"event": event, "data": data})

    @property
    def broadcast(self):
        return self.emit


class TaskRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_exception_writes_log_and_broadcasts(self):
        engine = DummyEngine()

        async def boom():
            raise RuntimeError("simulated engine failure")

        task = spawn_engine_task(boom(), engine, label="unit_test")
        try:
            await task
        except RuntimeError:
            pass
        # 给 done callback 派发出的 _emit_error 一个 tick 跑
        await asyncio.sleep(0)

        failures = [log for log in engine.logs if log["type"] == "task_failure"]
        self.assertEqual(len(failures), 1)
        self.assertFalse(failures[0]["is_public"])
        self.assertEqual(failures[0]["audience"], [{"type": "god"}])
        self.assertEqual(failures[0]["meta"]["label"], "unit_test")
        self.assertEqual(failures[0]["meta"]["error_type"], "RuntimeError")

        errors = [evt for evt in engine.emitted if evt["event"] == "task_error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["data"]["label"], "unit_test")
        self.assertEqual(errors[0]["data"]["error_type"], "RuntimeError")
        self.assertTrue(engine.task_failed)
        self.assertEqual(engine.snapshot_saves, 1)
        self.assertIsNone(engine.current_action_role)
        self.assertNotIn("simulated engine failure", errors[0]["data"]["message"])

    async def test_success_path_no_log_no_broadcast(self):
        engine = DummyEngine()

        async def ok():
            return 42

        task = spawn_engine_task(ok(), engine, label="happy")
        await task
        await asyncio.sleep(0)

        self.assertEqual([log for log in engine.logs if log["type"] == "task_failure"], [])
        self.assertEqual([evt for evt in engine.emitted if evt["event"] == "task_error"], [])


if __name__ == "__main__":
    unittest.main()
