from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from export_source_bundle import build_bundle, is_source_file


class SourceBundleTests(unittest.TestCase):
    def test_bundle_includes_paths_and_code_but_skips_secrets_and_output(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "pulsecheck" / "web.py"
            source.parent.mkdir()
            source.write_text("def app():\n    return 'ok'\n", encoding="utf-8")
            secret = root / ".env"
            secret.write_text("TOKEN=private\n", encoding="utf-8")
            output = root / "source_bundle.txt"
            output.write_text("old bundle\n", encoding="utf-8")

            self.assertTrue(is_source_file(source))
            self.assertFalse(is_source_file(secret))
            bundle = build_bundle(root, [source.relative_to(root)], output)

            self.assertIn("===== FILE: pulsecheck/web.py =====", bundle)
            self.assertIn("def app():\n    return 'ok'", bundle)
            self.assertNotIn("TOKEN=private", bundle)
            self.assertNotIn("old bundle", bundle)

    def test_bundle_excludes_non_source_files(self) -> None:
        self.assertFalse(is_source_file(Path("image.png")))
        self.assertTrue(is_source_file(Path("tests/test_web.py")))
        self.assertTrue(is_source_file(Path("pulsecheck/templates/index.html")))


if __name__ == "__main__":
    unittest.main()
