import { useCallback, useEffect, useState } from "react";
import { ClipboardCheck, Moon, Play, RefreshCw, Sun } from "lucide-react";
import { api, ApiError } from "../api";
import { useApp } from "../context";
import { fmtBusinessDate } from "../format";
import type { SessionState } from "../types";
import { InventoryCapture } from "../components/InventoryCapture";
import { ReconcilePanel } from "../components/ReconcilePanel";
import { SalesRecords } from "../components/SalesRecords";
import { StockAdjustments } from "../components/StockAdjustments";
import { WorkflowStatus } from "../components/WorkflowStatus";
import { EmptyState, Message, PageLoading, Spinner } from "../components/ui";

export function AuditPage() {
  const { refreshAlerts, status, businessDate } = useApp();
  const [state, setState] = useState<SessionState | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const testMode = !!status?.test_mode;
  // Production never sends a date: the server decides which business day is open.
  const requestDate = testMode ? businessDate : null;

  const load = useCallback(async () => {
    try {
      const r = await api.today(requestDate);
      setState(r.state);
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [requestDate]);

  const statusReady = status !== null;
  useEffect(() => { if (statusReady) load(); }, [statusReady, load]);

  // After midnight (store time) the server's business date moves on: drop the previous day's audit.
  const sessionDate = state?.session.business_date;
  useEffect(() => {
    if (status && !testMode && sessionDate && sessionDate !== status.today) load();
  }, [status, testMode, sessionDate, load]);

  const changed = useCallback(() => { load(); refreshAlerts(); }, [load, refreshAlerts]);

  const start = async () => {
    setStarting(true);
    try {
      const r = await api.startToday(requestDate);
      setState(r.state);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setStarting(false);
    }
  };

  if (state === undefined) {
    return error ? (
      <div className="space-y-3"><Message>{error}</Message><button className="btn-secondary" onClick={load}><RefreshCw className="size-4" /> Retry</button></div>
    ) : <PageLoading />;
  }

  if (state === null) {
    return (
      <EmptyState icon={ClipboardCheck}
        title={testMode && businessDate && businessDate !== status?.today ? `No test audit for ${fmtBusinessDate(businessDate)}` : "No inventory audit for today"}
        action={
          <button className="btn-primary btn-lg" onClick={start} disabled={starting}>
            {starting ? <Spinner className="size-5" /> : <Play className="size-5" />} Start Inventory Audit
          </button>
        } />
    );
  }

  const s = state.session;
  const locked = s.status === "reconciled";
  const openingDone = state.opening?.status === "confirmed";
  const closingDone = state.closing?.status === "confirmed";

  return (
    <div className="space-y-4 sm:space-y-5">
      {error && <Message>{error}</Message>}
      <WorkflowStatus stages={state.stages} />
      <InventoryCapture key={`${s.id}-opening`} phase="opening" step={1} icon={Sun} sessionId={s.id} capture={state.opening} readOnly={locked} onChanged={changed} />
      <StockAdjustments sessionId={s.id} items={state.adjustments} enabled={openingDone && !closingDone && !locked}
        readOnly={locked} onChanged={changed} />
      <InventoryCapture key={`${s.id}-closing`} phase="closing" step={3} icon={Moon} sessionId={s.id} capture={state.closing} readOnly={locked}
        locked={!openingDone} lockedReason="Available after opening inventory is confirmed" onChanged={changed} />
      <SalesRecords sessionId={s.id} sales={state.sales} readOnly={locked} onChanged={changed} />
      <ReconcilePanel state={state} onChanged={changed} />
    </div>
  );
}
