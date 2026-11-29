function nonEmptyText(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

export function apiErrorMessage(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return nonEmptyText(data) ?? fallback;

  const { detail, message, error } = data as Record<string, unknown>;
  if (Array.isArray(detail)) {
    const messages = detail
      .flatMap((issue: unknown) => {
        if (!issue || typeof issue !== "object" || !("msg" in issue)) return [];
        const text = nonEmptyText(issue.msg);
        return text ? [text] : [];
      });
    if (messages.length) return messages.join("; ");
  }
  if (detail && typeof detail === "object") {
    const fields = detail as Record<string, unknown>;
    const text = nonEmptyText(fields.message) ?? nonEmptyText(fields.error);
    if (text) return text;
  }
  return nonEmptyText(detail) ?? nonEmptyText(message) ?? nonEmptyText(error) ?? fallback;
}
