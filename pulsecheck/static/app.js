const form = document.querySelector("#run-form");
const submitButton = document.querySelector("#submit-button");
const formMessage = document.querySelector("#form-message");
const historyBody = document.querySelector("#run-history");
const runCount = document.querySelector("#run-count");
const runEmpty = document.querySelector("#run-empty");
const runDetail = document.querySelector("#run-detail");
const toolSelect = document.querySelector("#tool");
const viewButtons = document.querySelectorAll("[data-view-target]");
const pageViews = document.querySelectorAll(".page-view");
const useSelectedTestButton = document.querySelector("#use-selected-test");
const libraryForm = document.querySelector("#library-form");
const testsDirectoryInput = document.querySelector("#tests-directory");
const loadLibraryButton = document.querySelector("#load-library-button");
const libraryMessage = document.querySelector("#library-message");
const testList = document.querySelector("#test-list");
const testCount = document.querySelector("#test-count");
const builderMessage = document.querySelector("#builder-message");
const builderPreview = document.querySelector("#builder-preview");
const builderSource = document.querySelector("#builder-source");
const builderPreviewTitle = document.querySelector("#builder-preview-title");
const exportJMeterButton = document.querySelector("#export-jmeter");
const exportK6Button = document.querySelector("#export-k6");
const planTreeItems = document.querySelectorAll(".plan-tree-item");
const componentPropertyPanels = document.querySelectorAll("[data-component-properties]");
const environmentForm = document.querySelector("#environment-form");
const environmentNameInput = document.querySelector("#environment-name");
const environmentBaseUrlInput = document.querySelector("#environment-base-url");
const environmentDescriptionInput = document.querySelector("#environment-description");
const environmentMessage = document.querySelector("#environment-message");
const environmentList = document.querySelector("#environment-list");
const environmentCount = document.querySelector("#environment-count");
const environmentSelect = document.querySelector("#environment-select");
const environmentProfileDetails = document.querySelector("#environment-profile-details");
const environmentFormTitle = document.querySelector("#environment-form-title");
const saveEnvironmentButton = document.querySelector("#save-environment-button");
const cancelEnvironmentEditButton = document.querySelector("#cancel-environment-edit");
const engineConfigForm = document.querySelector("#engine-config-form");
const k6ExecutablePathInput = document.querySelector("#k6-executable-path");
const jmeterExecutablePathInput = document.querySelector("#jmeter-executable-path");
const engineConfigMessage = document.querySelector("#engine-config-message");
const saveEngineConfigButton = document.querySelector("#save-engine-config");
const resetEngineConfigButton = document.querySelector("#reset-engine-config");
let selectedRunId = null;
let selectedTest = null;
let previewedTest = null;
let testCatalog = [];
const testCatalogByTool = { k6: [], jmeter: [] };
let environmentProfiles = [];
let editingEnvironmentId = null;
const collapsedFolders = new Set();
let refreshInProgress = false;
let planExportInProgress = false;
let environmentRequestInProgress = false;
let engineConfigRequestInProgress = false;

function formatDate(value) {
  return new Date(value).toLocaleString();
}

function setMessage(message, isError = false) {
  formMessage.textContent = message;
  formMessage.classList.toggle("error", isError);
}

function setLibraryMessage(message, isError = false) {
  libraryMessage.textContent = message;
  libraryMessage.classList.toggle("error", isError);
}

function setEnvironmentMessage(message, isError = false) {
  environmentMessage.textContent = message;
  environmentMessage.classList.toggle("error", isError);
}

function setEngineConfigMessage(message, isError = false) {
  engineConfigMessage.textContent = message;
  engineConfigMessage.classList.toggle("error", isError);
}

function apiErrorMessage(result, statusCode, fallback) {
  if (Array.isArray(result.detail)) {
    return result.detail.map((issue) => issue.msg).join(" ");
  }
  return result.detail ?? `${fallback} (HTTP ${statusCode}).`;
}

