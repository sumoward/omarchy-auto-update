import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class PluginStandardsTests(unittest.TestCase):
    def test_manifest_schema_and_metadata(self) -> None:
        manifest_path = REPO_ROOT / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "manifest.json must exist at repo root")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))

        self.assertEqual(data.get("schemaVersion"), 1)
        self.assertEqual(data.get("id"), "sumoward.auto-update")
        self.assertEqual(data.get("author"), "sumoward")
        self.assertRegex(data.get("version", ""), r"\A\d+\.\d+\.\d+\Z")
        self.assertTrue(data.get("name"))
        self.assertTrue(data.get("description"))
        self.assertIn("bar-widget", data.get("kinds", []))

        entry = data.get("entryPoints", {}).get("barWidget")
        self.assertEqual(entry, "AutoUpdate.qml")
        self.assertTrue((REPO_ROOT / entry).is_file())

        bw = data.get("barWidget", {})
        self.assertTrue(bw.get("displayName"))
        self.assertTrue(bw.get("category"))
        self.assertIn(bw.get("defaultSection"), ("left", "center", "right"))

    def test_qml_qt612_qualified_commons_only(self) -> None:
        qml_path = REPO_ROOT / "AutoUpdate.qml"
        content = qml_path.read_text(encoding="utf-8")

        self.assertIn("import qs.Commons as Commons", content)
        self.assertIn("Commons.Color.", content)
        self.assertIn("Commons.Style.", content)

        # Ensure zero unqualified Color., Theme., or Config. usages
        unqualified_color = re.findall(r"(?<![A-Za-z0-9_.])Color\.[A-Za-z_]", content)
        unqualified_theme = re.findall(r"(?<![A-Za-z0-9_.])Theme\.[A-Za-z_]", content)
        unqualified_config = re.findall(r"(?<![A-Za-z0-9_.])Config\.[A-Za-z_]", content)
        self.assertEqual(unqualified_color, [], f"Found unqualified Color.*: {unqualified_color}")
        self.assertEqual(unqualified_theme, [], f"Found unqualified Theme.*: {unqualified_theme}")
        self.assertEqual(unqualified_config, [], f"Found unqualified Config.*: {unqualified_config}")

    def test_security_baseline_no_shell_injection(self) -> None:
        for rel in ("AutoUpdate.qml", "omarchy-auto-update"):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("sh -c", text, f"{rel} must not invoke sh -c")
            self.assertNotIn("bash -c", text, f"{rel} must not invoke bash -c")
            self.assertNotIn("shell=True", text, f"{rel} must not use shell=True")

    def test_marketplace_docs_license_and_preview(self) -> None:
        license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("2026", license_text)
        self.assertIn("Brian Ward", license_text)

        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("omarchy plugin add https://github.com/sumoward/omarchy-auto-update", readme)
        self.assertIn("omarchy plugin remove sumoward.auto-update", readme)
        self.assertIn("![Preview](preview.png)", readme)

        preview = REPO_ROOT / "preview.png"
        self.assertTrue(preview.is_file(), "preview.png must exist at repo root")
        raw = preview.read_bytes()
        self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"), "preview.png must be a valid PNG")
        self.assertLess(len(raw), 2 * 1024 * 1024, "preview.png must be under 2 MB")


if __name__ == "__main__":
    unittest.main()
