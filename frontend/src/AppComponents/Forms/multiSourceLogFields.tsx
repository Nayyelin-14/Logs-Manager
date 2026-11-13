import type { Control, ControllerRenderProps, Path } from "react-hook-form";
import {
  FormControl,
  FormDescription,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "../../components/ui/form";
import { Input } from "../../components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../components/ui/select";
import { Textarea } from "../../components/ui/textarea";
import { Action, Source } from "../../types/types";
import type { FormData } from "./multiSourceLog.schema";

type FieldKind = "text" | "number" | "url" | "datetime-local" | "textarea" | "action" | "outcome";

type SourceFieldConfig = {
  name: Path<FormData>;
  label: string;
  placeholder?: string;
  type?: FieldKind;
  min?: number;
  max?: number;
  step?: number;
  helper?: string;
  inputMode?: "text" | "numeric" | "decimal" | "url";
};

const ALLOW_DENY: SourceFieldConfig["type"] = "action";

const ACTION_OPTIONS = [
  { value: Action.ALLOW, label: "Allow" },
  { value: Action.DENY, label: "Deny / block" },
  { value: Action.ALERT, label: "Alert only" },
  { value: Action.LOGIN, label: "Login" },
  { value: Action.LOGOUT, label: "Logout" },
  { value: Action.CREATE, label: "Create" },
  { value: Action.DELETE, label: "Delete" },
  { value: Action.QUARANTINE, label: "Quarantine" },
];

const OUTCOME_OPTIONS = [
  { value: "success", label: "Success" },
  { value: "failure", label: "Failure" },
  { value: "unknown", label: "Unknown" },
];

const SOURCE_FIELDS: Record<Source, SourceFieldConfig[]> = {
  [Source.FIREWALL]: [
    {
      name: "eventType",
      label: "Event type",
      placeholder: "firewall_deny",
      helper: "Optional; derived from the action when omitted.",
    },
    {
      name: "action",
      label: "Action",
      type: ALLOW_DENY,
      helper: "Deny maps to firewall_deny, allow to firewall_allow.",
    },
    { name: "srcIp", label: "Source IP", placeholder: "192.168.1.10", inputMode: "text" },
    { name: "srcPort", label: "Source port", placeholder: "51413", type: "number", min: 1, max: 65535 },
    { name: "dstIp", label: "Destination IP", placeholder: "10.0.0.5" },
    { name: "dstPort", label: "Destination port", placeholder: "443", type: "number", min: 1, max: 65535 },
    { name: "protocol", label: "Protocol", placeholder: "TCP" },
    { name: "host", label: "Firewall hostname", placeholder: "fw-edge-01.example.com" },
    {
      name: "severity",
      label: "Severity",
      type: "number",
      min: 0,
      max: 10,
      helper: "0-10 where 10 is most severe. Defaults to PRI % 8 when priority is set.",
    },
    {
      name: "priority",
      label: "Syslog priority",
      placeholder: "134",
      type: "number",
      min: 0,
      max: 255,
      helper: "RFC 5424 PRI value, if your feed provides one.",
    },
    { name: "ruleName", label: "Firewall rule name", placeholder: "allow-web-outbound" },
    { name: "ruleId", label: "Firewall rule ID", placeholder: "rule-42" },
    { name: "reason", label: "Reason / message", placeholder: "carrier-loss", type: "textarea" },
  ],
  [Source.CROWDSTRIKE]: [
    {
      name: "eventType",
      label: "Detection type",
      placeholder: "malware_detected",
      helper: "e.g. malware_detected or process_blocked.",
    },
    { name: "host", label: "Host", placeholder: "WIN10-01" },
    { name: "user", label: "User", placeholder: "CORP\\alice" },
    { name: "process", label: "Process", placeholder: "powershell.exe" },
    { name: "srcIp", label: "Source IP", placeholder: "10.0.0.42" },
    {
      name: "severity",
      label: "Severity",
      type: "number",
      min: 0,
      max: 10,
      helper: "Falcon severity mapped to 0-10.",
    },
    {
      name: "action",
      label: "Detection action",
      type: "action",
      helper: "Quarantine/block/alert is preserved as the action detail.",
    },
    {
      name: "sha256",
      label: "SHA256",
      placeholder: "64 hexadecimal characters",
      helper: "Stored in raw and searchable tags.",
    },
  ],
  [Source.AWS]: [
    {
      name: "eventType",
      label: "CloudTrail event name",
      placeholder: "CreateUser",
      helper: "e.g. CreateUser, DeleteUser, ConsoleLogin.",
    },
    {
      name: "cloudAccountId",
      label: "AWS account ID",
      placeholder: "123456789012",
      helper: "12-digit account number.",
    },
    { name: "cloudRegion", label: "Region", placeholder: "ap-southeast-1" },
    {
      name: "cloudService",
      label: "Service",
      placeholder: "iam",
      helper: "Short name (iam) or DNS suffix (iam.amazonaws.com) both work.",
    },
    { name: "user", label: "IAM user / principal", placeholder: "alice" },
    { name: "srcIp", label: "Source IP", placeholder: "203.0.113.10" },
    { name: "severity", label: "Severity", type: "number", min: 0, max: 10 },
    {
      name: "status",
      label: "Status / error code",
      placeholder: "Success",
      helper: "AccessDenied and similar errors are normalized to failure.",
    },
    {
      name: "raw",
      label: "Raw CloudTrail payload",
      placeholder: '{"eventName":"CreateUser","awsRegion":"us-east-1"}',
      type: "textarea",
      helper: "Optional JSON object. Useful when forwarding an unmodified CloudTrail record.",
    },
  ],
  [Source.AD]: [
    {
      name: "eventType",
      label: "Event type",
      placeholder: "ad_logon_failed",
      helper: "Optional; derived from the Windows event ID when omitted.",
    },
    { name: "eventId", label: "Windows event ID", placeholder: "4625", type: "number", min: 0 },
    { name: "user", label: "User", placeholder: "CORP\\alice" },
    { name: "host", label: "Computer", placeholder: "DC01" },
    { name: "ip", label: "Source IP", placeholder: "203.0.113.77" },
    {
      name: "loginType",
      label: "Logon type",
      placeholder: "3",
      type: "number",
      min: 0,
      max: 11,
      helper: "Windows logon type (2 interactive, 3 network, 10 remote interactive).",
    },
    {
      name: "status",
      label: "Status",
      placeholder: "Failure",
      helper: "Failure statuses are normalized to outcome=failure.",
    },
    { name: "action", label: "Action", type: "action" },
    { name: "severity", label: "Severity", type: "number", min: 0, max: 10 },
  ],
  [Source.M365]: [
    {
      name: "eventType",
      label: "Operation",
      placeholder: "UserLoggedIn",
      helper: "e.g. UserLoggedIn, MailboxLogin, AddUser.",
    },
    { name: "user", label: "User", placeholder: "bob@example.com" },
    { name: "status", label: "Result status", placeholder: "Success" },
    {
      name: "workload",
      label: "Workload",
      placeholder: "Exchange",
      helper: "Exchange, SharePoint, Teams, AzureActiveDirectory, …",
    },
    { name: "ip", label: "Client IP", placeholder: "198.51.100.23" },
    { name: "severity", label: "Severity", type: "number", min: 0, max: 10 },
    { name: "action", label: "Action", type: "action", helper: "Optional override of the action derived from the operation." },
  ],
  [Source.API]: [
    {
      name: "eventType",
      label: "Event type",
      placeholder: "app_login_failed",
      helper: "Use the canonical lower-snake name your application emits.",
    },
    { name: "eventSubtype", label: "Event subtype", placeholder: "authentication" },
    { name: "user", label: "User", placeholder: "alice" },
    { name: "ip", label: "Source IP", placeholder: "203.0.113.7" },
    { name: "srcPort", label: "Source port", placeholder: "51413", type: "number", min: 1, max: 65535 },
    { name: "dstIp", label: "Destination IP", placeholder: "10.0.0.20" },
    { name: "dstPort", label: "Destination port", placeholder: "443", type: "number", min: 1, max: 65535 },
    { name: "protocol", label: "Protocol", placeholder: "TCP" },
    { name: "host", label: "Host", placeholder: "api-01" },
    { name: "process", label: "Process / service", placeholder: "auth-service" },
    { name: "severity", label: "Severity", type: "number", min: 0, max: 10 },
    { name: "action", label: "Action", type: "action" },
    { name: "status", label: "Status", placeholder: "failure" },
    { name: "url", label: "Request URL", placeholder: "https://app.example.com/login", type: "url" },
    { name: "httpMethod", label: "HTTP method", placeholder: "POST" },
    { name: "statusCode", label: "HTTP status", placeholder: "401", type: "number", min: 100, max: 599 },
    { name: "ruleName", label: "Rule name", placeholder: "auth-rate-limit" },
    { name: "reason", label: "Reason / message", placeholder: "wrong_password", type: "textarea" },
  ],
  [Source.NETWORK]: [
    {
      name: "eventType",
      label: "Event type",
      placeholder: "link_down",
      helper: "e.g. link_down, link_up, network_connection.",
    },
    { name: "host", label: "Router / device", placeholder: "r1" },
    { name: "interface", label: "Interface", placeholder: "ge-0/0/1" },
    {
      name: "mac",
      label: "MAC address",
      placeholder: "aa:bb:cc:dd:ee:ff",
      helper: "Stored in raw and tags.",
    },
    { name: "srcIp", label: "Source IP", placeholder: "192.0.2.10" },
    { name: "dstIp", label: "Destination IP", placeholder: "192.0.2.20" },
    { name: "srcPort", label: "Source port", placeholder: "51413", type: "number", min: 1, max: 65535 },
    { name: "dstPort", label: "Destination port", placeholder: "443", type: "number", min: 1, max: 65535 },
    { name: "protocol", label: "Protocol", placeholder: "UDP" },
    { name: "severity", label: "Severity", type: "number", min: 0, max: 10 },
    { name: "priority", label: "Syslog priority", placeholder: "190", type: "number", min: 0, max: 255 },
    { name: "action", label: "Action", type: "action" },
    { name: "reason", label: "Reason / message", placeholder: "carrier-loss", type: "textarea" },
  ],
};

const renderField = (
  config: SourceFieldConfig,
  field: ControllerRenderProps<FormData, Path<FormData>>
) => {
  if (config.type === "action") {
    return (
      <Select
        value={typeof field.value === "string" ? field.value : ""}
        onValueChange={(value) => field.onChange(value)}
      >
        <SelectTrigger className="w-full">
          <SelectValue placeholder="Derive from event type" />
        </SelectTrigger>
        <SelectContent>
          {ACTION_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    );
  }

  if (config.type === "outcome") {
    return (
      <Select
        value={typeof field.value === "string" ? field.value : ""}
        onValueChange={(value) => field.onChange(value)}
      >
        <SelectTrigger className="w-full">
          <SelectValue placeholder="Derive from event" />
        </SelectTrigger>
        <SelectContent>
          {OUTCOME_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    );
  }

  if (config.type === "textarea") {
    return (
      <Textarea
        {...field}
        value={typeof field.value === "string" ? field.value : ""}
        placeholder={config.placeholder}
        rows={3}
        className="font-mono text-xs"
      />
    );
  }

  return (
    <Input
      {...field}
      // Optional numeric fields start as ``undefined``; rendering that as a
      // value makes React warn when it later becomes a string. Keep the input
      // controlled from the first render.
      value={
        typeof field.value === "string" || typeof field.value === "number"
          ? field.value
          : ""
      }
      type={config.type ?? "text"}
      placeholder={config.placeholder}
      min={config.min}
      max={config.max}
      step={config.step}
      inputMode={config.inputMode}
    />
  );
};

const FieldGrid = ({
  control,
  fields,
}: {
  control: Control<FormData>;
  fields: SourceFieldConfig[];
}) => (
  <div className="grid gap-4 sm:grid-cols-2">
    {fields.map((config, index) => (
      <FormField
        key={`${config.name}-${index}`}
        control={control}
        name={config.name}
        render={({ field }) => (
          <FormItem className={config.type === "textarea" ? "sm:col-span-2" : undefined}>
            <FormLabel>{config.label}</FormLabel>
            <FormControl>{renderField(config, field)}</FormControl>
            {config.helper && <FormDescription>{config.helper}</FormDescription>}
            <FormMessage />
          </FormItem>
        )}
      />
    ))}
  </div>
);

interface SourceFieldsProps {
  control: Control<FormData>;
  source: Source;
}

export function SourceFields({ control, source }: SourceFieldsProps) {
  return <FieldGrid control={control} fields={SOURCE_FIELDS[source]} />;
}

/**
 * Fields shared by every source. Kept at the bottom of the form so the
 * source-specific section stays focused on the fields that matter most.
 */
export function CommonEventFields({ control }: { control: Control<FormData> }) {
  return (
    <FieldGrid
      control={control}
      fields={[
        {
          name: "timestamp",
          label: "Event timestamp",
          type: "datetime-local",
          step: 1,
          helper: "Leave blank to use the ingestion time. Interpreted as UTC.",
        },
        {
          name: "outcome",
          label: "Outcome",
          type: "outcome",
          helper: "Optional override; otherwise inferred from status/event type.",
        },
        {
          name: "description",
          label: "Description",
          placeholder: "What happened?",
          type: "textarea",
          helper: "Shown in Event Stream and preserved in the raw event.",
        },
        {
          name: "tagsInput",
          label: "Tags",
          placeholder: "prod, vpn, pci",
          helper: "Comma separated. Tags are searchable.",
        },
      ]}
    />
  );
}
