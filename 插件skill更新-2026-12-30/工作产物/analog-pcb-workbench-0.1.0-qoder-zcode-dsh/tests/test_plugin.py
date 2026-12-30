from pathlib import Path
import importlib
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
validate_plugin = importlib.import_module("validate_plugin")


class PluginValidationTests(unittest.TestCase):
    def test_current_plugin_is_valid(self):
        errors, count = validate_plugin.validate(ROOT)
        self.assertEqual(errors, [])
        self.assertGreater(count, 10)

    def test_missing_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "demo"
            root.mkdir()
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            errors, _ = validate_plugin.validate(root)
            self.assertTrue(any("plugin.json" in error for error in errors))

    def test_broken_relative_link_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "demo"
            root.mkdir()
            (root / ".qoder-plugin").mkdir()
            (root / ".qoder-plugin" / "plugin.json").write_text(json.dumps({
                "name": "demo",
                "displayName": "Demo",
                "version": "0.1.0",
                "description": "A valid demo plugin for validation",
                "keywords": ["qoder-plugin"],
            }), encoding="utf-8")
            skill = root / "skills" / "demo"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                "---\nname: demo\ndescription: A demo skill with enough description\n---\n[Missing](references/missing.md)\n",
                encoding="utf-8",
            )
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            errors, _ = validate_plugin.validate(root)
            self.assertTrue(any("无效相对链接" in error for error in errors))

    def test_cache_and_private_key_patterns_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "demo"
            root.mkdir()
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.pyc").write_bytes(b"cache")
            (root / "note.txt").write_text("sk-" + "A" * 24 + "\n", encoding="utf-8")
            errors, _ = validate_plugin.validate(root)
            self.assertTrue(any("缓存" in error for error in errors))
            self.assertTrue(any("密钥" in error for error in errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
