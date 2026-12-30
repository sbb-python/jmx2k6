import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from pulsecheck.playwright_integration import (
    build_api_script,
    start_browser_recording,
)


class PlaywrightIntegrationTests(unittest.TestCase):
    def test_api_script_is_valid_python_and_uses_environment_token(self) -> None:
        source = build_api_script(
            "https://perf03.example.internal/v1/items",
            "POST",
            {"active": True, "count": 2},
        )

        ast.parse(source)
        self.assertIn("from playwright.sync_api import sync_playwright", source)
        self.assertIn('os.environ.get("PULSECHECK_BEARER_TOKEN")', source)
        self.assertIn("REQUEST_BODY = json.loads(", source)
        self.assertNotIn("sensitive-access-token", source)

    def test_browser_recorder_uses_argument_list_and_saves_to_configured_folder(self) -> None:
        process = Mock()
        process.poll.return_value = None
        with TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "saved recordings"
            with patch(
                "pulsecheck.playwright_integration.subprocess.Popen",
                return_value=process,
            ) as popen:
                session = start_browser_recording(
                    "checkout-flow",
                    "https://perf03.example.internal/checkout",
                    output_dir,
                )

        command = popen.call_args.args[0]
        self.assertEqual(command[1:4], ["-m", "playwright", "codegen"])
        self.assertEqual(command[-1], "https://perf03.example.internal/checkout")
        self.assertNotIn("shell", popen.call_args.kwargs)
        self.assertEqual(session.status, "RUNNING")
        self.assertEqual(session.script_path.parent, output_dir.resolve())


if __name__ == "__main__":
    unittest.main()
