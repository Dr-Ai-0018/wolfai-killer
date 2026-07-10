import pathlib
import sys
import tempfile
import unittest
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlmodel import Session, select


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.storage.db import create_engine, init_db  # noqa: E402
from app.storage.models import RolePortrait, RolePortraitJob  # noqa: E402


class RolePortraitModelTests(unittest.TestCase):
    def test_init_db_creates_portrait_tables_and_unique_selected_index(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = create_engine(str(pathlib.Path(tmpdir) / "werewolf.db"))
            try:
                init_db(engine)
                inspector = sa.inspect(engine)

                self.assertIn("role_portraits", inspector.get_table_names())
                self.assertIn("role_portrait_jobs", inspector.get_table_names())
                index_names = {item["name"] for item in inspector.get_indexes("role_portraits")}
                self.assertIn("uniq_selected_use_per_role", index_names)
            finally:
                engine.dispose()

    def test_selected_portrait_unique_per_role_and_use(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = create_engine(str(pathlib.Path(tmpdir) / "werewolf.db"))
            try:
                init_db(engine)
                now = datetime.now(UTC)
                with Session(engine) as session:
                    session.add(RolePortrait(
                        role_code="WOLF",
                        filename="one.webp",
                        use_tag="card",
                        style_variant="cel-anime-v2",
                        prompt_hash="a" * 40,
                        prompt_snapshot="prompt one",
                        model="gpt-image-2",
                        size="1024x1024",
                        quality="medium",
                        generated_at=now,
                        is_selected=True,
                    ))
                    session.add(RolePortrait(
                        role_code="WOLF",
                        filename="two.webp",
                        use_tag="card",
                        style_variant="cel-anime-v2",
                        prompt_hash="b" * 40,
                        prompt_snapshot="prompt two",
                        model="gpt-image-2",
                        size="1024x1024",
                        quality="medium",
                        generated_at=now,
                        is_selected=True,
                    ))
                    with self.assertRaises(sa.exc.IntegrityError):
                        session.commit()
            finally:
                engine.dispose()

    def test_portrait_job_round_trips(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = create_engine(str(pathlib.Path(tmpdir) / "werewolf.db"))
            try:
                init_db(engine)
                now = datetime.now(UTC)
                with Session(engine) as session:
                    session.add(RolePortraitJob(
                        id="job-1",
                        role_code="SEER",
                        style_variant="cel-anime-v2",
                        prompt_snapshot="prompt",
                        model="gpt-5.4",
                        size="1024x1024",
                        quality="medium",
                        status="pending",
                        created_at=now,
                    ))
                    session.commit()

                    job = session.exec(select(RolePortraitJob).where(RolePortraitJob.id == "job-1")).one()
                    self.assertEqual(job.role_code, "SEER")
                    self.assertEqual(job.status, "pending")
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
