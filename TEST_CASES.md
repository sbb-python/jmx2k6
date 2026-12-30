# PulseCheck tests and performance scenarios

## What is a test case?

A performance test case defines the requests a load-testing tool sends and the checks it performs. Executable cases are stored in the tool's native format: `.js` for k6 and `.jmx` for JMeter. The UI currently selects the standard local health-check case for each tool: `pulsecheck/scripts/local-health-check.js` and `pulsecheck/scripts/local-health-check.jmx`. A separate JMeter learning plan is stored at `pulsecheck/scripts/jmeter-basics-local.jmx`.

The Python files in `tests/` are different. They are unit tests for PulseCheck itself: they verify run limits, result parsing, error handling, and the loopback health endpoint. They do not generate performance load.

## Current browser workflow

The FastAPI browser UI lets you select k6 or JMeter, an environment profile, an approved test, virtual users, duration, and optionally a saved service endpoint. Service targets combine an environment-specific base URL with a saved endpoint path. Runs display request count, average response time, p95 response time, and failed-request rate. By default run metadata and results persist in SQLite; an optional PostgreSQL and Redis/ARQ deployment is available. The catalog can browse and preview plans, but only plans whose content is explicitly approved by PulseCheck can execute.

The default bundled workload targets `http://127.0.0.1:8080/health`. Service targets must use an origin in `PULSECHECK_ALLOWED_TARGETS`; arbitrary run URLs are not accepted. The default ceiling is 50 virtual users and 300 seconds, configurable downward with `PULSECHECK_MAX_VIRTUAL_USERS` and `PULSECHECK_MAX_DURATION_SECONDS`. Each bundled iteration has a one-second pause, no more than 20 runs can be queued or active, and runs execute one at a time. In local mode the API starts an in-process database-polling worker. In distributed mode the API uses a database outbox and Redis/ARQ, with a separately started worker. JMeter requires Java and an installation with `jmeter` available on `PATH`.

## Test script language

k6 runs its bundled scenario as JavaScript. JMeter runs its bundled `.jmx` test plan in non-GUI mode and writes CSV JTL results for the UI to summarize.

## JMeter basics and PulseCheck

JMeter test plans are built from components. In the current bundled plan, they map to:

| JMeter component | Purpose | Current PulseCheck plan |
| --- | --- | --- |
| Test Plan | Root container for a test | Contains the local health-check scenario |
| Thread Group | Defines virtual users and how long they run | Uses the selected user count and duration; PulseCheck caps these at 50 users and 300 seconds |
| HTTP Request sampler | Sends an HTTP request | Sends `GET http://127.0.0.1:8080/health` |
| Timer | Adds a delay between iterations | Waits one second between requests |
| Response Assertion | Checks a response condition | The regular plan checks for HTTP 2xx; the learning plan checks for HTTP 200 |
| JTL results | Records samples for reporting | Written as a temporary CSV file and summarized in the UI |

Ramp-up and loop count are separate workload controls. Ramp-up spreads thread starts over time; loop count repeats actions per thread. The regular PulseCheck plan uses a duration-based Thread Group, a zero-second ramp-up, and the one-second timer. The separate learning plan demonstrates a fixed loop count and ramp-up. The UI does not currently expose a ramp-up setting.

### Do I need to open the JMeter GUI?

No, not to run a test from PulseCheck. Choose **Apache JMeter** in the browser UI and the worker starts JMeter in non-GUI mode with the bundled `.jmx` plan, then displays the summarized results. Open the JMeter GUI if you want to inspect or edit a plan manually; managing a library of editable plans is not yet a PulseCheck feature.

The lesson's sample of 10 users against `example.com` is not an approved PulseCheck plan or target. Do not direct load at public or client systems without explicit authorization. A non-local environment must be explicitly allow-listed and the browser asks for confirmation before the run.

The learning plan demonstrates 3 users, a 3-second ramp-up, 2 loops, and the one-second timer against `127.0.0.1:8080/health` (6 requests if each iteration completes). It is stored as a JMeter `.jmx` file, not as executable test steps in this Markdown document. It is for opening and learning in JMeter; the PulseCheck UI does not yet select this separate plan. Start PulseCheck before running the plan so its local health endpoint is available.

## Running the Python unit tests

From the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Only run load tests against systems you own or are explicitly authorized to test. The current scenario is local-only and is not a test of the mortgage microservices.
