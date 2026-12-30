# PulseCheck performance workspace

PulseCheck is a local-first Python web application for managing approved microservice endpoints, launching bounded k6 or Apache JMeter performance checks, and reviewing persisted run history. The browser workspace also generates Playwright API tests, launches Playwright browser codegen, exports simple test plans, and optionally exports application telemetry over OTLP.

## Software requirements

The required software depends on which PulseCheck features you use. Install the load engine on the machine that executes runs, and install the browser recorder's Chromium binary on the machine running the PulseCheck API.

| Setup | Required software | Where it is needed |
| --- | --- | --- |
| Local UI and API | Python 3.12 or newer, the Python dependencies installed from this repository, and a web browser | Developer workstation |
| k6 performance runs | k6 CLI | Local app host in local mode; worker host in distributed mode |
| JMeter performance runs | Java runtime compatible with the selected Apache JMeter release, plus the JMeter CLI | Local app host in local mode; worker host in distributed mode |
| Playwright browser recording | Python Playwright dependency and its Chromium browser installation | PulseCheck API host; the recorder launches Chromium on that machine |
| Default local persistence | SQLite, included with Python; no separate database service | Local app host |
| Optional multi-process deployment | Python 3.12+ and project dependencies on both API and worker hosts; PostgreSQL; Redis when using Redis/ARQ; matching test-library paths and runtime configuration | API and worker hosts, plus database/queue services |

