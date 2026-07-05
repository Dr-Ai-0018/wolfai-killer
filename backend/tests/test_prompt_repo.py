import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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


if __name__ == "__main__":
    unittest.main()
