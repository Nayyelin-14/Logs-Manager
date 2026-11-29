import assert from "node:assert/strict";
import test from "node:test";

import { localCalendarDate } from "../src/lib/calendarDate.ts";

test("preserves the calendar date selected at midnight in UTC+7", () => {
  const originalTZ = process.env.TZ;
  process.env.TZ = "Asia/Bangkok";
  try {
    const selected = new Date(2026, 10, 29);
    assert.equal(selected.toISOString(), "2026-11-28T17:00:00.000Z");
    assert.equal(localCalendarDate(selected), "2026-11-29");
  } finally {
    if (originalTZ === undefined) delete process.env.TZ;
    else process.env.TZ = originalTZ;
  }
});
