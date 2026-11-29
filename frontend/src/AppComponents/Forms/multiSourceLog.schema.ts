import type { DefaultValues } from "react-hook-form";
import { z } from "zod";
import { Action, Source } from "../../types/types";

/**
 * Optional whole-number field that treats an empty input as "not supplied"
 * instead of coercing it to ``0``. Without the preprocess step, clearing a
 * port field would produce 0 and fail the min(1) check.
 */
const optionalInt = (min: number, max: number, message?: string) =>
  z.preprocess(
    (value) => (value === "" || value === null || value === undefined ? undefined : value),
    z.coerce
      .number({ error: message ?? "Enter a whole number" })
      .int(message ?? "Enter a whole number")
      .min(min, message ?? `Must be ${min} or greater`)
      .max(max, message ?? `Must be ${max} or less`)
      .optional()
  );

const IPV4 = /^(\d{1,3}\.){3}\d{1,3}$/;
const IPV6 = /^[0-9a-fA-F:]+$/;

const isValidIp = (value: string) => {
  if (value.includes(":")) return IPV6.test(value) && value.split(":").length >= 3;
  if (!IPV4.test(value)) return false;
  return value.split(".").every((octet) => Number(octet) <= 255);
};

const optionalIp = z
  .string()
  .optional()
  .refine((value) => !value || isValidIp(value), "Enter a valid IPv4 or IPv6 address");

const optionalText = (max: number) => z.string().max(max, `Must be ${max} characters or less`).optional();

const optionalSha256 = z
  .string()
  .optional()
  .refine(
    (value) => !value || /^[a-fA-F0-9]{64}$/.test(value),
    "SHA256 must be 64 hexadecimal characters"
  );

const optionalMac = z
  .string()
  .optional()
  .refine(
    (value) => !value || /^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$/.test(value),
    "Use aa:bb:cc:dd:ee:ff"
  );

const optionalAccountId = z
  .string()
  .optional()
  .refine((value) => !value || /^\d{12}$/.test(value), "AWS account IDs are 12 digits");

const optionalJson = z
  .string()
  .optional()
  .superRefine((value, ctx) => {
    if (!value?.trim()) return;
    try {
      const parsed = JSON.parse(value);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        ctx.addIssue({ code: "custom", message: "Raw payload must be a JSON object" });
      }
    } catch {
      ctx.addIssue({ code: "custom", message: "Raw payload must be valid JSON" });
    }
  });

export const LogSchema = z.object({
  tenant: z.string().min(1, "Tenant is required"),
  source: z.nativeEnum(Source),
  timestamp: z.string().optional(),
  priority: optionalInt(0, 255, "Priority must be between 0 and 255"),
  vendor: optionalText(100),
  product: optionalText(100),
  eventType: optionalText(200),
  eventSubtype: optionalText(200),
  severity: z.preprocess(
    (value) => (value === "" || value === null || value === undefined ? undefined : value),
    z.coerce.number().min(0, "Severity is 0-10").max(10, "Severity is 0-10").optional()
  ),
  action: z.nativeEnum(Action).optional(),
  outcome: z.enum(["success", "failure", "unknown"]).optional(),
  srcIp: optionalIp,
  srcPort: optionalInt(1, 65535, "Port must be between 1 and 65535"),
  dstIp: optionalIp,
  dstPort: optionalInt(1, 65535, "Port must be between 1 and 65535"),
  protocol: optionalText(20),
  host: optionalText(255),
  process: optionalText(255),
  eventId: optionalInt(0, 2_147_483_647),
  url: z.union([z.string().url("Enter a valid URL"), z.literal("")]).optional(),
  httpMethod: optionalText(10),
  statusCode: optionalInt(100, 599, "HTTP status must be 100-599"),
  ruleName: optionalText(255),
  ruleId: optionalText(255),
  cloudAccountId: optionalAccountId,
  cloudRegion: optionalText(100),
  cloudService: optionalText(100),
  sha256: optionalSha256,
  status: optionalText(100),
  loginType: optionalInt(0, 11, "Logon type must be between 0 and 11"),
  interface: optionalText(100),
  mac: optionalMac,
  description: optionalText(2000),
  ip: optionalIp,
  tagsInput: z.string().optional(),
  user: optionalText(255),
  reason: optionalText(2000),
  workload: optionalText(100),
  raw: optionalJson,
});

export type FormData = z.infer<typeof LogSchema>;

export type IngestResponse = {
  success: boolean;
  eventId: string;
  message: string;
  event: unknown;
  alertTriggered: boolean;
  alerts: unknown[];
};

export const getLogDefaultValues = (tenant?: string): DefaultValues<FormData> => ({
  tenant: tenant ?? "",
  source: undefined,
  timestamp: "",
  severity: 0,
  tagsInput: "",
  priority: undefined,
  vendor: undefined,
  product: "",
  eventType: "",
  eventSubtype: "",
  action: undefined,
  outcome: undefined,
  srcIp: "",
  srcPort: undefined,
  dstIp: "",
  dstPort: undefined,
  protocol: "",
  host: "",
  process: "",
  eventId: undefined,
  url: "",
  httpMethod: "",
  statusCode: undefined,
  ruleName: "",
  ruleId: "",
  cloudAccountId: "",
  cloudRegion: "",
  cloudService: "",
  sha256: "",
  status: "",
  loginType: undefined,
  interface: "",
  mac: "",
  description: "",
  ip: "",
  user: "",
  reason: "",
  workload: "",
  raw: "",
});
