import { useState } from "react";
import { ArrowRight, CheckCircle2, CircleDot, Scale } from "lucide-react";
import { api, ApiError } from "../api";
import { useApp } from "../context";
import { fmtTime } from "../format";
import type { Reconciliation, SessionState } from "../types";
import { Message, Spinner } from "./ui";

function ResultSummary({ rec }: { rec: Reconciliation }) {
  const { navigate } = useApp();
  const c = rec.status_counts;
  const short = rec.totals.shortage_units ?? 0;
  const stats = [
    { label: "Matched", value: c.Matched ?? 0, cls: "text-ok" },
    { label: "Shortage", value: c.Shortage ?? 0, cls: (c.Shortage ?? 0) > 0 ? "text-bad" : "text-ink" },
    { label: "Excess", value: c.Excess ?? 0, cls: (c.Excess ?? 0) > 0 ? "text-warn" : "text-ink" },
    { label: "Verify", value: c["Verification Required"] ?? 0, cls: (c["Verification Required"] ?? 0) > 0 ? "text-warn" : "text-ink" },
  ];
  return (
    <section className="panel p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5">
          <CheckCircle2 className="size-6 text-ok" />
          <div>
            <h2 className="font-semibold">Reconciled</h2>
            <p className="text-xs text-muted">{fmtTime(rec.created_at)}</p>
          </div>
        </div>
        <button className="btn-primary" onClick={() => navigate("dashboard")}>View Dashboard <ArrowRight className="size-4" /></button>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {stats.map((s) => (
          <div key={s.label} className="rounded-lg border border-line px-3 py-2.5">
            <span className="text-xs text-muted">{s.label}</span>
            <span className={`block text-2xl font-semibold tabular-nums ${s.cls}`}>{s.value}</span>
          </div>
        ))}
        <div className={`rounded-lg border px-3 py-2.5 col-span-2 sm:col-span-1 ${short > 0 ? "border-bad/30 bg-bad-soft" : "border-line"}`}>
          <span className="text-xs text-muted">Unaccounted units</span>
          <span className={`block text-2xl font-semibold tabular-nums ${short > 0 ? "text-bad" : "text-ink"}`}>{short}</span>
        </div>
      </div>
    </section>
  );
}

export function ReconcilePanel({ state, onChanged }: { state: SessionState; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ message: string; issues?: string[] } | null>(null);
  const { refreshAlerts } = useApp();

  if (state.reconciliation) return <ResultSummary rec={state.reconciliation} />;

  const { ready, issues } = state.readiness;
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.reconcile(state.session.id);
    } catch (e) {
      const err = e as ApiError;
      setError({ message: err.message, issues: err.issues });
    } finally {
      setBusy(false);
      onChanged();
      refreshAlerts();
    }
  };

  return (
    <section className="panel p-4 sm:p-5 space-y-3">
      <button className="btn-primary btn-lg w-full h-14 text-base" disabled={!ready || busy} onClick={run}>
        {busy ? <Spinner className="size-5" /> : <Scale className="size-5" />} Reconcile Inventory
      </button>
      {!ready && issues.length > 0 && (
        <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1.5 text-xs text-muted">
          {issues.map((i) => (
            <li key={i.category} className="inline-flex items-center gap-1.5">
              <CircleDot className="size-3 text-warn" /> {i.message}
            </li>
          ))}
        </ul>
      )}
      {error && <Message items={error.issues}>{error.message}</Message>}
    </section>
  );
}
