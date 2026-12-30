// Runs a saved multi-step scenario. jmeter's scenario.jmx must behave the same way.
import http from "k6/http";
import { sleep } from "k6";
import exec from "k6/execution";
import { Trend } from "k6/metrics";

const plan = JSON.parse(open(__ENV.SCENARIO_FILE));
const stepDuration = new Trend("step_duration", true);
const REFERENCE = /\{\{([A-Za-z_][A-Za-z0-9_]{0,63})\}\}/g;
const WHOLE_REFERENCE = /^\{\{([A-Za-z_][A-Za-z0-9_]{0,63})\}\}$/;
const thinkTime = Number(__ENV.THINK_TIME_MS || "1000") / 1000;

const stages = (__ENV.STAGES || "").split("/").filter(Boolean).map((stage) => {
  const [seconds, users] = stage.split(":").map(Number);
  return { duration: `${seconds}s`, target: users };
});

export const options = {
  scenarios: {
    saved_scenario: stages.length
      ? {
        executor: "ramping-vus",
        startVUs: 0,
        stages,
        gracefulRampDown: "3s",
        gracefulStop: "3s",
      }
      : {
        executor: "constant-vus",
        vus: Number(__ENV.VUS || "1"),
        duration: __ENV.DURATION || "5s",
        gracefulStop: "3s",
      },
  },
};

function render(text, variables) {
  return text.replace(REFERENCE, (match, name) => (
    variables.has(name) ? String(variables.get(name)) : match
  ));
}

function renderBody(value, variables) {
  if (typeof value === "string") {
    const whole = value.match(WHOLE_REFERENCE);
    return whole && variables.has(whole[1]) ? variables.get(whole[1]) : render(value, variables);
  }
  if (Array.isArray(value)) return value.map((item) => renderBody(item, variables));
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).map(([key, item]) => [key, renderBody(item, variables)]),
    );
  }
  return value;
}

// A substituted value may only ever fill part of one path segment.
function renderPath(suffix, variables) {
  return suffix.split("/").map((segment) => {
    if (!segment.includes("{{")) return segment;
    const value = render(segment, variables);
    if (value === "" || value === "." || value === ".." || /[/\\\u0000-\u001f\u007f]/.test(value)) {
      throw new Error("Unsafe path value.");
    }
    return encodeURIComponent(value);
  }).join("/");
}

function buildRequest(step, variables) {
  let url = step.url;
  if (step.path_suffix) {
    url = url.replace(/\/$/, "") + renderPath(step.path_suffix, variables);
  }
  const headers = {};
  const setHeader = (name, value) => {
    for (const existing of Object.keys(headers)) {
      if (existing.toLowerCase() === name.toLowerCase()) delete headers[existing];
    }
    headers[name] = value;
  };
  let body = null;
  if (step.body !== null) {
    body = JSON.stringify(renderBody(step.body, variables));
    setHeader("Content-Type", "application/json");
  }
  for (const [name, template] of Object.entries(step.headers)) {
    const value = render(template, variables);
    if (/[\u0000-\u001f\u007f]/.test(value)) throw new Error("Unsafe header value.");
    setHeader(name, value);
  }
  if (step.token !== null) {
    setHeader("Authorization", __ENV[`PULSECHECK_TOKEN_${step.token}`]);
  }
  return { url, headers, body };
}

function extractValue(extraction, response) {
  let value;
  if (extraction.source === "header") {
    const wanted = extraction.selector.toLowerCase();
    const name = Object.keys(response.headers).find((key) => key.toLowerCase() === wanted);
    value = name === undefined ? undefined : response.headers[name];
  } else {
    value = JSON.parse(response.body);
    const selector = /\.([A-Za-z_][A-Za-z0-9_]*)|\[([0-9]+)\]/g;
    for (let part = selector.exec(extraction.selector); part; part = selector.exec(extraction.selector)) {
      const [, key, index] = part;
      const found = key === undefined
        ? Array.isArray(value) && Number(index) < value.length
        : value !== null && typeof value === "object" && !Array.isArray(value)
          && Object.prototype.hasOwnProperty.call(value, key);
      if (!found) throw new Error("Value not found.");
      value = value[key === undefined ? Number(index) : key];
    }
  }
  const usable = typeof value === "string" || typeof value === "boolean"
    || (typeof value === "number" && Math.abs(value) <= Number.MAX_SAFE_INTEGER);
  if (!usable || String(value).length > 4096) throw new Error("Value is not usable.");
  return value;
}

// Returns the failure label, or null when the step passed and its values were saved.
function checkResponse(step, response, variables) {
  const expected = step.expect_status === null
    ? response.status >= 200 && response.status < 300
    : response.status === step.expect_status;
  if (!expected) return String(response.status);
  try {
    if (step.expect_text !== null && !String(response.body).includes(step.expect_text)) {
      return "check_failed";
    }
    for (const extraction of step.extract) {
      variables.set(extraction.name, extractValue(extraction, response));
    }
  } catch (error) {
    return "check_failed";
  }
  return null;
}

export default function () {
  const row = plan.data.length
    ? plan.data[exec.scenario.iterationInTest % plan.data.length]
    : {};
  const variables = new Map([...Object.entries(plan.variables), ...Object.entries(row)]);

  for (const step of plan.steps) {
    let failure;
    let duration = 0;
    let request;
    try {
      request = buildRequest(step, variables);
    } catch (error) {
      failure = "check_failed";
    }
    if (request) {
      const response = http.request(step.method, request.url, request.body, {
        headers: request.headers,
        timeout: "10s",
        redirects: 0,
        tags: { name: step.name },
      });
      duration = response.timings.duration;
      failure = checkResponse(step, response, variables);
    }
    stepDuration.add(duration, {
      success: String(failure === null),
      status: failure === null ? "200" : failure,
    });
    sleep(thinkTime);
    // Later steps depend on this one, so end this user's iteration here.
    if (failure !== null) return;
  }
}
