import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pulsecheck.config import get_settings
from pulsecheck.test_catalog import (
    TestNotRunnableError,
    get_default_test,
    get_test,
    list_test_files,
    require_runnable_test,
)


class TestCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.test_directory = Path(self.temp_dir.name)
        source_directory = Path(__file__).parents[1] / "pulsecheck" / "scripts"
        for file_name in (
            "local-health-check.js",
            "local-health-check.jmx",
            "jmeter-basics-local.jmx",
        ):
            shutil.copyfile(source_directory / file_name, self.test_directory / file_name)
        (self.test_directory / "custom.js").write_text(
            "export default function () {}",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_lists_previewable_files_and_only_approves_known_local_plans(self) -> None:
        tests, truncated = list_test_files(self.test_directory)
        by_path = {test.path: test for test in tests}

        self.assertFalse(truncated)
        self.assertTrue(by_path["local-health-check.js"].runnable)
        self.assertTrue(by_path["local-health-check.jmx"].runnable)
        self.assertFalse(by_path["jmeter-basics-local.jmx"].runnable)
        self.assertFalse(by_path["custom.js"].runnable)
        self.assertTrue(by_path["custom.js"].previewable)

    def test_custom_paths_can_preview_but_not_run_custom_files(self) -> None:
        tests, _ = list_test_files(self.test_directory)
        custom_test = next(test for test in tests if test.path == "custom.js")
        self.assertEqual(get_test(custom_test.id, self.test_directory), custom_test)
        with self.assertRaises(TestNotRunnableError):
            require_runnable_test(custom_test.id, "k6", self.test_directory)

    def test_approved_jmeter_plan_is_runnable_from_nested_folder(self) -> None:
        nested_directory = self.test_directory / "perf03" / "smoke"
        nested_directory.mkdir(parents=True)
        nested_plan = nested_directory / "local-health-check.jmx"
        shutil.copyfile(self.test_directory / "local-health-check.jmx", nested_plan)

        tests, _ = list_test_files(self.test_directory)
        nested_test = next(
            test for test in tests if test.path == "perf03/smoke/local-health-check.jmx"
        )

        self.assertTrue(nested_test.runnable)
        self.assertEqual(
            require_runnable_test(nested_test.id, "jmeter", self.test_directory).file_path,
            nested_plan,
        )

    def test_default_test_uses_configured_library_path(self) -> None:
        default_test = get_default_test("jmeter", self.test_directory)
        self.assertEqual(default_test.path, "local-health-check.jmx")
        self.assertEqual(default_test.file_path.parent, self.test_directory)

    def test_test_directory_can_be_configured_with_environment_variable(self) -> None:
        with patch.dict(
            os.environ,
            {"PULSECHECK_TESTS_DIR": str(self.test_directory)},
        ):
            settings = get_settings()
        self.assertEqual(settings.tests_dir, self.test_directory)

    def test_engine_specific_directories_override_shared_test_directory(self) -> None:
        shared = self.test_directory / "shared"
        k6_directory = self.test_directory / "k6"
        jmeter_directory = self.test_directory / "jmeter"
        with patch.dict(
            os.environ,
            {
                "PULSECHECK_TESTS_DIR": str(shared),
                "PULSECHECK_K6_TESTS_DIR": str(k6_directory),
                "PULSECHECK_JMETER_TESTS_DIR": str(jmeter_directory),
            },
            clear=True,
        ):
            settings = get_settings()

        self.assertEqual(settings.tests_directory("k6"), k6_directory)
        self.assertEqual(settings.tests_directory("jmeter"), jmeter_directory)

    def test_unknown_test_id_is_rejected(self) -> None:
        with self.assertRaises(TestNotRunnableError):
            get_test("../outside.js", self.test_directory)


if __name__ == "__main__":
    unittest.main()
