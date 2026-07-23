"""REST contract and race tests for in-game takeover."""

from __future__ import annotations

import asyncio
import pathlib
import sys
import unittest

import httpx
from fastapi.testclient import TestClient


BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.runtime import get_game_manager
from app.domain.catalog import Camp, Role
from app.domain.engine import Controller, GameEngine, Player
from app.main import app


def install_engine(game_id: str, god_mode_password: str | None = None) -> GameEngine:
    engine = GameEngine(
        game_id,
        {
            "api": {
                "base_url": "https://example.test",
                "api_key": "sk-test",
                "default_timeout": 5,
            },
            "models": ["gpt-test"],
        },
        god_mode_password=god_mode_password,
    )
    engine.players = {
        1: Player(seat=1, role=Role.VILLAGER, camp=Camp.GOOD, is_human=True, alive=False),
        2: Player(
            seat=2,
            role=Role.WOLF,
            camp=Camp.WOLF,
            is_human=False,
            model_name="gpt-test",
            lover=4,
        ),
        3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        4: Player(
            seat=4,
            role=Role.MASON,
            camp=Camp.GOOD,
            is_human=False,
            lover=2,
            mason_peers=[5],
        ),
        5: Player(
            seat=5,
            role=Role.MASON,
            camp=Camp.GOOD,
            is_human=False,
            mason_peers=[4],
        ),
    }
    engine.observer_dead_seats = {1}
    emitted = []

    async def capture(event, data, to_seat=None):
        emitted.append({"event": event, "data": data, "to_seat": to_seat})

    engine.set_broadcast(capture)
    engine._test_emitted = emitted
    manager = get_game_manager()
    manager.games[game_id] = engine
    manager.connections[game_id] = {}
    return engine


class TakeoverRouteTests(unittest.TestCase):
    def setUp(self):
        manager = get_game_manager()
        manager.games.clear()
        manager.connections.clear()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()

    def test_god_mode_requires_password(self):
        install_engine("takeover-password", god_mode_password="moon-pass")

        response = self.client.post(
            "/api/game/takeover-password/takeover",
            json={"target_seat": 2, "my_dead_seat": 1},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"ok": False, "code": "bad_password"})

    def test_takeover_returns_full_private_role_and_release_returns_ai(self):
        engine = install_engine("takeover-release", god_mode_password="moon-pass")

        takeover = self.client.post(
            "/api/game/takeover-release/takeover",
            json={"target_seat": 2, "password": "moon-pass", "my_dead_seat": 1},
        )

        self.assertEqual(takeover.status_code, 200)
        body = takeover.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["controller"], Controller.HUMAN_TAKEOVER.value)
        self.assertEqual(body["role"]["wolf_peers"], [3])
        self.assertEqual(body["role"]["lover"], 4)
        self.assertTrue(body["role"]["is_human"])
        self.assertIn(2, engine.seat_secrets)
        self.assertEqual(engine._test_emitted[-1]["event"], "controller_changed")
        self.assertEqual(engine._test_emitted[-1]["to_seat"], 2)

        release = self.client.post(
            "/api/game/takeover-release/release",
            json={"seat": 2},
        )

        self.assertEqual(release.status_code, 200)
        self.assertEqual(release.json(), {"ok": True, "seat": 2, "controller": "ai"})
        self.assertEqual(engine.players[2].controller, Controller.AI)
        self.assertFalse(engine.players[2].is_human)
        self.assertNotIn(2, engine.seat_secrets)

        log_response = self.client.get(
            "/api/game/takeover-release/god-mode/takeover-log",
            headers={"X-God-Password": "moon-pass"},
        )
        self.assertEqual(log_response.status_code, 200)
        self.assertEqual(log_response.json()["total"], 2)

    def test_takeover_inherits_mason_peers(self):
        install_engine("takeover-mason")

        response = self.client.post(
            "/api/game/takeover-mason/takeover",
            json={"target_seat": 4, "my_dead_seat": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["role"]["mason_peers"], [5])

    def test_non_god_mode_ignores_password(self):
        install_engine("takeover-open")

        response = self.client.post(
            "/api/game/takeover-open/takeover",
            json={"target_seat": 2, "password": "ignored", "my_dead_seat": 1},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])


class TakeoverRaceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        manager = get_game_manager()
        manager.games.clear()
        manager.connections.clear()
        install_engine("takeover-race")

    async def test_two_concurrent_takeover_requests_one_wins(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            first, second = await asyncio.gather(
                client.post(
                    "/api/game/takeover-race/takeover",
                    json={"target_seat": 2, "my_dead_seat": 1},
                ),
                client.post(
                    "/api/game/takeover-race/takeover",
                    json={"target_seat": 2, "my_dead_seat": 1},
                ),
            )

        self.assertEqual(sorted([first.status_code, second.status_code]), [200, 409])
        loser = first if first.status_code == 409 else second
        self.assertEqual(loser.json()["code"], "seat_taken")


if __name__ == "__main__":
    unittest.main()
