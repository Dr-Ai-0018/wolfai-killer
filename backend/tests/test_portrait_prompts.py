import json
import pathlib
import sys
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.portrait_prompts import (  # noqa: E402
    build_final_prompt,
    default_subject_for,
    get_portrait_style,
    load_portrait_styles,
)


class PortraitPromptTests(unittest.TestCase):
    def test_loads_three_default_styles(self):
        styles = load_portrait_styles()

        self.assertEqual({style["id"] for style in styles}, {"cel-anime-v2", "bas-relief-v1", "custom"})
        self.assertIn("{{accent}}", get_portrait_style("cel-anime-v2")["prompt_lock"])

    def test_default_subject_uses_role_name_description_and_first_ability(self):
        subject = default_subject_for({
            "name": "预言家",
            "description": "每晚可以查验一名玩家。" * 20,
            "abilities": ["每晚查验一名玩家的阵营"],
        })

        self.assertIn("预言家", subject)
        self.assertIn("每晚查验一名玩家的阵营", subject)
        self.assertLess(len(subject), 220)

    def test_build_final_prompt_applies_style_accent_and_subject(self):
        prompt = build_final_prompt(
            {
                "id": "cel-anime-v2",
                "prompt_lock": "STYLE {{accent}}",
                "negative_lock": "NEGATIVE",
                "accent_by_camp": {"狼人阵营": "blood-red"},
            },
            {"name": "狼人", "camp": "狼人阵营", "description": "desc", "abilities": []},
        )

        self.assertIn("STYLE blood-red", prompt)
        self.assertIn("NEGATIVE", prompt)
        self.assertIn("SUBJECT: a 狼人 figure", prompt)

    def test_custom_prompt_returns_subject_override_only(self):
        prompt = build_final_prompt(
            {"id": "custom", "prompt_lock": "ignored", "negative_lock": "ignored"},
            {"name": "狼人", "camp": "狼人阵营"},
            subject_override="draw exactly this",
        )

        self.assertEqual(prompt, "draw exactly this")

    def test_missing_style_raises_key_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = pathlib.Path(tmpdir) / "portrait-styles.json"
            path.write_text(json.dumps({"styles": []}), encoding="utf-8")

            with self.assertRaises(KeyError):
                get_portrait_style("missing", path)


if __name__ == "__main__":
    unittest.main()
