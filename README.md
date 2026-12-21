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

## Scope and safety

- Both runners use the fixed scenario `GET http://127.0.0.1:8080/health`; the UI accepts no target URL.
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
