const form = document.querySelector("#run-form");
const submitButton = document.querySelector("#submit-button");
const formMessage = document.querySelector("#form-message");
const historyBody = document.querySelector("#run-history");
const runCount = document.querySelector("#run-count");
const runEmpty = document.querySelector("#run-empty");
const runDetail = document.querySelector("#run-detail");
const reportEmpty = document.querySelector("#report-empty");
const reportContent = document.querySelector("#report-content");
const reportHistory = document.querySelector("#report-history");
const downloadReportButton = document.querySelector("#download-report");
const toolSelect = document.querySelector("#tool");
const viewButtons = document.querySelectorAll("[data-view-target]");
const pageViews = document.querySelectorAll(".page-view");
const useSelectedTestButton = document.querySelector("#use-selected-test");
const convertToK6Button = document.querySelector("#convert-to-k6");
const conversionResult = document.querySelector("#conversion-result");
const conversionSummary = document.querySelector("#conversion-summary");
const conversionWarnings = document.querySelector("#conversion-warnings");
const convertedK6Source = document.querySelector("#converted-k6-source");
const downloadConvertedK6Button = document.querySelector("#download-converted-k6");
const conversionMessage = document.querySelector("#conversion-message");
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
const serviceForm = document.querySelector("#service-form");
const serviceBaseUrls = document.querySelector("#service-base-urls");
const serviceList = document.querySelector("#service-list");
const serviceCount = document.querySelector("#service-count");
const serviceDefaultOauth = document.querySelector("#service-default-oauth");
const serviceMessage = document.querySelector("#service-message");
const serviceFormTitle = document.querySelector("#service-form-title");
const cancelServiceEditButton = document.querySelector("#cancel-service-edit");
const endpointForm = document.querySelector("#endpoint-form");
const endpointService = document.querySelector("#endpoint-service");
const endpointOauth = document.querySelector("#endpoint-oauth");
const endpointMessage = document.querySelector("#endpoint-message");
const endpointFormTitle = document.querySelector("#endpoint-form-title");
const cancelEndpointEditButton = document.querySelector("#cancel-endpoint-edit");
const runEndpointSelect = document.querySelector("#run-endpoint");
const oauthForm = document.querySelector("#oauth-form");
const oauthList = document.querySelector("#oauth-list");
const oauthCount = document.querySelector("#oauth-count");
const oauthMessage = document.querySelector("#oauth-message");
const oauthFormTitle = document.querySelector("#oauth-form-title");
const cancelOauthEditButton = document.querySelector("#cancel-oauth-edit");
const engineConfigForm = document.querySelector("#engine-config-form");
const k6ExecutablePathInput = document.querySelector("#k6-executable-path");
const jmeterExecutablePathInput = document.querySelector("#jmeter-executable-path");
const engineConfigMessage = document.querySelector("#engine-config-message");
const saveEngineConfigButton = document.querySelector("#save-engine-config");
const resetEngineConfigButton = document.querySelector("#reset-engine-config");
const playwrightEnvironmentSelect = document.querySelector("#playwright-environment");
const playwrightEndpointSelect = document.querySelector("#playwright-endpoint");
const playwrightApiMessage = document.querySelector("#playwright-api-message");
const playwrightApiResult = document.querySelector("#playwright-api-result");
const playwrightApiSource = document.querySelector("#playwright-api-source");
const playwrightApiTitle = document.querySelector("#playwright-api-title");
const downloadPlaywrightApiButton = document.querySelector("#download-playwright-api");
const playwrightRecordingForm = document.querySelector("#playwright-recording-form");
const playwrightRecordingMessage = document.querySelector("#playwright-recording-message");
const playwrightRecordingLog = document.querySelector("#playwright-recording-log");
const startPlaywrightRecordingButton = document.querySelector("#start-playwright-recording");
const scenarioSaved = document.querySelector("#scenario-saved");
const scenarioName = document.querySelector("#scenario-name");
const scenarioEndpoint = document.querySelector("#scenario-endpoint");
const scenarioDefinition = document.querySelector("#scenario-definition");
const scenarioData = document.querySelector("#scenario-data");
const runScenarioSelect = document.querySelector("#run-scenario");
const runScenarioEngine = document.querySelector("#run-scenario-engine");
const scenarioMessage = document.querySelector("#scenario-message");
const scenarioDelete = document.querySelector("#scenario-delete");
let savedScenarios = [];
let selectedRunId = null;
let currentReportRuns = [];
let selectedTest = null;
let previewedTest = null;
let convertedK6 = null;
let conversionInProgress = false;
let testCatalog = [];
const testCatalogByTool = { k6: [], jmeter: [] };
let environmentProfiles = [];
let microservices = [];
let oauthProfiles = [];
let editingEnvironmentId = null;
const collapsedFolders = new Set();
let refreshInProgress = false;
let planExportInProgress = false;
let environmentRequestInProgress = false;
let engineConfigRequestInProgress = false;
let editingServiceId = null;
let editingEndpoint = null;
let editingOAuthProfileId = null;
let editingOAuthGrantType = null;
let editingOAuthStore = null;
let generatedPlaywrightApi = null;
let recordingPollTimer = null;

