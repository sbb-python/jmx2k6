const form = document.querySelector("#run-form");
const submitButton = document.querySelector("#submit-button");
const formMessage = document.querySelector("#form-message");
const historyBody = document.querySelector("#run-history");
const runCount = document.querySelector("#run-count");
const runEmpty = document.querySelector("#run-empty");
const runDetail = document.querySelector("#run-detail");
let selectedRunId = null;
let refreshInProgress = false;

function formatDate(value) {
  return new Date(value).toLocaleString();
}

function setMessage(message, isError = false) {
  formMessage.textContent = message;
  formMessage.classList.toggle("error", isError);
}

function renderRun(run) {
  selectedRunId = run.id;
  runEmpty.hidden = true;
  runDetail.hidden = false;
  document.querySelector("#run-id").textContent = run.id;
  document.querySelector("#run-status").textContent = run.status;
  document.querySelector("#run-status").className = `state state-${run.status.toLowerCase()}`;
  document.querySelector("#run-tool").textContent = run.tool === "jmeter" ? "Apache JMeter" : "k6";
  document.querySelector("#run-users").textContent = String(run.virtual_users);
  document.querySelector("#run-duration").textContent = `${run.duration_seconds}s`;
  document.querySelector("#run-message").textContent =
    run.error_message ?? (run.status === "COMPLETED"
      ? "Run completed against the local health endpoint."
      : `Run ${run.status.toLowerCase()} in the worker queue.`);

  const metrics = run.metrics;
  document.querySelector("#metric-requests").textContent = metrics ? String(metrics.requests) : "—";
  document.querySelector("#metric-average").textContent =
    metrics ? `${metrics.avg_response_time_ms.toFixed(1)} ms` : "—";
  document.querySelector("#metric-p95").textContent =
    metrics ? `${metrics.p95_response_time_ms.toFixed(1)} ms` : "—";
  document.querySelector("#metric-failures").textContent =
    metrics ? `${(metrics.failed_request_rate * 100).toFixed(2)}%` : "—";
}

function renderHistory(runs) {
  runCount.textContent = `${runs.length} ${runs.length === 1 ? "run" : "runs"}`;
  if (runs.length === 0) {
    historyBody.innerHTML = '<tr><td class="table-empty" colspan="6">No runs yet.</td></tr>';
    return;
  }

  historyBody.replaceChildren();
  for (const run of runs) {
    const row = document.createElement("tr");
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.setAttribute("aria-label", `View run ${run.id}`);
    const values = [
      run.id.slice(0, 8),
      run.tool === "jmeter" ? "JMeter" : "k6",
      "Local API health check",
      String(run.virtual_users),
      run.status,
      formatDate(run.created_at),
    ];
    for (const [index, value] of values.entries()) {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (index === 0) {
        cell.className = "run-short-id";
      }
      if (index === 4) {
        cell.className = `table-state state-${run.status.toLowerCase()}`;
      }
      row.append(cell);
    }
    const selectRun = () => renderRun(run);
    row.addEventListener("click", selectRun);
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectRun();
      }
    });
    historyBody.append(row);
  }
}

async function refreshRuns() {
  if (refreshInProgress) {
    return;
  }
  refreshInProgress = true;
  try {
    const response = await fetch("/api/v1/runs", { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`Could not load run history (HTTP ${response.status}).`);
    }
    const { runs } = await response.json();
    renderHistory(runs);
    if (selectedRunId) {
      const selected = runs.find((run) => run.id === selectedRunId);
      if (selected) {
        renderRun(selected);
      }
    }
    if (runs.some((run) => run.status === "QUEUED" || run.status === "RUNNING")) {
      setMessage("A run is queued or running. New tests are processed sequentially.");
    }
  } catch (error) {
    setMessage(error instanceof Error ? error.message : "Could not load run history.", true);
  } finally {
    refreshInProgress = false;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  submitButton.disabled = true;
  setMessage("Submitting the run to the worker queue...");
  const payload = {
    tool: document.querySelector("#tool").value,
    virtual_users: Number(document.querySelector("#virtual-users").value),
    duration_seconds: Number(document.querySelector("#duration").value),
  };
  try {
    const response = await fetch("/api/v1/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload),
    });
    const run = await response.json();
    if (!response.ok) {
      throw new Error(run.detail ?? `The run could not be queued (HTTP ${response.status}).`);
    }
    renderRun(run);
    setMessage("Run queued successfully.");
    await refreshRuns();
  } catch (error) {
    setMessage(error instanceof Error ? error.message : "The run could not be queued.", true);
  } finally {
    submitButton.disabled = false;
  }
});

refreshRuns();
window.setInterval(refreshRuns, 2000);