function showView(viewName) {
  const viewDetails = {
    explorer: {
      title: "Test Explorer",
      subtitle: "Choose an engine, browse the test tree, and inspect a plan.",
    },
    designer: {
      title: "Scenario Designer",
      subtitle: "Build a bounded test plan and export it for JMeter or k6.",
    },
    environments: {
      title: "Environments",
      subtitle: "Manage named reference profiles without changing the local run target.",
    },
    "engine-config": {
      title: "Engine Setup",
      subtitle: "Configure the local k6 and JMeter executable locations.",
    },
    runs: {
      title: "Run Setup",
      subtitle: "Configure an approved test, run it locally, and review its results.",
    },
  };
  for (const view of pageViews) {
    view.hidden = view.id !== `view-${viewName}`;
  }
  for (const button of viewButtons) {
    const active = button.dataset.viewTarget === viewName;
    button.classList.toggle("active", active);
    if (active) {
      button.setAttribute("aria-current", "page");
    } else {
      button.removeAttribute("aria-current");
    }
  }
  const details = viewDetails[viewName];
  document.querySelector("#view-breadcrumb").textContent = details.title;
  document.querySelector("#workspace-title").textContent = details.title;
  document.querySelector("#workspace-subtitle").textContent = details.subtitle;
}

function renderEnvironmentSelection() {
  const selected = environmentProfiles.find(
    (profile) => profile.id === environmentSelect.value,
  );
  if (!selected) {
    environmentProfileDetails.textContent =
      "Select a profile before continuing. Profiles are descriptive; runs still use the fixed localhost target.";
    return;
  }

  const reference = document.createElement("span");
  reference.textContent = "Reference Base URL: ";
  const url = document.createElement("code");
  url.textContent = selected.base_url;
  const description = selected.description
    ? ` · ${selected.description}`
    : "";
  environmentProfileDetails.replaceChildren(
    reference,
    url,
    document.createTextNode(
      `${description}${description ? "." : ""} Runs still use localhost.`,
    ),
  );
}

function updateRunActions() {
  const hasSelectedEnvironment = environmentProfiles.some(
    (profile) => profile.id === environmentSelect.value,
  );
  const canContinue = Boolean(selectedTest?.runnable && hasSelectedEnvironment);
  submitButton.disabled = !canContinue;
  useSelectedTestButton.disabled = !canContinue;
}

function renderEnvironmentProfiles() {
  const selectedId = environmentSelect.value;
  environmentSelect.replaceChildren(
    new Option("Select an environment profile", ""),
  );
  for (const profile of environmentProfiles) {
    environmentSelect.add(new Option(profile.name, profile.id));
  }
  if (environmentProfiles.some((profile) => profile.id === selectedId)) {
    environmentSelect.value = selectedId;
  } else {
    environmentSelect.value = "";
  }
  renderEnvironmentSelection();
  updateRunActions();

  environmentCount.textContent =
    `${environmentProfiles.length} ${environmentProfiles.length === 1 ? "profile" : "profiles"}`;
  environmentList.replaceChildren();
  if (environmentProfiles.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "No saved profiles. Add one to identify an environment such as perf03.";
    environmentList.append(empty);
    return;
  }

  for (const profile of environmentProfiles) {
    const item = document.createElement("article");
    item.className = "environment-card";
    const details = document.createElement("div");
    details.className = "environment-card-details";
    const name = document.createElement("h3");
    name.textContent = profile.name;
    const url = document.createElement("code");
    url.textContent = profile.base_url;
    const description = document.createElement("p");
    description.textContent = profile.description || "No description provided.";
    details.append(name, url, description);

    const actions = document.createElement("div");
    actions.className = "environment-card-actions";
    const editButton = document.createElement("button");
    editButton.type = "button";
    editButton.className = "secondary-button";
    editButton.textContent = "Edit";
    editButton.addEventListener("click", () => {
      editingEnvironmentId = profile.id;
      environmentNameInput.value = profile.name;
      environmentBaseUrlInput.value = profile.base_url;
      environmentDescriptionInput.value = profile.description;
      environmentFormTitle.textContent = "Edit profile";
      saveEnvironmentButton.textContent = "Save changes";
      cancelEnvironmentEditButton.hidden = false;
      setEnvironmentMessage(`Editing ${profile.name}.`);
      environmentNameInput.focus();
    });

    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "danger-button";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => {
      void deleteEnvironmentProfile(profile);
    });
    actions.append(editButton, deleteButton);
    item.append(details, actions);
    environmentList.append(item);
  }
}

