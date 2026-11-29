import { z } from "zod";

/**
 * Optional whole-number string. The form keeps numeric inputs as strings so
 * empty means "use the default" rather than coercing to 0.
 */
const optionalWholeNumber = (min: number, max: number, message: string) =>
  z
    .string()
    .optional()
    .superRefine((value, ctx) => {
      if (value === undefined || value.trim() === "") return;
      const parsed = Number(value);
      if (!Number.isInteger(parsed) || parsed < min || parsed > max) {
        ctx.addIssue({ code: "custom", message });
      }
    });

const optionalEmailList = z
  .string()
  .optional()
  .superRefine((value, ctx) => {
    if (!value?.trim()) return;
    const invalid = value
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean)
      .filter((entry) => !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(entry));
    if (invalid.length > 0) {
      ctx.addIssue({
        code: "custom",
        message: `Invalid email address: ${invalid.join(", ")}`,
      });
    }
  });

const optionalJsonObject = z
  .string()
  .optional()
  .superRefine((value, ctx) => {
    if (!value?.trim()) return;
    try {
      const parsed = JSON.parse(value);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        ctx.addIssue({ code: "custom", message: "Enter a JSON object" });
      }
    } catch {
      ctx.addIssue({ code: "custom", message: "Enter valid JSON" });
    }
  });

export const AlertRuleSchema = z
  .object({
    tenant: z.string().min(1, "Tenant is required"),
    name: z
      .string()
      .min(1, "Rule name is required")
      .max(100, "Rule name too long"),
    description: z.string().optional(),
    enabled: z.boolean(),
    severity: z.enum(["low", "medium", "high", "critical"]),
    // Top-level fields consumed by the evaluator.
    ruleType: z.enum(["threshold", "repeated_failures"]),
    groupBy: z.enum(["src_ip", "user_name", "host"]),
    threshold: optionalWholeNumber(1, 10000, "Threshold must be 1-10000"),
    windowMinutes: optionalWholeNumber(1, 1440, "Window must be 1-1440 minutes"),
    cooldownMinutes: optionalWholeNumber(
      0,
      43200,
      "Cooldown must be 0-43200 minutes"
    ),
    // Notification targets stored on the rule. Empty values fall back to the
    // tenant configuration at delivery time.
    notifyEmails: optionalEmailList,
    notifyWebhookUrl: z
      .union([z.string().url("Enter a valid webhook URL"), z.literal("")])
      .optional(),
    // Extra evaluator filter keys, merged with the filter derived from the
    // primary condition. Advanced use only.
    filterJson: optionalJsonObject,
    conditions: z
      .array(
        z.object({
          type: z.enum(
            ["event_type", "severity_min", "field_value", "repeated_failures"],
            { message: "Choose a supported condition type" }
          ),
          field: z.string().optional(),
          value: z.string().optional(),
          threshold: z.string().optional(),
          windowSeconds: z.string().optional(),
          groupBy: z.enum(["srcIp", "user", "host"]).optional(),
        })
      )
      .min(1, "At least one condition is required")
      .max(1, "Only one condition is allowed per rule"),
  })
  .superRefine((value, ctx) => {
    const condition = value.conditions[0];
    if (!condition) return;
    if (
      ["event_type", "severity_min", "field_value"].includes(condition.type) &&
      !condition.value?.trim()
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["conditions", 0, "value"],
        message: "Enter a value for this condition",
      });
    }
    if (condition.type === "field_value" && !condition.field) {
      ctx.addIssue({
        code: "custom",
        path: ["conditions", 0, "field"],
        message: "Choose the field to match",
      });
    }
    if (condition.type === "severity_min" && condition.value?.trim()) {
      const severity = Number(condition.value);
      if (!Number.isInteger(severity) || severity < 0 || severity > 10) {
        ctx.addIssue({
          code: "custom",
          path: ["conditions", 0, "value"],
          message: "Severity must be 0-10",
        });
      }
    }
  });

// Default values for the form. Threshold/window/cooldown mirror the backend
// defaults so an untouched form stores the same values the API would.
export const defaultValues = {
  tenant: "",
  name: "",
  description: "",
  enabled: true,
  severity: "medium" as const,
  ruleType: "threshold" as const,
  groupBy: "src_ip" as const,
  threshold: "5",
  windowMinutes: "5",
  cooldownMinutes: "15",
  notifyEmails: "",
  notifyWebhookUrl: "",
  filterJson: "",
  conditions: [
    {
      type: "event_type" as const,
      field: "",
      value: "",
      threshold: "5",
      windowSeconds: "300",
      groupBy: "srcIp" as const,
    },
  ],
};

// TypeScript type for form values
export type AlertRuleFormValues = z.infer<typeof AlertRuleSchema>;
