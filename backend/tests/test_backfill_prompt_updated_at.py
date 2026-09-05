import contextlib
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import prompt_repo
from scripts import backfill_prompt_updated_at as migration


class PromptBackfillTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "prompt_templates.json"
        self.document = {
            "version": 7,
            "extra": {"keep": True},
            "templates": [
                {"id": "missing", "system_template": "保留 {seat}", "user_template": "正文 {context}"},
                {"id": "empty", "updated_at": "", "llm_params": {"temperature": 0.3}},
                {"id": "null", "updated_at": None},
                {"id": "space", "updated_at": "  "},
                {"id": "existing", "updated_at": "2026-09-01T00:00:00Z"},
            ],
        }
        self.path.write_text(json.dumps(self.document, ensure_ascii=False), encoding="utf-8")
        self.original = self.path.read_bytes()
        self.sha = hashlib.sha256(self.original).hexdigest()

    def apply(self):
        return migration.backfill_prompt_updated_at(self.path, dry_run=False, expected_sha256=self.sha)

    def test_default_dry_run_changes_neither_bytes_nor_directory(self):
        before = list(self.path.parent.iterdir())
        result = migration.backfill_prompt_updated_at(self.path)
        self.assertEqual(result["changed"], 4)
        self.assertEqual(result["preserved"], 1)
        self.assertFalse(result["applied"])
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), before)

    def test_apply_preserves_all_non_token_fields_and_is_byte_idempotent(self):
        result = self.apply()
        self.assertTrue(result["applied"])
        actual = json.loads(self.path.read_bytes())
        for old, new in zip(self.document["templates"], actual["templates"]):
            self.assertEqual({k: v for k, v in old.items() if k != "updated_at"},
                             {k: v for k, v in new.items() if k != "updated_at"})
            token = new["updated_at"]
            self.assertTrue(token.endswith("Z"))
            self.assertIsNotNone(datetime.fromisoformat(token.replace("Z", "+00:00")).tzinfo)
        self.assertEqual(actual["templates"][-1], self.document["templates"][-1])
        self.assertEqual(actual["extra"], self.document["extra"])
        self.assertEqual(actual["version"], 7)
        backup = self.path.with_name(self.path.name + ".updated-at.bak")
        self.assertEqual(backup.read_bytes(), self.original)
        after = self.path.read_bytes()
        second = migration.backfill_prompt_updated_at(
            self.path, dry_run=False, expected_sha256=result["result_sha256"]
        )
        self.assertEqual(second["changed"], 0)
        self.assertFalse(second["applied"])
        self.assertEqual(self.path.read_bytes(), after)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_backfilled_token_protects_first_edit_and_rejects_stale_editor(self):
        self.apply()
        with patch.object(prompt_repo, "PROMPT_TEMPLATES_PATH", self.path), patch.object(prompt_repo, "_CACHE", None):
            first = prompt_repo.template_to_dict(prompt_repo.get("missing"))
            self.assertTrue(first["updated_at"])
            with patch.object(prompt_repo, "_utc_now_iso", return_value="2026-09-06T00:00:00Z"):
                saved = prompt_repo.update_template("missing", {"user_template": "first edit"}, first["updated_at"])
            self.assertNotEqual(saved["updated_at"], first["updated_at"])
            with self.assertRaisesRegex(ValueError, "模板已被更新"):
                prompt_repo.update_template("missing", {"user_template": "stale edit"}, first["updated_at"])
            self.assertEqual(prompt_repo.get("missing").user_template, "first edit")
            prompt_repo.update_template("missing", {"user_template": "refreshed edit"}, saved["updated_at"])
            self.assertEqual(prompt_repo.get("missing").user_template, "refreshed edit")

    def test_stale_dry_run_hash_cannot_overwrite_later_changes(self):
        self.path.write_bytes(self.original + b"\n")
        with self.assertRaisesRegex(ValueError, "指纹不匹配"):
            self.apply()
        self.assertEqual(self.path.read_bytes(), self.original + b"\n")
        self.assertEqual(len(list(self.path.parent.iterdir())), 1)

    def test_invalid_record_prevents_partial_migration(self):
        for invalid in ({"templates": {}}, {"templates": [{"id": "ok"}, "bad"]},
                        {"templates": [{"id": "same"}, {"id": "same"}]},
                        {"templates": [{"id": "bad", "updated_at": 42}]}):
            with self.subTest(invalid=invalid):
                self.path.write_text(json.dumps(invalid), encoding="utf-8")
                before = self.path.read_bytes()
                with self.assertRaises(ValueError):
                    migration.backfill_prompt_updated_at(
                        self.path, dry_run=False, expected_sha256=hashlib.sha256(before).hexdigest()
                    )
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(len(list(self.path.parent.iterdir())), 1)

    def test_existing_backup_is_never_overwritten(self):
        backup = self.path.with_name(self.path.name + ".updated-at.bak")
        backup.write_bytes(b"previous backup")
        with self.assertRaises(FileExistsError):
            self.apply()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(backup.read_bytes(), b"previous backup")
        self.assertEqual(len(list(self.path.parent.iterdir())), 2)

    def test_atomic_replace_failure_keeps_original_and_backup(self):
        with patch.object(migration.os, "replace", side_effect=OSError("synthetic failure")):
            with self.assertRaises(OSError):
                self.apply()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.path.with_name(self.path.name + ".updated-at.bak").read_bytes(), self.original)
        self.assertEqual(len(list(self.path.parent.iterdir())), 2)

    def test_list_root_is_preserved(self):
        self.path.write_text(json.dumps(self.document["templates"]), encoding="utf-8")
        result = migration.backfill_prompt_updated_at(self.path)
        migration.backfill_prompt_updated_at(self.path, dry_run=False, expected_sha256=result["source_sha256"])
        self.assertIsInstance(json.loads(self.path.read_bytes()), list)

    def test_cli_defaults_to_dry_run_and_requires_hash_for_apply(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(migration.main(["--path", str(self.path)]), 0)
        self.assertEqual(json.loads(output.getvalue())["mode"], "dry-run")
        self.assertNotIn("正文", output.getvalue())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            migration.main(["--path", str(self.path), "--apply"])
        self.assertEqual(self.path.read_bytes(), self.original)