async function loadEnvironmentProfiles() {
  try {
    const response = await fetch("/api/v1/environments", {
      headers: { Accept: "application/json" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        apiErrorMessage(result, response.status, "Could not load environment profiles"),
      );
    }
    environmentProfiles = result.profiles;
    renderEnvironmentProfiles();
    return true;
  } catch (error) {
    environmentCount.textContent = "Unavailable";
    environmentList.replaceChildren();
    const message = document.createElement("p");
    message.className = "explorer-message error";
    message.textContent =
      error instanceof Error ? error.message : "Could not load environment profiles.";
    environmentList.append(message);
    setEnvironmentMessage(message.textContent, true);
    return false;
  }
}

async function loadEngineConfiguration() {
  try {
    const response = await fetch("/api/v1/engine-config", {
      headers: { Accept: "application/json" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        apiErrorMessage(result, response.status, "Could not load engine configuration"),
      );
    }
    k6ExecutablePathInput.value = result.k6_path ?? "";
    jmeterExecutablePathInput.value = result.jmeter_path ?? "";
    setEngineConfigMessage("Blank paths use automatic detection.");
  } catch (error) {
    setEngineConfigMessage(
      error instanceof Error ? error.message : "Could not load engine configuration.",
      true,
    );
  }
}

async function deleteEnvironmentProfile(profile) {
  if (environmentRequestInProgress) {
    return;
  }
  if (!window.confirm(`Delete the ${profile.name} reference profile?`)) {
    return;
  }

  environmentRequestInProgress = true;
  setEnvironmentMessage(`Deleting ${profile.name}…`);
  try {
    const response = await fetch(
      `/api/v1/environments/${encodeURIComponent(profile.id)}`,
      { method: "DELETE", headers: { Accept: "application/json" } },
    );
    if (!response.ok) {
      const result = await response.json();
      throw new Error(
        apiErrorMessage(result, response.status, "Could not delete this profile"),
      );
    }
    if (editingEnvironmentId === profile.id) {
      resetEnvironmentForm();
    }
    if (await loadEnvironmentProfiles()) {
      setEnvironmentMessage(`${profile.name} deleted.`);
    }
  } catch (error) {
    setEnvironmentMessage(
      error instanceof Error ? error.message : "Could not delete this profile.",
      true,
    );
  } finally {
    environmentRequestInProgress = false;
  }
}

function resetEnvironmentForm() {
  environmentForm.reset();
  editingEnvironmentId = null;
  environmentFormTitle.textContent = "Add a profile";
  saveEnvironmentButton.textContent = "Save profile";
  cancelEnvironmentEditButton.hidden = true;
}

function selectPlanComponent(component) {
  for (const button of planTreeItems) {
    const isSelected = button.dataset.component === component;
    button.setAttribute("aria-selected", String(isSelected));
  }
  for (const panel of componentPropertyPanels) {
    panel.hidden = panel.dataset.componentProperties !== component;
  }
  const selected = [...planTreeItems].find(
    (button) => button.dataset.component === component,
  );
  document.querySelector("#property-title").textContent =
    selected?.textContent.trim() ?? "Component";
}

async function exportPlan(engine) {
  if (planExportInProgress) {
    return;
  }
  const fields = [
    document.querySelector("#builder-plan-name"),
    document.querySelector("#builder-users"),
    document.querySelector("#builder-duration"),
    document.querySelector("#builder-timer"),
    document.querySelector("#builder-status-code"),
  ];
  if (!fields.every((field) => field.reportValidity())) {
    return;
  }

  planExportInProgress = true;
  exportJMeterButton.disabled = true;
  exportK6Button.disabled = true;
  builderMessage.classList.remove("error");
  builderMessage.textContent = "Generating the plan export…";
  try {
    const response = await fetch("/api/v1/plans/export", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        name: fields[0].value,
        virtual_users: Number(fields[1].value),
        duration_seconds: Number(fields[2].value),
        timer_delay_ms: Number(fields[3].value),
        expected_status_code: Number(fields[4].value),
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(result.detail)
        ? result.detail.map((issue) => issue.msg).join(" ")
        : result.detail;
      throw new Error(detail ?? `Could not export this plan (HTTP ${response.status}).`);
    }

    const isJMeter = engine === "jmeter";
    const extension = isJMeter ? "jmx" : "js";
    const source = isJMeter ? result.jmeter_source : result.k6_source;
    const fileName = `${result.file_name}.${extension}`;
    const blob = new Blob([source], {
      type: isJMeter ? "application/xml" : "text/javascript",
    });
    const downloadUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = fileName;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);

    builderPreviewTitle.textContent = `Generated ${engine === "jmeter" ? "JMeter" : "k6"} source`;
    builderSource.textContent = source;
    builderPreview.hidden = false;
    builderMessage.textContent = `Exported ${fileName}. It targets only the local PulseCheck health endpoint.`;
  } catch (error) {
    builderMessage.textContent =
      error instanceof Error ? error.message : "Could not export this plan.";
    builderMessage.classList.add("error");
  } finally {
    planExportInProgress = false;
    exportJMeterButton.disabled = false;
    exportK6Button.disabled = false;
  }
}

function renderRun(run) {
  selectedRunId = run.id;
  runEmpty.hidden = true;
  runDetail.hidden = false;
  document.querySelector("#run-id").textContent = run.id;
  document.querySelector("#run-status").textContent = run.status;
  document.querySelector("#run-status").className = `state state-${run.status.toLowerCase()}`;
  const test = testCatalog.find(
    (item) => item.id === run.scenario_id && item.tool === run.tool,
  );
  document.querySelector("#run-test").textContent =
    test?.name ?? (run.scenario_id === "local-health-check" ? "Local health check" : run.scenario_id);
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
      testCatalog.find(
        (item) => item.id === run.scenario_id && item.tool === run.tool,
      )?.name ?? (run.scenario_id === "local-health-check" ? "Local health check" : run.scenario_id),
      run.tool === "jmeter" ? "JMeter" : "k6",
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

function renderTestList() {
  const visibleTests = testCatalogByTool[toolSelect.value];
  testList.replaceChildren();
  if (visibleTests.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "No test files found for this runner.";
    testList.append(empty);
    return;
  }

  const root = { folders: new Map(), files: [] };
  for (const test of visibleTests) {
    const segments = test.path.split(/[\\/]/).filter(Boolean);
    segments.pop();
    let node = root;
    let folderPath = "";
    for (const segment of segments) {
      folderPath = folderPath ? `${folderPath}/${segment}` : segment;
      if (!node.folders.has(segment)) {
        node.folders.set(segment, {
          path: folderPath,
          node: { folders: new Map(), files: [] },
        });
      }
      node = node.folders.get(segment).node;
    }
    node.files.push(test);
  }

  const tree = document.createElement("ul");
  tree.className = "test-tree";
  tree.setAttribute("role", "tree");
  tree.setAttribute("aria-label", "Available test files");

  function appendNodes(parent, node) {
    for (const [name, folder] of node.folders) {
      const item = document.createElement("li");
      item.className = "tree-node";
      const collapsedKey = `${toolSelect.value}:${folder.path}`;
      const expanded = !collapsedFolders.has(collapsedKey);
      const folderRow = document.createElement("div");
      folderRow.className = "tree-folder";
      folderRow.setAttribute("role", "treeitem");
      folderRow.setAttribute("aria-expanded", String(expanded));
      folderRow.setAttribute("aria-label", `${name} folder`);
      folderRow.tabIndex = 0;
      const caret = document.createElement("span");
      caret.className = "tree-caret";
      caret.setAttribute("aria-hidden", "true");
      const label = document.createElement("span");
      label.textContent = name;
      const heading = document.createElement("span");
      heading.className = "tree-folder-label";
      heading.append(caret, label);
      folderRow.append(heading);

      const children = document.createElement("ul");
      children.className = "tree-children";
      children.setAttribute("role", "group");
      children.hidden = !expanded;
      appendNodes(children, folder.node);
      function toggleFolder() {
        const nextExpanded = folderRow.getAttribute("aria-expanded") !== "true";
        folderRow.setAttribute("aria-expanded", String(nextExpanded));
        children.hidden = !nextExpanded;
        if (nextExpanded) {
          collapsedFolders.delete(collapsedKey);
        } else {
          collapsedFolders.add(collapsedKey);
        }
      }
      folderRow.addEventListener("click", toggleFolder);
      folderRow.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          toggleFolder();
        }
      });
      folderRow.append(children);
      item.append(folderRow);
      parent.append(item);
    }

    for (const test of node.files) {
      const item = document.createElement("li");
      item.className = "tree-node";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "tree-file";
      button.setAttribute("role", "treeitem");
      button.setAttribute("aria-selected", String(previewedTest?.id === test.id));
      const details = document.createElement("span");
      details.className = "tree-file-details";
      const name = document.createElement("strong");
      name.textContent = test.name;
      const path = document.createElement("code");
      path.textContent = test.path;
      const status = document.createElement("span");
      status.className = test.runnable ? "test-status approved" : "test-status preview-only";
      status.textContent = test.runnable ? "Runnable" : "Preview only";
      details.append(name, path);
      button.append(details, status);
      button.addEventListener("click", () => {
        void previewTest(test);
      });
      item.append(button);
      parent.append(item);
    }
  }

  appendNodes(tree, root);
  testList.append(tree);
}

