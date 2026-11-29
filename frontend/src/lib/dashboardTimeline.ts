import type { DashboardStats } from "../types/types";

export function buildDashboardTimeline(
  data: Pick<DashboardStats, "eventsBySource" | "alertsByDay" | "windowStart" | "windowEnd">,
  range: string,
  bucket: "hour" | "day",
  now = Date.now(),
) {
  const hour = 60 * 60 * 1000;
  const day = 24 * hour;
  const step = bucket === "hour" ? hour : day;
  const days = range === "1d" ? 1 : range === "3d" ? 3 : range === "30d" ? 30 : 7;
  const end = data.windowEnd ? Date.parse(data.windowEnd) : now;
  const start = data.windowStart ? Date.parse(data.windowStart) : end - days * day;
  const bucketStart = (timestamp: number) => Math.floor(timestamp / step) * step;

  const points = new Map<number, { date: string; events: number; alerts: number }>();
  for (let time = bucketStart(start); time <= bucketStart(end); time += step) {
    const iso = new Date(time).toISOString();
    points.set(time, {
      date: bucket === "hour" ? iso : iso.slice(0, 10),
      events: 0,
      alerts: 0,
    });
  }

  for (const event of data.eventsBySource) {
    const point = points.get(bucketStart(Date.parse(event.timestamp)));
    if (point) point.events += event._count.id;
  }
  for (const alert of data.alertsByDay) {
    const point = points.get(bucketStart(Date.parse(alert.triggeredAt)));
    if (point) point.alerts += alert._count.id;
  }
  return [...points.values()];
}
