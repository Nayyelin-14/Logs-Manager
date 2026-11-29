import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";

import { Button } from "../../components/ui/button";
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "../../components/ui/form";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import { Source } from "../../types/types";
import { useAppMutation } from "../../hooks/useMutationApi";
import { adminApi } from "../../api";
import {
  invalidateAllDataCount,
  invalidateDashboardStats,
  invalidateLogQueries,
} from "../../api/query";
import { useUserStore } from "../../store/userStore";
import {
  getLogDefaultValues,
  LogSchema,
  type FormData,
  type IngestResponse,
} from "./multiSourceLog.schema";
import { SourceFields, CommonEventFields } from "./multiSourceLogFields";

interface TenantOption {
  id: string;
  name: string;
  is_active: boolean;
}

interface MultiSourceLogFormProps {
  setIsOpen: (open: boolean) => void;
  tenant: string;
  range?: string;
}

export function MultiSourceLogForm({
  setIsOpen,
  tenant,
  range,
}: MultiSourceLogFormProps) {
  const [selectedSource, setSelectedSource] = useState<Source | undefined>(
    undefined
  );
  const user = useUserStore((state) => state.user);
  const isAdmin = user?.role === "ADMIN";
  const isPlatformAdmin = isAdmin && !user?.tenant;

  // Platform admins may file an event for any tenant. Tenant-bound accounts
  // (viewers and tenant admins) are locked to their own tenant. `/tenants` is
  // a platform-admin endpoint, so it is only fetched when it can succeed.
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

  const scopedTenant = tenant && tenant !== "all" ? tenant : undefined;
  const preferredTenant = isPlatformAdmin
    ? (scopedTenant ?? tenantOptions[0] ?? "")
    : (user?.tenant ?? scopedTenant ?? "");

  const form = useForm<FormData>({
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    resolver: zodResolver(LogSchema) as any,
    defaultValues: getLogDefaultValues(preferredTenant || undefined),
  });

  // The platform-admin tenant list loads asynchronously. Preselect the scoped
  // tenant (or the first available one) once it is known, and never leave the
  // old "unknown" placeholder in the field.
  useEffect(() => {
    const current = form.getValues("tenant");
    if ((!current || current === "unknown") && preferredTenant) {
      form.setValue("tenant", preferredTenant, { shouldValidate: true });
    }
  }, [form, preferredTenant]);

  const { mutate: createLog, isPending: logCreating } =
    useAppMutation<IngestResponse>({
      endpoint: "/ingest/ui",
      method: "post",
      invalidateFn: async () => {
        await invalidateLogQueries();
        await invalidateAllDataCount(tenant);
        await invalidateDashboardStats(tenant, range, user?.id.toString());
      },
      successMessage: "Log has been created successfully.",
      errorMessage: "Failed to create new log.",
    });

  const onSubmit = (data: FormData) => {
    // The platform-admin tenant list resolves asynchronously; fall back to the
    // preselected tenant so a fast submit cannot post an empty tenant.
    const { tagsInput, raw, timestamp, ...rest } = data;
    const payload: Record<string, unknown> = {
      ...rest,
      tenant: data.tenant || preferredTenant,
    };

    if (timestamp?.trim()) {
      // ``datetime-local`` omits seconds and the offset. The form labels the
      // value as UTC, so complete it to an explicit UTC instant.
      const withSeconds = timestamp.length === 16 ? `${timestamp}:00` : timestamp;
      payload.timestamp = /(?:Z|[+-]\d{2}:\d{2})$/.test(withSeconds)
        ? withSeconds
        : `${withSeconds}Z`;
    }

    if (tagsInput?.trim()) {
      payload.tags = tagsInput
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean);
    }

    if (raw?.trim()) {
      // Validated by the Zod schema before submit; keep the object shape the
      // parsers expect instead of sending a JSON string.
      payload.raw = JSON.parse(raw);
    }

    // Omit untouched optional fields so they do not overwrite parser-derived
    // values (for example an empty ``status`` or ``severity``).
    for (const [key, value] of Object.entries(payload)) {
      if (value === "" || value === undefined || value === null) {
        delete payload[key];
      }
    }

    createLog(payload, {
      onSuccess: () => setIsOpen(false),
    });
  };

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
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
                    disabled={!isAdmin}
                  >
                    <SelectTrigger>
                      <SelectValue placeholder={isAdmin ? "Select tenant" : tenantOptions[0]} />
                    </SelectTrigger>
                    <SelectContent>
                      {tenantOptions.map((t) => (
                        <SelectItem key={t} value={t}>{t}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormControl>
                {isPlatformAdmin &&
                  !isLoadingTenants &&
                  tenantOptions.length === 0 && (
                    <p className="text-xs text-ink-muted">
                      No active tenants yet. Create one under Administration →
                      Tenants first.
                    </p>
                  )}
                <FormMessage />
              </FormItem>
            )}
          />

          <FormField
            control={form.control}
            name="source"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Source</FormLabel>
                <FormControl>
                  <Select
                    value={field.value ?? ""}
                    onValueChange={(value: Source) => {
                      field.onChange(value);
                      setSelectedSource(value);
                    }}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue placeholder="Select source" />
                    </SelectTrigger>
                    <SelectContent>
                      {Object.values(Source).map((src) => (
                        <SelectItem key={src} value={src}>
                          {src}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
        </div>

        {selectedSource && (
          <div key={selectedSource} className="space-y-4 rounded-sm border border-border bg-surface-muted/35 p-3.5">
            <div className="flex items-center justify-between gap-3 border-b border-border pb-2.5">
              <div>
                <p className="app-eyebrow">Source details</p>
                <p className="mt-0.5 font-mono text-[10px] font-semibold tracking-[0.08em] text-ink uppercase">
                  {selectedSource}
                </p>
              </div>
              <span className="font-mono text-[8px] tracking-[0.12em] text-ink-muted uppercase">
                Normalized event
              </span>
            </div>
            <SourceFields control={form.control} source={selectedSource} />
            <div className="border-t border-border pt-3.5">
              <p className="app-eyebrow mb-3">Common event fields</p>
              <CommonEventFields control={form.control} />
            </div>
          </div>
        )}

        <Button
          type="submit"
          disabled={!selectedSource || logCreating}
          className="w-full"
        >
          {logCreating && <LoaderCircle className="size-3.5 animate-spin" />}
          {logCreating ? "Creating log" : "Create log"}
        </Button>
      </form>
    </Form>
  );
}