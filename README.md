# PulseCheck performance workspace

PulseCheck is a Python web application for launching bounded k6 or Apache JMeter checks and viewing persistent run history.

## Local architecture

```text
Browser UI (Jinja templates + local JavaScript)
                 |
                 v
          FastAPI async API
                  |
                  v
          SQLite run history
                  |
                  v
       In-process background worker
             /              \
            v                v
           k6              JMeter
```

The web process persists run requests to SQLite and processes them one at a time in a background worker. Load generators run outside the request handler, and normalized results are saved to the local database file. An optional PostgreSQL and Redis/ARQ configuration remains available for a separately managed multi-process deployment.

The UI guides each run in order: choose a performance engine, select a required environment profile, choose a test folder and file, then configure and submit the run.

## Scope and safety

- Both runners use the fixed scenario `GET http://127.0.0.1:8080/health`; the UI accepts no target URL.
- Environment profiles such as `perf03` and `perf06` are editable reference metadata only. Selecting one does not change the run target.
- The Engine Setup view can configure the local k6 and JMeter launcher paths. These launchers execute local processes, so keep PulseCheck bound to loopback and do not expose it to a network.
- Requests are capped at 3 virtual users and 30 seconds; each iteration has a one-second pause.
- The database limits the number of queued or active runs to 20.
- The web server binds to loopback (`127.0.0.1`) by default.
- There is currently **no user authentication or authorization**. Do not expose this service to a network or use it for team access until an approved OIDC/SSO integration, role checks, audit logging, and deployment security review are implemented.
- This local scenario does not test Beeceptor, AWS, EKS, or mortgage microservices.

## Prerequisites

- Python 3.12+
- k6 installed (the Windows default `C:\Program Files\k6\k6.exe` path or a `k6` executable on `PATH`) to use k6
- Apache JMeter and Java installed, with `jmeter` available on `PATH`, to use JMeter

The `pyproject.toml` pins the direct Python dependencies. The default local setup does not require Docker, PostgreSQL, or Redis.

## Start PulseCheck locally

From the project root, run the setup script using Python 3.12 or newer. It creates `.venv`, installs the Python dependencies, and checks for k6, Java, and JMeter:

```powershell
py -3.12 .\setup_project.py
```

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

SQLite tables are created automatically. Run history is stored in `pulsecheck.db` in the project working directory. You do not need to start a separate worker.

## Export source files into one text file

To create a readable snapshot of the repository's code and configuration files, run:

```powershell
.\.venv\Scripts\python.exe .\export_source_bundle.py
```

This creates `source_bundle.txt` in the repository root. Each file is preceded by its relative path, preserving the folder structure in the bundle. Git supplies the file list, so ignored files and directories (including `.venv`, `.vscode`, and `.git`) are skipped. Common source and configuration formats are included; binary assets, documentation, and environment secret files are excluded. Use `--output` to choose another destination. The generated bundle is ignored by Git and does not replace the original files.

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

The explorer recursively lists `.js` and `.jmx` files in that folder and lets you preview their source. Files are preview-only unless explicitly approved by the application; the bundled k6 and JMeter `local-health-check` plans are currently the only runnable test contents. Exact-content copies are runnable from any subfolder in the configured library. Edits to those approved files also make them preview-only until reviewed. Runnable tests are still restricted to the fixed local health endpoint and configured run limits.

When using the optional external Redis/ARQ worker, configure the shared and/or per-engine test directory variables for both the API and worker before starting them; in-app folder changes are disabled in that mode.

### Scenario Designer

Choose **Build a test plan** in Step 2 to edit a plan tree and its component properties. The initial designer includes a Thread Group, HTTP Request, pacing timer, and response assertion. It can export the plan as a JMeter `.jmx` file or a k6 `.js` script.

Exports are bounded to 3 virtual users and 30 seconds, and target only `http://127.0.0.1:8080/health`. Exported files are not automatically approved for PulseCheck execution; the Test Explorer's existing approval rules still apply.

### Environment profiles

Use **Environments** to add, edit, and delete named profiles with a reference Base URL and description. In Test Explorer, select a saved profile after choosing a runner; this is required before continuing to Run Setup. The profile is informational only: the API and both runners continue to use the fixed local health endpoint. Profile URLs are not sent with run requests or used to make network connections.

### Engine executable locations

Open **Engine Setup** to enter an absolute path for `k6.exe`/`k6` and the JMeter launcher (`jmeter.bat`, `jmeter.cmd`, `jmeter.exe`, `jmeter.sh`, or `jmeter`). PulseCheck checks that the file exists and has the expected launcher name. Blank paths use the normal automatic detection behavior (the standard Windows k6 location or `PATH` for k6; `PATH` for JMeter). Saved locations are stored in the application database and are read by the worker for each queued run. JMeter still requires Java.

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
- `GET /api/v1/config` - local target and run limits
- `GET /api/v1/engine-config` - configured k6 and JMeter launcher paths
- `PUT /api/v1/engine-config` - set or clear launcher paths
- `GET /api/v1/environments` - saved environment reference profiles
- `POST /api/v1/environments` - create an environment reference profile
- `PUT /api/v1/environments/{id}` - update a profile
- `DELETE /api/v1/environments/{id}` - delete a profile
- `POST /api/v1/plans/export` - generate JMeter and k6 source from a bounded plan definition
- `GET /api/v1/tests?tool=k6|jmeter` - discover tests in the selected engine's folder
- `PUT /api/v1/tests/library` - change the selected engine's test folder for the local app session
- `GET /api/v1/tests/{test_id}?tool=k6|jmeter` - preview a test source file for the selected engine
- `GET /api/v1/runs` - most recent persisted runs
- `GET /api/v1/runs/{id}` - one run and its metrics
- `POST /api/v1/runs` - validate, persist, and queue a local run
- `GET /api/docs` - generated OpenAPI documentation

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
```

Unit tests use in-memory SQLite databases and a mocked Redis queue. PostgreSQL migration SQL can be checked without a database with:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

## Production work still required

The default SQLite/in-process setup is for local use, not a production shared service. Before team or client deployment, use managed PostgreSQL and Redis/ARQ; add organization OIDC/SSO and role-based authorization; approved environment/scenario allowlists; user identity and audit events on runs; stuck-job recovery and outbox monitoring; secret management; worker/container isolation; quotas and per-team concurrency limits; secure result retention; monitoring; and a reviewed AWS/EKS deployment. Never accept arbitrary target URLs or expose an unauthenticated run endpoint.
