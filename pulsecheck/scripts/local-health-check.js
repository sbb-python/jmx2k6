import http from "k6/http";
import { check, sleep } from "k6";

const stages = (__ENV.STAGES || "").split("/").filter(Boolean).map((stage) => {
  const [seconds, users] = stage.split(":").map(Number);
  return { duration: `${seconds}s`, target: users };
});

export const options = {
  scenarios: {
    local_health_check: stages.length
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
  thresholds: {
    http_req_failed: ["rate<0.01"],
  },
};

export default function () {
  const headers = { "Content-Type": "application/json" };
  if (__ENV.PULSECHECK_AUTHORIZATION) {
    headers.Authorization = __ENV.PULSECHECK_AUTHORIZATION;
  }
  const response = http.request(
    __ENV.PULSECHECK_HTTP_METHOD || "GET",
    __ENV.TARGET_URL || "http://127.0.0.1:8080/health",
    __ENV.PULSECHECK_REQUEST_BODY || null,
    { headers, timeout: "2s", redirects: 0 },
  );
  check(response, {
    "service endpoint returns a successful status": (res) =>
      res.status >= 200 && res.status < 300,
  });
  sleep(Number(__ENV.THINK_TIME_MS || "1000") / 1000);
}