async function previewTest(test) {
  previewedTest = test;
  selectedTest = null;
  document.querySelector("#test-id").value = "";
  document.querySelector("#selected-test-name").textContent = "None";
  updateRunActions();
  renderTestList();
  document.querySelector("#test-preview-name").textContent = test.name;
  document.querySelector("#test-preview-path").textContent = test.path;
  document.querySelector("#test-preview-description").textContent = test.description;
  document.querySelector("#test-preview-status").textContent =
    test.runnable ? "Approved to run" : "Preview only";
  document.querySelector("#test-preview-status").className =
    test.runnable ? "test-status approved" : "test-status preview-only";
  document.querySelector("#test-source").textContent = "Loading source…";

  try {
    const response = await fetch(
      `/api/v1/tests/${encodeURIComponent(test.id)}?tool=${encodeURIComponent(test.tool)}`,
      {
      headers: { Accept: "application/json" },
      },
    );
    const detail = await response.json();
    if (!response.ok) {
      throw new Error(detail.detail ?? `Could not load test file (HTTP ${response.status}).`);
    }
    document.querySelector("#test-source").textContent = detail.source;
    if (test.runnable) {
      selectedTest = test;
      toolSelect.value = test.tool;
      document.querySelector("#test-id").value = test.id;
      document.querySelector("#selected-test-name").textContent = test.name;
      updateRunActions();
      setMessage(
        environmentSelect.value
          ? `${test.name} selected. Runs are restricted to the approved local health endpoint.`
          : `${test.name} selected. Choose an environment profile to continue.`,
      );
    } else {
      selectedTest = null;
      document.querySelector("#test-id").value = "";
      document.querySelector("#selected-test-name").textContent = "None";
      updateRunActions();
      setMessage("This file is available to inspect, but is not approved to run.");
    }
    renderTestList();
  } catch (error) {
    selectedTest = null;
    document.querySelector("#test-id").value = "";
    document.querySelector("#selected-test-name").textContent = "None";
    updateRunActions();
    document.querySelector("#test-source").textContent = "";
    setMessage(error instanceof Error ? error.message : "Could not load test file.", true);
  }
}

