import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.ws_messages import (
    build_connected_payload,
    build_error_payload,
    build_missing_game_payload,
    handle_websocket_message,
)
from app.domain.action_pipeline import ActionSource


class DummyPhase:
    def __init__(self, value: str):
        self.value = value


class DummyPlayer:
    def __init__(self, seat: int):
        self.seat = seat

    def to_private_dict(self, players=None):
        return {"seat": self.seat, "role": "村民"}

    def to_public_dict(self):
        return {"seat": self.seat, "alive": True}


class DummyEngine:
    def __init__(self):
        self.phase = DummyPhase("waiting")
        self.day_count = 1
        self.night_count = 0
        self.players = {1: DummyPlayer(1)}
        self.logs = [{"is_public": True, "content": "hello"}]
        self.waiting_for_human = 1
        self.human_action_type = "speech"
        self.human_action_options = {"candidates": [2, 3]}
        self.human_action_phase_id = "waiting:1:0:speech:1"
        self.god_mode_password = "gm-pass"
        self.submitted = []

    def submit_human_action(self, seat, action_data, **kwargs):
        self.submitted.append((seat, action_data, kwargs))
        return True


class GameWsTests(unittest.TestCase):
    def test_build_connected_payload_and_missing_game_payload(self):
        engine = DummyEngine()
        payload = build_connected_payload(engine, 1, engine.players[1])

        self.assertEqual(payload["event"], "connected")
        self.assertEqual(payload["data"]["seat"], 1)
        self.assertEqual(payload["data"]["game_state"]["waiting_for_human"], 1)
        self.assertEqual(payload["data"]["game_state"]["human_action_phase_id"], "waiting:1:0:speech:1")
        self.assertEqual(build_missing_game_payload()["event"], "error")

    def test_handle_websocket_message_for_ping_and_action(self):
        engine = DummyEngine()

        pong = handle_websocket_message(engine, 1, {"type": "ping"})
        action = handle_websocket_message(engine, 1, {"type": "action", "data": {"content": "hi"}})
        ignored = handle_websocket_message(engine, 2, {"type": "action", "data": {"content": "skip"}})

        self.assertEqual(pong, {"event": "pong", "data": {}})
        self.assertEqual(action, {"event": "action_received", "data": {"success": True}})
        self.assertIsNone(ignored)
        self.assertEqual(engine.submitted[0][0:2], (1, {"content": "hi"}))
        self.assertEqual(engine.submitted[0][2]["source"], ActionSource.HUMAN_WS)

    # ---- schema 校验回归（#19）----

    def test_non_dict_payload_returns_error_event_not_raise(self):
        engine = DummyEngine()
        for bad in ["just a string", 42, ["list", "not", "dict"], None]:
            result = handle_websocket_message(engine, 1, bad)
            self.assertEqual(result["event"], "error", f"bad={bad!r}")
            self.assertIn("JSON 对象", result["data"]["message"])
        self.assertEqual(engine.submitted, [], "malformed 不应触发 submit")

    def test_missing_type_field_returns_error(self):
        engine = DummyEngine()
        result = handle_websocket_message(engine, 1, {"data": {"content": "hi"}})
        self.assertEqual(result["event"], "error")
        self.assertIn("type", result["data"]["message"])

    def test_non_string_type_field_returns_error(self):
        engine = DummyEngine()
        result = handle_websocket_message(engine, 1, {"type": 42})
        self.assertEqual(result["event"], "error")

    def test_unknown_type_returns_error_with_name(self):
        engine = DummyEngine()
        result = handle_websocket_message(engine, 1, {"type": "broadcast_panic"})
        self.assertEqual(result["event"], "error")
        self.assertIn("broadcast_panic", result["data"]["message"])

    def test_action_with_non_dict_data_returns_error_not_submit(self):
        engine = DummyEngine()
        result = handle_websocket_message(engine, 1, {"type": "action", "data": "not a dict"})
        self.assertEqual(result["event"], "error")
        self.assertEqual(engine.submitted, [], "校验失败不应进入 engine")

    def test_action_without_data_field_defaults_to_empty_dict(self):
        # 兼容：缺 data 字段时按空 dict 处理，submit_human_action 仍会被调用
        engine = DummyEngine()
        result = handle_websocket_message(engine, 1, {"type": "action"})
        self.assertEqual(result, {"event": "action_received", "data": {"success": True}})
        self.assertEqual(engine.submitted[0][0:2], (1, {}))

    def test_build_error_payload_shape(self):
        payload = build_error_payload("oops")
        self.assertEqual(payload, {"event": "error", "data": {"message": "oops"}})
