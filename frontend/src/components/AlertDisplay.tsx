import { useCallback, useEffect, useState } from "react";
import { Copy, Eye, FileWarning, ImageOff, PackageMinus, PackagePlus, ScanLine, Scale, ShieldAlert, type LucideIcon } from "lucide-react";
import { api, ApiError } from "../api";
import { isManager, useApp } from "../context";
import { fmtDateTime, fmtDiff, fmtNum } from "../format";
import type { Alert, AlertDetail } from "../types";
import { CaptureEvidence } from "./EvidenceModal";
import { StoredImage } from "./ImagePreview";
import { AdjustmentsTable } from "./StockAdjustments";
import { Message, Modal, PageLoading, Spinner, StatusBadge } from "./ui";

const CATEGORY_ICON: Record<string, LucideIcon> = {
  shortage: PackageMinus,
  excess: PackagePlus,
  missing_opening: ImageOff,
  missing_closing: ImageOff,
  missing_sales: FileWarning,
  invalid_sales: FileWarning,
  duplicate_image: Copy,
  suspicious_image: ShieldAlert,
  unapproved_adjustment: ScanLine,
  unreliable_count: ScanLine,
  incomplete_reconciliation: Scale,
};

const tone = (a: Alert) =>
  a.status === "resolved" ? "bg-canvas text-faint" : a.category === "shortage" ? "bg-bad-soft text-bad" : "bg-warn-soft text-warn";