async function loadTestCatalog(tool = toolSelect.value, selectInitial = true) {
  try {
    const response = await fetch(`/api/v1/tests?tool=${encodeURIComponent(tool)}`, {
      headers: { Accept: "application/json" },
    });
    const catalog = await response.json();
    if (!response.ok) {
      throw new Error(catalog.detail ?? `Could not load tests (HTTP ${response.status}).`);
    }
    testCatalogByTool[tool] = catalog.tests;
    testCatalog = [...testCatalogByTool.k6, ...testCatalogByTool.jmeter];
    if (tool !== toolSelect.value) {
      return true;
    }

    testsDirectoryInput.value = catalog.directory;
    const engineName = tool === "jmeter" ? "JMeter" : "k6";
    setLibraryMessage(`Current ${engineName} folder: ${catalog.directory}`);
    testCount.textContent =
      `${catalog.tests.length} ${catalog.tests.length === 1 ? "test" : "tests"}`;
    if (catalog.truncated) {
      testCount.textContent += " · first 200 shown";
    }
    renderTestList();
    const initial = catalog.tests.find((test) => test.runnable)
      ?? catalog.tests[0];
    if (selectInitial && initial) {
      await previewTest(initial);
    } else if (selectInitial) {
      selectedTest = null;
      previewedTest = null;
      document.querySelector("#test-id").value = "";
      document.querySelector("#selected-test-name").textContent = "None";
      updateRunActions();
      document.querySelector("#test-preview-name").textContent = "Select a test file";
      document.querySelector("#test-preview-path").textContent = "";
      document.querySelector("#test-preview-description").textContent =
        "Choose a file to inspect its source.";
      document.querySelector("#test-preview-status").textContent = "—";
      document.querySelector("#test-preview-status").className = "test-status";
      document.querySelector("#test-source").textContent = "";
      setMessage("No test files were found in this engine's configured folder.", true);
    }
    await refreshRuns();
    return true;
  } catch (error) {
    if (tool === toolSelect.value) {
      testCount.textContent = "Unavailable";
      setLibraryMessage(
        error instanceof Error ? error.message : "Could not load the configured folder.",
        true,
      );
      testList.replaceChildren();
      const message = document.createElement("p");
      message.className = "explorer-message error";
      message.textContent = error instanceof Error ? error.message : "Could not load tests.";
      testList.append(message);
    }
    return false;
  }
}

