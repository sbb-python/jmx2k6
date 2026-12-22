import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from typing import Any
from xml.etree import ElementTree
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.engine import URL

from pulsecheck.config import Settings
from pulsecheck.dispatcher import dispatch_outbox_once
from pulsecheck.k6_runner import RunMetrics
from pulsecheck.models import OutboxMessage
from pulsecheck.web import create_app


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.fail = False

    async def enqueue_job(
        self,
        function_name: str,
        *args: Any,
        **kwargs: Any,
    ) -> object:
        if self.fail:
            raise RedisError("queue unavailable")
        self.jobs.append((function_name, args, kwargs))
        return object()


class FastApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.queue = FakeQueue()
        self.settings = Settings(
            database_url="sqlite+aiosqlite://",
            redis_url="redis://127.0.0.1:6379/0",
            max_pending_runs=2,
        )
        self.app = create_app(
            self.settings,
            queue_pool=self.queue,
            create_schema=True,
        )
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://127.0.0.1",
        )

    async def asyncTearDown(self) -> None:
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)

    async def test_browser_page_and_health_endpoint(self) -> None:
        page = await self.client.get("/")
        health = await self.client.get("/health")
        stylesheet = await self.client.get("/static/app.css")
        script = await self.client.get("/static/app.js")
        self.assertEqual(page.status_code, 200)
        self.assertIn("PulseCheck Performance Workspace", page.text)
        self.assertIn('data-view-target="explorer"', page.text)
        self.assertIn('data-view-target="designer"', page.text)
        self.assertIn('data-view-target="environments"', page.text)
        self.assertIn('data-view-target="engine-config"', page.text)
        self.assertIn('data-view-target="runs"', page.text)
        self.assertLess(page.text.index('id="view-explorer"'), page.text.index('id="view-designer"'))
        self.assertLess(page.text.index('id="view-designer"'), page.text.index('id="view-runs"'))
        self.assertIn('id="environment-select"', page.text)
        self.assertIn('id="environment-select" name="environment_profile" required', page.text)
        self.assertLess(page.text.index('id="environment-select"'), page.text.index('class="panel test-explorer-panel"'))
        self.assertIn('id="k6-executable-path"', page.text)
        self.assertIn('id="jmeter-executable-path"', page.text)
        self.assertIn("Environment profiles are reference metadata only", page.text)
        self.assertIn('role="tree"', page.text)
        self.assertIn('id="tests-directory"', page.text)
        self.assertEqual(health.json(), {"status": "UP"})
        self.assertEqual(stylesheet.status_code, 200)
        self.assertEqual(script.status_code, 200)

    async def test_config_exposes_fixed_local_profile(self) -> None:
        response = await self.client.get("/api/v1/config")
        self.assertEqual(response.status_code, 200)
        config = response.json()

        self.assertEqual(config["target_description"], "GET 127.0.0.1:8080/health")
        self.assertEqual(config["tools"], ["k6", "jmeter"])
        self.assertEqual(config["max_virtual_users"], 3)
        self.assertEqual(config["max_duration_seconds"], 30)

    async def test_engine_executable_paths_can_be_set_validated_and_cleared(self) -> None:
        with TemporaryDirectory() as temp_dir:
            k6_path = Path(temp_dir) / "k6.exe"
            jmeter_path = Path(temp_dir) / "jmeter.bat"
            wrong_name_path = Path(temp_dir) / "custom-runner.exe"
            for path in (k6_path, jmeter_path, wrong_name_path):
                path.write_text("test launcher", encoding="utf-8")

            initial = await self.client.get("/api/v1/engine-config")
            self.assertEqual(initial.status_code, 200)
            self.assertEqual(initial.json(), {"k6_path": None, "jmeter_path": None})

            saved = await self.client.put(
                "/api/v1/engine-config",
                json={
                    "k6_path": str(k6_path),
                    "jmeter_path": str(jmeter_path),
                },
            )
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(Path(saved.json()["k6_path"]), k6_path.resolve())
            self.assertEqual(Path(saved.json()["jmeter_path"]), jmeter_path.resolve())

            invalid_name = await self.client.put(
                "/api/v1/engine-config",
                json={
                    "k6_path": str(wrong_name_path),
                    "jmeter_path": str(jmeter_path),
                },
            )
            self.assertEqual(invalid_name.status_code, 422)

            missing_path = await self.client.put(
                "/api/v1/engine-config",
                json={
                    "k6_path": str(Path(temp_dir) / "missing-k6.exe"),
                    "jmeter_path": str(jmeter_path),
                },
            )
            self.assertEqual(missing_path.status_code, 422)

            cleared = await self.client.put(
                "/api/v1/engine-config",
                json={"k6_path": "", "jmeter_path": None},
            )
            self.assertEqual(cleared.status_code, 200, cleared.text)
            self.assertEqual(cleared.json(), {"k6_path": None, "jmeter_path": None})

    async def test_engine_executable_paths_persist_across_app_restart(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            database_url = URL.create(
                "sqlite+aiosqlite",
                database=str(root / "engine-settings.db"),
            ).render_as_string(hide_password=False)
            k6_path = root / "k6.exe"
            jmeter_path = root / "jmeter.bat"
            k6_path.write_text("test launcher", encoding="utf-8")
            jmeter_path.write_text("test launcher", encoding="utf-8")
            settings = Settings(database_url=database_url, redis_url=None)

            first_app = create_app(settings, create_schema=True)
            async with first_app.router.lifespan_context(first_app):
                async with AsyncClient(
                    transport=ASGITransport(app=first_app),
                    base_url="http://127.0.0.1",
                ) as client:
                    saved = await client.put(
                        "/api/v1/engine-config",
                        json={
                            "k6_path": str(k6_path),
                            "jmeter_path": str(jmeter_path),
                        },
                    )
                    self.assertEqual(saved.status_code, 200, saved.text)

            second_app = create_app(settings, create_schema=True)
            async with second_app.router.lifespan_context(second_app):
                async with AsyncClient(
                    transport=ASGITransport(app=second_app),
                    base_url="http://127.0.0.1",
                ) as client:
                    config = await client.get("/api/v1/engine-config")

            self.assertEqual(config.json()["k6_path"], str(k6_path.resolve()))
            self.assertEqual(
                config.json()["jmeter_path"],
                str(jmeter_path.resolve()),
            )

    async def test_environment_profiles_are_editable_metadata_only(self) -> None:
        created = await self.client.post(
            "/api/v1/environments",
            json={
                "name": " perf03 ",
                "base_url": "https://perf03.example.internal/",
                "description": "Performance environment",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        profile = created.json()
        self.assertEqual(profile["name"], "perf03")
        self.assertEqual(profile["base_url"], "https://perf03.example.internal")
        self.assertEqual(profile["description"], "Performance environment")

        duplicate = await self.client.post(
            "/api/v1/environments",
            json={
                "name": "PERF03",
                "base_url": "https://other.example.internal",
                "description": "",
            },
        )
        self.assertEqual(duplicate.status_code, 409)

        invalid_url = await self.client.post(
            "/api/v1/environments",
            json={
                "name": "bad-url",
                "base_url": "https://user:password@perf03.example.internal",
                "description": "",
            },
        )
        self.assertEqual(invalid_url.status_code, 422)

        updated = await self.client.put(
            f"/api/v1/environments/{profile['id']}",
            json={
                "name": "perf06",
                "base_url": "http://perf06.example.internal",
                "description": "Updated reference",
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["name"], "perf06")

        profiles = await self.client.get("/api/v1/environments")
        self.assertEqual(
            [item["name"] for item in profiles.json()["profiles"]],
            ["perf06"],
        )
        run_with_profile_as_target = await self.client.post(
            "/api/v1/runs",
            json={
                "tool": "k6",
                "virtual_users": 1,
                "duration_seconds": 5,
                "environment_id": profile["id"],
            },
        )
        self.assertEqual(run_with_profile_as_target.status_code, 422)
        self.assertEqual(self.queue.jobs, [])

        deleted = await self.client.delete(
            f"/api/v1/environments/{profile['id']}"
        )
        self.assertEqual(deleted.status_code, 204)
        missing = await self.client.get("/api/v1/environments")
        self.assertEqual(missing.json()["profiles"], [])

    async def test_environment_profiles_persist_across_app_restart(self) -> None:
        with TemporaryDirectory() as temp_dir:
            database_url = URL.create(
                "sqlite+aiosqlite",
                database=str(Path(temp_dir) / "profiles.db"),
            ).render_as_string(hide_password=False)
            settings = Settings(database_url=database_url, redis_url=None)
            first_app = create_app(settings, create_schema=True)

            async with first_app.router.lifespan_context(first_app):
                async with AsyncClient(
                    transport=ASGITransport(app=first_app),
                    base_url="http://127.0.0.1",
                ) as client:
                    created = await client.post(
                        "/api/v1/environments",
                        json={
                            "name": "perf06",
                            "base_url": "https://perf06.example.internal",
                            "description": "Persisted profile",
                        },
                    )
                    self.assertEqual(created.status_code, 201, created.text)

            second_app = create_app(settings, create_schema=True)
            async with second_app.router.lifespan_context(second_app):
                async with AsyncClient(
                    transport=ASGITransport(app=second_app),
                    base_url="http://127.0.0.1",
                ) as client:
                    profiles = await client.get("/api/v1/environments")

            self.assertEqual(
                profiles.json()["profiles"][0]["name"],
                "perf06",
            )

    async def test_scenario_builder_exports_both_engines_with_bounded_target(self) -> None:
        response = await self.client.post(
            "/api/v1/plans/export",
            json={
                "name": "Local builder draft",
                "virtual_users": 2,
                "duration_seconds": 15,
                "timer_delay_ms": 500,
                "expected_status_code": 200,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        exports = response.json()
        jmeter_plan = ElementTree.fromstring(exports["jmeter_source"])

        self.assertEqual(exports["file_name"], "Local-builder-draft")
        self.assertEqual(
            jmeter_plan.findtext(".//stringProp[@name='ThreadGroup.num_threads']"),
            "2",
        )
        self.assertEqual(
            jmeter_plan.findtext(".//stringProp[@name='ConstantTimer.delay']"),
            "500",
        )
        self.assertIn("http://127.0.0.1:8080/health", exports["k6_source"])

        rejected = await self.client.post(
            "/api/v1/plans/export",
            json={
                "name": "External target",
                "virtual_users": 1,
                "duration_seconds": 5,
                "timer_delay_ms": 1000,
                "expected_status_code": 200,
                "target_url": "https://example.com",
            },
        )
        self.assertEqual(rejected.status_code, 422)

    async def test_test_explorer_lists_and_previews_local_plans(self) -> None:
        response = await self.client.get("/api/v1/tests")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Path(response.json()["directory"]),
            Path(__file__).parents[1] / "pulsecheck" / "scripts",
        )
        tests = response.json()["tests"]
        k6_test = next(
            test for test in tests if test["tool"] == "k6" and test["runnable"]
        )
        basic_plan = next(
            test for test in tests if test["path"] == "jmeter-basics-local.jmx"
        )
        self.assertEqual(k6_test["path"], "local-health-check.js")
        self.assertFalse(basic_plan["runnable"])

        preview = await self.client.get(f"/api/v1/tests/{k6_test['id']}")
        self.assertEqual(preview.status_code, 200)
        self.assertIn("127.0.0.1", preview.json()["source"])

    async def test_custom_test_in_configured_directory_is_preview_only(self) -> None:
        with TemporaryDirectory() as temp_dir:
            test_directory = Path(temp_dir)
            shutil.copyfile(
                Path(__file__).parents[1]
                / "pulsecheck"
                / "scripts"
                / "local-health-check.js",
                test_directory / "local-health-check.js",
            )
            (test_directory / "custom.js").write_text(
                "export default function () {}",
                encoding="utf-8",
            )
            settings = Settings(
                database_url="sqlite+aiosqlite://",
                redis_url="redis://127.0.0.1:6379/0",
                tests_dir=test_directory,
            )
            app = create_app(settings, queue_pool=FakeQueue(), create_schema=True)
            async with app.router.lifespan_context(app):
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://127.0.0.1",
                ) as client:
                    catalog = (await client.get("/api/v1/tests")).json()["tests"]
                    custom = next(test for test in catalog if test["path"] == "custom.js")
                    preview = await client.get(f"/api/v1/tests/{custom['id']}")
                    rejected_run = await client.post(
                        "/api/v1/runs",
                        json={
                            "tool": "k6",
                            "test_id": custom["id"],
                            "virtual_users": 1,
                            "duration_seconds": 5,
                        },
                    )

            self.assertEqual(preview.status_code, 200)
            self.assertIn("export default", preview.json()["source"])
            self.assertEqual(rejected_run.status_code, 422)

    async def test_test_library_folder_can_be_changed_in_local_mode(self) -> None:
            with TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                initial_directory = root / "initial"
                selected_directory = root / "selected"
                initial_directory.mkdir()
                selected_directory.mkdir()
                (initial_directory / "initial.js").write_text(
                    "export default function () {}",
                    encoding="utf-8",
                )
                shutil.copyfile(
                    Path(__file__).parents[1]
                    / "pulsecheck"
                    / "scripts"
                    / "local-health-check.js",
                    selected_directory / "local-health-check.js",
                )
                (selected_directory / "selected.jmx").write_text(
                    "<jmeterTestPlan />",
                    encoding="utf-8",
                )
                settings = Settings(
                    database_url=URL.create(
                        "sqlite+aiosqlite",
                        database=str(root / "runs.db"),
                    ).render_as_string(hide_password=False),
                    redis_url=None,
                    tests_dir=initial_directory,
                )
                app = create_app(settings)

                async with app.router.lifespan_context(app):
                    async with AsyncClient(
                        transport=ASGITransport(app=app),
                        base_url="http://127.0.0.1",
                    ) as client:
                        changed = await client.put(
                            "/api/v1/tests/library",
                            json={"path": str(selected_directory)},
                        )
                        catalog = await client.get("/api/v1/tests")
                        approved_test = next(
                            test for test in catalog.json()["tests"] if test["runnable"]
                        )
                        with patch(
                            "pulsecheck.worker.run_k6",
                            return_value=RunMetrics(1, 2.0, 3.0, 0.0),
                        ) as run_k6:
                            queued = await client.post(
                                "/api/v1/runs",
                                json={
                                    "tool": "k6",
                                    "test_id": approved_test["id"],
                                    "virtual_users": 1,
                                    "duration_seconds": 1,
                                },
                            )
                            self.assertEqual(queued.status_code, 202, queued.text)
                            for _ in range(50):
                                run = await client.get(
                                    f"/api/v1/runs/{queued.json()['id']}"
                                )
                                self.assertEqual(run.status_code, 200, run.text)
                                if run.json()["status"] == "COMPLETED":
                                    break
                                await asyncio.sleep(0.05)
                        invalid = await client.put(
                            "/api/v1/tests/library",
                            json={"path": str(root / "missing")},
                        )
                        unchanged = await client.get("/api/v1/tests")

                self.assertEqual(changed.status_code, 200)
                self.assertEqual(Path(changed.json()["path"]), selected_directory)
                self.assertEqual(queued.status_code, 202)
                self.assertEqual(run.json()["status"], "COMPLETED")
                run_k6.assert_called_once()
                self.assertEqual(
                    Path(run_k6.call_args.args[1]),
                    selected_directory / "local-health-check.js",
                )
                self.assertEqual(catalog.json()["directory"], str(selected_directory))
                self.assertEqual(len(catalog.json()["tests"]), 2)
                self.assertEqual(invalid.status_code, 422)
                self.assertEqual(unchanged.json()["directory"], str(selected_directory))

    async def test_jmeter_test_folder_is_independent_and_used_for_runs(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            jmeter_directory = root / "jmeter"
            nested_directory = jmeter_directory / "regression" / "smoke"
            nested_directory.mkdir(parents=True)
            scripts_directory = Path(__file__).parents[1] / "pulsecheck" / "scripts"
            shutil.copyfile(
                scripts_directory / "local-health-check.jmx",
                jmeter_directory / "local-health-check.jmx",
            )
            shutil.copyfile(
                scripts_directory / "jmeter-basics-local.jmx",
                nested_directory / "jmeter-basics-local.jmx",
            )
            shutil.copyfile(
                scripts_directory / "local-health-check.jmx",
                nested_directory / "local-health-check.jmx",
            )
            settings = Settings(
                database_url=URL.create(
                    "sqlite+aiosqlite",
                    database=str(root / "runs.db"),
                ).render_as_string(hide_password=False),
                redis_url=None,
                tests_dir=scripts_directory,
            )
            app = create_app(settings)

            async with app.router.lifespan_context(app):
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://127.0.0.1",
                ) as client:
                    changed = await client.put(
                        "/api/v1/tests/library",
                        json={
                            "tool": "jmeter",
                            "path": str(jmeter_directory),
                        },
                    )
                    jmeter_catalog = await client.get(
                        "/api/v1/tests?tool=jmeter"
                    )
                    k6_catalog = await client.get("/api/v1/tests?tool=k6")
                    jmeter_tests = jmeter_catalog.json()["tests"]
                    nested_test = next(
                        test
                        for test in jmeter_tests
                        if test["path"] == "regression/smoke/jmeter-basics-local.jmx"
                    )
                    nested_runnable_test = next(
                        test
                        for test in jmeter_tests
                        if test["path"] == "regression/smoke/local-health-check.jmx"
                    )
                    preview = await client.get(
                        f"/api/v1/tests/{nested_test['id']}?tool=jmeter"
                    )
                    self.assertTrue(nested_runnable_test["runnable"])
                    with patch(
                        "pulsecheck.worker.run_jmeter",
                        return_value=RunMetrics(1, 2.0, 3.0, 0.0),
                    ) as run_jmeter:
                        queued = await client.post(
                            "/api/v1/runs",
                            json={
                                "tool": "jmeter",
                                "test_id": nested_runnable_test["id"],
                                "virtual_users": 1,
                                "duration_seconds": 1,
                            },
                        )
                        self.assertEqual(queued.status_code, 202, queued.text)
                        for _ in range(50):
                            run = await client.get(
                                f"/api/v1/runs/{queued.json()['id']}"
                            )
                            self.assertEqual(run.status_code, 200, run.text)
                            if run.json()["status"] == "COMPLETED":
                                break
                            await asyncio.sleep(0.05)

            self.assertEqual(changed.status_code, 200, changed.text)
            self.assertEqual(
                Path(jmeter_catalog.json()["directory"]),
                jmeter_directory,
            )
            self.assertTrue(all(test["tool"] == "jmeter" for test in jmeter_tests))
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertIn("jmeterTestPlan", preview.json()["source"])
            self.assertEqual(Path(k6_catalog.json()["directory"]), scripts_directory)
            self.assertTrue(
                all(test["tool"] == "k6" for test in k6_catalog.json()["tests"])
            )
            self.assertEqual(run.json()["status"], "COMPLETED")
            run_jmeter.assert_called_once()
            self.assertEqual(
                Path(run_jmeter.call_args.args[1]),
                nested_directory / "local-health-check.jmx",
            )

    async def test_external_worker_requires_environment_configured_test_folder(self) -> None:
            response = await self.client.put(
                "/api/v1/tests/library",
                json={"path": "C:\\performance-tests"},
            )
            self.assertEqual(response.status_code, 409)

    async def test_local_mode_runs_without_redis_or_postgres(self) -> None:
        with TemporaryDirectory() as temp_dir:
            database_url = URL.create(
                "sqlite+aiosqlite",
                database=str(Path(temp_dir) / "runs.db"),
            ).render_as_string(hide_password=False)
            settings = Settings(database_url=database_url, redis_url=None)
            app = create_app(settings)

            async with app.router.lifespan_context(app):
                self.assertFalse(app.state.uses_arq)
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://127.0.0.1",
                ) as client:
                    with patch(
                        "pulsecheck.worker.run_k6",
                        return_value=RunMetrics(1, 2.0, 3.0, 0.0),
                    ):
                        response = await client.post(
                            "/api/v1/runs",
                            json={
                                "tool": "k6",
                                "virtual_users": 1,
                                "duration_seconds": 5,
                            },
                        )
                        self.assertEqual(response.status_code, 202)
                        run_id = response.json()["id"]

                        for _ in range(50):
                            result = await client.get(f"/api/v1/runs/{run_id}")
                            self.assertEqual(result.status_code, 200, result.text)
                            if result.json()["status"] == "COMPLETED":
                                break
                            await asyncio.sleep(0.05)

                    self.assertEqual(result.json()["status"], "COMPLETED")
                    self.assertEqual(result.json()["metrics"]["requests"], 1)

    async def test_create_run_persists_and_enqueues_job(self) -> None:
        test_catalog = (await self.client.get("/api/v1/tests")).json()["tests"]
        default_test = next(
            test for test in test_catalog if test["tool"] == "k6" and test["runnable"]
        )
        response = await self.client.post(
            "/api/v1/runs",
            json={
                "tool": "k6",
                "virtual_users": 2,
                "duration_seconds": 10,
            },
        )
        self.assertEqual(response.status_code, 202)
        run = response.json()
        self.assertEqual(run["status"], "QUEUED")
        self.assertEqual(run["scenario_id"], default_test["id"])
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        self.assertEqual(self.queue.jobs[0][0], "execute_run")
        self.assertEqual(self.queue.jobs[0][1], (run["id"],))

        persisted = await self.client.get(f"/api/v1/runs/{run['id']}")
        history = await self.client.get("/api/v1/runs")
        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(persisted.json()["id"], run["id"])
        self.assertEqual(history.json()["runs"][0]["id"], run["id"])

    async def test_arbitrary_targets_and_out_of_bound_settings_are_rejected(self) -> None:
        response = await self.client.post(
            "/api/v1/runs",
            json={
                "tool": "k6",
                "virtual_users": 4,
                "duration_seconds": 5,
                "target_url": "https://example.com",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.queue.jobs, [])

    async def test_pending_queue_limit_is_enforced(self) -> None:
        payload = {"tool": "jmeter", "virtual_users": 1, "duration_seconds": 5}
        self.assertEqual((await self.client.post("/api/v1/runs", json=payload)).status_code, 202)
        self.assertEqual((await self.client.post("/api/v1/runs", json=payload)).status_code, 202)
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        response = await self.client.post("/api/v1/runs", json=payload)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(self.queue.jobs), 2)

    async def test_queue_outage_keeps_run_queued_for_outbox_retry(self) -> None:
        self.queue.fail = True
        response = await self.client.post(
            "/api/v1/runs",
            json={"tool": "k6", "virtual_users": 1, "duration_seconds": 5},
        )
        self.assertEqual(response.status_code, 202)
        await dispatch_outbox_once(
            self.app.state.session_factory,
            self.queue,
        )
        run = (await self.client.get("/api/v1/runs")).json()["runs"][0]
        self.assertEqual(run["status"], "QUEUED")
        async with self.app.state.session_factory() as session:
            outbox_message = await session.scalar(
                select(OutboxMessage).where(OutboxMessage.run_id == run["id"])
            )
        self.assertIsNotNone(outbox_message)
        self.assertGreaterEqual(outbox_message.attempts, 1)
        self.assertEqual(outbox_message.last_error, "queue unavailable")
        self.assertIsNotNone(outbox_message.next_attempt_at)


if __name__ == "__main__":
    unittest.main()