k6 and JMeter are alternatives: Java and JMeter are not needed if you only run k6 tests; k6 is not needed if you only run JMeter tests. In distributed mode, the API host does not need the load-engine binaries unless it also executes runs; the worker host does. Chromium is only needed for browser recording, not for the Playwright API-script generator or normal UI use. The project is not yet safe for unauthenticated shared or public deployment; see [Current boundaries and operational notes](#current-boundaries-and-operational-notes) before placing it on a server.

## Product capabilities

```text
Test Explorer       Browse and preview .js/.jmx plans; only approved plan contents can run.
Scenario Designer   Export a bounded local plan; save multi-step scenarios for Run Setup.
Environments        Manage named environment origins.
Services & Endpoints
                    Map services to one base URL per environment and save reusable paths,
                    HTTP methods, optional JSON bodies, and OAuth overrides.
OAuth Profiles      Store client-credentials or password-grant credentials in the OS keyring or encrypted database.
Engine Setup        Configure local k6 and JMeter launcher paths.
Run Setup           Queue an approved test against the local health check or saved endpoint.
Reporting           Review recent run metrics and download the visible history as CSV.
Playwright          Generate Python APIRequestContext tests or launch browser codegen.
```

## Architecture and execution modes

```text
Browser UI (Jinja2 templates, JavaScript, CSS)
                     |
                     v
             FastAPI async API  ---- optional OTLP HTTP/protobuf ----> Collector
                     |
                     v
       SQLAlchemy async persistence
          |                       |
          v                       v
 SQLite, local mode        PostgreSQL, distributed mode
          |                       |
 DB-polling local worker    run_outbox -> Redis/ARQ queue
          |                       |
          +-----------+-----------+
                      v
               k6 or JMeter CLI
                      |
                      v
        normalized summary metrics -> run record / reports
```

The default local mode uses SQLite and an in-process worker task. The API commits each run to the database; the worker polls for queued work and runs one test at a time. No Redis, PostgreSQL, Docker, or separate worker process is needed.

The optional distributed mode uses PostgreSQL, Redis, and ARQ. The API commits a run and an outbox message in the same database transaction. An outbox dispatcher retries queue publication; a separately started ARQ worker executes jobs with one concurrent job. Configure the same database, queue, allow-list, test library paths, encryption key, and telemetry settings in the API and worker processes.

HTTP request handling and database work are asynchronous. The k6/JMeter subprocess and OAuth token request run outside the event loop. Raw per-request samples are temporary; the worker stores aggregate run metrics and one-second buckets with the run.

## Run lifecycle

1. Choose k6 or JMeter and select an approved plan from that engine's test library.
2. Select an environment and optionally a saved service endpoint. PulseCheck joins that environment's service base URL with the endpoint path; clients cannot submit an arbitrary run URL.
3. The browser asks for confirmation before non-local targets and non-GET methods. The API validates the run limits, endpoint mapping, origin allow-list, and required non-GET confirmation.
4. The API stores a run snapshot: engine, plan ID, environment and endpoint names, target URL, method, body, OAuth profile reference, VUs, duration, and lifecycle timestamps. External mode also creates an outbox record atomically.
5. The worker rechecks that the target remains allow-listed, the request body is valid bounded JSON, and the selected plan is still approved. If OAuth is configured, it obtains a short-lived token immediately before execution.
6. The selected engine runs the approved local plan as a child process. The runner parses its summary output; the worker stores normalized metrics or a bounded error message and marks the run completed or failed.
7. The UI refreshes persisted run history. Reporting summarizes the latest 50 runs; selecting a run shows its status and metrics.

## Source map for contributors

| Area | Main files | Responsibility |
| --- | --- | --- |
| App startup and HTTP API | `pulsecheck/web.py`, `pulsecheck/__main__.py` | FastAPI app, UI/static serving, route validation, local/distributed lifespan, run creation |
| Configuration and safety | `pulsecheck/config.py`, `pulsecheck/limits.py`, `pulsecheck/target_policy.py` | Environment configuration, hard workload ceilings, safe origins and paths |
| Request/response types | `pulsecheck/schemas.py` | Strict Pydantic validation and API response shapes |
| Persistence | `pulsecheck/models.py`, `pulsecheck/database.py`, `pulsecheck/migrations/` | SQLAlchemy models, SQLite startup upgrades, Alembic schema history |
| Queueing | `pulsecheck/dispatcher.py`, `pulsecheck/worker.py` | Transactional outbox dispatch, local DB polling, ARQ execution, run state transitions |
| Load engines | `pulsecheck/k6_runner.py`, `pulsecheck/jmeter_runner.py` | CLI discovery, bounded arguments, subprocess lifecycle, metric parsing |
| Plan catalog/conversion | `pulsecheck/test_catalog.py`, `pulsecheck/plan_builder.py`, `pulsecheck/jmx_converter.py` | Test discovery and approval, source export, supported JMX-to-k6 conversion |
| Credentials | `pulsecheck/credential_vault.py`, `pulsecheck/oauth.py` | OS keyring or Fernet storage and allow-listed OAuth token acquisition |
| Playwright | `pulsecheck/playwright_integration.py` | API script generation and local browser-codegen subprocess management |
| Telemetry | `pulsecheck/telemetry.py` | Optional OTLP traces, metrics, and application logs |
| UI | `pulsecheck/templates/index.html`, `pulsecheck/static/app.js`, `pulsecheck/static/app.css` | Workspace markup, browser interactions, SVG charts, responsive styling |
| Tests | `tests/` | Unit and API tests using temporary/in-memory SQLite and mocked external processes |

When adding run behavior, keep validation consistent across `schemas.py`, `web.py`, `worker.py`, and the engine runner. Persist new run inputs in the run snapshot and database migration, update the UI and API tests, and preserve the worker's independent target and test-approval checks. Add database changes as a new Alembic revision; SQLite startup upgrades belong in `database.py` when the migration needs SQLite-specific handling.

## Scope and safety

- The approved bundled k6 and JMeter scenarios can call the local `/health` endpoint or a configured service endpoint. Service targets are assembled from environment-specific base URLs and saved endpoint paths; arbitrary run URLs are not accepted.
- Service and OAuth token origins must be explicitly allow-listed in `PULSECHECK_ALLOWED_TARGETS`. Run targets are revalidated when queued and by the worker, redirects are disabled, and runs default to a ceiling of 50 virtual users and 300 seconds.
- Non-local targets require browser confirmation. All non-GET methods require confirmation too; endpoint request bodies are optional JSON capped at 64 KiB.
- OAuth supports client credentials and the deprecated password grant (use the latter only with a trusted identity provider). Credentials may be stored in a supported OS keyring or encrypted in the database with Fernet. Access tokens are temporary and passed to the runner through its process environment.
- The Engine Setup view can configure the local k6 and JMeter launcher paths. These launchers execute local processes, so keep PulseCheck bound to loopback and do not expose it to a network.
- Requests are capped by `PULSECHECK_MAX_VIRTUAL_USERS` (default 50, hard maximum 50) and `PULSECHECK_MAX_DURATION_SECONDS` (default 300, hard maximum 300); each iteration has a one-second pause. Runs are still executed one at a time.
- k6 remains the high-throughput load backend alongside JMeter; the k6 binary is internally Go-based, but PulseCheck adds no Go source code.
- The database limits the number of queued or active runs to 20.
- The web server binds to loopback (`127.0.0.1`) by default.
- The browser asks for confirmation before non-local or non-GET runs. The API independently enforces the origin allow-list and requires a confirmation flag for non-GET runs; non-local confirmation is a UI guard, not authentication.
- There is currently **no user authentication or authorization**. Do not expose this service to a network or use it for team access until an approved OIDC/SSO integration, role checks, audit logging, and deployment security review are implemented.
- The bundled health check is intentionally narrow. It does not test Beeceptor, AWS, EKS, or mortgage-specific workflows.

## Prerequisites

- Python 3.12+
- k6 installed (the Windows default `C:\Program Files\k6\k6.exe` path or a `k6` executable on `PATH`) to use k6
- Apache JMeter and Java installed, with `jmeter` available on `PATH`, to use JMeter
- Chromium installed for the local Playwright browser recorder

The `pyproject.toml` pins the direct Python dependencies. The default local setup does not require Docker, PostgreSQL, or Redis.

Install the Playwright Chromium browser once after setting up the Python environment:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

## Start PulseCheck locally

From the project root, run the setup script using Python 3.12 or newer. It creates `.venv`, installs the Python dependencies, and checks for k6, Java, and JMeter:

```powershell
py -3.12 .\setup_project.py
```

After setup, Windows users can double-click `start-pulsecheck-local.bat`.
It starts local SQLite mode at [http://127.0.0.1:8080](http://127.0.0.1:8080).
Open that address in a browser and keep the launcher window open; press Ctrl+C
to stop it. The launcher clears `DATABASE_URL` and `REDIS_URL` only in its own
process. It does not configure or install Python, k6, Java, or JMeter.

On macOS or Linux, use:

```sh
python3.12 setup_project.py
```

If you previously set external database or queue URLs, clear them in the shell before starting local mode:

```powershell
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
Remove-Item Env:REDIS_URL -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pulsecheck
```

On macOS or Linux, start it with `.venv/bin/python -m pulsecheck`.

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). The API's interactive OpenAPI page is at [http://127.0.0.1:8080/api/docs](http://127.0.0.1:8080/api/docs).

SQLite tables are created automatically. Startup also upgrades run snapshot columns in an existing local database. Run history and the service catalog are stored in `pulsecheck.db` in the project working directory. You do not need to start a separate worker.

`python -m pulsecheck` binds to `127.0.0.1:8080`. If that port is already in use, start the same app on another loopback port with Uvicorn:

```powershell
.\.venv\Scripts\python.exe -m uvicorn pulsecheck.web:app --host 127.0.0.1 --port 8081
```

Changing the web port does not change the bundled local load-test target (`http://127.0.0.1:8080/health`); it remains an independently configured target.

## Consolidated source snapshot

`source_bundle.txt` is a readable snapshot of the project's source and configuration files, with each relative file path shown above its contents. The normal folder-based source files remain authoritative; refresh the snapshot whenever those files change.

## Test Explorer

The Test Explorer keeps separate folders for k6 and JMeter. Select the engine to switch its folder and browse that engine's tests in the nested tree. In local mode, enter a different path and select **Load folder**; it applies to the selected engine for the current app session and worker. Each engine shows up to 200 tests.

By default, both engines use `pulsecheck/scripts` or the shared `PULSECHECK_TESTS_DIR`. Set per-engine variables to use independent default folders after restarting PulseCheck:

```powershell
$env:PULSECHECK_TESTS_DIR = "D:\performance-tests"
$env:PULSECHECK_K6_TESTS_DIR = "D:\performance-tests\k6"
$env:PULSECHECK_JMETER_TESTS_DIR = "D:\performance-tests\jmeter"
.\.venv\Scripts\python.exe -m pulsecheck
```

```sh
export PULSECHECK_TESTS_DIR=/home/me/performance-tests
export PULSECHECK_K6_TESTS_DIR=/home/me/performance-tests/k6
export PULSECHECK_JMETER_TESTS_DIR=/home/me/performance-tests/jmeter
.venv/bin/python -m pulsecheck
```

The explorer recursively lists `.js` and `.jmx` files in that folder and lets you preview source files up to 256 KiB. It shows at most 200 files per engine. A plan is runnable only when its engine, file name, and SHA-256 content match a built-in approval; currently the two `local-health-check` plans are approved. Exact-content copies are runnable from subfolders, while editing an approved plan makes it preview-only. Merely placing a new script in the folder does not authorize it to run.

A run uses the selected environment's `/health` path unless you select a saved service endpoint. Service targets are assembled from a configured service base URL and a safe endpoint path; arbitrary target URLs, query strings, and fragments are not accepted. The API and worker both verify the target origin against the allow-list.

The default allow-list includes `http://127.0.0.1:8080` and `http://localhost:8080`. To allow a non-local environment, explicitly add its origin (scheme, hostname, and optional port; no path) to the comma-separated variable before starting the API and worker:

```powershell
$env:PULSECHECK_ALLOWED_TARGETS = "https://perf03.example.internal,https://perf06.example.internal"
.\.venv\Scripts\python.exe -m pulsecheck
```

Only add environments you are authorized to test. The browser requires confirmation for each non-local run; the server and worker independently enforce the configured allow-list.

When using the optional external Redis/ARQ worker, configure the shared and/or per-engine test directory variables for both the API and worker before starting them; in-app folder changes are disabled in that mode.

### JMeter to k6 conversion

Select a `.jmx` file in Test Explorer and choose **Convert JMeter plan to k6** to preview and download a generated `.js` script. The converter accepts JMeter XML up to 256 KiB, at most 10,000 elements, and a nesting depth of 64. It converts the first standard Thread Group and supports bodyless `GET` samplers for the fixed `http://127.0.0.1:8080/health` endpoint plus constant timers. It converts at most 50 samplers, caps VUs at 50, caps duration or iterations at 300, and caps each constant timer at 5 seconds. Unsupported components, ramp-up, or assertions that cannot be represented are reported as warnings; samplers targeting other hosts or paths are skipped, and conversion fails if no supported local sampler remains. Generated scripts are for review and download; conversion does not execute them or add them to the test library.

### Scenario Designer

Choose **Build a test plan** in Step 2 to edit a bounded plan definition. The designer exports a Thread Group, local-health HTTP request, pacing timer, and response assertion as JMeter `.jmx` or k6 `.js` source. The target is fixed to `http://127.0.0.1:8080/health`; the plan controls include a name, VUs, duration, timer delay, and expected status code.

Exports are bounded by the configured run ceilings (at most 50 virtual users and 300 seconds), and target only `http://127.0.0.1:8080/health`. Exported files are not automatically approved for PulseCheck execution; the Test Explorer's existing approval rules still apply.

The designer also has a **Saved scenario definitions** editor. Select saved service endpoints and add them as ordered steps, then edit the JSON definition to add initial variables, checks, and extraction rules. To run it, go to **Run Setup**, choose an environment, pick it under **Saved multi-step scenario**, choose k6 or Apache JMeter, and queue it. The run uses the last saved version. Virtual users, duration, load shape, think time, and thresholds apply as usual.

Each virtual user runs the steps in order, then pauses for the think time and starts again. A step passes on any 2xx response, or on exactly `expect_status` if set; `expect_text` additionally requires that text in the response. A failed check, failed extraction, or request error skips the remaining steps of that pass. Redirects are not followed and each request times out after 10 seconds. Metrics count individual requests across all steps.

Test data can be pasted as CSV (header row of variable names, up to 1000 rows and 64 KiB); passes use the rows in round-robin order. Steps use the OAuth profile of their endpoint or service. Alternatively, an `Authorization` header may forward an extracted token, as `{{token}}` or `Bearer {{token}}`. Every step needs an allow-listed base URL for the chosen environment. Definitions and CSV data are stored unencrypted, so never put credentials or secrets in them.

Each step selects an existing `endpoint_id`. An optional `path_suffix` is appended to that endpoint's saved path. `{{name}}` references may occur in the suffix, JSON body string values, or non-reserved request headers. Extractions introduce variables for later steps, either from a simple JSON selector such as `$.customer.id` or `$.items[0]`, or from a response header such as `X-Request-ID`. Variables must be defined before use and cannot be redefined. A definition can contain up to 50 steps, 50 initial variables, 20 headers per step, and 20 extractions per step.

For example, after replacing both endpoint IDs with IDs selected from the catalog:

```json
{
  "variables": {"region": "west"},
  "steps": [
    {
      "endpoint_id": "create-endpoint-id",
      "body": {"region": "{{region}}"},
      "extract": [{"name": "order_id", "source": "json", "selector": "$.id"}]
    },
    {
      "endpoint_id": "read-endpoint-id",
      "path_suffix": "/{{order_id}}",
      "headers": {"X-Region": "{{region}}"}
    }
  ]
}
```

Definitions and initial variables are stored **unencrypted** in the application database; do not save credentials, tokens, or other secrets in them. Deleting a referenced endpoint leaves an invalid definition that must be edited before it can be saved again. The existing runnable-plan approval, target validation, and run limits are unchanged.

### Environment profiles

Use **Environments** to add, edit, and delete named origin profiles. Use **Services & Endpoints** to save services, one base URL per environment, and reusable endpoint paths with HTTP method, optional JSON body, and optional OAuth-profile override. A service can have many environment mappings and endpoints. Base URLs must use HTTP(S) and an allow-listed origin; endpoint paths are restricted to safe ASCII URL characters, and query strings and fragments are not accepted. A GET request may include a body in the catalog, but use HTTP methods and bodies according to the target API's contract.

Use **OAuth Profiles** to select client credentials or the legacy password grant and save the required credentials. New profiles can use Windows Credential Manager, macOS Keychain, or Linux Secret Service through the OS keyring; the database stores a reference, not the credential values. The API and worker must use the same OS account and access the same unlocked keyring. A missing or unsupported keyring is an error, not a fallback to database storage. Keyring storage is therefore generally unsuitable for workers on separate hosts without shared access. Wait for queued and active runs using a keyring profile to finish before replacing or deleting its credentials. When an entry is replaced or deleted, PulseCheck attempts to remove the old keyring entry; cleanup failures are logged and require manual removal.

Existing encrypted profiles remain usable. For encrypted database storage, configure `PULSECHECK_SECRET_KEY` in the process environment. Generate a key once and store it in an approved secrets manager:

```powershell
$env:PULSECHECK_SECRET_KEY = (& .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
```

```sh
export PULSECHECK_SECRET_KEY="$(.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
```

The same key must be supplied to the API and worker processes and retained for the lifetime of the encrypted records. Rotating or losing it makes existing credentials unreadable. OAuth token URL origins must also be allow-listed; remote token URLs must use HTTPS. The UI never returns stored secrets. A service may use one default OAuth profile, and individual endpoints may override it. The API obtains a short-lived access token immediately before a run and does not persist it.

Select an environment and optional service endpoint in **Run Setup**. PulseCheck snapshots the endpoint URL, method, request body, and OAuth profile reference into the run record. The worker rechecks target allow-listing and retrieves an OAuth token before starting the approved runner. Non-GET requests always require an explicit browser confirmation and server-side confirmation flag.

### Engine executable locations

Open **Engine Setup** to enter an absolute path for `k6.exe`/`k6` and the JMeter launcher (`jmeter.bat`, `jmeter.cmd`, `jmeter.exe`, `jmeter.sh`, or `jmeter`). PulseCheck checks that the file exists and has the expected launcher name. Blank paths use the normal automatic detection behavior (the standard Windows k6 location or `PATH` for k6; `PATH` for JMeter). Saved locations are stored in the application database and are read by the worker for each queued run. JMeter still requires Java.

### Reporting

Open **Reporting** to summarize the latest 50 runs, compare any two completed runs, and inspect a run's one-second buckets, HTTP status/network error breakdown, and quality gate. The table and CSV include throughput, p90/p95/p99, failure rate, and gate status. Older runs retain their original aggregates; missing detailed data is shown as unavailable.

New runs calculate percentiles with the nearest-rank method from request samples. Throughput is total requests divided by the configured run duration (requests/second); it is not the engine's wall-clock rate. One-second buckets group requests by completion time and include request and failure counts, mean latency, and p95. k6 reports `http_req_duration` (which excludes connection setup); JMeter reports sampler elapsed time, so engine results are not necessarily directly equivalent. k6's HTTP failure metric treats 2xx and 3xx as expected responses, while the JMeter plan asserts 2xx; the k6 plan also has a separate 2xx check. Errors are grouped by HTTP status or `network/other`, without storing response bodies, headers, or tokens. Raw engine sample files are temporary; aggregated details are retained with each run. There is currently no run deletion or automatic retention policy.

In **Run Setup**, optionally set maximum p90/p95/p99 latency, maximum error percentage, and minimum throughput. Each run snapshots its thresholds. A gate passes at equality, fails if any threshold is breached, and is incomplete if a required metric is unavailable. The quality-gate result is separate from execution status: a completed run can have a failed gate. k6's built-in threshold exit no longer marks execution as failed when valid results are available; only the configured PulseCheck gate determines the reported quality outcome. It does not currently enforce a CI/CD build gate.

### Load shape and think time

In **Run Setup**, open **Load shape** to choose how users arrive and how long they pause.

| Shape | Behaviour |
|---|---|
| Steady | All users for the whole duration. |
| Ramp | Ramp up over a quarter of the duration, hold, then ramp down. |
| Step | Increase users in four levels. |
| Spike | A small base load, a sudden jump to all users, then back to the base. |
| Custom | Your own stages, entered as `seconds:users` pairs such as `10:10, 40:10, 10:0`. |

Through the API, send `load_profile` with `POST /api/runs`:

```json
{
  "virtual_users": 10,
  "duration_seconds": 60,
  "load_profile": {
    "think_time_ms": 500,
    "stages": [
      {"duration_seconds": 10, "target_users": 10},
      {"duration_seconds": 40, "target_users": 10},
      {"duration_seconds": 10, "target_users": 0}
    ]
  }
}
```

Each stage moves linearly from the previous user count (starting at 0) to its target. There can be up to 10 stages; their durations must add up to `duration_seconds` and the highest target must equal `virtual_users`. Think time is 100–10000 ms (default 1000). The normal user and duration limits still apply. JMeter takes a second or two to start, which shortens the beginning of a run, so compare short JMeter and k6 runs with care. Apply migration `0012_add_run_load_profile` before upgrading PostgreSQL.

### Playwright API DSL and browser recording

Open **Playwright** to generate a Python `APIRequestContext` script from a saved service endpoint or start Playwright codegen for an allow-listed target. The generated API script makes one functional request, optionally reads a bearer token from `PULSECHECK_BEARER_TOKEN`, asserts that the response is successful, and is downloaded for review. It does not execute inside PulseCheck and is not a load-test script; saved OAuth secrets are never copied into generated code.

Browser recording launches Chromium on the machine running PulseCheck. Install the Chromium browser binary once with `python -m playwright install chromium`. By default, scripts and codegen logs are saved under `recordings/playwright`; set `PULSECHECK_PLAYWRIGHT_RECORDINGS_DIR` to use another directory. Only one recording can run at a time per app process. The live recording status is kept in process memory; generated scripts and logs are written to disk. Only an allow-listed origin and safe path can be used as the initial URL. Codegen records user interactions, so do not type secrets or personal data while recording; inspect the saved Python before running it. The recorder is not a high-volume load generator.

### OpenTelemetry

PulseCheck exports HTTP request spans/metrics, worker run spans, application logs, and aggregate load-run summary metrics over OTLP HTTP/protobuf when an endpoint is configured. Set standard OpenTelemetry environment variables before starting both the API and worker, for example:

```powershell
$env:OTEL_SERVICE_NAME = "pulsecheck"
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://127.0.0.1:4318"
.\.venv\Scripts\python.exe -m pulsecheck
```

The endpoint should be an OTLP Collector or compatible backend; PulseCheck does not bundle a collector or storage backend. Signal-specific variables such as `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`, and `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` can override the shared endpoint. PulseCheck exports its own API/worker telemetry; it does not ingest telemetry from target services or automatically instrument them. Run-summary metrics are aggregates, not time-series samples from each request. Telemetry deliberately omits request bodies, OAuth credentials/tokens, and target URLs; configure exporter headers through `OTEL_EXPORTER_OTLP_HEADERS` if the collector requires authentication, and keep those headers in the process environment.

## Configuration reference

Unset variables use the defaults shown below. Environment variables must be present in the process environment before PulseCheck starts; the app does not load a `.env` file.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./pulsecheck.db` | SQLAlchemy database URL. SQLite is local mode; PostgreSQL is used with the external worker deployment. The SQLite file is relative to the process working directory. |
| `REDIS_URL` | Unset | When set, the API dispatches run jobs through Redis/ARQ instead of starting the local database-polling worker. |
| `PULSECHECK_ALLOWED_TARGETS` | `http://127.0.0.1:8080,http://localhost:8080` | Comma-separated HTTP(S) origins (scheme, host, optional port; no path). These are the only origins permitted for service and OAuth targets. |
| `PULSECHECK_MAX_VIRTUAL_USERS` | `50` | Configurable run ceiling from 1 through the hard maximum of 50. |
| `PULSECHECK_MAX_DURATION_SECONDS` | `300` | Configurable run ceiling from 1 through the hard maximum of 300 seconds. |
| `PULSECHECK_TESTS_DIR` | `pulsecheck/scripts` | Shared initial test library directory. |
| `PULSECHECK_K6_TESTS_DIR` | Unset | Optional k6-specific initial test directory; overrides the shared directory for k6. |
| `PULSECHECK_JMETER_TESTS_DIR` | Unset | Optional JMeter-specific initial test directory; overrides the shared directory for JMeter. |
| `PULSECHECK_SECRET_KEY` | Unset | Fernet key required to encrypt/decrypt saved OAuth credentials. Keep stable and identical across API/worker processes. |
| `PULSECHECK_PLAYWRIGHT_RECORDINGS_DIR` | `<working directory>/recordings/playwright` | Destination for generated Playwright Python scripts and codegen logs. |
| `OTEL_SERVICE_NAME` | `pulsecheck` | OpenTelemetry resource service name. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Unset | Shared OTLP HTTP/protobuf base endpoint; signal-specific endpoint variables can override it. Telemetry exporters are disabled when no endpoint is configured. |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`, `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` | Unset | Optional signal-specific OTLP HTTP endpoints. |
| `OTEL_EXPORTER_OTLP_HEADERS` | Unset | Optional exporter headers for collectors that require authentication. Do not commit header values. |

The local server entry point binds to `127.0.0.1:8080`; its host and port are set in `pulsecheck/web.py`, not through an application environment variable. Use the Uvicorn CLI example above to choose another loopback port. The bundled test target remains `127.0.0.1:8080/health`.

## Optional PostgreSQL and Redis/ARQ setup

When you need a multi-process deployment, run PostgreSQL and Redis separately, set `DATABASE_URL` and `REDIS_URL`, then apply the PostgreSQL migrations:

```powershell
$env:DATABASE_URL = "postgresql+asyncpg://pulsecheck:YOUR_PASSWORD@127.0.0.1:5432/pulsecheck"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Start the API in one terminal and the ARQ worker in another. Set both environment variables in each terminal before starting its process:

```powershell
.\.venv\Scripts\python.exe -m pulsecheck
```

```powershell
.\.venv\Scripts\arq.exe pulsecheck.worker.WorkerSettings
```

Keep database credentials out of source control.

## API endpoints

- `GET /health` - health check
- `GET /api/v1/config` - target policy and run limits
- `GET /api/v1/engine-config` - configured k6 and JMeter launcher paths
- `PUT /api/v1/engine-config` - set or clear launcher paths
- `GET /api/v1/environments` - saved profiles and whether their origins are currently allow-listed
- `POST /api/v1/environments` - create a profile on an allow-listed origin
- `PUT /api/v1/environments/{id}` - update a profile
- `DELETE /api/v1/environments/{id}` - delete a profile
- `GET /api/v1/oauth-profiles` - list redacted OAuth profiles
- `POST /api/v1/oauth-profiles` - save a client-credentials or password-grant profile with a selected credential store
- `PUT /api/v1/oauth-profiles/{id}` - update a profile or replace its credentials
- `DELETE /api/v1/oauth-profiles/{id}` - delete an unused profile
- `GET /api/v1/services` - list services, environment base URLs, and endpoints
- `POST /api/v1/services` - create a service and its environment URL mappings
- `PUT /api/v1/services/{id}` - update a service and its environment URL mappings
- `DELETE /api/v1/services/{id}` - delete a service and its endpoints
- `POST /api/v1/services/{id}/endpoints` - add an endpoint
- `PUT /api/v1/services/{id}/endpoints/{endpoint_id}` - update an endpoint
- `DELETE /api/v1/services/{id}/endpoints/{endpoint_id}` - delete an endpoint
- `POST /api/v1/plans/export` - generate JMeter and k6 source from a bounded plan definition
- `GET /api/v1/scenarios` - list saved multi-request definitions
- `POST /api/v1/scenarios` - save a validated definition referencing existing endpoints
- `PUT /api/v1/scenarios/{id}` - update a definition
- `DELETE /api/v1/scenarios/{id}` - delete a definition
- `POST /api/v1/playwright/api-script` - generate a Python `APIRequestContext` script for an allow-listed target
- `POST /api/v1/playwright/recordings` - start local Playwright codegen for an allow-listed target
- `GET /api/v1/playwright/recordings/{id}` - read local recording status
- `GET /api/v1/tests?tool=k6|jmeter` - discover tests in the selected engine's folder
- `PUT /api/v1/tests/library` - change the selected engine's test folder for the local app session
- `GET /api/v1/tests/{test_id}?tool=k6|jmeter` - preview a test source file for the selected engine
- `POST /api/v1/tests/convert-to-k6` - convert a JMeter test ID into bounded local-target k6 source
- `GET /api/v1/runs` - most recent persisted runs
- `GET /api/v1/runs/{id}` - one run and its metrics
- `POST /api/v1/runs` - validate, persist, and queue an approved local or configured service run
- `POST /api/v1/runs/{id}/cancel` - stop a queued or running run
- `GET /api/docs` - generated OpenAPI documentation

## Run tests

Run the unit/API suite from the repository root with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
```

The tests cover configuration bounds, target policy, credential encryption and OAuth, test-plan parsing/conversion, engine command construction and result parsing, API/database behavior, worker state transitions, and telemetry/Playwright integrations. Unit tests use temporary or in-memory SQLite databases and mocked external processes/queues; they do not generate performance load or verify delivery to a live OTLP collector.

To opt into local end-to-end checks, install k6, JMeter and Java, Playwright Chromium, and configure an accessible supported OS keyring. The tests use synthetic credentials, a temporary local database, and a loopback HTTP service:

```powershell
$env:PULSECHECK_RUN_LOCAL_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m unittest tests.test_integration_local -v
Remove-Item Env:\PULSECHECK_RUN_LOCAL_INTEGRATION
```

These checks do not exercise PostgreSQL, Redis, or an OTLP collector.

PostgreSQL migration SQL can be checked without a database with:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

For PostgreSQL, apply migrations with `python -m alembic upgrade head` before starting the API and worker. SQLite creates missing tables and applies the local run-snapshot/constraint upgrade during startup.

## Current boundaries and operational notes

- The app has no user login, roles, tenant isolation, or audit trail. The local API is unauthenticated; keep it loopback-only.
- Only the built-in hash-approved k6 and JMeter health-check plans and the bundled saved-scenario runners can execute. Other `.js` and `.jmx` files can be browsed and previewed, not run as arbitrary scripts. Designer exports and JMX converter output are downloads that are not automatically approved.
- Saved scenarios are linear: no loops, branches, or custom code. Apply migration `0013_add_run_scenario_plan` before running them on PostgreSQL.
- A queued or running run can be stopped with **Stop run** or `POST /api/v1/runs/{id}/cancel`. A queued run becomes `CANCELLED` immediately; a running one stays `RUNNING` until its worker kills the load-generator process tree, normally within a few seconds. Cancelled runs keep no metrics. Finished runs return 409.
- A running run whose worker stops sending heartbeats for 60 seconds is marked `FAILED` as interrupted and is never retried automatically. Apply migration `0011_add_run_cancellation` before upgrading PostgreSQL, and keep API and worker clocks synchronized. On Windows the load generator also dies if the worker is killed; on Linux/macOS a hard-killed worker can leave it running until the engine's own duration ends.
- Load execution is single-worker and defaults to 50 VUs, 300 seconds per run, and 20 queued or active runs. The bundled plans pause for the configured think time (one second by default) between iterations; persisted results include aggregates and per-second buckets rather than raw samples.
- PulseCheck exports its own telemetry but does not receive target-service traces/metrics/logs, discover service topology, profile target code, or collect eBPF/RUM data. There is no collector bundled.
- The Playwright API DSL creates a functional request script and the browser recorder creates Python codegen output; neither runs a browser test as a load test inside PulseCheck.
- The supported load protocol is HTTP(S) using GET, POST, PUT, PATCH, or DELETE. gRPC, GraphQL, WebSockets, streaming/LLM metrics, chaos testing, geo-distributed load, SLO CI gates, historical anomaly detection, and automated regression analysis are not implemented.

## Production work still required

The default SQLite/in-process setup is for local use, not a production shared service. Before team or client deployment, use managed PostgreSQL and Redis/ARQ; add organization OIDC/SSO and role-based authorization; user identity and audit events on runs; stuck queued-job handling and outbox monitoring; external secret management; worker/container isolation; quotas and per-team concurrency limits; secure result retention; monitoring; and a reviewed deployment. Reassess the target allow-list and scenario approval model for the deployment. Never accept arbitrary target URLs or expose an unauthenticated run endpoint.
