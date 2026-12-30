"""Opt-in local integration tests using real load engines and OS keyring."""

import asyncio
import json
import os
import socket
import threading
import time
import unittest
from base64 import b64encode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

from httpx import ASGITransport, AsyncClient
from playwright.async_api import async_playwright
from sqlalchemy import select
from sqlalchemy.engine import URL
import uvicorn

from pulsecheck.config import Settings
from pulsecheck.credential_vault import delete_keyring_credentials
from pulsecheck.jmeter_runner import run_jmeter
from pulsecheck.k6_runner import RunSettings, run_k6
from pulsecheck.models import OAuthProfile
from pulsecheck.web import create_app


class _Target(BaseHTTPRequestHandler):
    observed_authorizations: list[str] = []

    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        raw_body = self.rfile.read(length).decode("utf-8")
        if self.path == "/echo":
            valid = (
                self.headers.get("Authorization") == "Bearer synthetic-token"
                and json.loads(raw_body) == {"text": "${__groovy(1+1)}"}
            )
            self.send_response(200 if valid else 400)
            self.end_headers()
            return
        fields = parse_qs(raw_body)
        expected = "Basic " + b64encode(b"test-client:test-secret").decode("ascii")
        valid = (
            self.path == "/token"
            and fields.get("grant_type") == ["client_credentials"]
            and self.headers.get("Authorization") == expected
        )
        body = json.dumps(
            {"access_token": "synthetic-token", "token_type": "Bearer"} if valid else {}
        ).encode("utf-8")
        self.send_response(200 if valid else 400)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.observed_authorizations.append(self.headers.get("Authorization", ""))
        valid = (
            self.path == "/health"
            and self.headers.get("Authorization") == "Bearer synthetic-token"
        )
        self.send_response(200 if valid else 401)
        self.end_headers()
        self.wfile.write(b"ok")