export function AlertRow({ alert, onView }: { alert: Alert; onView: () => void }) {
  const Icon = CATEGORY_ICON[alert.category] || ShieldAlert;
  return (
    <li className="flex items-start gap-3 px-4 sm:px-5 py-3.5">
      <span className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${tone(alert)}`}><Icon className="size-4.5" /></span>
      <div className="min-w-0 grow">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-sm">{alert.category_label}</span>
          {alert.product_name && <span className="text-sm text-ink-2">· {alert.product_name}</span>}
          {alert.quantity !== null && alert.product_id && (
            <span className={`text-sm font-semibold tabular-nums ${alert.quantity < 0 ? "text-bad" : "text-warn"}`}>{fmtDiff(alert.quantity)}</span>
          )}
        </div>
        <p className="text-sm text-muted truncate">{alert.message}</p>
        <p className="text-xs text-faint mt-0.5">{alert.store_id} · {alert.cabinet_id} · {fmtDateTime(alert.created_at)}</p>
      </div>
      <div className="flex flex-col sm:flex-row items-end sm:items-center gap-2 shrink-0">
        <StatusBadge status={alert.status} />
        <button className="btn-ghost h-8 px-2.5 text-accent-strong" onClick={onView}><Eye className="size-4" /><span className="hidden sm:inline">View Details</span></button>
      </div>
    </li>
  );
}

export function AlertDetailModal({ alertId, onClose, onChanged }: { alertId: number; onClose: () => void; onChanged: () => void }) {
  const { user } = useApp();
  const [data, setData] = useState<AlertDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.alert(alertId).then(setData).catch((e: ApiError) => setError(e.message));
  }, [alertId]);
  useEffect(load, [load]);

  const act = async (kind: "ack" | "resolve") => {
    setBusy(true);
    setError(null);
    try {
      if (kind === "ack") await api.acknowledgeAlert(alertId, note.trim() || undefined);
      else await api.resolveAlert(alertId, note.trim());
      setNote("");
      load();
      onChanged();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const ev = data?.evidence;
  const canAct = data && isManager(user) && data.status !== "resolved";
  const row = ev?.reconciliation_row;

  return (
    <Modal open onClose={onClose} size="xl"
      title={data ? <span className="flex items-center gap-3">{data.category_label}<StatusBadge status={data.status} /></span> : "Alert"}
      footer={canAct ? (
        <div className="flex flex-col sm:flex-row gap-2 w-full">
          <input className="field grow" placeholder="Note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} aria-label="Note" />
          <div className="flex gap-2 justify-end">
            {data!.status === "open" && <button className="btn-secondary" disabled={busy} onClick={() => act("ack")}>Acknowledge</button>}
            <button className="btn-primary" disabled={busy || !note.trim()} onClick={() => act("resolve")}>{busy && <Spinner />} Resolve</button>
          </div>
        </div>
      ) : undefined}>
      {!data ? (error ? <Message>{error}</Message> : <PageLoading />) : (
        <div className="space-y-5">
          <div className="space-y-1">
            <p className="text-[15px] font-medium">{data.message}</p>
            <p className="text-xs text-muted">{data.store_id} · {data.cabinet_id} · Business date {data.business_date} · {fmtDateTime(data.created_at)}</p>
          </div>
          {row && (
            <dl className="grid grid-cols-4 sm:grid-cols-7 gap-2">
              {([["Opening", row.opening], ["Added", row.added], ["Sold", row.sold], ["Wasted", row.wasted], ["Expected", row.expected], ["Actual", row.actual]] as [string, number | null][]).map(([k, v]) => (
                <div key={k} className="rounded-lg border border-line px-3 py-2"><dt className="text-[11px] text-muted">{k}</dt><dd className="text-lg font-semibold tabular-nums">{fmtNum(v)}</dd></div>
              ))}
              <div className="rounded-lg border border-line px-3 py-2"><dt className="text-[11px] text-muted">Difference</dt><dd className="text-lg font-semibold tabular-nums">{fmtDiff(row.difference)}</dd></div>
            </dl>
          )}
          {ev && ev.image_ids.length > 0 && (
            <div className="grid gap-5 md:grid-cols-2">
              {ev.image_ids.map((id, i) => (
                <div key={id}>
                  <h3 className="text-sm font-medium mb-2">{i === 0 ? "Submitted photo" : "Matching earlier photo"}</h3>
                  <StoredImage imageId={id} title={`Image ${id}`} />
                </div>
              ))}
            </div>
          )}
          {ev && (ev.opening !== undefined || ev.closing !== undefined) && (
            <div className="grid gap-5 md:grid-cols-2">
              <CaptureEvidence label="Morning" capture={ev.opening} productId={data.product_id || undefined} />
              <CaptureEvidence label="Evening" capture={ev.closing} productId={data.product_id || undefined} />
            </div>
          )}
          {ev?.adjustments && ev.adjustments.length > 0 && (
            <div>
              <h3 className="text-sm font-medium mb-1">Stock adjustments</h3>
              <AdjustmentsTable items={ev.adjustments} onChanged={() => undefined} reviewable={false} />
            </div>
          )}
          {ev?.transactions && ev.transactions.length > 0 && (
            <div>
              <h3 className="text-sm font-medium mb-1">Transactions</h3>
              <div className="overflow-x-auto max-h-56 overflow-y-auto">
                <table className="w-full">
                  <thead><tr className="border-b border-line"><th className="th">Transaction</th><th className="th">Product</th><th className="th num">Qty</th></tr></thead>
                  <tbody className="divide-y divide-line">
                    {ev.transactions.map((t) => (
                      <tr key={`${t.transaction_id}-${t.product_id}`}><td className="td font-mono text-xs">{t.transaction_id}</td><td className="td">{t.name}</td><td className="td num">{t.quantity}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          <div>
            <h3 className="text-sm font-medium mb-2">History</h3>
            <ol className="space-y-2 border-l border-line pl-4">
              {data.history.map((h, i) => (
                <li key={i} className="text-sm">
                  <span className="font-medium capitalize">{h.action}</span>
                  <span className="text-muted"> · {fmtDateTime(h.created_at)}{h.user_name ? ` · ${h.user_name}` : ""}</span>
                  {h.note && <p className="text-ink-2">{h.note}</p>}
                </li>
              ))}
            </ol>
          </div>
          {error && <Message>{error}</Message>}
        </div>
      )}
    </Modal>
  );
}
