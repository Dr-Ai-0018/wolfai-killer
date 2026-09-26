import pathlib
import json
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import prompt_repo
from app.services.prompt_repo import PromptRenderError, render, variables_for


class PromptRepoTests(unittest.TestCase):
    def test_render_day_vote_keeps_json_example_literal(self):
        _, user, params = render("day.vote", {"seat": 3, "context": "当前上下文"})

        self.assertIn("你是 3 号玩家", user)
        self.assertIn('{"target": 座位号整数}', user)
        self.assertEqual(params, {})

    def test_render_missing_variable_raises_clear_error(self):
        with self.assertRaisesRegex(PromptRenderError, "缺少变量: context"):
            render("day.vote", {"seat": 3})

    def test_variables_for_lists_template_fields(self):
        self.assertEqual(variables_for("day.speech"), ["context", "extra_info", "seat"])

    def test_crud_matrix_and_variables_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "prompt_templates.json"
            path.write_text(
                json.dumps(
                    {
                        "templates": [
                            {
                                "id": "sample.one",
                                "phase": "night",
                                "role_code": "WOLF",
                                "active": True,
                                "updated_at": "old",
                                "system_template": "sys {seat}",
                                "user_template": "user {context}",
                                "llm_params": {"temperature": 0.7, "bad": "ignored"},
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            original_path = prompt_repo.PROMPT_TEMPLATES_PATH
            original_cache = prompt_repo._CACHE
            prompt_repo.PROMPT_TEMPLATES_PATH = path
            prompt_repo._CACHE = None
            try:
                detail = prompt_repo.template_to_dict(prompt_repo.get("sample.one"))
                self.assertEqual(detail["llm_params"], {"temperature": 0.7})

                created = prompt_repo.create_template(
                    {
                        "id": "sample.two",
                        "phase": "day",
                        "role_code": "",
                        "system_template": "",
                        "user_template": "hello {seat}",
                    }
                )
                self.assertTrue(created["active"])

                updated = prompt_repo.update_template(
                    "sample.two",
                    {"user_template": "bye {seat}"},
                    created["updated_at"],
                )
                self.assertEqual(updated["user_template"], "bye {seat}")

                with self.assertRaisesRegex(ValueError, "刷新"):
                    prompt_repo.soft_delete_template("sample.two", created["updated_at"])
                self.assertTrue(prompt_repo.get("sample.two").active)
                deleted = prompt_repo.soft_delete_template("sample.two", updated["updated_at"])
                self.assertFalse(deleted["active"])
                self.assertIn("sample.two", {item.id for item in prompt_repo.list_templates()})
                self.assertNotIn("sample.two", {item.id for item in prompt_repo.list_templates(include_inactive=False)})

                matrix = prompt_repo.matrix_payload()
                self.assertIn("night", matrix["matrix"])
                variables = prompt_repo.variables_payload("sample.one")
                self.assertEqual([item["name"] for item in variables["variables"]], ["context", "seat"])
            finally:
                prompt_repo.PROMPT_TEMPLATES_PATH = original_path
                prompt_repo._CACHE = original_cache


if __name__ == "__main__":
    unittest.main()
