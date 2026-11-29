import AllRulesTable from "../AppComponents/Tables/RulesTable";
import { useUserStore } from "../store/userStore";
import { Button } from "@/components/ui/button";
import { ShieldQuestion } from "lucide-react";

export default function RulesPage() {
  const user = useUserStore((state) => state.user);
  
  if (user?.role !== "ADMIN") {
    return (
      <section className="mx-auto flex w-full max-w-[1500px] scroll-mt-20 flex-col gap-5 pb-12">
        <div className="flex flex-col gap-4">
          <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-[30px]">Detection Rules</h1>
          <p className="text-sm text-ink-muted">Manage active security detection logic, queries, and alerting thresholds.</p>
        </div>
        <div className="rounded-2xl border border-border/50 bg-card p-8 shadow-sm">
          <div className="flex flex-col items-center justify-center gap-4 text-center">
            <ShieldQuestion className="size-10 text-ink-muted" />
            <div>
              <p className="text-lg font-semibold text-ink">Access Denied</p>
              <p className="mt-1 text-sm text-ink-muted">
                You need administrator privileges to manage detection rules.
              </p>
            </div>
            <Button variant="outline" onClick={() => window.history.back()}>
              Go back
            </Button>
          </div>
        </div>
      </section>
    );
  }
  
  const tenant = new URLSearchParams(window.location.search).get("tenant") || "all";
  return <AllRulesTable tenant={tenant} />;
}
