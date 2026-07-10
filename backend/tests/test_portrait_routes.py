import asyncio
import pathlib
import sys
import unittest

from fastapi import HTTPException


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.routers import admin as admin_router  # noqa: E402
from app.routers import meta as meta_router  # noqa: E402
from app.schemas.requests import (  # noqa: E402
    PortraitDeleteRequest,
    PortraitGenerateRequest,
    PortraitSelectRequest,
)


class PortraitRoutesTests(unittest.TestCase):
    def test_admin_portrait_routes_delegate_to_service(self):
        captured = {}
        original = admin_router.portrait_service

        class FakePortraitService:
            def list_role_portraits(self, engine, code):
                captured["list"] = (engine, code)
                return {"role_code": code}

            def select_portrait(self, engine, **kwargs):
                captured["select"] = kwargs
                return {"portrait": {"id": kwargs["portrait_id"]}}

            def delete_portrait(self, engine, **kwargs):
                captured["delete"] = kwargs
                return {"deleted": {"id": kwargs["portrait_id"]}}

            async def submit_generation_job(self, engine, **kwargs):
                captured["generate"] = kwargs
                return {"job_id": "job-1", "status": "pending"}

            def get_job(self, engine, job_id):
                captured["get_job"] = job_id
                return {"id": job_id}

            def list_jobs(self, engine, **kwargs):
                captured["list_jobs"] = kwargs
                return {"jobs": []}

            def cancel_job(self, engine, job_id):
                captured["cancel"] = job_id
                return {"id": job_id, "status": "cancelled"}

        admin_router.portrait_service = FakePortraitService()
        try:
            self.assertEqual(asyncio.run(admin_router.get_admin_role_portraits("WOLF", {})), {"role_code": "WOLF"})
            self.assertEqual(
                asyncio.run(admin_router.select_admin_role_portrait(
                    "WOLF",
                    7,
                    PortraitSelectRequest(use_tag="card"),
                    {},
                )),
                {"portrait": {"id": 7}},
            )
            self.assertEqual(
                asyncio.run(admin_router.delete_admin_role_portrait(
                    "WOLF",
                    7,
                    PortraitDeleteRequest(confirm_selected=True),
                    {},
                )),
                {"deleted": {"id": 7}},
            )
            self.assertEqual(
                asyncio.run(admin_router.generate_admin_role_portrait(
                    "WOLF",
                    PortraitGenerateRequest(style_variant="cel-anime-v2", target_use_tag="card"),
                    {"sub": "admin"},
                )),
                {"job_id": "job-1", "status": "pending"},
            )
            self.assertEqual(asyncio.run(admin_router.get_admin_portrait_job("job-1", {})), {"id": "job-1"})
            self.assertEqual(asyncio.run(admin_router.list_admin_portrait_jobs(status="pending", role_code="WOLF", limit=5, offset=0, _={})), {"jobs": []})
            self.assertEqual(asyncio.run(admin_router.cancel_admin_portrait_job("job-1", {})), {"id": "job-1", "status": "cancelled"})
        finally:
            admin_router.portrait_service = original

        self.assertEqual(captured["select"]["use_tag"], "card")
        self.assertTrue(captured["delete"]["confirm_selected"])
        self.assertEqual(captured["generate"]["created_by"], "admin")
        self.assertEqual(captured["list_jobs"]["limit"], 5)

    def test_portrait_route_errors_map_to_http(self):
        error = admin_router._admin_portrait_error(KeyError("missing"))

        self.assertIsInstance(error, HTTPException)
        self.assertEqual(error.status_code, 404)

    def test_public_manifest_endpoint_uses_service(self):
        original = meta_router.portrait_service

        class FakePortraitService:
            def read_manifest(self, engine):
                return {"roles": {"WOLF": {"card": "WOLF-card.webp"}}}

        meta_router.portrait_service = FakePortraitService()
        try:
            payload = asyncio.run(meta_router.get_role_portraits_manifest())
        finally:
            meta_router.portrait_service = original

        self.assertEqual(payload["roles"]["WOLF"]["card"], "WOLF-card.webp")


if __name__ == "__main__":
    unittest.main()
