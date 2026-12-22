import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  scenarios: {
    local_health_check: {
      executor: "constant-vus",
      vus: Number(__ENV.VUS || "1"),
      duration: __ENV.DURATION || "5s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
  },
};

export default function () {
  const response = http.get("http://127.0.0.1:8080/health", { timeout: "2s" });
  check(response, {
    "local health endpoint responds": (res) => res.status === 200,
  });
  sleep(1);
}
