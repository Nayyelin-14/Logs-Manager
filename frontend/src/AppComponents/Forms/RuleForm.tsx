import React, { useEffect, useMemo } from "react";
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
  { value: "eventType", label: "Event type" },
  { value: "severity", label: "Severity" },
  { value: "srcIp", label: "Source IP" },
  { value: "dstIp", label: "Destination IP" },
  { value: "user", label: "User" },
  { value: "host", label: "Host" },
  { value: "process", label: "Process" },
  { value: "status", label: "Status" },
];

const GROUP_BY_OPTIONS = [
  { value: "srcIp", label: "Source IP" },
  { value: "user", label: "User" },
  { value: "host", label: "Host" },
];

const SEVERITY_OPTIONS = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

// Condition type explanations
const CONDITION_TYPE_EXPLANATIONS: Record<string, string> = {
  event_type:
    "Match events where the normalized event type equals a specific value.",
  severity_min: "Match events with severity at or above the chosen threshold.",
  field_value: "Match events where a specific field contains an exact value.",
  repeated_failures:
    "Match when multiple matching events occur within a time window.",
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

  const currentCondition = rule?.conditions?.[0];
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
              threshold: String(currentCondition?.threshold ?? 1),
              windowSeconds: String(currentCondition?.windowSeconds ?? 60),
              groupBy:
                currentCondition?.groupBy === "src_ip"
                  ? "srcIp"
                  : currentCondition?.groupBy === "user_name"
                    ? "user"
                    : ((currentCondition?.groupBy as
                        | "srcIp"
                        | "user"
                        | "host") ?? "srcIp"),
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
    const cleanedData = {
      ...data,
      // The platform-admin tenant list loads asynchronously; never submit an
      // empty tenant while the preselected value is available.
      tenant: data.tenant || preferredTenant,
      conditions: data.conditions.map((c) => {
        const condition: Record<string, unknown> = { type: c.type };

        const value = c.value?.trim();
        if (value) condition.value = value;

        const threshold = toNumber(c.threshold);
        if (threshold !== undefined) condition.threshold = threshold;

        const windowSeconds = toNumber(c.windowSeconds);
        if (windowSeconds !== undefined)
          condition.windowSeconds = windowSeconds;

        const groupBy =
          c.groupBy === "srcIp"
            ? "src_ip"
            : c.groupBy === "user"
              ? "user_name"
              : c.groupBy;
        if (groupBy) condition.groupBy = groupBy;

        if (c.type === "field_value" && c.field) {
          // Map frontend field names to backend column names so the evaluator
          // can apply the filter correctly.
          const fieldMap: Record<string, string> = {
            srcIp: "src_ip",
            dstIp: "dst_ip",
            user: "user_name",
            host: "host",
            process: "process",
            status: "status_code",
            action: "action",
            source: "source",
          };
          const frontendField: string = c.field;
          condition.field = fieldMap[frontendField] ?? frontendField;
        }
        return condition;
      }),
    };
    createRule(cleanedData, { onSuccess: () => setOpen(false) });
  }

  const condition = form.watch("conditions.0");
  const detectionPreview = (() => {
    const c = condition;
    if (!c?.type)
      return "Select a condition type to see the detection preview.";

    switch (c.type) {
      case "event_type":
        return `Trigger an alert when an event of type <strong>${c.value || "[event type]"}</strong> is detected.`;
      case "severity_min":
        return `Trigger an alert when an event has severity <strong>≥ ${c.value || "[0-10]"}</strong>.`;
      case "field_value":
        return `Trigger an alert when the field <strong>${c.field || "[field]"}</strong> equals <strong>${c.value || "[value]"}</strong>.`;
      case "repeated_failures": {
        const threshold = c.threshold || "1";
        const windowSec = c.windowSeconds || "60";
        const groupBy =
          c.groupBy === "srcIp"
            ? "source IP"
            : c.groupBy === "user"
              ? "user"
              : "host";
        return `Trigger an alert when <strong>${threshold}</strong> or more failed login events occur from the same <strong>${groupBy}</strong> within <strong>${windowSec}</strong> seconds.`;
      }
      default:
        return "Select a condition type to see the detection preview.";
    }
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
                    <div className="border-t border-border/50 pt-4 space-y-3">
                      <FormField
                        control={form.control}
                        name={`conditions.${index}.groupBy`}
                        render={({ field }) => (
                          <FormItem>
                            <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                              Group by
                            </FormLabel>
                            <FormControl>
                              <Select
                                onValueChange={field.onChange}
                                value={field.value ?? "srcIp"}
                              >
                                <SelectTrigger className="mt-2 h-10 w-full rounded-xl border-0 bg-surface-container px-3.5 text-left text-sm">
                                  <SelectValue placeholder="Select grouping field" />
                                </SelectTrigger>
                                <SelectContent>
                                  {GROUP_BY_OPTIONS.map((opt) => (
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
                              Group events by this field to count occurrences.
                            </FormDescription>
                            <FormMessage />
                          </FormItem>
                        )}
                      />
                      <div className="grid grid-cols-2 gap-3">
                        <FormField
                          control={form.control}
                          name={`conditions.${index}.threshold`}
                          render={({ field }) => (
                            <FormItem>
                              <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                                Count threshold
                              </FormLabel>
                              <FormControl>
                                <Input
                                  className="mt-2 h-10 rounded-xl border-0 bg-surface-container px-3.5 text-sm"
                                  type="number"
                                  min={1}
                                  placeholder="3"
                                  value={field.value ?? ""}
                                  onChange={(e) =>
                                    field.onChange(e.target.value)
                                  }
                                />
                              </FormControl>
                              <FormDescription className="mt-1 text-xs">
                                Alert after this many matching events
                              </FormDescription>
                              <FormMessage />
                            </FormItem>
                          )}
                        />
                        <FormField
                          control={form.control}
                          name={`conditions.${index}.windowSeconds`}
                          render={({ field }) => (
                            <FormItem>
                              <FormLabel className="text-xs font-semibold text-ink-muted uppercase tracking-wider">
                                Time window (s)
                              </FormLabel>
                              <FormControl>
                                <Input
                                  className="mt-2 h-10 rounded-xl border-0 bg-surface-container px-3.5 text-sm"
                                  type="number"
                                  min={1}
                                  placeholder="60"
                                  value={field.value ?? ""}
                                  onChange={(e) =>
                                    field.onChange(e.target.value)
                                  }
                                />
                              </FormControl>
                              <FormDescription className="mt-1 text-xs">
                                Count events within this many seconds
                              </FormDescription>
                              <FormMessage />
                            </FormItem>
                          )}
                        />
                      </div>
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

        {/* Section D: Detection Preview */}
        <section className="space-y-3">
          <div className="flex items-start gap-3 border-b border-border/70 pb-3">
            <div>
              <p className="app-eyebrow">D</p>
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
