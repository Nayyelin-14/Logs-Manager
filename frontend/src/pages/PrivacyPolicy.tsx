import { Shield, Mail } from "lucide-react";
import { Panel, PanelHeader, PanelHeading, PanelEyebrow, PanelTitle, PanelDescription, PanelContent } from "../components/ui/panel";
import PageHeader from "../AppComponents/layout/PageHeader";

export default function PrivacyPolicyPage() {
  return (
    <div className="relative mx-auto w-full max-w-[900px] pb-12">
      <div className="pointer-events-none absolute -top-16 right-1/6 h-48 w-96 rounded-full bg-brand/5 blur-3xl" />
      <PageHeader
        eyebrow="Legal"
        title="Privacy Policy"
        description="How Logs-Manager collects, stores, and protects your data."
      />

      <Panel className="mt-8">
        <PanelHeader>
          <PanelHeading>
            <PanelEyebrow>Information we collect</PanelEyebrow>
            <PanelTitle>Logs and alert data</PanelTitle>
            <PanelDescription>
              Logs-Manager ingests security log events from your infrastructure
              sources (firewalls, endpoints, cloud services, and identity
              providers). Each event is stored with its source, type, severity,
              source/destination IP, action, outcome, and raw payload.
            </PanelDescription>
          </PanelHeading>
        </PanelHeader>
        <PanelContent>
          <p className="mb-4 text-sm leading-6 text-ink-muted">
            We do not collect personal data from visitors of this website. The
            only data stored is the security telemetry you or your authorized
            operators send to the service through the ingestion endpoints.
          </p>
        </PanelContent>
      </Panel>

      <Panel className="mt-6">
        <PanelHeader>
          <PanelHeading>
            <PanelEyebrow>Log storage and retention</PanelEyebrow>
            <PanelTitle>Seven-day retention</PanelTitle>
            <PanelDescription>
              Ingested events are stored in a PostgreSQL database and retained
              for seven days.
            </PanelDescription>
          </PanelHeading>
        </PanelHeader>
        <PanelContent>
          <p className="mb-4 text-sm leading-6 text-ink-muted">
            Events older than seven days are automatically purged by the
            retention scheduler. You control which log sources and tenants send
            data; we do not access, share, or sell your log data to third
            parties.
          </p>
        </PanelContent>
      </Panel>

      <Panel className="mt-6">
        <PanelHeader>
          <PanelHeading>
            <PanelEyebrow>Notifications</PanelEyebrow>
            <PanelTitle>Gmail API usage</PanelTitle>
            <PanelDescription>
              Gmail is used exclusively to deliver alert notification emails.
            </PanelDescription>
          </PanelHeading>
        </PanelHeader>
        <PanelContent>
          <p className="mb-4 text-sm leading-6 text-ink-muted">
            When an alert rule threshold is met, Logs-Manager may send an email
            notification to the tenant's configured alert recipients. This is
            done through the Gmail API (messages.send) using a service account
            you authorize. Email content includes the alert title, severity,
            tenant, event count, and a deep link to the alert detail page.
            No log payload or event data is included in the email body.
          </p>
        </PanelContent>
      </Panel>

      <Panel className="mt-6">
        <PanelHeader>
          <PanelHeading>
            <PanelEyebrow>Your rights</PanelEyebrow>
            <PanelTitle>Access and deletion</PanelTitle>
            <PanelDescription>
              You may request access to, correction of, or deletion of data
              associated with your account or tenant.
            </PanelDescription>
          </PanelHeading>
        </PanelHeader>
        <PanelContent>
          <p className="mb-4 text-sm leading-6 text-ink-muted">
            Contact us at <span className="font-mono text-brand hover:underline">yelinnay4@gmail.com</span>
            with any privacy-related requests or questions. We will respond
            within a reasonable timeframe.
          </p>
        </PanelContent>
      </Panel>

      <Panel className="mt-6">
        <PanelHeader>
          <PanelHeading>
            <PanelEyebrow>Contact</PanelEyebrow>
            <PanelTitle>Questions about this policy</PanelTitle>
            <PanelDescription>
              Reach out to our support contact for privacy inquiries.
            </PanelDescription>
          </PanelHeading>
        </PanelHeader>
        <PanelContent>
          <div className="flex items-center gap-3 rounded-xl border border-border/50 bg-surface-muted p-3">
            <Mail className="size-5 text-brand" />
            <div>
              <p className="text-xs font-medium text-ink">yelinnay4@gmail.com</p>
              <p className="mt-0.5 text-[10px] text-ink-muted">Privacy and data inquiries</p>
            </div>
          </div>
        </PanelContent>
      </Panel>

      <div className="mt-8 flex items-center gap-2 text-xs text-ink-muted">
        <Shield className="size-3.5 text-ink-muted" />
        <span>© {new Date().getFullYear()} Logs-Manager. Tenant-aware security operations.</span>
      </div>
    </div>
  );
}
