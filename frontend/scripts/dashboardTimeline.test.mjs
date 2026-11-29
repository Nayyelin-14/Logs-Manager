import assert from "node:assert/strict";
import test from "node:test";

import { buildDashboardTimeline } from "../src/lib/dashboardTimeline.ts";

for (const { range, bucket, windowStart, windowEnd, firstDate, lastBucket, count } of [
  {
    range: "1d", bucket: "hour", windowStart: "2026-08-20T12:34:00Z",
    windowEnd: "2026-08-21T12:34:00Z", firstDate: "2026-08-20T12:00:00.000Z",
    lastBucket: "2026-08-21T12:00:00Z", count: 25,
  },
  {
    range: "7d", bucket: "day", windowStart: "2026-08-20T12:34:00Z",
    windowEnd: "2026-08-27T12:34:00Z", firstDate: "2026-08-20",
    lastBucket: "2026-08-27T00:00:00Z", count: 8,
  },
]) {
  test(`includes both partial ${bucket} buckets and reconciles with the total`, () => {
    const firstBucket = bucket === "hour" ? firstDate : `${firstDate}T00:00:00Z`;
    const points = buildDashboardTimeline({
      windowStart,
      windowEnd,
      eventsBySource: [
        { timestamp: firstBucket, _count: { id: 2 } },
        { timestamp: firstBucket, _count: { id: 3 } },
        { timestamp: lastBucket, _count: { id: 7 } },
      ],
      alertsByDay: [{ triggeredAt: firstBucket, _count: { id: 1 } }],
    }, range, bucket);

    assert.equal(points.length, count);
    assert.deepEqual(points[0], { date: firstDate, events: 5, alerts: 1 });
    assert.equal(points.at(-1).events, 7);
    assert.equal(points.reduce((sum, point) => sum + point.events, 0), 12);
  });
}
