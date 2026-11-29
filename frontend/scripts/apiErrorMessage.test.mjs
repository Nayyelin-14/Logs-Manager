import assert from "node:assert/strict";
import test from "node:test";

import { apiErrorMessage } from "../src/api/errorMessage.ts";

test("prefers the FastAPI detail string to a generic message", () => {
  assert.equal(
    apiErrorMessage({ detail: "Invalid credentials", message: "Error" }, "Fallback"),
    "Invalid credentials",
  );
});

test("renders FastAPI validation messages and structured detail", () => {
  assert.equal(
    apiErrorMessage({ detail: [{ msg: "Field required" }, { msg: "Invalid email" }] }, "Fallback"),
    "Field required; Invalid email",
  );
  assert.equal(
    apiErrorMessage({ detail: { error: "disabled", message: "Email delivery is disabled" } }, "Fallback"),
    "Email delivery is disabled",
  );
});

test("uses the response message or fallback when detail is absent", () => {
  assert.equal(apiErrorMessage({ message: "Try later" }, "Fallback"), "Try later");
  assert.equal(apiErrorMessage(undefined, "Fallback"), "Fallback");
});
