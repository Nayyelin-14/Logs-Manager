import assert from "node:assert/strict";
import test from "node:test";

import { appendFilterParam } from "../src/api/filterParams.ts";

test("omits the all sentinel for severity, role, status and event type", () => {
  const params = new URLSearchParams();
  for (const name of ["severity", "role", "status", "event_type"]) {
    appendFilterParam(params, name, "all");
    appendFilterParam(params, name, "ALL");
  }
  assert.equal(params.toString(), "");
});

test("preserves real filters and literal search text", () => {
  const params = new URLSearchParams();
  appendFilterParam(params, "severity", "high");
  appendFilterParam(params, "role", "ADMIN");
  appendFilterParam(params, "status", "open");
  appendFilterParam(params, "event_type", "login_failed");
  appendFilterParam(params, "search", "all");
  appendFilterParam(params, "tenant", "all");
  appendFilterParam(params, "date", null);
  assert.equal(
    params.toString(),
    "severity=high&role=ADMIN&status=open&event_type=login_failed&search=all&tenant=all",
  );
});
