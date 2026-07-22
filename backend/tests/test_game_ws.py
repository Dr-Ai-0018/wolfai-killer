import asyncio
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.ws_messages import (
    build_authentication_required_payload,
    build_connected_payload,
    build_error_payload,
    build_invalid_seat_secret_payload,
    build_missing_game_payload,
    extract_authentication_secret,
    handle_websocket_message,
)
from app.domain.action_pipeline import ActionSource
from app.domain.catalog import Camp, Role
from app.domain.human import submit_human_action_response


class DummyPhase:
    def __init__(self, value: str):
        self.value = value


class DummyPlayer:
    def __init__(self, seat: int):
        self.seat = seat
        self.alive = True
        self.is_human = True
        self.role = Role.VILLAGER
        self.camp = Camp.GOOD

    def to_private_dict(self, players=None):
        return {"seat": self.seat, "role": "村民"}

    def to_public_dict(self):
        return {"seat": self.seat, "alive": True}


class DummyEngine:
    def __init__(self):
        self.phase = DummyPhase("waiting")
        self.paused = False
        self.day_count = 1
        self.night_count = 0
        self.players = {1: DummyPlayer(1), 2: DummyPlayer(2)}
        self.logs = [{"is_public": True, "content": "hello"}]
        self.waiting_for_human = 1
        self.human_action_type = "speech"
        self.human_action_options = {"candidates": [2, 3]}
        self.human_action_phase_id = "waiting:1:0:speech:1"
        self.human_response = None
        self.human_response_event = asyncio.Event()
        self.god_mode_password = "gm-pass"
        self.submitted = []

    def submit_human_action(self, seat, action_data, **kwargs):
        self.submitted.append((seat, action_data, kwargs))
        return submit_human_action_response(self, seat, action_data, **kwargs)


class GameWsTests(unittest.TestCase):
    def test_build_connected_payload_and_missing_game_payload(self):
        engine = DummyEngine()
        payload = build_connected_payload(engine, 1, engine.players[1])

        self.assertEqual(payload["event"], "connected")
        self.assertEqual(payload["data"]["seat"], 1)
        self.assertEqual(payload["data"]["game_state"]["waiting_for_human"], 1)
        self.assertEqual(payload["data"]["game_state"]["human_action_phase_id"], "waiting:1:0:speech:1")
        self.assertEqual(build_missing_game_payload()["event"], "error")

        other_seat = build_connected_payload(engine, 2, engine.players[2])
        self.assertEqual(other_seat["data"]["game_state"]["waiting_for_human"], 1)
        self.assertIsNone(other_seat["data"]["game_state"]["human_action_type"])
        self.assertEqual(other_seat["data"]["game_state"]["human_action_options"], {})
        self.assertIsNone(other_seat["data"]["game_state"]["human_action_phase_id"])

        self.assertEqual(build_missing_game_payload()["data"]["code"], "game_not_found")
        self.assertEqual(build_invalid_seat_secret_payload()["data"]["code"], "invalid_seat_secret")
        self.assertEqual(build_authentication_required_payload()["data"]["code"], "authentication_required")

    def test_extract_authentication_secret_requires_non_empty_authenticate_frame(self):
        self.assertEqual(
            extract_authentication_secret({"type": "authenticate", "seat_secret": "SEAT01"}),
            "SEAT01",
        )
        for bad in [
            None,
            "SEAT01",
            {"type": "ping", "seat_secret": "SEAT01"},
            {"type": "authenticate"},
            {"type": "authenticate", "seat_secret": "  "},
            {"type": "authenticate", "seat_secret": 123},
        ]:
            self.assertIsNone(extract_authentication_secret(bad), bad)

    def test_handle_websocket_message_for_ping_and_action(self):
        engine = DummyEngine()

        pong = handle_websocket_message(engine, 1, {"type": "ping"})
        action = handle_websocket_message(
            engine,
            1,
            {
                "type": "action",
                "action_type": "speech",
                "phase_id": "waiting:1:0:speech:1",
                "data": {"content": "hi"},
            },
        )

        self.assertEqual(pong, {"event": "pong", "data": {}})
        self.assertEqual(action, {"event": "action_received", "data": {"success": True}})
        self.assertEqual(engine.submitted[0][0:2], (1, {"content": "hi"}))
        self.assertEqual(engine.submitted[0][2]["source"], ActionSource.HUMAN_WS)
        self.assertEqual(engine.submitted[0][2]["action_type"], "speech")
        self.assertEqual(engine.submitted[0][2]["phase_id"], "waiting:1:0:speech:1")

    def test_action_for_non_waiting_seat_reaches_validator_and_returns_rejection(self):
        engine = DummyEngine()

        result = handle_websocket_message(
            engine,
            2,
            {"type": "action", "action_type": "speech", "data": {"content": "skip"}},
        )

        self.assertEqual(
            result,
            {
                "event": "action_received",
                "data": {
                    "success": False,
                    "code": "actor_not_waiting",
                    "message": "当前不是该座位的行动时机",
                },
            },
        )
        self.assertEqual(engine.submitted[0][0], 2)

    def test_action_without_pending_reaches_validator_and_returns_no_pending(self):
        engine = DummyEngine()
        engine.waiting_for_human = None
        engine.human_action_type = None
        engine.human_action_phase_id = None

        result = handle_websocket_message(
            engine,
            1,
            {"type": "action", "action_type": "vote", "phase_id": "vote:old", "data": {"target": 2}},
        )

        self.assertEqual(result["event"], "action_received")
        self.assertEqual(result["data"]["code"], "no_pending_action")
        self.assertFalse(result["data"]["success"])
        self.assertEqual(engine.submitted[0][2]["action_type"], "vote")
        self.assertEqual(engine.submitted[0][2]["phase_id"], "vote:old")

    def test_back_to_back_actions_in_same_pending_return_duplicate(self):
        engine = DummyEngine()
        message = {
            "type": "action",
            "action_type": "speech",
            "phase_id": engine.human_action_phase_id,
            "data": {"content": "first"},
        }

        first = handle_websocket_message(engine, 1, message)
        second = handle_websocket_message(engine, 1, message)

        self.assertTrue(first["data"]["success"])
        self.assertFalse(second["data"]["success"])
        self.assertEqual(second["data"]["code"], "duplicate_action")
        self.assertEqual(len(engine.submitted), 2)

    def test_action_missing_phase_id_returns_stable_rejection(self):
        engine = DummyEngine()

        result = handle_websocket_message(
            engine,
            1,
            {"type": "action", "action_type": "speech", "data": {"content": "missing phase"}},
        )

        self.assertEqual(result["event"], "action_received")
        self.assertFalse(result["data"]["success"])
        self.assertEqual(result["data"]["code"], "phase_id_required")
        self.assertIsNone(engine.human_response)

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
        # 兼容：缺 data 字段时按空 dict 进入统一校验，由具体 action schema 拒绝。
        engine = DummyEngine()
        result = handle_websocket_message(
            engine,
            1,
            {
                "type": "action",
                "action_type": "speech",
                "phase_id": engine.human_action_phase_id,
            },
        )
        self.assertEqual(result["event"], "action_received")
        self.assertEqual(result["data"]["code"], "content_required")
        self.assertFalse(result["data"]["success"])
        self.assertEqual(engine.submitted[0][0:2], (1, {}))

    def test_build_error_payload_shape(self):
        payload = build_error_payload("oops")
        self.assertEqual(payload, {"event": "error", "data": {"message": "oops"}})
