"""Disposable end-to-end check of saved scenarios with real k6 and JMeter."""

import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from pulsecheck.jmeter_runner import run_jmeter
from pulsecheck.k6_runner import RunSettings, run_k6


class _Flow(BaseHTTPRequestHandler):
    lock = threading.Lock()
    requests: list[tuple[str, str, str]] = []

    def log_message(self, format: str, *args: object) -> None:
        del format, args

    def _reply(self, status: int, body: object, headers: dict[str, str] | None = None) -> None:
        content = json.dumps(body).encode("utf-8")
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.lock:
            self.requests.append((self.path, body["user"], body["note"]))
        self._reply(
            201,
            {"token": f"token-{body['user']}", "items": [{"id": 7}], "user": body["user"]},
            {"X-Trace-Id": f"trace {body['user']}", "Set-Cookie": "session=abc; Path=/"},
        )

    def do_GET(self) -> None:
        user = unquote(self.path.rsplit("/", 1)[-1])
        authorization = self.headers.get("Authorization", "")
        trace = self.headers.get("X-Trace", "")
        with self.lock:
            self.requests.append((self.path, authorization, trace))
        valid = (
            authorization in (f"Bearer token-{user}", "Bearer oauth-token")
            and trace == f"trace {user}"
            and self.headers.get("Cookie") == "session=abc"
        )
        self._reply(200 if valid else 401, {"result": "found" if valid else "denied"})


def _plan(origin: str, **overrides: object) -> dict:
    def step(name: str, method: str, path: str, **extra: object) -> dict:
        return {
            "name": name, "method": method, "url": origin + path, "path_suffix": "",
            "headers": {}, "body": None, "extract": [], "expect_status": None,
            "expect_text": None, "token": None, **extra,
        }

    login = step(
        "1. Login", "POST", "/login", expect_status=201,
        body={"user": "{{user}}", "note": "${__groovy(1+1)} {{region}}"},
        extract=[
            {"name": "token", "source": "json", "selector": "$.token"},
            {"name": "item", "source": "json", "selector": "$.items[0].id"},
            {"name": "trace", "source": "header", "selector": "x-trace-id"},
        ],
    )
    search = step(
        "2. Search", "GET", "/search", path_suffix="/{{item}}/{{user}}",
        headers={"Authorization": "Bearer {{token}}", "X-Trace": "{{trace}}"},
        expect_text="found",
    )
    return {
        "name": "Flow",
        "variables": {"region": "west"},
        "data": [{"user": "ann"}, {"user": "bo b"}],
        "steps": [login, {**search, **overrides}],
    }


@unittest.skipUnless(
    os.getenv("PULSECHECK_RUN_LOCAL_INTEGRATION") == "1",
    "Set PULSECHECK_RUN_LOCAL_INTEGRATION=1 to run real local integrations.",
)
class ScenarioEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        _Flow.requests = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Flow)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.origin = f"http://127.0.0.1:{server.server_address[1]}"

    def _run(self, runner, plan: dict, **settings: object):
        _Flow.requests = []
        return runner(RunSettings(
            virtual_users=2, duration_seconds=5, target_url=self.origin + "/login",
            http_method="POST", think_time_ms=200, scenario=plan, **settings,
        ))

    def test_values_pass_between_steps(self) -> None:
        for runner in (run_k6, run_jmeter):
            with self.subTest(runner=runner.__name__):
                metrics = self._run(runner, _plan(self.origin))
                self.assertGreater(metrics.requests, 4)
                self.assertEqual(metrics.failed_request_rate, 0, metrics.details["error_breakdown"])
                logins = [request for request in _Flow.requests if request[0] == "/login"]
                searches = [request for request in _Flow.requests if request[0] != "/login"]
                self.assertEqual({user for _, user, _ in logins}, {"ann", "bo b"})
                self.assertEqual({note for _, _, note in logins}, {"${__groovy(1+1)} west"})
                self.assertEqual({path for path, _, _ in searches}, {"/search/7/ann", "/search/7/bo%20b"})

    def test_oauth_token_is_sent_for_its_step(self) -> None:
        plan = _plan(self.origin, headers={"X-Trace": "{{trace}}"}, token=0)
        for runner in (run_k6, run_jmeter):
            with self.subTest(runner=runner.__name__):
                metrics = self._run(runner, plan, access_tokens=("oauth-token",))
                self.assertEqual(metrics.failed_request_rate, 0, metrics.details["error_breakdown"])

    def test_failures_are_reported_and_end_the_iteration(self) -> None:
        def broken_login(**change: object) -> dict:
            plan = _plan(self.origin)
            plan["steps"][0].update(change)
            return plan

        cases = (
            ("wrong status", broken_login(expect_status=200), "201", False),
            (
                "missing value",
                broken_login(extract=[{"name": "token", "source": "json", "selector": "$.absent"}]),
                "check_failed", False,
            ),
            ("missing text", _plan(self.origin, expect_text="absent"), "check_failed", True),
            ("unsafe path", _plan(self.origin, path_suffix="/{{dots}}"), "check_failed", False),
            ("rejected", _plan(self.origin, headers={}), "401", True),
        )
        for runner in (run_k6, run_jmeter):
            for name, plan, code, reaches_search in cases:
                with self.subTest(runner=runner.__name__, case=name):
                    plan["variables"]["dots"] = ".."
                    metrics = self._run(runner, plan)
                    self.assertEqual(set(metrics.details["error_breakdown"]), {code})
                    self.assertGreater(metrics.failed_request_rate, 0)
                    self.assertEqual(
                        any(path != "/login" for path, _, _ in _Flow.requests), reaches_search
                    )


if __name__ == "__main__":
    unittest.main()