@unittest.skipUnless(
    os.environ.get("PULSECHECK_RUN_LOCAL_INTEGRATION") == "1",
    "Set PULSECHECK_RUN_LOCAL_INTEGRATION=1 to run real local engines and keyring.",
)
class LocalEngineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_browser_creates_and_deletes_keyring_profile(self) -> None:
        with TemporaryDirectory() as directory:
            database_url = URL.create(
                "sqlite+aiosqlite", database=str(Path(directory) / "browser.db")
            ).render_as_string(hide_password=False)
            app = create_app(Settings(database_url=database_url), create_schema=True)
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                for _ in range(100):
                    if server.started:
                        break
                    if task.done():
                        await task
                    await asyncio.sleep(0.05)
                self.assertTrue(server.started, "Local browser test server did not start.")
                async with async_playwright() as playwright:
                    browser = await playwright.chromium.launch(headless=True)
                    try:
                        page = await browser.new_page()
                        await page.goto(f"http://127.0.0.1:{port}/")
                        await page.locator("[data-view-target='oauth']").click()
                        self.assertTrue(await page.locator("#oauth-password-fields").is_hidden())
                        await page.locator("#oauth-grant-type").select_option("password")
                        self.assertTrue(await page.locator("#oauth-password-fields").is_visible())
                        await page.locator("#oauth-grant-type").select_option("client_credentials")
                        await page.locator("#oauth-name").fill("Browser integration")
                        await page.locator("#oauth-token-url").fill("http://127.0.0.1:8080/token")
                        await page.locator("#oauth-client-id").fill("synthetic-client")
                        await page.locator("#oauth-client-secret").fill("synthetic-secret")
                        await page.locator("#save-oauth").click()
                        await page.get_by_text("OAuth profile saved.", exact=True).wait_for()
                        response = await page.request.get(
                            f"http://127.0.0.1:{port}/api/v1/oauth-profiles"
                        )
                        self.assertEqual(response.status, 200)
                        profiles = (await response.json())["profiles"]
                        self.assertEqual(profiles[0]["grant_type"], "client_credentials")
                        self.assertEqual(profiles[0]["credential_store"], "keyring")
                        self.assertNotIn("synthetic-secret", json.dumps(profiles))
                    finally:
                        await browser.close()
            finally:
                if server.started:
                    async with app.state.session_factory() as session:
                        profiles = (await session.scalars(select(OAuthProfile))).all()
                        for profile in profiles:
                            delete_keyring_credentials(profile.credentials_encrypted)
                server.should_exit = True
                await task
                listener.close()

    async def test_real_engines_follow_stages_and_think_time(self) -> None:
        hits: list[float] = []

        class Health(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                del format, args

            def do_GET(self) -> None:
                hits.append(time.monotonic())
                self.send_response(200)
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Health)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        settings = RunSettings(
            virtual_users=4,
            duration_seconds=16,
            target_url=f"http://127.0.0.1:{server.server_port}/health",
            think_time_ms=200,
            # 1 user for 8 seconds, then 4 users for 8 seconds.
            stages=((1, 1), (7, 1), (1, 4), (7, 4)),
        )
        try:
            for runner in (run_k6, run_jmeter):
                with self.subTest(runner=runner.__name__):
                    hits.clear()
                    metrics = await asyncio.to_thread(runner, settings)
                    self.assertEqual(metrics.failed_request_rate, 0)
                    # Windows are anchored to both ends: engines take a while to start.
                    first, last = hits[0], hits[-1]
                    low = sum(1 <= hit - first < 4 for hit in hits)
                    high = sum(1 <= last - hit < 4 for hit in hits)
                    # About 5/s for one user and 20/s for four.
                    self.assertTrue(8 <= low <= 20, low)
                    self.assertTrue(40 <= high <= 66, high)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    async def test_real_engines_stop_sending_load_when_cancelled(self) -> None:
        hits: list[float] = []

        class Health(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                del format, args

            def do_GET(self) -> None:
                hits.append(time.monotonic())
                self.send_response(200)
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Health)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            with TemporaryDirectory() as directory:
                database_url = URL.create(
                    "sqlite+aiosqlite", database=str(Path(directory) / "cancel.db")
                ).render_as_string(hide_password=False)
                app = create_app(
                    Settings(database_url=database_url, allowed_target_origins=(origin,)),
                    create_schema=True,
                )
                async with app.router.lifespan_context(app):
                    async with AsyncClient(
                        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
                    ) as client:
                        environment = (await client.post("/api/v1/environments", json={
                            "name": "cancel", "base_url": origin, "description": "",
                        })).json()
                        service = (await client.post("/api/v1/services", json={
                            "name": "cancel", "description": "",
                            "base_urls": [{
                                "environment_id": environment["id"], "base_url": origin,
                            }],
                        })).json()
                        endpoint = (await client.post(
                            f"/api/v1/services/{service['id']}/endpoints",
                            json={"name": "health", "path": "/health", "method": "GET"},
                        )).json()
                        for tool in ("k6", "jmeter"):
                            with self.subTest(tool=tool):
                                hits.clear()
                                run = (await client.post("/api/v1/runs", json={
                                    "tool": tool, "environment_id": environment["id"],
                                    "endpoint_id": endpoint["id"], "virtual_users": 1,
                                    "duration_seconds": 60,
                                })).json()
                                for _ in range(120):
                                    if hits:
                                        break
                                    await asyncio.sleep(0.25)
                                self.assertTrue(hits, "The engine never reached the target.")
                                url = f"/api/v1/runs/{run['id']}"
                                await client.post(url + "/cancel")
                                for _ in range(60):
                                    await asyncio.sleep(0.25)
                                    run = (await client.get(url)).json()
                                    if run["status"] != "RUNNING":
                                        break
                                self.assertEqual(run["status"], "CANCELLED")
                                await asyncio.sleep(1)
                                stopped_at = len(hits)
                                await asyncio.sleep(2)
                                self.assertEqual(len(hits), stopped_at)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    async def test_real_engines_use_keyring_client_credentials(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Target)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            with TemporaryDirectory() as directory:
                database_url = URL.create(
                    "sqlite+aiosqlite", database=str(Path(directory) / "integration.db")
                ).render_as_string(hide_password=False)
                app = create_app(
                    Settings(database_url=database_url, allowed_target_origins=(origin,)),
                    create_schema=True,
                )
                async with app.router.lifespan_context(app):
                    async with AsyncClient(
                        transport=ASGITransport(app=app), base_url="http://127.0.0.1"
                    ) as client:
                        async def post(path: str, data: dict) -> dict:
                            response = await client.post(path, json=data)
                            self.assertLess(response.status_code, 300, response.text)
                            return response.json()

                        environment = await post("/api/v1/environments", {
                            "name": "integration", "base_url": origin, "description": "",
                        })
                        profile = await post("/api/v1/oauth-profiles", {
                            "name": "integration",
                            "token_url": origin + "/token",
                            "grant_type": "client_credentials",
                            "credential_store": "keyring",
                            "client_id": "test-client",
                            "client_secret": "test-secret",
                        })
                        async with app.state.session_factory() as session:
                            record = await session.get(OAuthProfile, profile["id"])
                            self.assertIsNotNone(record)
                            reference = record.credentials_encrypted
                        try:
                            service = await post("/api/v1/services", {
                                "name": "integration", "description": "",
                                "default_oauth_profile_id": profile["id"],
                                "base_urls": [{
                                    "environment_id": environment["id"], "base_url": origin,
                                }],
                            })
                            endpoint = await post(
                                f"/api/v1/services/{service['id']}/endpoints",
                                {"name": "health", "path": "/health", "method": "GET"},
                            )
                            post_endpoint = await post(
                                f"/api/v1/services/{service['id']}/endpoints",
                                {"name": "echo", "path": "/echo", "method": "POST",
                                 "request_body": {"text": "${__groovy(1+1)}"}},
                            )
                            for tool, request_endpoint in product(
                                ("k6", "jmeter"), (endpoint, post_endpoint)
                            ):
                                with self.subTest(tool=tool, endpoint=request_endpoint["name"]):
                                    run = await post("/api/v1/runs", {
                                        "tool": tool, "environment_id": environment["id"],
                                        "endpoint_id": request_endpoint["id"], "virtual_users": 1,
                                        "duration_seconds": 2, "confirm_non_get": True,
                                    })
                                    for _ in range(120):
                                        await asyncio.sleep(0.25)
                                        response = await client.get(f"/api/v1/runs/{run['id']}")
                                        self.assertEqual(response.status_code, 200, response.text)
                                        run = response.json()
                                        if run["status"] in {"COMPLETED", "FAILED"}:
                                            break
                                    self.assertEqual(run["status"], "COMPLETED", run["error_message"])
                                    self.assertGreater(run["metrics"]["requests"], 0)
                                    self.assertEqual(
                                        run["metrics"]["failed_request_rate"], 0,
                                        f"Sample failures: {run['metrics']['error_breakdown']}; "
                                        f"synthetic authorizations: {_Target.observed_authorizations}",
                                    )
                        finally:
                            delete_keyring_credentials(reference)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