toolSelect.addEventListener("change", () => {
  selectedTest = null;
  previewedTest = null;
  document.querySelector("#test-id").value = "";
  document.querySelector("#selected-test-name").textContent = "None";
  document.querySelector("#test-preview-name").textContent = "Select a test file";
  document.querySelector("#test-preview-path").textContent = "";
  document.querySelector("#test-preview-description").textContent =
    "Choose a file to inspect its source.";
  document.querySelector("#test-preview-status").textContent = "—";
  document.querySelector("#test-preview-status").className = "test-status";
  document.querySelector("#test-source").textContent = "";
  updateRunActions();
  setMessage("Select a runnable test for this tool from Test Explorer.");
  renderTestList();
  void loadTestCatalog(toolSelect.value);
});

for (const button of viewButtons) {
  button.addEventListener("click", () => {
    showView(button.dataset.viewTarget);
  });
}

useSelectedTestButton.addEventListener("click", () => {
  if (
    selectedTest?.runnable
    && environmentProfiles.some((profile) => profile.id === environmentSelect.value)
  ) {
    showView("runs");
  }
});

for (const button of planTreeItems) {
  button.addEventListener("click", () => {
    selectPlanComponent(button.dataset.component);
  });
}

exportJMeterButton.addEventListener("click", () => {
  void exportPlan("jmeter");
});
exportK6Button.addEventListener("click", () => {
  void exportPlan("k6");
});

environmentSelect.addEventListener("change", () => {
  renderEnvironmentSelection();
  updateRunActions();
  if (selectedTest?.runnable) {
    setMessage(
      environmentSelect.value
        ? `${selectedTest.name} selected. Runs are restricted to the approved local health endpoint.`
        : "Choose an environment profile to continue.",
    );
  }
});

environmentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (environmentRequestInProgress || !environmentForm.reportValidity()) {
    return;
  }
  environmentRequestInProgress = true;
  saveEnvironmentButton.disabled = true;
  setEnvironmentMessage("Saving environment profile…");
  const payload = {
    name: environmentNameInput.value.trim(),
    base_url: environmentBaseUrlInput.value.trim(),
    description: environmentDescriptionInput.value.trim(),
  };
  const method = editingEnvironmentId ? "PUT" : "POST";
  const url = editingEnvironmentId
    ? `/api/v1/environments/${encodeURIComponent(editingEnvironmentId)}`
    : "/api/v1/environments";
  try {
    const response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        apiErrorMessage(result, response.status, "Could not save this profile"),
      );
    }
    resetEnvironmentForm();
    if (await loadEnvironmentProfiles()) {
      environmentSelect.value = result.id;
      renderEnvironmentSelection();
      updateRunActions();
      setEnvironmentMessage(`${result.name} saved. Its Base URL is reference metadata only.`);
    } else {
      setEnvironmentMessage(
        `${result.name} was saved, but the profile list could not be refreshed.`,
        true,
      );
    }
  } catch (error) {
    setEnvironmentMessage(
      error instanceof Error ? error.message : "Could not save this profile.",
      true,
    );
  } finally {
    environmentRequestInProgress = false;
    saveEnvironmentButton.disabled = false;
  }
});

cancelEnvironmentEditButton.addEventListener("click", () => {
  resetEnvironmentForm();
  setEnvironmentMessage("Edit cancelled.");
});

engineConfigForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (engineConfigRequestInProgress) {
    return;
  }
  engineConfigRequestInProgress = true;
  saveEngineConfigButton.disabled = true;
  resetEngineConfigButton.disabled = true;
  setEngineConfigMessage("Saving executable locations…");
  try {
    const response = await fetch("/api/v1/engine-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        k6_path: k6ExecutablePathInput.value.trim() || null,
        jmeter_path: jmeterExecutablePathInput.value.trim() || null,
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        apiErrorMessage(result, response.status, "Could not save engine configuration"),
      );
    }
    k6ExecutablePathInput.value = result.k6_path ?? "";
    jmeterExecutablePathInput.value = result.jmeter_path ?? "";
    setEngineConfigMessage(
      "Executable locations saved. The worker uses them when it starts each run.",
    );
  } catch (error) {
    setEngineConfigMessage(
      error instanceof Error ? error.message : "Could not save engine configuration.",
      true,
    );
  } finally {
    engineConfigRequestInProgress = false;
    saveEngineConfigButton.disabled = false;
    resetEngineConfigButton.disabled = false;
  }
});

resetEngineConfigButton.addEventListener("click", () => {
  k6ExecutablePathInput.value = "";
  jmeterExecutablePathInput.value = "";
  engineConfigForm.requestSubmit();
});

libraryForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loadLibraryButton.disabled = true;
  setLibraryMessage("Loading test folder…");
  try {
    const response = await fetch("/api/v1/tests/library", {
      method: "PUT",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        path: testsDirectoryInput.value.trim(),
        tool: toolSelect.value,
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.detail ?? `Could not use this folder (HTTP ${response.status}).`);
    }
    testsDirectoryInput.value = result.path;
    if (await loadTestCatalog(toolSelect.value)) {
      const engineName = toolSelect.value === "jmeter" ? "JMeter" : "k6";
      setLibraryMessage(`Loaded ${engineName} folder: ${result.path}`);
    }
  } catch (error) {
    setLibraryMessage(
      error instanceof Error ? error.message : "Could not load the selected folder.",
      true,
    );
  } finally {
    loadLibraryButton.disabled = false;
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!environmentProfiles.some((profile) => profile.id === environmentSelect.value)) {
    showView("explorer");
    environmentSelect.focus();
    setMessage("Select an environment profile in Test Explorer before running.", true);
    return;
  }
  if (!selectedTest?.runnable) {
    setMessage("Select an approved test from Test Explorer before running.", true);
    return;
  }
  submitButton.disabled = true;
  setMessage("Submitting the selected test...");
  const payload = {
    tool: document.querySelector("#tool").value,
    test_id: document.querySelector("#test-id").value,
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
    setMessage("Test run queued successfully.");
    await refreshRuns();
  } catch (error) {
    setMessage(error instanceof Error ? error.message : "The run could not be queued.", true);
  } finally {
    updateRunActions();
  }
});

showView("explorer");
void loadEnvironmentProfiles();
void loadEngineConfiguration();
void loadTestCatalog(toolSelect.value);
void loadTestCatalog(toolSelect.value === "k6" ? "jmeter" : "k6", false);
refreshRuns();
window.setInterval(refreshRuns, 2000);
