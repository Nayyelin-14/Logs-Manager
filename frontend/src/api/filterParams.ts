const unfilteredFields = new Set(["severity", "role", "status", "event_type"]);

export function appendFilterParam(
  params: URLSearchParams,
  name: string,
  value: string | null | undefined,
) {
  if (!value || (unfilteredFields.has(name) && value.toLowerCase() === "all")) {
    return;
  }
  params.append(name, value);
}
