import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services import atomic_json


class AtomicJsonTests(unittest.TestCase):
    def test_success_keeps_exact_previous_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "catalog.json"
            old = b'{"before": true}\r\n'
            path.write_bytes(old)
            atomic_json.write_json_with_backup(path, {"after": "新值"})
            self.assertEqual(path.with_name("catalog.json.pre-write.bak").read_bytes(), old)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"after": "新值"})

    def test_replace_failure_preserves_current_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "catalog.json"
            old = b'{"before": true}\n'
            path.write_bytes(old)
            real_replace = atomic_json.os.replace

            def fail_primary(src, dst):
                if pathlib.Path(dst) == path:
                    raise OSError("simulated replace failure")
                return real_replace(src, dst)

            with patch.object(atomic_json.os, "replace", side_effect=fail_primary):
                with self.assertRaisesRegex(OSError, "simulated"):
                    atomic_json.write_json_with_backup(path, {"after": True})
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(path.with_name("catalog.json.pre-write.bak").read_bytes(), old)
            self.assertEqual(list(pathlib.Path(tmp).glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
