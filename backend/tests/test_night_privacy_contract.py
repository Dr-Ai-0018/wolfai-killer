import ast
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def engine_calls(path: pathlib.Path, method_name: str) -> list[ast.Call]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != method_name:
            continue
        if isinstance(node.func.value, ast.Name) and node.func.value.id == "engine":
            calls.append(node)
    return calls


class NightPrivacyContractTests(unittest.TestCase):
    def test_public_night_flow_only_persists_phase_log(self):
        path = ROOT / "app/domain/night/flow.py"
        calls = engine_calls(path, "add_log")

        self.assertEqual(len(calls), 1)
        self.assertIsInstance(calls[0].args[0], ast.Constant)
        self.assertEqual(calls[0].args[0].value, "phase")

    def test_hidden_night_log_producers_declare_explicit_audience(self):
        expected_counts = {
            ROOT / "app/domain/first_night.py": 4,
            ROOT / "app/domain/night/roles.py": 8,
        }

        for path, expected_count in expected_counts.items():
            with self.subTest(path=path.name):
                calls = engine_calls(path, "add_log")
                self.assertEqual(len(calls), expected_count)
                for call in calls:
                    self.assertIn("audience", {keyword.arg for keyword in call.keywords})

    def test_private_night_events_are_always_seat_targeted(self):
        expected_counts = {
            ROOT / "app/domain/first_night.py": 2,
            ROOT / "app/domain/night/roles.py": 2,
        }

        for path, expected_count in expected_counts.items():
            with self.subTest(path=path.name):
                calls = engine_calls(path, "emit")
                self.assertEqual(len(calls), expected_count)
                for call in calls:
                    self.assertIn("to_seat", {keyword.arg for keyword in call.keywords})

    def test_couple_acknowledgement_announcements_never_embed_pair_payload(self):
        path = ROOT / "app/domain/night/flow.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        messages = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "announce_role_action" or len(node.args) < 2:
                continue
            role_arg, message_arg = node.args[:2]
            if (
                isinstance(role_arg, ast.Constant)
                and role_arg.value == "情侣"
                and isinstance(message_arg, ast.Constant)
            ):
                messages.append(message_arg.value)

        self.assertEqual(
            messages,
            ["情侣请睁眼，确认彼此", "情侣请闭眼"],
        )


if __name__ == "__main__":
    unittest.main()
