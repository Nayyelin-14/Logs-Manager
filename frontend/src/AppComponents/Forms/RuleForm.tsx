import React, { useEffect, useMemo, useRef } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useQuery } from "@tanstack/react-query";

import {
  AlertRuleSchema,
  defaultValues,
  type AlertRuleFormValues,
} from "../../Schemas/CreateScherma";
import {
  Form,
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "../../components/ui/form";
import { Input } from "../../components/ui/input";
import { Textarea } from "../../components/ui/textarea";
import { Button } from "../../components/ui/button";
import { LoaderCircle } from "lucide-react";
import { Switch } from "../../components/ui/switch";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import type { AlertRuleType } from "../../types/types";
import { adminApi } from "../../api";
import { useUserStore } from "../../store/userStore";
import { useAppMutation } from "../../hooks/useMutationApi";
import { invalidateAllDataCount, invalidateRuleQueries } from "../../api/query";
import { DeleteConfirmDialog } from "../Tables/shared/DeleteConfirmDialog";

interface CreateRuleFormProps {
  setOpen: (open: boolean) => void;
  tenant: string;
  rule?: AlertRuleType | null;
  onDelete?: () => void;
  isDeleting?: boolean;
}

interface TenantOption {
  id: string;
  name: string;
  is_active: boolean;
}

const FIELD_OPTIONS = [
  { value: "action", label: "Action" },
  { value: "event_type", label: "Event type" },
  { value: "outcome", label: "Outcome" },
  { value: "source", label: "Source" },
  { value: "severity_gte", label: "Severity (≥)" },
  { value: "src_ip", label: "Source IP" },
  { value: "dst_ip", label: "Destination IP" },
  { value: "user_name", label: "User" },
  { value: "host", label: "Host" },
  { value: "process", label: "Process" },
  { value: "status_code", label: "HTTP status code" },
];

const GROUP_BY_OPTIONS = [
  { value: "src_ip", label: "Source IP" },
  { value: "user_name", label: "User" },
  { value: "host", label: "Host" },
];

const RULE_TYPE_OPTIONS = [
  { value: "threshold", label: "Threshold" },
  { value: "repeated_failures", label: "Repeated failures" },
];

const SEVERITY_OPTIONS = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

type RuleCondition = {
  type: string;
  value?: string;
  field?: string;
  threshold?: number | string;
  windowSeconds?: number | string;
  groupBy?: string;
};

/**
 * Mirror the evaluator filter the backend derives from the primary condition.
 * The same object drives the live preview and the submitted ``filter`` so the
 * advanced JSON cannot accidentally replace the condition filter.
 */
function deriveConditionFilter(condition?: RuleCondition | null) {
  const filter: Record<string, unknown> = {};
  if (!condition?.type) return filter;

  const value = condition.value?.trim();
  switch (condition.type) {
    case "event_type":
    case "threshold_count":
      if (value) filter.event_type = value;
      break;
    case "severity_min": {
      const severity = Number(value);
      if (Number.isFinite(severity)) filter.severity_gte = severity;
      break;
    }
    case "field_value":
      if (condition.field && value) {
        filter[condition.field] =
          condition.field === "action" ? value.toLowerCase() : value;
      }
      break;
    case "repeated_failures":
      filter.outcome = "failure";
      filter.action = "login";
      break;
    default:
      break;
  }
  return filter;
}

// Condition type explanations
const CONDITION_TYPE_EXPLANATIONS: Record<string, string> = {
  event_type:
    "Match events where the normalized event type equals a specific value.",
  severity_min: "Match events with severity at or above the chosen threshold.",
  field_value: "Match events where a specific field contains an exact value.",
  repeated_failures:
    "Match failed logins grouped by a field, alerting once the count threshold is reached inside the time window.",
};

export function AlertRuleForm({
  setOpen,
  tenant: routeTenant,
  rule,
  onDelete,
  isDeleting,
}: CreateRuleFormProps) {
  const user = useUserStore((state) => state.user);
  const isAdmin = user?.role === "ADMIN";
  const isPlatformAdmin = isAdmin && !user?.tenant;

  // Tenant-bound accounts can only write rules for their own tenant.
  // Platform admins can pick any active tenant; `/tenants` is the
  // platform-admin endpoint that returns the authoritative list.
  const { data: tenants = [], isLoading: isLoadingTenants } = useQuery<
    TenantOption[]
  >({
    queryKey: ["tenants"],
    queryFn: async () => (await adminApi.get<TenantOption[]>("/tenants")).data,
    enabled: isPlatformAdmin,
  });

  const tenantOptions = useMemo(() => {
    if (isPlatformAdmin) {
      return tenants.filter((t) => t.is_active).map((t) => t.name);
    }
    return [user?.tenant].filter((t): t is string => Boolean(t));
  }, [isPlatformAdmin, tenants, user?.tenant]);

  const scopedTenant = routeTenant !== "all" ? routeTenant : undefined;
  const preferredTenant = isPlatformAdmin
    ? (scopedTenant ?? tenantOptions[0] ?? "")
    : (user?.tenant ?? scopedTenant ?? "");

  const currentCondition = rule?.conditions?.[0] as RuleCondition | undefined;
  const ruleNotify = (rule?.notify ?? {}) as {
    emails?: string[] | string;
    email?: string;
    webhook_url?: string;
  };
  const storedEmails = Array.isArray(ruleNotify.emails)
    ? ruleNotify.emails
    : ruleNotify.emails
      ? [ruleNotify.emails]
      : ruleNotify.email
        ? [ruleNotify.email]
        : [];
  const existingFilter = (rule?.filter ?? {}) as Record<string, unknown>;
  const derivedForExisting = deriveConditionFilter(currentCondition);
  const extraFilterEntries = Object.entries(existingFilter).filter(
    ([key]) => !(key in derivedForExisting)
  );
  const storedGroupBy =
    rule?.group_by === "user_name"
      ? "user_name"
      : rule?.group_by === "host"
        ? "host"
        : "src_ip";

  const form = useForm<AlertRuleFormValues>({
    resolver: zodResolver(AlertRuleSchema),
    defaultValues: rule
      ? {
          name: rule.name,
          description: rule.description ?? "",
          tenant: rule.tenant,
          enabled: rule.enabled ?? true,
          severity:
            (rule.severity as "low" | "medium" | "high" | "critical") ??
            "medium",
          ruleType:
            rule.rule_type === "repeated_failures"
              ? "repeated_failures"
              : "threshold",
          groupBy: storedGroupBy,
          threshold: String(rule.threshold ?? 5),
          windowMinutes: String(rule.window_minutes ?? 5),
          cooldownMinutes: String(rule.cooldown_minutes ?? 15),
          notifyEmails: storedEmails.join(", "),
          notifyWebhookUrl: ruleNotify.webhook_url ?? "",
          filterJson:
            extraFilterEntries.length > 0
              ? JSON.stringify(Object.fromEntries(extraFilterEntries), null, 2)
              : "",
          conditions: [
            {
              type:
                currentCondition?.type === "threshold_count"
                  ? "repeated_failures"
                  : ((currentCondition?.type ?? "event_type") as
                      | "event_type"
                      | "severity_min"
                      | "field_value"
                      | "repeated_failures"),
              field: currentCondition?.field ?? "",
              value:
                currentCondition?.value === undefined
                  ? ""
                  : String(currentCondition.value),
              threshold: String(rule.threshold ?? currentCondition?.threshold ?? 5),
              windowSeconds: String(
                (rule.window_minutes ?? 5) * 60
              ),
              groupBy:
                storedGroupBy === "user_name"
                  ? "user"
                  : storedGroupBy === "host"
                    ? "host"
                    : "srcIp",
            },
          ],
        }
      : {
          ...defaultValues,
          tenant: preferredTenant,
        },
    mode: "onChange",
  }) as ReturnType<typeof useForm<AlertRuleFormValues>>;

  useEffect(() => {
    const current = form.getValues("tenant");
    if (!rule && (!current || current === "unknown") && preferredTenant) {
      form.setValue("tenant", preferredTenant, { shouldValidate: true });
    }
  }, [form, rule, preferredTenant]);

  // Keep rule_type aligned with the primary condition unless the operator
  // explicitly overrides it afterwards. The backend derives the same value.
  const watchedConditionType = form.watch("conditions.0.type");
  const previousConditionType = useRef(watchedConditionType);
  useEffect(() => {
    if (previousConditionType.current === watchedConditionType) return;
    previousConditionType.current = watchedConditionType;
    form.setValue(
      "ruleType",
      watchedConditionType === "repeated_failures"
        ? "repeated_failures"
        : "threshold",
      { shouldValidate: true }
    );
  }, [watchedConditionType, form]);

  const { mutate: createRule, isPending } = useAppMutation({
    endpoint: rule ? `/update-rule/${rule.id}` : "/create-alertRule",
    method: rule ? "put" : "post",
    invalidateFn: async () => {
      await invalidateRuleQueries();
      await invalidateAllDataCount(routeTenant);
    },
    successMessage: rule ? "Alert rule updated." : "Alert rule created.",
    errorMessage: rule
      ? "Failed to update alert rule."
      : "Failed to create alert rule.",
  });

  function onSubmit(data: AlertRuleFormValues) {
    const toNumber = (value?: string) => {
      if (value === undefined || value === "") return undefined;
      const parsed = Number(value);
      return Number.isFinite(parsed) ? parsed : undefined;
    };

    // Send only the fields the API accepts. Empty optional strings are omitted
    // so the backend's "value must not be blank" validator is not triggered.
    const threshold = toNumber(data.threshold) ?? 5;
    const windowMinutes = toNumber(data.windowMinutes) ?? 5;
    const cooldownMinutes = toNumber(data.cooldownMinutes) ?? 15;
    const emails = (data.notifyEmails ?? "")
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean);

    const notify: Record<string, unknown> = {
      cooldown_minutes: cooldownMinutes,
    };
    if (emails.length > 0) notify.emails = emails;
    if (data.notifyWebhookUrl?.trim()) {
      notify.webhook_url = data.notifyWebhookUrl.trim();
    }

    let extraFilter: Record<string, unknown> = {};
    if (data.filterJson?.trim()) {
      // Validated by the Zod schema; merge below so the condition filter wins.
      extraFilter = JSON.parse(data.filterJson);
    }

    const conditionData = data.conditions[0];
    const fieldMap: Record<string, string> = {
      srcIp: "src_ip",
      dstIp: "dst_ip",
      user: "user_name",
      status: "status_code",
      eventType: "event_type",
      severity: "severity_gte",
    };
    const condition: Record<string, unknown> = { type: conditionData.type };
    const conditionValue = conditionData.value?.trim();
    if (conditionValue) condition.value = conditionValue;
    if (conditionData.type === "field_value" && conditionData.field) {
      condition.field = fieldMap[conditionData.field] ?? conditionData.field;
    }
    if (conditionData.type === "repeated_failures") {
      // Top-level behavior fields are the single source of truth; keep the
      // stored condition in sync for older readers of ``conditions``.
      condition.threshold = threshold;
      condition.windowSeconds = windowMinutes * 60;
      condition.groupBy = data.groupBy;
    }

    const filter = {
      ...extraFilter,
      ...deriveConditionFilter({
        type: conditionData.type,
        value: conditionValue,
        field: condition.field as string | undefined,
      }),
    };

    createRule(
      {
        name: data.name,
        description: data.description ?? "",
        tenant: data.tenant || preferredTenant,
        enabled: data.enabled,
        severity: data.severity,
        rule_type: data.ruleType,
        group_by: data.groupBy,
        threshold,
        window_minutes: windowMinutes,
        cooldown_minutes: cooldownMinutes,
        notify,
        filter,
        conditions: [condition],
      },
      { onSuccess: () => setOpen(false) }
    );
  }

  const condition = form.watch("conditions.0");
  const watchedGroupBy = form.watch("groupBy");
  const watchedThreshold = form.watch("threshold");
  const watchedWindow = form.watch("windowMinutes");
  const watchedCooldown = form.watch("cooldownMinutes");
  const watchedEmails = form.watch("notifyEmails");
  const watchedWebhook = form.watch("notifyWebhookUrl");

  const detectionPreview = (() => {
    const c = condition;
    if (!c?.type)
      return "Select a condition type to see the detection preview.";

    const escapeHtml = (value: unknown) =>
      String(value ?? "").replace(/[&<>"']/g, (char) => {
        const entities: Record<string, string> = {
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        };
        return entities[char];
      });

    let trigger = "";
    switch (c.type) {
      case "event_type":
        trigger = `an event of type <strong>${escapeHtml(c.value || "[event type]")}</strong> is detected`;
        break;
      case "severity_min":
        trigger = `an event has severity <strong>≥ ${escapeHtml(c.value || "[0-10]")}</strong>`;
        break;
      case "field_value":
        trigger = `the field <strong>${escapeHtml(c.field || "[field]")}</strong> equals <strong>${escapeHtml(c.value || "[value]")}</strong>`;
        break;
      case "repeated_failures":
        trigger = `failed login events are detected`;
        break;
      default:
        return "Select a condition type to see the detection preview.";
    }

    const groupLabels: Record<string, string> = {
      src_ip: "source IP",
      user_name: "user",
      host: "host",
    };
    const groupLabel = groupLabels[watchedGroupBy] ?? watchedGroupBy;
    const thresholdValue = watchedThreshold || "5";
    const windowValue = watchedWindow || "5";
    const cooldownValue = Number(watchedCooldown || 0);
    const emails = (watchedEmails ?? "")
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean);

    const parts = [
      `Trigger an alert when ${trigger}.`,
      `Alert when <strong>${escapeHtml(thresholdValue)}</strong> or more matching events occur from the same <strong>${escapeHtml(groupLabel)}</strong> within <strong>${escapeHtml(windowValue)}</strong> minutes.`,
    ];
    if (cooldownValue > 0) {
      parts.push(
        `Do not re-alert for the same ${escapeHtml(groupLabel)} more than once every <strong>${escapeHtml(cooldownValue)}</strong> minutes.`
      );
    }
    parts.push(
      emails.length > 0
        ? `Email recipients: <strong>${emails.map(escapeHtml).join(", ")}</strong>.`
        : "Email falls back to the tenant alert recipients, then the rule creator."
    );
    if (watchedWebhook?.trim()) {
      parts.push("A rule webhook is configured (URL hidden).");
    }
    return parts.join(" ");
  })();

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(onSubmit)}
        className="flex min-h-full flex-col gap-6"
      >
        {/* Section A: Basic Information */}
        <section className="space-y-4">
          <div className="flex items-start justify-between gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">A</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Basic Information
              </h3>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              control={form.control}
              name="name"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Rule name</FormLabel>
                  <FormControl>
                    <Input
                      className="h-10 rounded-xl border-0 bg-surface-container-low px-3.5 text-[13px] text-ink focus-visible:ring-1 focus-visible:ring-brand/50"
                      placeholder="Brute force - repeated failures"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="tenant"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Tenant</FormLabel>
                  <FormControl>
                    <Select
                      value={field.value || preferredTenant}
                      onValueChange={field.onChange}
                      disabled={Boolean(rule) || !isAdmin}
                    >
                      <SelectTrigger className="h-10 rounded-xl border-0 bg-surface-container-low px-3.5 text-[13px] text-ink focus-visible:ring-1 focus-visible:ring-brand/50">
                        <SelectValue
                          placeholder={
                            isAdmin ? "Select tenant" : tenantOptions[0]
                          }
                        />
                      </SelectTrigger>
                      <SelectContent>
                        {tenantOptions.map((t) => (
                          <SelectItem key={t} value={t}>
                            {t}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormControl>
                  {isPlatformAdmin &&
                    !isLoadingTenants &&
                    tenantOptions.length === 0 && (
                      <p className="text-xs text-ink-muted">
                        No active tenants yet. Create one before adding a
                        detection rule.
                      </p>
                    )}
                  <FormDescription>
                    This rule applies only to the selected tenant.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />
          </div>

          <FormField
            control={form.control}
            name="description"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Description</FormLabel>
                <FormControl>
                  <Textarea
                    {...field}
                    placeholder="Describe what this rule detects and why it matters."
                    className="min-h-24 rounded-xl border-0 bg-surface-container-low px-3.5 py-3 text-[13px] text-ink focus-visible:ring-1 focus-visible:ring-brand/50"
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />

          <FormField
            control={form.control}
            name="enabled"
            render={({ field }) => (
              <FormItem className="flex items-center gap-3">
                <FormLabel className="w-[140px] flex-shrink-0">
                  Status
                </FormLabel>
                <FormControl>
                  <Switch
                    checked={field.value ?? true}
                    onCheckedChange={(checked) => field.onChange(checked)}
                  />
                </FormControl>
                <FormDescription>
                  Disabled rules will not evaluate incoming events.
                </FormDescription>
              </FormItem>
            )}
          />
        </section>

        {/* Section B: Detection Logic */}
        <section className="space-y-4">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">B</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Detection Logic
              </h3>
              <p className="mt-1 text-xs text-ink-muted">
                Define what event conditions trigger this alert.
              </p>
            </div>
            <span className="font-mono text-xs tracking-[0.1em] text-ink-muted uppercase">
              Condition 1 of 1
            </span>
          </div>

          <FormMessage>{form.formState.errors.conditions?.message}</FormMessage>

          {form.watch("conditions").map((_condition, index) => {
            const conditionType = form.watch(`conditions.${index}.type`);
            return (
              <React.Fragment key={index}>
                <div className="space-y-4 rounded-xl border border-[#22262d] bg-surface-container-low p-4">
                  {/* Condition Header */}
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold tracking-wider text-ink-muted uppercase">
                      CONDITION {String(index + 1).padStart(2, "0")}
                    </span>
                  </div>

                  {/* Step 1: Choose what triggers the alert */}
                  {/* Step 1: Choose trigger condition */}
                  <div className="space-y-3">
                    <FormField
                      control={form.control}
                      name={`conditions.${index}.type`}
                      render={({ field }) => (
                        <FormItem className="space-y-2">
                          <div className="space-y-1">
                            <FormLabel className="text-sm font-semibold text-ink">
                              What should trigger this alert?
                            </FormLabel>
                            <p className="text-xs text-ink-muted">
                              Choose the condition that an incoming event must
                              match.
                            </p>
                          </div>

                          <FormControl>
                            <Select
                              onValueChange={field.onChange}
                              value={field.value}
                            >
                              <SelectTrigger className="h-12 w-full rounded-lg border border-border bg-surface-container px-4 text-sm font-medium text-ink shadow-none hover:border-brand/50 focus:ring-2 focus:ring-brand/30">
                                <SelectValue placeholder="Choose a trigger condition" />
                              </SelectTrigger>

                              <SelectContent className="max-w-[var(--radix-select-trigger-width)]">
                                <SelectItem value="event_type" className="py-3">
                                  <div className="flex flex-col gap-1">
                                    <span className="text-sm font-medium">
                                      Event Type
                                    </span>
                                  </div>
                                </SelectItem>

                                <SelectItem
                                  value="severity_min"
                                  className="py-3"
                                >
                                  <div className="flex flex-col gap-1">
                                    <span className="text-sm font-medium">
                                      Minimum Severity
                                    </span>
                                    <span className="text-xs text-ink-muted">
                                      Match events at or above a severity level.
                                    </span>
                                  </div>
                                </SelectItem>

                                <SelectItem
                                  value="field_value"
                                  className="py-3"
                                >
                                  <div className="flex flex-col gap-1">
                                    <span className="text-sm font-medium">
                                      Field Equals Value
                                    </span>
                                    <span className="text-xs text-ink-muted">
                                      Match events where a specific field equals
                                      a value.
                                    </span>
                                  </div>
                                </SelectItem>

                                <SelectItem
                                  value="repeated_failures"
                                  className="py-3"
                                >
                                  <div className="flex flex-col gap-1">
                                    <span className="text-sm font-medium">
                                      Repeated Events
                                    </span>
                                    <span className="text-xs text-ink-muted">
                                      Detect repeated matching events within a
                                      time window.
                                    </span>
                                  </div>
                                </SelectItem>
                              </SelectContent>
                            </Select>
                          </FormControl>

                          {conditionType && (
                            <div className="rounded-lg px-3.5 py-3">
                              <p className="text-xs leading-relaxed text-ink-muted">
                                {CONDITION_TYPE_EXPLANATIONS[conditionType]}
                              </p>
                            </div>
                          )}

                          <FormMessage />
                        </FormItem>
                      )}
                    />
                  </div>

                  {/* Step 2: Configure selected condition */}
                  {conditionType === "event_type" && (
                    <div className="mt-5 border-t border-border pt-5">
                      <FormField
                        control={form.control}
                        name={`conditions.${index}.value`}
                        render={({ field }) => (
                          <FormItem className="space-y-2">
                            <div className="space-y-1">
                              <FormLabel className="text-sm font-semibold text-ink">
                                Which event type should match?
                              </FormLabel>
                              <p className="text-xs text-ink-muted">
                                Enter the exact normalized event type to detect.
                              </p>
                            </div>

                            <FormControl>
                              <Input
                                className="h-12 rounded-lg border border-border bg-surface-container px-4 text-sm text-ink placeholder:text-ink-muted focus-visible:ring-2 focus-visible:ring-brand/30"
                                placeholder="e.g. malware_detected"
                                value={field.value ?? ""}
                                onChange={(e) => field.onChange(e.target.value)}
                              />
                            </FormControl>

                            <FormDescription className="text-xs leading-relaxed">
                              Example:{" "}
                              <span className="font-medium text-ink">
                                ad_logon_failed
                              </span>{" "}
                              or{" "}
                              <span className="font-medium text-ink">
                                malware_detected
                              </span>
                              . The alert triggers when an incoming event
                              matches this type.
                            </FormDescription>

                            <FormMessage />
                          </FormItem>
                        )}
                      />
                    </div>
                  )}

                  {conditionType === "severity_min" && (
                    <div className="border-t border-border/50 pt-4">
                      <FormField
                        control={form.control}
                        name={`conditions.${index}.value`}
                        render={({ field }) => (
                          <FormItem>
                            <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                              Minimum severity level
                            </FormLabel>
                            <FormControl>
                              <Input
                                className="mt-2 h-10 rounded-xl border-0 bg-surface-container px-3.5 text-sm"
                                type="number"
                                min={0}
                                max={10}
                                placeholder="8"
                                value={field.value ?? ""}
                                onChange={(e) => field.onChange(e.target.value)}
                              />
                            </FormControl>
                            <FormDescription className="mt-1">
                              Events with severity ≥ this value will match.
                              Range: 0-10 (higher = more severe).
                            </FormDescription>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                    </div>
                  )}

                  {conditionType === "field_value" && (
                    <div className="border-t border-border/50 pt-4 space-y-3">
                      <FormField
                        control={form.control}
                        name={`conditions.${index}.field`}
                        render={({ field }) => (
                          <FormItem>
                            <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                              Which field should match?
                            </FormLabel>
                            <FormControl>
                              <Select
                                onValueChange={field.onChange}
                                value={field.value}
                              >
                                <SelectTrigger className="mt-2 h-10 w-full rounded-xl border-0 bg-surface-container px-3.5 text-left text-sm">
                                  <SelectValue placeholder="Select a field" />
                                </SelectTrigger>
                                <SelectContent>
                                  {FIELD_OPTIONS.map((opt) => (
                                    <SelectItem
                                      key={opt.value}
                                      value={opt.value}
                                    >
                                      {opt.label}
                                    </SelectItem>
                                  ))}
                                </SelectContent>
                              </Select>
                            </FormControl>
                            <FormDescription className="mt-1">
                              Choose the event field to check (action, user,
                              source IP, host, etc.)
                            </FormDescription>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                      <FormField
                        control={form.control}
                        name={`conditions.${index}.value`}
                        render={({ field }) => (
                          <FormItem>
                            <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                              What value should it have?
                            </FormLabel>
                            <FormControl>
                              <Input
                                className="mt-2 h-10 rounded-xl border-0 bg-surface-container px-3.5 text-sm"
                                placeholder="Enter the exact value"
                                value={field.value ?? ""}
                                onChange={(e) => field.onChange(e.target.value)}
                              />
                            </FormControl>
                            <FormDescription className="mt-1">
                              The exact value to match in the selected field.
                              Case-sensitive.
                            </FormDescription>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                    </div>
                  )}

                  {conditionType === "repeated_failures" && (
                    <div className="border-t border-border/50 pt-4">
                      <p className="text-xs leading-relaxed text-ink-muted">
                        This condition matches failed login events (outcome =
                        failure, action = login). The count threshold, time
                        window and grouping field are configured once in{" "}
                        <span className="font-medium text-ink">
                          Rule Behavior
                        </span>{" "}
                        below.
                      </p>
                    </div>
                  )}
                </div>
              </React.Fragment>
            );
          })}
        </section>

        {/* Section C: Alert Configuration */}
        <section className="space-y-3">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">C</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Alert Configuration
              </h3>
            </div>
          </div>

          <FormField
            control={form.control}
            name="severity"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Alert severity</FormLabel>
                <FormControl>
                  <Select
                    onValueChange={field.onChange}
                    value={field.value ?? "medium"}
                  >
                    <SelectTrigger className="h-10 w-full rounded-xl border-0 bg-surface-container-low px-3.5 text-[13px] text-ink outline-none focus-visible:ring-1 focus-visible:ring-brand/50">
                      <SelectValue placeholder="Select severity" />
                    </SelectTrigger>
                    <SelectContent>
                      {SEVERITY_OPTIONS.map((opt) => (
                        <SelectItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormControl>
                <FormMessage />
                <FormDescription>
                  Severity level assigned to alerts created by this rule.
                </FormDescription>
              </FormItem>
            )}
          />
        </section>

        {/* Section D: Rule Behavior */}
        <section className="space-y-4">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">D</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Rule Behavior
              </h3>
              <p className="mt-1 text-xs text-ink-muted">
                How matching events are counted and how often the alert can
                fire.
              </p>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              control={form.control}
              name="ruleType"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Rule type</FormLabel>
                  <FormControl>
                    <Select
                      onValueChange={field.onChange}
                      value={field.value ?? "threshold"}
                    >
                      <SelectTrigger className="h-10 w-full rounded-xl border-0 bg-surface-container-low px-3.5 text-[13px] text-ink">
                        <SelectValue placeholder="Select rule type" />
                      </SelectTrigger>
                      <SelectContent>
                        {RULE_TYPE_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormControl>
                  <FormDescription>
                    Derived from the condition. Repeated failures matches failed
                    logins; threshold counts any matching event.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="groupBy"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Group by</FormLabel>
                  <FormControl>
                    <Select
                      onValueChange={field.onChange}
                      value={field.value ?? "src_ip"}
                    >
                      <SelectTrigger className="h-10 w-full rounded-xl border-0 bg-surface-container-low px-3.5 text-[13px] text-ink">
                        <SelectValue placeholder="Select grouping field" />
                      </SelectTrigger>
                      <SelectContent>
                        {GROUP_BY_OPTIONS.map((opt) => (
                          <SelectItem key={opt.value} value={opt.value}>
                            {opt.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormControl>
                  <FormDescription>
                    Events are counted per distinct value of this field (for
                    example one alert per source IP).
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="threshold"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Count threshold</FormLabel>
                  <FormControl>
                    <Input
                      type="number"
                      min={1}
                      max={10000}
                      placeholder="5"
                      value={field.value ?? ""}
                      onChange={(e) => field.onChange(e.target.value)}
                    />
                  </FormControl>
                  <FormDescription>
                    Alert once this many matching events are seen for the same
                    group value. Use 1 for a single-event detection.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="windowMinutes"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Time window (minutes)</FormLabel>
                  <FormControl>
                    <Input
                      type="number"
                      min={1}
                      max={1440}
                      placeholder="5"
                      value={field.value ?? ""}
                      onChange={(e) => field.onChange(e.target.value)}
                    />
                  </FormControl>
                  <FormDescription>
                    Only events inside this lookback window are counted.
                    Range: 1-1440 minutes.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="cooldownMinutes"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Cooldown (minutes)</FormLabel>
                  <FormControl>
                    <Input
                      type="number"
                      min={0}
                      max={43200}
                      placeholder="15"
                      value={field.value ?? ""}
                      onChange={(e) => field.onChange(e.target.value)}
                    />
                  </FormControl>
                  <FormDescription>
                    Do not re-notify the same group within this period. Use 0 to
                    notify on every evaluation. Range: 0-43200 minutes.
                  </FormDescription>
                  <FormMessage />
                </FormItem>
              )}
            />
          </div>
        </section>

        {/* Section E: Notifications */}
        <section className="space-y-4">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">E</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Notifications
              </h3>
              <p className="mt-1 text-xs text-ink-muted">
                Optional rule-level targets. Leave blank to use the tenant
                configuration.
              </p>
            </div>
          </div>

          <FormField
            control={form.control}
            name="notifyEmails"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Notify emails</FormLabel>
                <FormControl>
                  <Input
                    placeholder="soc@example.com, on-call@example.com"
                    value={field.value ?? ""}
                    onChange={(e) => field.onChange(e.target.value)}
                  />
                </FormControl>
                <FormDescription>
                  Comma separated. When this list is empty, delivery falls back
                  to the tenant alert recipients, then to the rule creator.
                </FormDescription>
                <FormMessage />
              </FormItem>
            )}
          />

          <FormField
            control={form.control}
            name="notifyWebhookUrl"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Rule webhook URL</FormLabel>
                <FormControl>
                  <Input
                    type="url"
                    autoComplete="off"
                    placeholder="https://discord.com/api/webhooks/…"
                    value={field.value ?? ""}
                    onChange={(e) => field.onChange(e.target.value)}
                  />
                </FormControl>
                <FormDescription>
                  Optional per-rule Discord/webhook override. Leave blank to use
                  the tenant or global webhook. The URL is never shown in the
                  alert list or included in previews.
                </FormDescription>
                <FormMessage />
              </FormItem>
            )}
          />
        </section>

        {/* Section F: Advanced Filter */}
        <section className="space-y-4">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">F</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Advanced Filter
              </h3>
              <p className="mt-1 text-xs text-ink-muted">
                Optional extra evaluator filter keys, merged with the filter
                derived from the condition.
              </p>
            </div>
          </div>

          <FormField
            control={form.control}
            name="filterJson"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Additional filter (JSON)</FormLabel>
                <FormControl>
                  <Textarea
                    {...field}
                    placeholder={'{\n  "source": "aws",\n  "user_name": "alice"\n}'}
                    className="min-h-24 font-mono text-xs"
                  />
                </FormControl>
                <FormDescription>
                  Supported keys: outcome, action, source, event_type,
                  severity_gte, src_ip, dst_ip, user_name, host, process,
                  status_code. The condition filter always wins on conflicts.
                </FormDescription>
                <FormMessage />
              </FormItem>
            )}
          />

          <div className="rounded-xl border border-[#22262d] bg-surface-container-low p-3">
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Evaluator filter preview
            </p>
            <pre className="overflow-x-auto font-mono text-xs text-ink">
              {JSON.stringify(deriveConditionFilter(condition), null, 2)}
            </pre>
          </div>
        </section>

        {/* Section G: Detection Preview */}
        <section className="space-y-3">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">G</p>
              <h3 className="mt-1 text-sm font-semibold tracking-tight text-ink">
                Detection Preview
              </h3>
            </div>
          </div>
          <div
            className="rounded-xl border border-[#22262d] bg-surface-container-low p-4"
            dangerouslySetInnerHTML={{ __html: detectionPreview }}
          />
        </section>

        <div className="sticky bottom-0 z-10 -mx-6 mt-auto flex items-center justify-between gap-3 border-t border-[#22262d] bg-[#0b0e12] px-6 py-4">
          <div>
            {rule && onDelete ? (
              <DeleteConfirmDialog
                isDeleting={Boolean(isDeleting)}
                onConfirm={onDelete}
                confirmText="Delete rule"
                title="Delete detection rule?"
                description="This will immediately cease telemetry evaluations for this rule and cannot be undone."
                targetName={rule.name}
                targetEmail={rule.id}
                triggerLabel="Delete Rule"
              />
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-xl bg-surface-container px-4 py-2.5 text-[12px] font-medium text-ink-muted transition-colors hover:text-ink"
            >
              Cancel
            </button>
            <Button
              type="submit"
              className="h-10 rounded-xl bg-brand px-5 text-white shadow-md shadow-brand/20 hover:bg-brand-hover hover:text-white"
              disabled={isPending}
            >
              {isPending ? (
                <LoaderCircle className="size-4 animate-spin" />
              ) : null}
              {isPending
                ? "Saving rule"
                : rule
                  ? "Save Changes"
                  : "Create Rule"}
            </Button>
          </div>
        </div>
      </form>
    </Form>
  );
}
