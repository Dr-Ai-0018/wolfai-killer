import asyncio
import pathlib
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from unittest import mock

from sqlmodel import Session


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import portrait_service  # noqa: E402
from app.storage.db import create_engine, init_db  # noqa: E402
from app.storage.models import RolePortraitJob  # noqa: E402


class PortraitServiceTests(unittest.TestCase):
    def _engine(self, tmpdir: str):
        engine = create_engine(str(pathlib.Path(tmpdir) / "werewolf.db"))
        init_db(engine)
        return engine

    def test_add_list_select_and_manifest_rebuild(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._engine(tmpdir)
            data_dir = pathlib.Path(tmpdir) / "data"
            frontend_dir = pathlib.Path(tmpdir) / "frontend_roles"
            try:
                role_dir = data_dir / "portraits" / "WOLF"
                role_dir.mkdir(parents=True)
                (role_dir / "candidate.webp").write_bytes(b"webp")
                portrait = portrait_service.add_portrait(
                    engine,
                    role_code="WOLF",
                    filename="candidate.webp",
                    use_tag="card",
                    style_variant="cel-anime-v2",
                    prompt_snapshot="prompt",
                    model="gpt-image-2",
                    size="1024x1024",
                    quality="medium",
                )

                listed = portrait_service.list_role_portraits(engine, "WOLF")
                self.assertEqual(listed["candidates"][0]["id"], portrait.id)

                selected = portrait_service.select_portrait(
                    engine,
                    role_code="WOLF",
                    portrait_id=portrait.id,
                    use_tag="card",
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_dir,
                )
                manifest = portrait_service.read_manifest(engine, data_dir=data_dir, frontend_roles_dir=frontend_dir)

                self.assertEqual(selected["portrait"]["is_selected"], True)
                self.assertIn("WOLF", manifest["roles"])
                self.assertIn("card", manifest["roles"]["WOLF"])
                self.assertTrue((frontend_dir / manifest["roles"]["WOLF"]["card"]).exists())
            finally:
                engine.dispose()

    def test_select_replaces_previous_selected_portrait(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._engine(tmpdir)
            data_dir = pathlib.Path(tmpdir) / "data"
            frontend_dir = pathlib.Path(tmpdir) / "frontend_roles"
            try:
                role_dir = data_dir / "portraits" / "SEER"
                role_dir.mkdir(parents=True)
                (role_dir / "one.webp").write_bytes(b"one")
                (role_dir / "two.webp").write_bytes(b"two")
                first = portrait_service.add_portrait(
                    engine,
                    role_code="SEER",
                    filename="one.webp",
                    use_tag="card",
                    style_variant="cel-anime-v2",
                    prompt_snapshot="one",
                    model="gpt-image-2",
                    size="1024x1024",
                    quality="medium",
                    is_selected=True,
                )
                second = portrait_service.add_portrait(
                    engine,
                    role_code="SEER",
                    filename="two.webp",
                    use_tag="card",
                    style_variant="cel-anime-v2",
                    prompt_snapshot="two",
                    model="gpt-image-2",
                    size="1024x1024",
                    quality="medium",
                )

                portrait_service.select_portrait(
                    engine,
                    role_code="SEER",
                    portrait_id=second.id,
                    use_tag="card",
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_dir,
                )
                listed = portrait_service.list_role_portraits(engine, "SEER")

                self.assertEqual(listed["selected"]["card"]["id"], second.id)
                self.assertEqual([item["id"] for item in listed["candidates"]], [first.id])
            finally:
                engine.dispose()

    def test_delete_selected_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._engine(tmpdir)
            data_dir = pathlib.Path(tmpdir) / "data"
            frontend_dir = pathlib.Path(tmpdir) / "frontend_roles"
            try:
                role_dir = data_dir / "portraits" / "HUNTER"
                role_dir.mkdir(parents=True)
                (role_dir / "selected.webp").write_bytes(b"selected")
                portrait = portrait_service.add_portrait(
                    engine,
                    role_code="HUNTER",
                    filename="selected.webp",
                    use_tag="hero",
                    style_variant="bas-relief-v1",
                    prompt_snapshot="selected",
                    model="gpt-image-2",
                    size="1024x1024",
                    quality="medium",
                    is_selected=True,
                )

                with self.assertRaises(PermissionError):
                    portrait_service.delete_portrait(
                        engine,
                        role_code="HUNTER",
                        portrait_id=portrait.id,
                        data_dir=data_dir,
                        frontend_roles_dir=frontend_dir,
                    )
                deleted = portrait_service.delete_portrait(
                    engine,
                    role_code="HUNTER",
                    portrait_id=portrait.id,
                    confirm_selected=True,
                    data_dir=data_dir,
                    frontend_roles_dir=frontend_dir,
                )

                self.assertEqual(deleted["deleted"]["id"], portrait.id)
                self.assertFalse((role_dir / "selected.webp").exists())
            finally:
                engine.dispose()

    def test_job_lifecycle_success_writes_portrait(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._engine(tmpdir)
            data_dir = pathlib.Path(tmpdir) / "data"

            async def fake_generate_one_image(**kwargs):
                kwargs["out_path"].parent.mkdir(parents=True, exist_ok=True)
                kwargs["out_path"].write_bytes(b"webp")
                return {"file_size": 4, "generation_ms": 1}

            async def run_case():
                with mock.patch.object(portrait_service.portrait_generator, "generate_one_image", fake_generate_one_image):
                    submitted = await portrait_service.submit_generation_job(
                        engine,
                        role_code="WOLF",
                        style_variant="cel-anime-v2",
                        target_use_tag="card",
                        created_by="admin",
                        data_dir=data_dir,
                    )
                    for _ in range(50):
                        job = portrait_service.get_job(engine, submitted["job_id"])
                        if job["status"] == "done":
                            return job
                        await asyncio.sleep(0.01)
                return portrait_service.get_job(engine, submitted["job_id"])

            try:
                job = asyncio.run(run_case())
                listed = portrait_service.list_role_portraits(engine, "WOLF")

                self.assertEqual(job["status"], "done")
                self.assertIsNotNone(job["result_portrait_id"])
                self.assertEqual(len(listed["candidates"]), 1)
                self.assertEqual(listed["candidates"][0]["meta"]["file_size"], 4)
            finally:
                engine.dispose()

    def test_cancel_pending_job(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = self._engine(tmpdir)
            try:
                with Session(engine) as session:
                    session.add(RolePortraitJob(
                        id="job-cancel",
                        role_code="WOLF",
                        style_variant="cel-anime-v2",
                        prompt_snapshot="prompt",
                        status="pending",
                        created_at=datetime.now(UTC),
                    ))
                    session.commit()

                job = portrait_service.cancel_job(engine, "job-cancel")

                self.assertEqual(job["status"], "cancelled")
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
