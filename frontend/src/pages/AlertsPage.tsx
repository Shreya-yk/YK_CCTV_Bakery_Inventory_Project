import { useCallback, useEffect, useState } from "react";
import { BellOff } from "lucide-react";
import { api, ApiError } from "../api";
import { useApp } from "../context";
import { cx } from "../format";
import type { Alert } from "../types";
import { AlertDetailModal, AlertRow } from "../components/AlertDisplay";
import { EmptyState, Message, PageLoading } from "../components/ui";

type Tab = "active" | "resolved";

export function AlertsPage() {
  const { refreshAlerts } = useApp();
  const [tab, setTab] = useState<Tab>("active");
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await api.alerts(tab);
      setAlerts(r.alerts);
      setError(null);
      refreshAlerts();
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [tab, refreshAlerts]);
  useEffect(() => { setAlerts(null); load(); }, [load]);

  return (
    <div className="space-y-4">
      <div className="inline-flex rounded-lg border border-line bg-surface p-1" role="tablist">
        {(["active", "resolved"] as Tab[]).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={cx("h-8 px-4 rounded-md text-sm font-medium capitalize transition-colors", tab === t ? "bg-accent-soft text-accent-strong" : "text-muted hover:text-ink")}>
            {t}
          </button>
        ))}
      </div>
      {error && <Message>{error}</Message>}
      {!alerts ? <PageLoading /> : alerts.length === 0 ? (
        <EmptyState icon={BellOff} title={tab === "active" ? "No active alerts" : "No resolved alerts"} />
      ) : (
        <ul className="panel divide-y divide-line">
          {alerts.map((a) => <AlertRow key={a.id} alert={a} onView={() => setOpen(a.id)} />)}
        </ul>
      )}
      {open !== null && (
        <AlertDetailModal alertId={open} onClose={() => setOpen(null)} onChanged={load} />
      )}
    </div>
  );
}
