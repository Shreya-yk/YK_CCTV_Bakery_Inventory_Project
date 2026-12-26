import { useEffect, useState } from "react";
import { api } from "../api";
import { fmtDiff, fmtNum, fmtTime } from "../format";
import type { Adjustment, Capture, ReconRow, Transaction } from "../types";
import { StoredImage } from "./ImagePreview";
import { AdjustmentsTable } from "./StockAdjustments";
import { Modal, StatusBadge } from "./ui";

export function CaptureEvidence({ label, capture, productId }: { label: string; capture: Capture | null | undefined; productId?: string }) {
  if (!capture) {
    return (
      <div>
        <h3 className="text-sm font-medium mb-2">{label}</h3>
        <div className="rounded-lg border border-dashed border-line-strong h-40 flex items-center justify-center text-sm text-muted">Not captured</div>
      </div>
    );
  }
  const qty = productId ? capture.items.find((i) => i.product_id === productId)?.quantity ?? 0 : capture.total;
  return (
    <div>
      <div className="flex items-baseline justify-between mb-2">
        <h3 className="text-sm font-medium">{label}</h3>
        <span className="text-xs text-muted">{fmtTime(capture.image.captured_at)} · <span className="font-semibold text-ink tabular-nums">{qty}</span> {productId ? "counted" : "detected"}</span>
      </div>
      <StoredImage key={`${capture.image_id}-${productId || ""}`} imageId={capture.image_id} hasAnnotated={capture.image.has_annotated}
        width={capture.image.width} height={capture.image.height} title={label}
        captureId={productId ? capture.id : undefined} productId={productId} defaultVariant={productId ? "original" : undefined} />
    </div>
  );
}

export function EvidenceModal({ row, sessionId, opening, closing, adjustments, onClose }: {
  row: ReconRow; sessionId: number; opening?: Capture | null; closing?: Capture | null;
  adjustments: Adjustment[]; onClose: () => void;
}) {
  const [txns, setTxns] = useState<Transaction[] | null>(null);
  useEffect(() => {
    api.transactions(sessionId).then((t) => setTxns(t.filter((x) => x.product_id === row.product_id))).catch(() => setTxns([]));
  }, [sessionId, row.product_id]);
  const adj = adjustments.filter((a) => a.product_id === row.product_id);
  const figures: [string, string][] = [
    ["Opening", fmtNum(row.opening)], ["Added", fmtNum(row.added)], ["Sold", fmtNum(row.sold)], ["Wasted", fmtNum(row.wasted)],
    ["Expected", fmtNum(row.expected)], ["Actual", fmtNum(row.actual)], ["Difference", fmtDiff(row.difference)],
  ];
  return (
    <Modal open onClose={onClose} size="xl" title={<span className="flex items-center gap-3">{row.name}<StatusBadge status={row.status} /></span>}>
      <div className="space-y-5">
        <dl className="grid grid-cols-4 sm:grid-cols-7 gap-2">
          {figures.map(([k, v]) => (
            <div key={k} className="rounded-lg border border-line px-3 py-2">
              <dt className="text-[11px] text-muted">{k}</dt>
              <dd className="text-lg font-semibold tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
        <div className="grid gap-5 md:grid-cols-2">
          <CaptureEvidence label="Morning" capture={opening} productId={row.product_id} />
          <CaptureEvidence label="Evening" capture={closing} productId={row.product_id} />
        </div>
        {adj.length > 0 && (
          <div>
            <h3 className="text-sm font-medium mb-1">Stock adjustments</h3>
            <AdjustmentsTable items={adj} onChanged={() => undefined} reviewable={false} />
          </div>
        )}
        <div>
          <h3 className="text-sm font-medium mb-1">Sales</h3>
          {txns === null ? <p className="text-sm text-muted">…</p> : txns.length === 0 ? <p className="text-sm text-muted">No sales recorded</p> : (
            <div className="overflow-x-auto max-h-56 overflow-y-auto">
              <table className="w-full">
                <thead><tr className="border-b border-line"><th className="th">Transaction</th><th className="th">Time</th><th className="th num">Qty</th></tr></thead>
                <tbody className="divide-y divide-line">
                  {txns.map((t) => (
                    <tr key={t.transaction_id}><td className="td font-mono text-xs">{t.transaction_id}</td><td className="td text-muted">{fmtTime(t.sold_at)}</td><td className="td num">{t.quantity}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}