// The API returns UTC times without a zone suffix.
function parseServerDate(value) {
  return new Date(/(Z|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`);
}

function formatDate(value) {
  return parseServerDate(value).toLocaleString();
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

function setCatalogMessage(element, message, isError = false) {
  element.textContent = message;
  element.classList.toggle("error", isError);
}

function renderOAuthOptions() {
  const defaultValue = serviceDefaultOauth.value;
  const endpointValue = endpointOauth.value;
  for (const [select, placeholder, selectedValue] of [
    [serviceDefaultOauth, "No default authentication", defaultValue],
    [endpointOauth, "Use service default", endpointValue],
  ]) {
    select.replaceChildren(new Option(placeholder, ""));
    for (const profile of oauthProfiles) {
      select.add(new Option(profile.name, profile.id));
    }
    if (oauthProfiles.some((profile) => profile.id === selectedValue)) {
      select.value = selectedValue;
    }
  }
}

function renderServiceBaseInputs() {
  serviceBaseUrls.replaceChildren();
  for (const profile of environmentProfiles) {
    const label = document.createElement("label");
    label.textContent = `Base URL · ${profile.name}`;
    const input = document.createElement("input");
    input.type = "url";
    input.maxLength = 2048;
    input.placeholder = "https://service.example.internal";
    input.className = "service-base-url";
    input.dataset.environmentId = profile.id;
    serviceBaseUrls.append(label, input);
  }
}

function startEditingService(service) {
  editingServiceId = service.id;
  document.querySelector("#service-name").value = service.name;
  document.querySelector("#service-description").value = service.description;
  serviceDefaultOauth.value = service.default_oauth_profile_id ?? "";
  for (const input of serviceBaseUrls.querySelectorAll(".service-base-url")) {
    const saved = service.base_urls.find(
      (item) => item.environment_id === input.dataset.environmentId,
    );
    input.value = saved?.base_url ?? "";
  }
  serviceFormTitle.textContent = `Edit ${service.name}`;
  document.querySelector("#save-service").textContent = "Save service changes";
  cancelServiceEditButton.hidden = false;
  serviceForm.scrollIntoView({ behavior: "smooth", block: "start" });
}

function startEditingEndpoint(service, endpoint) {
  editingEndpoint = { serviceId: service.id, endpointId: endpoint.id };
  endpointService.value = service.id;
  document.querySelector("#endpoint-name").value = endpoint.name;
  document.querySelector("#endpoint-path").value = endpoint.path;
  document.querySelector("#endpoint-method").value = endpoint.method;
  document.querySelector("#endpoint-body").value = endpoint.request_body
    ? JSON.stringify(endpoint.request_body, null, 2)
    : "";
  endpointOauth.value = endpoint.oauth_profile_id ?? "";
  endpointFormTitle.textContent = `Edit ${endpoint.name}`;
  document.querySelector("#save-endpoint").textContent = "Save endpoint changes";
  cancelEndpointEditButton.hidden = false;
  endpointForm.scrollIntoView({ behavior: "smooth", block: "start" });
}

function startEditingOAuthProfile(profile) {
  editingOAuthProfileId = profile.id;
  editingOAuthGrantType = profile.grant_type;
  editingOAuthStore = profile.credential_store;
  document.querySelector("#oauth-name").value = profile.name;
  document.querySelector("#oauth-token-url").value = profile.token_url;
  document.querySelector("#oauth-grant-type").value = profile.grant_type;
  document.querySelector("#oauth-credential-store").value = profile.credential_store;
  updateOAuthGrantFields();
  document.querySelector("#oauth-client-auth").value = profile.client_auth_method;
  document.querySelector("#oauth-scopes").value = profile.scopes;
  for (const selector of [
    "#oauth-client-id",
    "#oauth-client-secret",
    "#oauth-username",
    "#oauth-password",
  ]) {
    document.querySelector(selector).value = "";
  }
  oauthFormTitle.textContent = `Edit ${profile.name}`;
  document.querySelector("#save-oauth").textContent = "Save profile changes";
  cancelOauthEditButton.hidden = false;
  setCatalogMessage(oauthMessage, "Leave credentials blank to keep them unchanged, or enter all values required by the grant.");
  oauthForm.scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderRunEndpointOptions() {
  const selectedId = runEndpointSelect.value;
  runEndpointSelect.replaceChildren(new Option("Local health check", ""));
  for (const service of microservices) {
    const base = service.base_urls.find(
      (item) => item.environment_id === environmentSelect.value && item.allowed_to_run,
    );
    for (const endpoint of service.endpoints) {
      const option = new Option(
        `${service.name} · ${endpoint.method} ${endpoint.path} — ${endpoint.name}`,
        endpoint.id,
      );
      option.disabled = !base;
      option.dataset.serviceId = service.id;
      runEndpointSelect.add(option);
    }
  }
  if ([...runEndpointSelect.options].some((option) => option.value === selectedId && !option.disabled)) {
    runEndpointSelect.value = selectedId;
  } else {
    runEndpointSelect.value = "";
  }
}

function renderPlaywrightOptions() {
  const selectedEnvironment = playwrightEnvironmentSelect.value || environmentSelect.value;
  const selectedEndpointId = playwrightEndpointSelect.value;
  playwrightEnvironmentSelect.replaceChildren(
    new Option("Select an allow-listed environment", ""),
  );
  for (const profile of environmentProfiles.filter((item) => item.allowed_to_run)) {
    playwrightEnvironmentSelect.add(new Option(profile.name, profile.id));
  }
  if (environmentProfiles.some(
    (profile) => profile.id === selectedEnvironment && profile.allowed_to_run,
  )) {
    playwrightEnvironmentSelect.value = selectedEnvironment;
  }

  playwrightEndpointSelect.replaceChildren(new Option("Select an endpoint", ""));
  for (const service of microservices) {
    const base = service.base_urls.find(
      (item) => item.environment_id === playwrightEnvironmentSelect.value && item.allowed_to_run,
    );
    if (!base) {
      continue;
    }
    for (const endpoint of service.endpoints) {
      const option = new Option(
        `${service.name} · ${endpoint.method} ${endpoint.path} — ${endpoint.name}`,
        endpoint.id,
      );
      playwrightEndpointSelect.add(option);
    }
  }
  if ([...playwrightEndpointSelect.options].some(
    (option) => option.value === selectedEndpointId,
  )) {
    playwrightEndpointSelect.value = selectedEndpointId;
  }
}

function updateRunLimits(config) {
  const updateOptions = (select, values, maximum, labelForValue) => {
    const selected = Number(select.value);
    const options = [...new Set([1, ...values.filter((value) => value <= maximum), maximum])]
      .sort((left, right) => left - right);
    select.replaceChildren(
      ...options.map((value) => new Option(labelForValue(value), String(value))),
    );
    select.value = String(options.includes(selected) ? selected : Math.min(10, maximum));
  };
  updateOptions(
    document.querySelector("#virtual-users"),
    [5, 10, 25, 50],
    config.max_virtual_users,
    (value) => `${value} ${value === 1 ? "user" : "users"}`,
  );
  updateOptions(
    document.querySelector("#duration"),
    [5, 10, 30, 60, 300],
    config.max_duration_seconds,
    (value) => `${value} ${value === 1 ? "second" : "seconds"}`,
  );
  document.querySelector("#builder-users").max = String(config.max_virtual_users);
  document.querySelector("#builder-duration").max = String(config.max_duration_seconds);
  document.querySelector("#builder-limit-help").textContent =
    `Configured maximum: ${config.max_virtual_users} users and ${config.max_duration_seconds} seconds.`;
  document.querySelector("#run-limit-notice").textContent =
    `${config.max_virtual_users} virtual users and ${config.max_duration_seconds} seconds`;
}

async function loadAppConfig() {
  try {
    const response = await fetch("/api/v1/config", {
      headers: { Accept: "application/json" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(result, response.status, "Could not load run limits"));
    }
    updateRunLimits(result);
  } catch (error) {
    setMessage(
      error instanceof Error ? error.message : "Could not load configured run limits.",
      true,
    );
  }
}

function renderMicroservices() {
  serviceCount.textContent = `${microservices.length} ${microservices.length === 1 ? "service" : "services"}`;
  const selectedService = endpointService.value;
  endpointService.replaceChildren(new Option("Select a service", ""));
  for (const service of microservices) {
    endpointService.add(new Option(service.name, service.id));
  }
  if (microservices.some((service) => service.id === selectedService)) {
    endpointService.value = selectedService;
  }
  serviceList.replaceChildren();
  if (microservices.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "Add a service and at least one allow-listed environment base URL.";
    serviceList.append(empty);
  }
  for (const service of microservices) {
    const card = document.createElement("article");
    card.className = "catalog-card";
    const heading = document.createElement("div");
    heading.className = "catalog-card-heading";
    const title = document.createElement("h3");
    title.textContent = service.name;
    const cardActions = document.createElement("div");
    cardActions.className = "catalog-card-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "secondary-button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => startEditingService(service));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "danger-button";
    remove.textContent = "Delete service";
    remove.addEventListener("click", () => void deleteMicroservice(service.id));
    cardActions.append(edit, remove);
    heading.append(title, cardActions);
    card.append(heading);
    if (service.description) {
      const description = document.createElement("p");
      description.textContent = service.description;
      card.append(description);
    }
    for (const base of service.base_urls) {
      const baseLine = document.createElement("p");
      baseLine.className = "catalog-base-url";
      baseLine.textContent = `${base.environment_name}: ${base.base_url}${base.allowed_to_run ? "" : " (not allow-listed)"}`;
      card.append(baseLine);
    }
    const endpoints = document.createElement("div");
    endpoints.className = "catalog-endpoints";
    for (const endpoint of service.endpoints) {
      const row = document.createElement("div");
      row.className = "catalog-endpoint";
      const label = document.createElement("code");
      label.textContent = `${endpoint.method} ${endpoint.path} · ${endpoint.name}`;
      const actions = document.createElement("span");
      actions.className = "catalog-endpoint-actions";
      const editEndpoint = document.createElement("button");
      editEndpoint.type = "button";
      editEndpoint.className = "text-button";
      editEndpoint.textContent = "Edit";
      editEndpoint.addEventListener("click", () => startEditingEndpoint(service, endpoint));
      const deleteEndpoint = document.createElement("button");
      deleteEndpoint.type = "button";
      deleteEndpoint.className = "text-button";
      deleteEndpoint.textContent = "Remove";
      deleteEndpoint.addEventListener("click", () => void deleteServiceEndpoint(service.id, endpoint.id));
      actions.append(editEndpoint, deleteEndpoint);
      row.append(label, actions);
      endpoints.append(row);
    }
    if (service.endpoints.length === 0) {
      const emptyEndpoints = document.createElement("p");
      emptyEndpoints.className = "property-help";
      emptyEndpoints.textContent = "No endpoints saved.";
      endpoints.append(emptyEndpoints);
    }
    card.append(endpoints);
    serviceList.append(card);
  }
  renderRunEndpointOptions();
  renderEnvironmentSelection();
  updateRunActions();
  renderPlaywrightOptions();
}

function renderOAuthProfiles() {
  oauthCount.textContent = `${oauthProfiles.length} ${oauthProfiles.length === 1 ? "profile" : "profiles"}`;
  renderOAuthOptions();
  oauthList.replaceChildren();
  if (oauthProfiles.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "No OAuth profiles saved. Credentials are write-only after saving.";
    oauthList.append(empty);
  }
  for (const profile of oauthProfiles) {
    const card = document.createElement("article");
    card.className = "catalog-card";
    const heading = document.createElement("div");
    heading.className = "catalog-card-heading";
    const title = document.createElement("h3");
    title.textContent = profile.name;
    const cardActions = document.createElement("div");
    cardActions.className = "catalog-card-actions";
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "secondary-button";
    edit.textContent = "Edit";
    edit.addEventListener("click", () => startEditingOAuthProfile(profile));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "danger-button";
    remove.textContent = "Delete profile";
    remove.addEventListener("click", () => void deleteOAuthProfile(profile.id));
    cardActions.append(edit, remove);
    heading.append(title, cardActions);
    const tokenUrl = document.createElement("code");
    tokenUrl.textContent = profile.token_url;
    const auth = document.createElement("p");
    auth.textContent = `${profile.grant_type === "password" ? "Password grant" : "Client credentials"} · ${profile.client_auth_method === "basic" ? "HTTP Basic" : "Client credentials in request body"} · ${profile.has_credentials ? (profile.credential_store === "keyring" ? "OS keyring" : "Encrypted database") : "Credentials missing"}`;
    card.append(heading, tokenUrl, auth);
    oauthList.append(card);
  }
}

async function loadCatalogs() {
  const [servicesResponse, oauthResponse] = await Promise.all([
    fetch("/api/v1/services", { headers: { Accept: "application/json" } }),
    fetch("/api/v1/oauth-profiles", { headers: { Accept: "application/json" } }),
  ]);
  const [servicesResult, oauthResult] = await Promise.all([
    servicesResponse.json(),
    oauthResponse.json(),
  ]);
  if (!servicesResponse.ok) {
    throw new Error(apiErrorMessage(servicesResult, servicesResponse.status, "Could not load services"));
  }
  if (!oauthResponse.ok) {
    throw new Error(apiErrorMessage(oauthResult, oauthResponse.status, "Could not load OAuth profiles"));
  }
  microservices = servicesResult.services;
  oauthProfiles = oauthResult.profiles;
  renderMicroservices();
  renderOAuthProfiles();
  renderPlaywrightOptions();
  renderScenarioEndpoints();
}

async function sendCatalogRequest(url, method, payload) {
  const response = await fetch(url, {
    method,
    headers: {
      Accept: "application/json",
      ...(payload ? { "Content-Type": "application/json" } : {}),
    },
    ...(payload ? { body: JSON.stringify(payload) } : {}),
  });
  if (response.status === 204) {
    if (!response.ok) {
      throw new Error(`Request failed (HTTP ${response.status}).`);
    }
    return null;
  }
  const result = await response.json();
  if (!response.ok) {
    throw new Error(apiErrorMessage(result, response.status, "Request failed"));
  }
  return result;
}

async function deleteMicroservice(serviceId) {
  if (!window.confirm("Delete this service and all its endpoints?")) {
    return;
  }
  try {
    await sendCatalogRequest(`/api/v1/services/${encodeURIComponent(serviceId)}`, "DELETE");
    await loadCatalogs();
    setCatalogMessage(serviceMessage, "Service deleted.");
  } catch (error) {
    setCatalogMessage(serviceMessage, error instanceof Error ? error.message : "Could not delete service.", true);
  }
}

async function deleteServiceEndpoint(serviceId, endpointId) {
  if (!window.confirm("Delete this service endpoint?")) {
    return;
  }
  try {
    await sendCatalogRequest(
      `/api/v1/services/${encodeURIComponent(serviceId)}/endpoints/${encodeURIComponent(endpointId)}`,
      "DELETE",
    );
    await loadCatalogs();
    setCatalogMessage(endpointMessage, "Endpoint deleted.");
  } catch (error) {
    setCatalogMessage(endpointMessage, error instanceof Error ? error.message : "Could not delete endpoint.", true);
  }
}

async function deleteOAuthProfile(profileId) {
  if (!window.confirm("Delete this OAuth profile?")) {
    return;
  }
  try {
    await sendCatalogRequest(`/api/v1/oauth-profiles/${encodeURIComponent(profileId)}`, "DELETE");
    await loadCatalogs();
    setCatalogMessage(oauthMessage, "OAuth profile deleted.");
  } catch (error) {
    setCatalogMessage(oauthMessage, error instanceof Error ? error.message : "Could not delete OAuth profile.", true);
  }
}

function apiErrorMessage(result, statusCode, fallback) {
  if (Array.isArray(result.detail)) {
    return result.detail.map((issue) => issue.msg).join(" ");
  }
  return result.detail ?? `${fallback} (HTTP ${statusCode}).`;
}

function renderScenarioEndpoints() {
  const selected = scenarioEndpoint.value;
  scenarioEndpoint.replaceChildren(new Option("Select a saved endpoint", ""));
  for (const service of microservices) {
    for (const endpoint of service.endpoints) {
      scenarioEndpoint.add(new Option(`${service.name} · ${endpoint.method} ${endpoint.path} — ${endpoint.name}`, endpoint.id));
    }
  }
  scenarioEndpoint.value = selected;
}

async function loadScenarios(selectedId = "") {
  savedScenarios = await sendCatalogRequest("/api/v1/scenarios", "GET");
  scenarioSaved.replaceChildren(new Option("New scenario", ""));
  for (const scenario of savedScenarios) {
    scenarioSaved.add(new Option(scenario.name, scenario.id));
  }
  scenarioSaved.value = selectedId;
  scenarioDelete.disabled = !scenarioSaved.value;
  const runScenarioId = runScenarioSelect.value;
  runScenarioSelect.replaceChildren(new Option("None — run the selected test", ""));
  for (const scenario of savedScenarios) {
    runScenarioSelect.add(new Option(scenario.name, scenario.id));
  }
  runScenarioSelect.value = savedScenarios.some((item) => item.id === runScenarioId) ? runScenarioId : "";
  renderEnvironmentSelection();
  updateRunActions();
}

scenarioSaved.addEventListener("change", () => {
  const scenario = savedScenarios.find((item) => item.id === scenarioSaved.value);
  scenarioName.value = scenario?.name ?? "";
  scenarioDefinition.value = JSON.stringify({
    variables: scenario?.variables ?? {},
    steps: scenario?.steps ?? [],
  }, null, 2);
  scenarioData.value = scenario?.data_csv ?? "";
  scenarioDelete.disabled = !scenario;
  setCatalogMessage(scenarioMessage, "");
});

document.querySelector("#scenario-add-step").addEventListener("click", () => {
  try {
    if (!scenarioEndpoint.value) {
      throw new Error("Select a saved endpoint first.");
    }
    const definition = JSON.parse(scenarioDefinition.value);
    if (!Array.isArray(definition.steps)) {
      throw new Error("The scenario definition must have a steps array.");
    }
    definition.steps.push({ endpoint_id: scenarioEndpoint.value });
    scenarioDefinition.value = JSON.stringify(definition, null, 2);
    setCatalogMessage(scenarioMessage, "Endpoint added. Save the scenario to keep it.");
  } catch (error) {
    setCatalogMessage(scenarioMessage, error instanceof Error ? error.message : "Invalid definition.", true);
  }
});

document.querySelector("#scenario-save").addEventListener("click", async () => {
  try {
    const definition = JSON.parse(scenarioDefinition.value);
    if (!definition || typeof definition !== "object" || Array.isArray(definition)) {
      throw new Error("Scenario definition must be a JSON object.");
    }
    const id = scenarioSaved.value;
    const result = await sendCatalogRequest(
      id ? `/api/v1/scenarios/${encodeURIComponent(id)}` : "/api/v1/scenarios",
      id ? "PUT" : "POST",
      { ...definition, name: scenarioName.value, data_csv: scenarioData.value },
    );
    await loadScenarios(result.id);
    setCatalogMessage(scenarioMessage, "Scenario saved. Choose it in Run Setup to run it.");
  } catch (error) {
    setCatalogMessage(scenarioMessage, error instanceof Error ? error.message : "Could not save scenario.", true);
  }
});

scenarioDelete.addEventListener("click", async () => {
  if (!scenarioSaved.value || !window.confirm("Delete this saved scenario?")) {
    return;
  }
  try {
    await sendCatalogRequest(`/api/v1/scenarios/${encodeURIComponent(scenarioSaved.value)}`, "DELETE");
    await loadScenarios();
    scenarioSaved.dispatchEvent(new Event("change"));
    setCatalogMessage(scenarioMessage, "Scenario deleted.");
  } catch (error) {
    setCatalogMessage(scenarioMessage, error instanceof Error ? error.message : "Could not delete scenario.", true);
  }
});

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
      subtitle: "Manage origins that are explicitly allow-listed for test runs.",
    },
    services: {
      title: "Services & Endpoints",
      subtitle: "Manage environment-specific service URLs and reusable API endpoints.",
    },
    oauth: {
      title: "OAuth Profiles",
      subtitle: "Store encrypted OAuth password-grant credentials for service runs.",
    },
    playwright: {
      title: "Playwright",
      subtitle: "Generate APIRequestContext tests and record local browser flows.",
    },
    "engine-config": {
      title: "Engine Setup",
      subtitle: "Configure the local k6 and JMeter executable locations.",
    },
    runs: {
      title: "Run Setup",
      subtitle: "Configure an approved test for the selected environment and review results.",
    },
    reporting: {
      title: "Reporting",
      subtitle: "Compare saved run results and export a concise report.",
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
  const scenarioRun = scenarioRunPlan();
  const selectedRunScenario = document.querySelector("#selected-run-scenario");
  if (scenarioRun) {
    const summary = scenarioRun.problem
      ?? `${scenarioRun.steps.length} ${scenarioRun.steps.length === 1 ? "step" : "steps"} run in order.`;
    selectedRunScenario.textContent = scenarioRun.scenario.name;
    document.querySelector("#selected-run-target").textContent =
      scenarioRun.steps[0]?.url ?? "Not ready";
    document.querySelector(".run-target-help").textContent = scenarioRun.nonGet
      ? `${summary} Some steps can change data. You must confirm before every run.`
      : summary;
    environmentProfileDetails.textContent = `Scenario ${scenarioRun.scenario.name}: ${summary}`;
    return;
  }
  selectedRunScenario.textContent = "GET /health";
  const selectedEndpointId = runEndpointSelect.value;
  const endpointEntry = microservices
    .map((service) => ({
      service,
      endpoint: service.endpoints.find((item) => item.id === selectedEndpointId),
    }))
    .find((entry) => entry.endpoint);
  const selectedRunTarget = document.querySelector("#selected-run-target");
  const runTargetHelp = document.querySelector(".run-target-help");
  if (!selected) {
    environmentProfileDetails.textContent =
      "Select an allow-listed environment profile before continuing.";
    selectedRunTarget.textContent = "Select an environment";
    runTargetHelp.textContent = "Select an environment before choosing a service endpoint.";
    return;
  }

  if (!selected.allowed_to_run) {
    environmentProfileDetails.textContent =
      `${selected.base_url} is not allow-listed. Ask an administrator to configure PULSECHECK_ALLOWED_TARGETS.`;
    selectedRunTarget.textContent = "Not allow-listed";
    runTargetHelp.textContent =
      "This profile cannot be used until its origin is allow-listed.";
    return;
  }

  let targetUrl = `${selected.base_url.replace(/\/+$/, "")}/health`;
  let runDescription = "GET /health";
  let targetAllowed = true;
  let nonGet = false;
  let requiresConfirmation = selected.requires_confirmation;
  if (endpointEntry) {
    const base = endpointEntry.service.base_urls.find(
      (item) => item.environment_id === selected.id,
    );
    if (!base || !base.allowed_to_run) {
      targetAllowed = false;
    } else {
      targetUrl = `${base.base_url.replace(/\/+$/, "")}${endpointEntry.endpoint.path}`;
      runDescription = `${endpointEntry.endpoint.method} ${endpointEntry.endpoint.path}`;
      nonGet = endpointEntry.endpoint.method !== "GET";
      requiresConfirmation = base.requires_confirmation;
    }
  }
  selectedRunTarget.textContent = targetAllowed ? targetUrl : "No allow-listed service base URL";
  selectedRunScenario.textContent = runDescription;
  runTargetHelp.textContent = nonGet
    ? "This request can change data. You must confirm it before every run."
    : requiresConfirmation
      ? "Non-local targets require confirmation before each run."
      : `${runDescription} will be used for this run.`;
  const reference = document.createElement("span");
  reference.textContent = "Run target: ";
  const url = document.createElement("code");
  url.textContent = targetAllowed ? targetUrl : "No allow-listed service base URL";
  const description = selected.description
    ? ` · ${selected.description}`
    : "";
  environmentProfileDetails.replaceChildren(
    reference,
    url,
    document.createTextNode(
      `${description}${description ? "." : ""} ${runDescription}${
        nonGet ? " This non-GET request requires confirmation." : ""
      }${
        requiresConfirmation
          ? " This non-local target will require confirmation before each run."
          : ""
      }`,
    ),
  );
}

function scenarioRunPlan() {
  const scenario = savedScenarios.find((item) => item.id === runScenarioSelect.value);
  if (!scenario) {
    return null;
  }
  const plan = { scenario, steps: [], nonGet: false, requiresConfirmation: false, problem: null };
  const environment = environmentProfiles.find(
    (profile) => profile.id === environmentSelect.value && profile.allowed_to_run,
  );
  if (!environment) {
    plan.problem = "Select an environment profile in Test Explorer first.";
    return plan;
  }
  for (const [index, step] of scenario.steps.entries()) {
    const service = microservices.find((item) =>
      item.endpoints.some((endpoint) => endpoint.id === step.endpoint_id),
    );
    if (!service) {
      plan.problem = `Step ${index + 1} uses an endpoint that no longer exists.`;
      return plan;
    }
    const endpoint = service.endpoints.find((item) => item.id === step.endpoint_id);
    const base = service.base_urls.find(
      (item) => item.environment_id === environment.id && item.allowed_to_run,
    );
    if (!base) {
      plan.problem = `Step ${index + 1}: ${service.name} has no allow-listed base URL for ${environment.name}.`;
      return plan;
    }
    plan.steps.push({
      method: endpoint.method,
      url: `${base.base_url.replace(/\/+$/, "")}${endpoint.path}`,
    });
    plan.nonGet ||= endpoint.method !== "GET";
    plan.requiresConfirmation ||= base.requires_confirmation;
  }
  return plan;
}

function updateRunActions() {
  const hasSelectedEnvironment = environmentProfiles.some(
    (profile) => profile.id === environmentSelect.value && profile.allowed_to_run,
  );
  const selectedEndpoint = [...runEndpointSelect.options].find(
    (option) => option.value === runEndpointSelect.value,
  );
  const canContinue = Boolean(
    selectedTest?.runnable
    && hasSelectedEnvironment
    && (!runEndpointSelect.value || (selectedEndpoint && !selectedEndpoint.disabled)),
  );
  const scenarioRun = scenarioRunPlan();
  runEndpointSelect.disabled = Boolean(scenarioRun);
  document.querySelector("#run-scenario-engine-field").hidden = !scenarioRun;
  document.querySelector("#selected-test-name").closest(".fixed-field").hidden = Boolean(scenarioRun);
  submitButton.firstChild.textContent = scenarioRun ? "Queue scenario " : "Queue selected test ";
  submitButton.disabled = scenarioRun ? Boolean(scenarioRun.problem) : !canContinue;
  useSelectedTestButton.disabled = !canContinue;
}

function renderEnvironmentProfiles() {
  const selectedId = environmentSelect.value;
  environmentSelect.replaceChildren(
    new Option("Select an environment profile", ""),
  );
  for (const profile of environmentProfiles) {
    const option = new Option(
      profile.allowed_to_run ? profile.name : `${profile.name} (not allow-listed)`,
      profile.id,
    );
    option.disabled = !profile.allowed_to_run;
    environmentSelect.add(option);
  }
  renderServiceBaseInputs();
  renderRunEndpointOptions();
  if (
    environmentProfiles.some(
      (profile) => profile.id === selectedId && profile.allowed_to_run,
    )
  ) {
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
    description.textContent = profile.allowed_to_run
      ? `${profile.description || "No description provided."} ${
        profile.requires_confirmation
          ? "Each run requires confirmation because this is a non-local target."
          : "Local target."
      }`
      : "Not allow-listed. Configure PULSECHECK_ALLOWED_TARGETS to enable runs.";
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
    renderPlaywrightOptions();
    try {
      await loadCatalogs();
    } catch (catalogError) {
      setCatalogMessage(
        serviceMessage,
        catalogError instanceof Error ? catalogError.message : "Could not load service catalog.",
        true,
      );
      setCatalogMessage(
        oauthMessage,
        catalogError instanceof Error ? catalogError.message : "Could not load OAuth profiles.",
        true,
      );
    }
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

async function generatePlaywrightApiScript() {
  const environment = environmentProfiles.find(
    (profile) => profile.id === playwrightEnvironmentSelect.value && profile.allowed_to_run,
  );
  const entry = microservices
    .map((service) => ({
      service,
      endpoint: service.endpoints.find(
        (endpoint) => endpoint.id === playwrightEndpointSelect.value,
      ),
    }))
    .find((item) => item.endpoint);
  const base = entry?.service.base_urls.find(
    (item) => item.environment_id === environment?.id && item.allowed_to_run,
  );
  if (!environment || !entry?.endpoint || !base) {
    setCatalogMessage(
      playwrightApiMessage,
      "Choose an allow-listed environment and a service endpoint with a base URL.",
      true,
    );
    return;
  }
  const targetUrl = `${base.base_url.replace(/\/+$/, "")}${entry.endpoint.path}`;
  setCatalogMessage(playwrightApiMessage, "Generating Playwright API test…");
  try {
    const response = await fetch("/api/v1/playwright/api-script", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        target_url: targetUrl,
        http_method: entry.endpoint.method,
        request_body: entry.endpoint.request_body,
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(result, response.status, "Could not generate API test"));
    }
    generatedPlaywrightApi = result;
    playwrightApiTitle.textContent = `Generated ${result.file_name}`;
    playwrightApiSource.textContent = result.source;
    playwrightApiResult.hidden = false;
    setCatalogMessage(
      playwrightApiMessage,
      "Review the script; it reads an optional bearer token from the environment and is not run by PulseCheck.",
    );
  } catch (error) {
    setCatalogMessage(
      playwrightApiMessage,
      error instanceof Error ? error.message : "Could not generate Playwright API test.",
      true,
    );
  }
}

async function pollPlaywrightRecording(recordingId) {
  try {
    const response = await fetch(
      `/api/v1/playwright/recordings/${encodeURIComponent(recordingId)}`,
      { headers: { Accept: "application/json" } },
    );
    const result = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(result, response.status, "Could not read recording status"));
    }
    if (result.status === "RUNNING") {
      setCatalogMessage(
        playwrightRecordingMessage,
        `Recorder is open. Close the browser to save ${result.file_name} in ${result.script_path}.`,
      );
      recordingPollTimer = window.setTimeout(
        () => void pollPlaywrightRecording(recordingId),
        1500,
      );
      return;
    }
    playwrightRecordingLog.textContent = result.log_tail ?? "";
    playwrightRecordingLog.hidden = !result.log_tail;
    if (result.status === "COMPLETED") {
      setCatalogMessage(
        playwrightRecordingMessage,
        `Recording saved to ${result.script_path}. Review it before running.`,
      );
    } else {
      setCatalogMessage(
        playwrightRecordingMessage,
        `Codegen stopped without saving a script. Check ${result.log_path} or install Chromium.`,
        true,
      );
    }
    startPlaywrightRecordingButton.disabled = false;
  } catch (error) {
    setCatalogMessage(
      playwrightRecordingMessage,
      error instanceof Error ? error.message : "Could not read recording status.",
      true,
    );
    startPlaywrightRecordingButton.disabled = false;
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

function runTestName(run) {
  if (run.scenario_id === "saved-scenario") return `Scenario: ${run.endpoint_name}`;
  const test = testCatalog.find(
    (item) => item.id === run.scenario_id && item.tool === run.tool,
  );
  return test?.name ?? (run.scenario_id === "local-health-check" ? "Local health check" : run.scenario_id);
}

function renderRun(run) {
  selectedRunId = run.id;
  runEmpty.hidden = true;
  runDetail.hidden = false;
  document.querySelector("#run-id").textContent = run.id;
  document.querySelector("#run-status").textContent = run.status;
  document.querySelector("#run-status").className = `state state-${run.status.toLowerCase()}`;
  document.querySelector("#run-test").textContent = runTestName(run);
  document.querySelector("#run-tool").textContent = run.tool === "jmeter" ? "Apache JMeter" : "k6";
  document.querySelector("#run-users").textContent = String(run.virtual_users);
  document.querySelector("#run-duration").textContent = `${run.duration_seconds}s`;
  document.querySelector("#run-environment").textContent = run.environment_name;
  document.querySelector("#run-target").textContent = run.target_url;
  const stages = run.load_profile?.stages ?? [];
  document.querySelector("#run-load").textContent =
    `${stages.length ? formatStages(stages) : "steady"}, ${run.load_profile?.think_time_ms ?? 1000} ms think time`;
  const stopping = run.status === "RUNNING" && Boolean(run.cancel_requested_at);
  document.querySelector("#run-message").textContent =
    run.error_message ?? (run.status === "COMPLETED"
      ? `Run completed against ${run.environment_name}.`
      : stopping
        ? "Stopping the load generator…"
        : `Run ${run.status.toLowerCase()} in the worker queue.`);
  const cancelButton = document.querySelector("#cancel-run");
  cancelButton.hidden = run.status !== "QUEUED" && run.status !== "RUNNING";
  cancelButton.disabled = stopping;

  const metrics = run.metrics;
  document.querySelector("#metric-requests").textContent = metrics ? String(metrics.requests) : "—";
  document.querySelector("#metric-average").textContent =
    metrics ? `${metrics.avg_response_time_ms.toFixed(1)} ms` : "—";
  document.querySelector("#metric-p95").textContent =
    metrics ? `${metrics.p95_response_time_ms.toFixed(1)} ms` : "—";
  document.querySelector("#metric-failures").textContent =
    metrics ? `${(metrics.failed_request_rate * 100).toFixed(2)}%` : "—";
}

document.querySelector("#cancel-run").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const response = await fetch(`/api/v1/runs/${encodeURIComponent(selectedRunId)}/cancel`, {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(result, response.status, "Could not stop the run"));
    }
    renderRun(result);
    await refreshRuns();
  } catch (error) {
    button.disabled = false;
    setMessage(error instanceof Error ? error.message : "Could not stop the run.", true);
  }
});

function formatStages(stages) {
  return stages.map((stage) => `${stage.duration_seconds}:${stage.target_users}`).join(", ");
}

function largestOption(selector) {
  return Math.max(...[...document.querySelector(selector).options].map((option) => Number(option.value)));
}

function presetStages(shape, users, duration) {
  const stage = (seconds, target) => ({ duration_seconds: seconds, target_users: target });
  const minimum = { ramp: 3, step: 8, spike: 10 }[shape];
  if (duration < minimum) {
    throw new Error(`This load shape needs a duration of at least ${minimum} seconds.`);
  }
  if (shape === "ramp") {
    const ramp = Math.max(1, Math.floor(duration / 4));
    return [stage(ramp, users), stage(duration - 2 * ramp, users), stage(ramp, 0)];
  }
  if (shape === "step") {
    const length = Math.floor(duration / 4);
    return [1, 2, 3, 4].flatMap((step) => {
      const target = Math.ceil((users * step) / 4);
      const total = step === 4 ? duration - 3 * length : length;
      return [stage(1, target), stage(total - 1, target)];
    });
  }
  const base = Math.max(1, Math.round(users / 5));
  const part = Math.floor((duration - 2) / 3);
  return [
    stage(part, base), stage(1, users), stage(part, users),
    stage(1, base), stage(duration - 2 - 2 * part, base),
  ];
}

function parseStages(text) {
  const stages = text.split(",").map((item) => {
    const match = item.trim().match(/^(\d+):(\d+)$/);
    if (!match) throw new Error("Write stages as seconds:users, for example 10:5, 30:5, 10:0.");
    return { duration_seconds: Number(match[1]), target_users: Number(match[2]) };
  });
  const seconds = stages.reduce((total, stage) => total + stage.duration_seconds, 0);
  const users = Math.max(...stages.map((stage) => stage.target_users));
  if (
    stages.length > 10 || stages.some((stage) => stage.duration_seconds < 1)
    || users < 1 || users > largestOption("#virtual-users")
    || seconds > largestOption("#duration")
  ) {
    throw new Error("Use up to 10 stages of at least 1 second, within the user and duration limits.");
  }
  return stages;
}

function readLoadProfile() {
  const shape = document.querySelector("#load-shape").value;
  const thinkTime = Number(document.querySelector("#think-time").value);
  if (!Number.isInteger(thinkTime) || thinkTime < 100 || thinkTime > 10000) {
    throw new Error("Think time must be a whole number from 100 to 10000 ms.");
  }
  let stages = [];
  if (shape === "custom") {
    stages = parseStages(document.querySelector("#load-stages").value);
  } else if (shape !== "steady") {
    stages = presetStages(
      shape,
      Number(document.querySelector("#virtual-users").value),
      Number(document.querySelector("#duration").value),
    );
  }
  return { think_time_ms: thinkTime, stages };
}

function updateLoadShape() {
  const select = document.querySelector("#load-shape");
  const input = document.querySelector("#load-stages");
  const custom = select.value === "custom";
  input.readOnly = !custom;
  document.querySelector("#virtual-users").disabled = custom;
  document.querySelector("#duration").disabled = custom;
  document.querySelector("#load-summary").textContent = select.selectedOptions[0].textContent;
  if (custom) return;
  try {
    input.value = formatStages(readLoadProfile().stages);
  } catch (error) {
    input.value = error.message;
  }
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
      runTestName(run),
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

function reportMetric(run, key) {
  return run.metrics ? run.metrics[key] : null;
}

function svgElement(name, attributes = {}) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) {
    element.setAttribute(key, String(value));
  }
  return element;
}

function renderLatencyChart(container, runs) {
  container.replaceChildren();
  if (runs.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "Completed runs with metrics will appear here.";
    container.append(empty);
    return;
  }

  const width = 640;
  const height = 250;
  const margin = { top: 16, right: 16, bottom: 38, left: 52 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const maxValue = Math.max(
    1,
    ...runs.flatMap((run) => [
      reportMetric(run, "avg_response_time_ms"),
      reportMetric(run, "p95_response_time_ms"),
    ]),
  );
  const x = (index) => margin.left + (
    runs.length === 1 ? plotWidth / 2 : (index * plotWidth) / (runs.length - 1)
  );
  const y = (value) => margin.top + plotHeight - (value / maxValue) * plotHeight;
  const chart = svgElement("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": "Average and 95th percentile response time for recent completed runs",
  });
  const title = svgElement("title");
  title.textContent = "Response time by run";
  chart.append(title);

  for (const fraction of [0, 0.5, 1]) {
    const value = maxValue * fraction;
    const gridY = y(value);
    chart.append(
      svgElement("line", {
        x1: margin.left,
        x2: width - margin.right,
        y1: gridY,
        y2: gridY,
        class: "chart-gridline",
      }),
    );
    const label = svgElement("text", {
      x: margin.left - 7,
      y: gridY + 3,
      "text-anchor": "end",
      class: "chart-axis-label",
    });
    label.textContent = value.toFixed(value < 10 ? 1 : 0);
    chart.append(label);
  }

  const series = [
    { key: "avg_response_time_ms", className: "chart-average-line", pointClass: "chart-average-point", name: "Average" },
    { key: "p95_response_time_ms", className: "chart-p95-line", pointClass: "chart-p95-point", name: "p95" },
  ];
  for (const item of series) {
    const points = runs.map((run, index) => {
      const value = reportMetric(run, item.key);
      return `${x(index)},${y(value)}`;
    });
    chart.append(
      svgElement("polyline", {
        points: points.join(" "),
        class: item.className,
      }),
    );
    runs.forEach((run, index) => {
      const value = reportMetric(run, item.key);
      const point = svgElement("circle", {
        cx: x(index),
        cy: y(value),
        r: 3.5,
        class: item.pointClass,
      });
      const pointTitle = svgElement("title");
      pointTitle.textContent =
        `${item.name}: ${value.toFixed(1)} ms · ${formatDate(run.created_at)}`;
      point.append(pointTitle);
      chart.append(point);
    });
  }

  const firstLabel = svgElement("text", {
    x: margin.left,
    y: height - 10,
    class: "chart-axis-label",
  });
  firstLabel.textContent = parseServerDate(runs[0].created_at).toLocaleDateString();
  chart.append(firstLabel);
  const lastLabel = svgElement("text", {
    x: width - margin.right,
    y: height - 10,
    "text-anchor": "end",
    class: "chart-axis-label",
  });
  lastLabel.textContent = parseServerDate(runs[runs.length - 1].created_at).toLocaleDateString();
  chart.append(lastLabel);
  container.append(chart);
}

function renderFailureChart(container, runs) {
  container.replaceChildren();
  if (runs.length === 0) {
    const empty = document.createElement("p");
    empty.className = "explorer-message";
    empty.textContent = "Completed runs with metrics will appear here.";
    container.append(empty);
    return;
  }

  for (const run of runs.slice(0, 12)) {
    const rate = Math.min(1, Math.max(0, reportMetric(run, "failed_request_rate")));
    const row = document.createElement("div");
    row.className = "failure-bar-row";
    const label = document.createElement("span");
    label.className = "failure-bar-label";
    label.textContent = run.id.slice(0, 8);
    label.title = `${run.environment_name} · ${formatDate(run.created_at)}`;
    const track = document.createElement("div");
    track.className = "failure-bar-track";
    track.setAttribute("role", "img");
    track.setAttribute(
      "aria-label",
      `${run.environment_name}: ${(rate * 100).toFixed(2)} percent request failures`,
    );
    const fill = document.createElement("div");
    fill.className = "failure-bar-fill";
    fill.style.width = `${rate * 100}%`;
    track.append(fill);
    const value = document.createElement("strong");
    value.className = "failure-bar-value";
    value.textContent = `${(rate * 100).toFixed(2)}%`;
    row.append(label, track, value);
    container.append(row);
  }
}

function renderReportTable(runs) {
  reportHistory.replaceChildren();
  for (const run of runs) {
    const row = document.createElement("tr");
    const metrics = run.metrics;
    const values = [
      formatDate(run.created_at),
      run.environment_name,
      run.tool === "jmeter" ? "JMeter" : "k6",
      String(run.virtual_users),
      metrics ? String(metrics.requests) : "—",
      metrics?.throughput_per_second == null ? "—" : metrics.throughput_per_second.toFixed(2),
      metrics ? metrics.avg_response_time_ms.toFixed(1) : "—",
      metrics?.p90_response_time_ms == null ? "—" : metrics.p90_response_time_ms.toFixed(1),
      metrics ? metrics.p95_response_time_ms.toFixed(1) : "—",
      metrics?.p99_response_time_ms == null ? "—" : metrics.p99_response_time_ms.toFixed(1),
      metrics ? `${(metrics.failed_request_rate * 100).toFixed(2)}%` : "—",
      metrics?.quality_gate?.status ?? "—",
      run.status,
    ];
    for (const [index, value] of values.entries()) {
      const cell = document.createElement("td");
      cell.textContent = value;
      if (index === values.length - 1) {
        cell.className = `table-state state-${run.status.toLowerCase()}`;
      }
      row.append(cell);
    }
    reportHistory.append(row);
  }
}

function reportSelectOptions(runs) {
  for (const id of ["report-baseline", "report-candidate", "report-selected-run"]) {
    const select = document.getElementById(id);
    // Rebuilding on every refresh would close a dropdown the user has open.
    if (
      select.options.length === runs.length
      && runs.every((run, index) => select.options[index].value === run.id)
    ) continue;
    const previous = select.value;
    select.replaceChildren();
    for (const run of runs) {
      const option = document.createElement("option");
      option.value = run.id;
      const created = parseServerDate(run.created_at).toLocaleString(undefined, {
        month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
      });
      option.textContent = `${created} · ${toolLabel(run)} · ${run.virtual_users} VUs · ${run.duration_seconds}s`;
      select.append(option);
    }
    if (runs.some((run) => run.id === previous)) {
      select.value = previous;
    } else if (id === "report-baseline" && runs.length > 1) {
      select.value = runs[1].id;
    }
  }
}

function toolLabel(run) {
  return run.tool === "jmeter" ? "JMeter" : "k6";
}

function runDifferences(baseline, candidate) {
  const describeLoad = (run) => {
    const stages = run.load_profile?.stages ?? [];
    return `${stages.length ? `ramping (${stages.map((stage) => `${stage.target_users} users in ${stage.duration_seconds}s`).join(", ")})` : "steady"}, ${run.load_profile?.think_time_ms ?? 1000} ms think time`;
  };
  return [
    ["Tool", toolLabel],
    ["Target", (run) => `${run.http_method} ${run.target_url}`],
    ["Scenario", (run) => run.endpoint_name],
    ["Users", (run) => String(run.virtual_users)],
    ["Duration", (run) => `${run.duration_seconds}s`],
    ["Load", describeLoad],
  ].filter(([, read]) => read(baseline) !== read(candidate))
    .map(([label, read]) => `${label}: ${read(baseline)} → ${read(candidate)}`);
}

function renderComparison(baseline, candidate) {
  const comparison = document.getElementById("report-comparison");
  comparison.replaceChildren();
  for (const [side, run] of [["baseline", baseline], ["candidate", candidate]]) {
    document.getElementById(`report-${side}-info`).textContent = run
      ? `${run.http_method} ${run.target_url} · ${run.environment_name} · run ${run.id.slice(0, 8)}`
      : "";
  }

  const note = document.getElementById("report-compare-note");
  note.className = "compare-note";
  const differences = baseline && candidate ? runDifferences(baseline, candidate) : [];
  if (!baseline || !candidate) {
    note.textContent = "Complete a run to compare results.";
  } else if (baseline.id === candidate.id) {
    note.textContent = "Both sides show the same run. Choose a different baseline or candidate.";
    note.classList.add("warn");
  } else if (differences.length) {
    note.textContent = `Not a like-for-like comparison. ${differences.join(" · ")}`;
    note.classList.add("warn");
  } else {
    note.textContent = "Same tool, target and load: a like-for-like comparison.";
    note.classList.add("same");
  }

  // [label, metric, unit, decimals, factor, which direction is an improvement]
  for (const [label, key, unit, decimals, factor, better] of [
    ["Requests", "requests", "", 0, 1, 0],
    ["Throughput", "throughput_per_second", " req/s", 2, 1, 1],
    ["Average response", "avg_response_time_ms", " ms", 1, 1, -1],
    ["p90 response", "p90_response_time_ms", " ms", 1, 1, -1],
    ["p95 response", "p95_response_time_ms", " ms", 1, 1, -1],
    ["p99 response", "p99_response_time_ms", " ms", 1, 1, -1],
    ["Error rate", "failed_request_rate", "%", 2, 100, -1],
  ]) {
    const before = baseline?.metrics?.[key];
    const after = candidate?.metrics?.[key];
    const format = (value) => value == null ? "—" : `${(value * factor).toFixed(decimals)}${unit}`;
    let change = "—";
    let tone = "neutral";
    if (before != null && after != null) {
      const delta = Number(((after - before) * factor).toFixed(decimals));
      if (delta === 0) {
        change = "No change";
      } else {
        const sign = delta > 0 ? "+" : "−";
        const percent = before && unit !== "%"
          ? ` (${sign}${Math.abs(((after - before) / before) * 100).toFixed(0)}%)`
          : "";
        change = `${sign}${Math.abs(delta).toFixed(decimals)}${unit === "%" ? " points" : unit}${percent}`;
        if (better) {
          const improved = Math.sign(delta) === better;
          tone = improved ? "better" : "worse";
          change += improved ? " · better" : " · worse";
        }
      }
    }
    const row = document.createElement("tr");
    for (const value of [label, format(before), format(after)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    const changeCell = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `change change-${tone}`;
    badge.textContent = change;
    changeCell.append(badge);
    row.append(changeCell);
    comparison.append(row);
  }
}

function renderReportDetails() {
  const findRun = (id) => currentReportRuns.find((run) => run.id === document.getElementById(id).value);
  renderComparison(findRun("report-baseline"), findRun("report-candidate"));
  const selected = findRun("report-selected-run");
  renderRunSummary(selected);
  renderQualityGate(selected?.metrics?.quality_gate);
  renderErrorBreakdown(selected?.metrics?.error_breakdown);
  renderTimeSeries(selected?.metrics?.time_series ?? []);
}

function renderRunSummary(run) {
  document.getElementById("report-selected-info").textContent = run
    ? `${run.http_method} ${run.target_url} · ${run.environment_name} · run ${run.id.slice(0, 8)}`
    : "";
  const stats = document.getElementById("report-detail-stats");
  stats.replaceChildren();
  for (const [label, key, unit, decimals, factor] of [
    ["Requests", "requests", "", 0, 1],
    ["Throughput", "throughput_per_second", " req/s", 2, 1],
    ["Average", "avg_response_time_ms", " ms", 1, 1],
    ["p95", "p95_response_time_ms", " ms", 1, 1],
    ["p99", "p99_response_time_ms", " ms", 1, 1],
    ["Error rate", "failed_request_rate", "%", 2, 100],
  ]) {
    const value = run?.metrics?.[key];
    const tile = document.createElement("div");
    const term = document.createElement("dt");
    term.textContent = label;
    const detail = document.createElement("dd");
    detail.textContent = value == null ? "—" : `${(value * factor).toFixed(decimals)}${unit}`;
    tile.append(term, detail);
    stats.append(tile);
  }
}

function renderQualityGate(gate) {
  const box = document.getElementById("report-gate");
  const [title, tone] = {
    PASSED: ["Quality gate passed", "same"],
    FAILED: ["Quality gate failed", "fail"],
    INCOMPLETE: ["Quality gate incomplete", "warn"],
    NOT_CONFIGURED: ["Quality gate: no thresholds were set for this run", ""],
  }[gate?.status] ?? ["Quality gate unavailable for this run", ""];
  box.className = `compare-note ${tone}`;
  const heading = document.createElement("strong");
  heading.textContent = title;
  box.replaceChildren(heading);
  if (!gate?.checks.length) {
    return;
  }
  const list = document.createElement("ul");
  for (const check of gate.checks) {
    const [label, unit, factor, limitWord] = {
      max_p90_ms: ["p90 response", " ms", 1, "at most"],
      max_p95_ms: ["p95 response", " ms", 1, "at most"],
      max_p99_ms: ["p99 response", " ms", 1, "at most"],
      max_error_rate: ["Error rate", "%", 100, "at most"],
      min_throughput_per_second: ["Throughput", " req/s", 1, "at least"],
    }[check.threshold] ?? [check.threshold, "", 1, "limit"];
    const format = (value) => value == null ? "unavailable" : `${Number((value * factor).toFixed(2))}${unit}`;
    const result = check.passed === null ? "Unknown" : check.passed ? "Pass" : "Fail";
    const item = document.createElement("li");
    item.textContent = `${result} · ${label} ${format(check.actual)} (${limitWord} ${format(check.limit)})`;
    list.append(item);
  }
  box.append(list);
}

function renderErrorBreakdown(errors) {
  const box = document.getElementById("report-errors");
  const entries = Object.entries(errors ?? {});
  box.className = `compare-note ${entries.length ? "fail" : errors ? "same" : ""}`;
  if (!entries.length) {
    box.textContent = errors ? "No failed requests." : "Error breakdown unavailable for this run.";
    return;
  }
  const heading = document.createElement("strong");
  heading.textContent = "Errors";
  const list = document.createElement("ul");
  for (const [status, count] of entries) {
    const item = document.createElement("li");
    item.textContent = `${/^\d+$/.test(status) ? `HTTP ${status}` : status.replaceAll("_", " ")}: ${count}`;
    list.append(item);
  }
  box.replaceChildren(heading, list);
}

function renderTimeSeries(points) {
  const series = document.getElementById("report-series");
  series.replaceChildren();
  const slowest = Math.max(0, ...points.map((point) => point.p95_response_time_ms));
  for (const point of points) {
    const row = document.createElement("tr");
    row.title = new Date(point.timestamp * 1000).toLocaleTimeString();
    for (const value of [
      `${point.timestamp - points[0].timestamp + 1}s`, String(point.requests),
      String(point.failed_requests), `${point.avg_response_time_ms.toFixed(1)} ms`,
      `${point.p95_response_time_ms.toFixed(1)} ms`,
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    if (point.failed_requests) {
      row.children[2].className = "detail-failures";
    }
    const bar = document.createElement("span");
    bar.className = "detail-bar";
    bar.style.width = `${slowest ? (point.p95_response_time_ms / slowest) * 100 : 0}%`;
    row.lastElementChild.append(bar);
    series.append(row);
  }
  if (!points.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 5;
    cell.textContent = "Time-series data unavailable.";
    row.append(cell);
    series.append(row);
  }
}

for (const id of ["report-baseline", "report-candidate", "report-selected-run"]) {
  document.getElementById(id).addEventListener("change", renderReportDetails);
}

document.querySelector("#report-swap").addEventListener("click", () => {
  const baseline = document.querySelector("#report-baseline");
  const candidate = document.querySelector("#report-candidate");
  [baseline.value, candidate.value] = [candidate.value, baseline.value];
  renderReportDetails();
});

function renderReports(runs) {
  currentReportRuns = runs;
  reportEmpty.hidden = runs.length > 0;
  reportContent.hidden = runs.length === 0;
  downloadReportButton.disabled = runs.length === 0;
  if (runs.length === 0) {
    return;
  }

  const completedRuns = runs.filter(
    (run) => run.status === "COMPLETED" && run.metrics,
  );
  reportSelectOptions(completedRuns);
  renderReportDetails();
  const totalRequests = completedRuns.reduce(
    (total, run) => total + run.metrics.requests,
    0,
  );
  const weightedLatency = totalRequests > 0
    ? completedRuns.reduce(
      (total, run) => total + run.metrics.avg_response_time_ms * run.metrics.requests,
      0,
    ) / totalRequests
    : null;
  const weightedFailureRate = totalRequests > 0
    ? completedRuns.reduce(
      (total, run) => total + run.metrics.failed_request_rate * run.metrics.requests,
      0,
    ) / totalRequests
    : null;

  document.querySelector("#report-completed").textContent = String(completedRuns.length);
  document.querySelector("#report-requests").textContent = totalRequests.toLocaleString();
  document.querySelector("#report-latency").textContent =
    weightedLatency === null ? "—" : `${weightedLatency.toFixed(1)} ms`;
  document.querySelector("#report-failures").textContent =
    weightedFailureRate === null ? "—" : `${(weightedFailureRate * 100).toFixed(2)}%`;

  const chartRuns = completedRuns.slice(0, 12).reverse();
  renderLatencyChart(document.querySelector("#latency-chart"), chartRuns);
  renderFailureChart(document.querySelector("#failure-chart"), completedRuns);
  renderReportTable(runs);
}

function downloadReportCsv(runs) {
  const headers = [
    "run_id", "status", "tool", "environment", "target_url", "virtual_users",
    "duration_seconds", "requests", "throughput_per_second", "avg_response_time_ms",
    "p90_response_time_ms", "p95_response_time_ms", "p99_response_time_ms",
    "failed_request_rate", "quality_gate", "created_at",
  ];
  const csvCell = (value) => {
    let text = String(value ?? "");
    if (/^[\u0000-\u0020]*[=+\-@]/.test(text)) {
      text = `'${text}`;
    }
    return `"${text.replace(/"/g, '""')}"`;
  };
  const rows = runs.map((run) => [
    run.id,
    run.status,
    run.tool,
    run.environment_name,
    run.target_url,
    run.virtual_users,
    run.duration_seconds,
    reportMetric(run, "requests"),
    reportMetric(run, "throughput_per_second"),
    reportMetric(run, "avg_response_time_ms"),
    reportMetric(run, "p90_response_time_ms"),
    reportMetric(run, "p95_response_time_ms"),
    reportMetric(run, "p99_response_time_ms"),
    reportMetric(run, "failed_request_rate"),
    run.metrics?.quality_gate?.status,
    run.created_at,
  ]);
  const csv = [headers, ...rows]
    .map((row) => row.map(csvCell).join(","))
    .join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = `pulsecheck-report-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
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
    renderReports(runs);
    if (selectedRunId) {
      const selected = runs.find((run) => run.id === selectedRunId);
      if (selected) {
        renderRun(selected);
      }
    }
    const runActiveMessage = "A run is queued or running. New tests are processed sequentially.";
    if (runs.some((run) => run.status === "QUEUED" || run.status === "RUNNING")) {
      setMessage(runActiveMessage);
    } else if (document.querySelector("#form-message").textContent === runActiveMessage) {
      setMessage("No runs are active.");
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
  convertedK6 = null;
  conversionResult.hidden = true;
  conversionWarnings.replaceChildren();
  convertedK6Source.textContent = "";
  downloadConvertedK6Button.disabled = true;
  conversionMessage.hidden = true;
  conversionMessage.textContent = "";
  conversionMessage.classList.remove("error");
  convertToK6Button.hidden = test.tool !== "jmeter";
  convertToK6Button.disabled = true;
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
    if (previewedTest === test && test.tool === "jmeter") {
      convertToK6Button.disabled = false;
    }
    if (test.runnable) {
      selectedTest = test;
      toolSelect.value = test.tool;
      document.querySelector("#test-id").value = test.id;
      document.querySelector("#selected-test-name").textContent = test.name;
      updateRunActions();
      setMessage(
        environmentSelect.value
          ? `${test.name} selected for ${environmentSelect.selectedOptions[0].textContent}.`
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
    convertToK6Button.hidden = true;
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
      convertToK6Button.hidden = true;
      convertToK6Button.disabled = true;
      conversionResult.hidden = true;
      conversionMessage.hidden = true;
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
  convertToK6Button.hidden = true;
  convertToK6Button.disabled = true;
  conversionResult.hidden = true;
  conversionMessage.hidden = true;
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
    && environmentProfiles.some(
      (profile) => profile.id === environmentSelect.value && profile.allowed_to_run,
    )
  ) {
    showView("runs");
  }
});

convertToK6Button.addEventListener("click", async () => {
  if (
    conversionInProgress
    || !previewedTest
    || previewedTest.tool !== "jmeter"
  ) {
    return;
  }
  const convertingTest = previewedTest;
  conversionInProgress = true;
  convertToK6Button.disabled = true;
  conversionMessage.hidden = false;
  conversionMessage.classList.remove("error");
  conversionMessage.textContent = "Converting JMeter plan to k6…";
  conversionResult.hidden = true;
  try {
    const response = await fetch("/api/v1/tests/convert-to-k6", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ test_id: convertingTest.id }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(
        result.detail ?? `Could not convert this plan (HTTP ${response.status}).`,
      );
    }
    if (previewedTest !== convertingTest) {
      return;
    }
    convertedK6 = result;
    convertedK6Source.textContent = result.source;
    conversionSummary.textContent =
      `Converted ${result.converted_samplers} sampler(s). Output is limited to the local PulseCheck health endpoint.`;
    conversionWarnings.replaceChildren();
    for (const warning of result.warnings) {
      const item = document.createElement("li");
      item.textContent = warning;
      conversionWarnings.append(item);
    }
    conversionResult.hidden = false;
    downloadConvertedK6Button.disabled = false;
    conversionMessage.textContent = result.warnings.length
      ? "Conversion completed with warnings. Review the generated script before using it."
      : "Conversion completed. Review the generated script before using it.";
  } catch (error) {
    if (previewedTest === convertingTest) {
      conversionMessage.textContent =
        error instanceof Error ? error.message : "Could not convert this JMeter plan.";
      conversionMessage.classList.add("error");
    }
  } finally {
    conversionInProgress = false;
    convertToK6Button.disabled = !previewedTest || previewedTest.tool !== "jmeter";
  }
});

downloadConvertedK6Button.addEventListener("click", () => {
  if (!convertedK6) {
    return;
  }
  const blob = new Blob([convertedK6.source], { type: "text/javascript" });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = convertedK6.file_name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
});

downloadReportButton.addEventListener("click", () => {
  downloadReportCsv(currentReportRuns);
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
  renderRunEndpointOptions();
  renderEnvironmentSelection();
  playwrightEnvironmentSelect.value = environmentSelect.value;
  renderPlaywrightOptions();
  updateRunActions();
  if (selectedTest?.runnable) {
    setMessage(
      environmentSelect.value
        ? `${selectedTest.name} selected for ${environmentSelect.selectedOptions[0].textContent}.`
        : "Choose an environment profile to continue.",
    );
  }
});

playwrightEnvironmentSelect.addEventListener("change", () => {
  renderPlaywrightOptions();
});

playwrightEndpointSelect.addEventListener("change", () => {
  const endpointId = playwrightEndpointSelect.value;
  const service = microservices.find((item) =>
    item.endpoints.some((endpoint) => endpoint.id === endpointId),
  );
  const endpoint = service?.endpoints.find((item) => item.id === endpointId);
  const base = service?.base_urls.find(
    (item) => item.environment_id === playwrightEnvironmentSelect.value && item.allowed_to_run,
  );
  if (endpoint && base) {
    document.querySelector("#playwright-target-url").value =
      `${base.base_url.replace(/\/+$/, "")}${endpoint.path}`;
  }
});

document.querySelector("#generate-playwright-api").addEventListener("click", () => {
  void generatePlaywrightApiScript();
});

downloadPlaywrightApiButton.addEventListener("click", () => {
  if (!generatedPlaywrightApi) {
    return;
  }
  const blob = new Blob([generatedPlaywrightApi.source], { type: "text/x-python" });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = generatedPlaywrightApi.file_name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
});

playwrightRecordingForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (recordingPollTimer !== null) {
    window.clearTimeout(recordingPollTimer);
    recordingPollTimer = null;
  }
  const name = document.querySelector("#playwright-recording-name").value.trim();
  const targetUrl = document.querySelector("#playwright-target-url").value.trim();
  if (!window.confirm(
    `Open a browser on this machine and record actions starting at ${targetUrl}? Only continue if you are authorized to access this target.`,
  )) {
    return;
  }
  startPlaywrightRecordingButton.disabled = true;
  playwrightRecordingLog.hidden = true;
  setCatalogMessage(playwrightRecordingMessage, "Starting Playwright codegen…");
  try {
    const response = await fetch("/api/v1/playwright/recordings", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ name, target_url: targetUrl }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(result, response.status, "Could not start recording"));
    }
    await pollPlaywrightRecording(result.recording_id);
  } catch (error) {
    setCatalogMessage(
      playwrightRecordingMessage,
      error instanceof Error ? error.message : "Could not start Playwright recording.",
      true,
    );
    startPlaywrightRecordingButton.disabled = false;
  }
});

runEndpointSelect.addEventListener("change", () => {
  renderEnvironmentSelection();
  updateRunActions();
});

runScenarioSelect.addEventListener("change", () => {
  renderEnvironmentSelection();
  updateRunActions();
  const scenarioRun = scenarioRunPlan();
  setMessage(
    scenarioRun
      ? scenarioRun.problem ?? "Ready to run the saved version of this scenario."
      : selectedTest
        ? `${selectedTest.name} selected.`
        : "Select an approved plan from Test Explorer.",
    Boolean(scenarioRun?.problem),
  );
});

serviceForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const baseUrls = [...serviceBaseUrls.querySelectorAll(".service-base-url")]
    .filter((input) => input.value.trim())
    .map((input) => ({
      environment_id: input.dataset.environmentId,
      base_url: input.value.trim(),
    }));
  if (baseUrls.length === 0) {
    setCatalogMessage(serviceMessage, "Add at least one environment base URL.", true);
    return;
  }
  const saveButton = document.querySelector("#save-service");
  saveButton.disabled = true;
  try {
    const payload = {
      name: document.querySelector("#service-name").value.trim(),
      description: document.querySelector("#service-description").value.trim(),
      default_oauth_profile_id: serviceDefaultOauth.value || null,
      base_urls: baseUrls,
    };
    await sendCatalogRequest(
      editingServiceId
        ? `/api/v1/services/${encodeURIComponent(editingServiceId)}`
        : "/api/v1/services",
      editingServiceId ? "PUT" : "POST",
      payload,
    );
    serviceForm.reset();
    editingServiceId = null;
    serviceFormTitle.textContent = "Add a microservice";
    saveButton.textContent = "Save service";
    cancelServiceEditButton.hidden = true;
    await loadCatalogs();
    setCatalogMessage(serviceMessage, "Service saved.");
  } catch (error) {
    setCatalogMessage(serviceMessage, error instanceof Error ? error.message : "Could not save service.", true);
  } finally {
    saveButton.disabled = false;
  }
});

endpointForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  let requestBody = null;
  const bodyText = document.querySelector("#endpoint-body").value.trim();
  if (bodyText) {
    try {
      requestBody = JSON.parse(bodyText);
    } catch {
      setCatalogMessage(endpointMessage, "Request body must be valid JSON.", true);
      return;
    }
    if (requestBody === null || typeof requestBody !== "object") {
      setCatalogMessage(endpointMessage, "Request body must be a JSON object or array.", true);
      return;
    }
  }
  const saveButton = document.querySelector("#save-endpoint");
  saveButton.disabled = true;
  try {
    await sendCatalogRequest(
      editingEndpoint
        ? `/api/v1/services/${encodeURIComponent(editingEndpoint.serviceId)}/endpoints/${encodeURIComponent(editingEndpoint.endpointId)}`
        : `/api/v1/services/${encodeURIComponent(endpointService.value)}/endpoints`,
      editingEndpoint ? "PUT" : "POST",
      {
        name: document.querySelector("#endpoint-name").value.trim(),
        path: document.querySelector("#endpoint-path").value.trim(),
        method: document.querySelector("#endpoint-method").value,
        request_body: requestBody,
        oauth_profile_id: endpointOauth.value || null,
      },
    );
    endpointForm.reset();
    editingEndpoint = null;
    endpointFormTitle.textContent = "Add an endpoint";
    saveButton.textContent = "Add endpoint";
    cancelEndpointEditButton.hidden = true;
    await loadCatalogs();
    setCatalogMessage(endpointMessage, "Endpoint saved.");
  } catch (error) {
    setCatalogMessage(endpointMessage, error instanceof Error ? error.message : "Could not save endpoint.", true);
  } finally {
    saveButton.disabled = false;
  }
});

function updateOAuthGrantFields() {
  document.querySelector("#oauth-password-fields").hidden =
    document.querySelector("#oauth-grant-type").value !== "password";
}

document.querySelector("#oauth-grant-type").addEventListener("change", updateOAuthGrantFields);

oauthForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const grantType = document.querySelector("#oauth-grant-type").value;
  const credentialStore = document.querySelector("#oauth-credential-store").value;
  const credentials = {
    client_id: document.querySelector("#oauth-client-id").value,
    client_secret: document.querySelector("#oauth-client-secret").value,
    ...(grantType === "password" ? {
      username: document.querySelector("#oauth-username").value,
      password: document.querySelector("#oauth-password").value,
    } : {}),
  };
  const providedCredentials = Object.values(credentials).filter(Boolean).length;
  const requiredCount = grantType === "password" ? 4 : 2;
  const mustReplace = !editingOAuthProfileId || grantType !== editingOAuthGrantType
    || credentialStore !== editingOAuthStore;
  if ((mustReplace && providedCredentials !== requiredCount)
      || (providedCredentials !== 0 && providedCredentials !== requiredCount)) {
    setCatalogMessage(oauthMessage, "Provide all credentials required for the selected grant, or leave them blank when keeping existing credentials.", true);
    return;
  }
  const saveButton = document.querySelector("#save-oauth");
  saveButton.disabled = true;
  try {
    const payload = {
      name: document.querySelector("#oauth-name").value.trim(),
      token_url: document.querySelector("#oauth-token-url").value.trim(),
      grant_type: grantType,
      credential_store: credentialStore,
      client_auth_method: document.querySelector("#oauth-client-auth").value,
      scopes: document.querySelector("#oauth-scopes").value.trim(),
      ...(providedCredentials ? credentials : {}),
    };
    await sendCatalogRequest(
      editingOAuthProfileId
        ? `/api/v1/oauth-profiles/${encodeURIComponent(editingOAuthProfileId)}`
        : "/api/v1/oauth-profiles",
      editingOAuthProfileId ? "PUT" : "POST",
      payload,
    );
    oauthForm.reset();
    editingOAuthProfileId = null;
    editingOAuthGrantType = null;
    editingOAuthStore = null;
    updateOAuthGrantFields();
    oauthFormTitle.textContent = "Add an OAuth profile";
    saveButton.textContent = "Save profile";
    cancelOauthEditButton.hidden = true;
    await loadCatalogs();
    setCatalogMessage(oauthMessage, "OAuth profile saved.");
  } catch (error) {
    setCatalogMessage(oauthMessage, error instanceof Error ? error.message : "Could not save OAuth profile.", true);
  } finally {
    saveButton.disabled = false;
  }
});

cancelServiceEditButton.addEventListener("click", () => {
  serviceForm.reset();
  editingServiceId = null;
  serviceFormTitle.textContent = "Add a microservice";
  document.querySelector("#save-service").textContent = "Save service";
  cancelServiceEditButton.hidden = true;
});

cancelEndpointEditButton.addEventListener("click", () => {
  endpointForm.reset();
  editingEndpoint = null;
  endpointFormTitle.textContent = "Add an endpoint";
  document.querySelector("#save-endpoint").textContent = "Add endpoint";
  cancelEndpointEditButton.hidden = true;
});

cancelOauthEditButton.addEventListener("click", () => {
  oauthForm.reset();
  editingOAuthProfileId = null;
  editingOAuthGrantType = null;
  editingOAuthStore = null;
  updateOAuthGrantFields();
  oauthFormTitle.textContent = "Add an OAuth profile";
  document.querySelector("#save-oauth").textContent = "Save profile";
  cancelOauthEditButton.hidden = true;
  setCatalogMessage(oauthMessage, "Choose an available credential store before saving.");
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
      setEnvironmentMessage(`${result.name} saved as an allow-listed test target.`);
      if (selectedTest?.runnable) {
        setMessage(`${selectedTest.name} selected for ${result.name}.`);
      }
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

const thresholdSettings = document.querySelector("#threshold-settings");
thresholdSettings.addEventListener("invalid", () => {
  thresholdSettings.open = true;
}, true);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const selectedEnvironment = environmentProfiles.find(
    (profile) => profile.id === environmentSelect.value,
  );
  if (!selectedEnvironment || !selectedEnvironment.allowed_to_run) {
    showView("explorer");
    environmentSelect.focus();
    setMessage("Select an allow-listed environment profile before running.", true);
    return;
  }
  const scenarioRun = scenarioRunPlan();
  if (scenarioRun?.problem) {
    setMessage(scenarioRun.problem, true);
    return;
  }
  if (!scenarioRun && !selectedTest?.runnable) {
    setMessage("Select an approved test from Test Explorer before running.", true);
    return;
  }
  const endpointId = scenarioRun ? null : runEndpointSelect.value || null;
  const endpointEntry = endpointId
    ? microservices
      .map((service) => ({
        service,
        endpoint: service.endpoints.find((item) => item.id === endpointId),
      }))
      .find((entry) => entry.endpoint)
    : null;
  const endpointBase = endpointEntry?.service.base_urls.find(
    (base) => base.environment_id === selectedEnvironment.id && base.allowed_to_run,
  );
  if (endpointId && (!endpointEntry || !endpointBase)) {
    setMessage("The selected endpoint has no allow-listed base URL for this environment.", true);
    return;
  }
  const targetUrl = endpointEntry
    ? `${endpointBase.base_url.replace(/\/+$/, "")}${endpointEntry.endpoint.path}`
    : `${selectedEnvironment.base_url.replace(/\/+$/, "")}/health`;
  const nonGet = scenarioRun
    ? scenarioRun.nonGet
    : Boolean(endpointEntry && endpointEntry.endpoint.method !== "GET");
  let confirmation = null;
  if (scenarioRun) {
    if (scenarioRun.requiresConfirmation || nonGet) {
      const targets = scenarioRun.steps
        .map((step, index) => `${index + 1}. ${step.method} ${step.url}`)
        .join("\n");
      confirmation = `You are about to run scenario ${scenarioRun.scenario.name} against ${selectedEnvironment.name}:\n${targets}${nonGet ? "\nSome steps may change data." : ""}`;
    }
  } else if (
    (endpointEntry
      ? endpointBase.requires_confirmation
      : selectedEnvironment.requires_confirmation) || nonGet
  ) {
    confirmation = `You are about to run ${selectedTest.name} against ${selectedEnvironment.name} at ${targetUrl}${nonGet ? ` using ${endpointEntry.endpoint.method}. This may change data.` : ""}`;
  }
  if (confirmation && !window.confirm(`${confirmation}\nContinue only if you are authorized to test this environment.`)) {
    return;
  }
  let loadProfile;
  try {
    loadProfile = readLoadProfile();
  } catch (error) {
    document.querySelector("#load-settings").open = true;
    setMessage(error.message, true);
    return;
  }
  submitButton.disabled = true;
  setMessage(`Submitting to ${selectedEnvironment.name}...`);
  const payload = {
    ...(scenarioRun
      ? { tool: runScenarioEngine.value, saved_scenario_id: scenarioRun.scenario.id }
      : {
        tool: document.querySelector("#tool").value,
        test_id: document.querySelector("#test-id").value,
        endpoint_id: endpointId,
      }),
    environment_id: selectedEnvironment.id,
    confirm_non_get: nonGet,
    virtual_users: Number(document.querySelector("#virtual-users").value),
    duration_seconds: Number(document.querySelector("#duration").value),
    load_profile: loadProfile,
  };
  const stages = loadProfile.stages;
  if (stages.length) {
    payload.virtual_users = Math.max(...stages.map((stage) => stage.target_users));
    payload.duration_seconds = stages.reduce((total, stage) => total + stage.duration_seconds, 0);
  }
  const thresholds = {};
  for (const [id, key, factor] of [
    ["threshold-p90", "max_p90_ms", 1], ["threshold-p95", "max_p95_ms", 1],
    ["threshold-p99", "max_p99_ms", 1], ["threshold-error", "max_error_rate", 0.01],
    ["threshold-throughput", "min_throughput_per_second", 1],
  ]) {
    const value = document.getElementById(id).value;
    if (value !== "") thresholds[key] = Number(value) * factor;
  }
  if (Object.keys(thresholds).length) payload.thresholds = thresholds;
  try {
    const response = await fetch("/api/v1/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload),
    });
    const run = await response.json();
    if (!response.ok) {
      throw new Error(apiErrorMessage(run, response.status, "The run could not be queued"));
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

for (const id of ["load-shape", "virtual-users", "duration"]) {
  document.getElementById(id).addEventListener("change", updateLoadShape);
}

showView("explorer");
void loadScenarios().catch((error) => {
  setCatalogMessage(scenarioMessage, error instanceof Error ? error.message : "Could not load scenarios.", true);
});
void loadAppConfig();
void loadEnvironmentProfiles();
void loadEngineConfiguration();
void loadTestCatalog(toolSelect.value);
void loadTestCatalog(toolSelect.value === "k6" ? "jmeter" : "k6", false);
refreshRuns();
window.setInterval(refreshRuns, 2000);
