import { useState } from "react";
import { ArrowLeftRight, Image as ImageIcon, PackagePlus, ThumbsDown, ThumbsUp, Trash2, X } from "lucide-react";
import { api, ApiError } from "../api";
import { canReview, useApp } from "../context";
import { cx, fmtTime } from "../format";
import type { Adjustment } from "../types";
import { PhotoButtons, type PickedImage } from "./ImageCapture";
import { ImageViewer } from "./ImagePreview";
import { Message, Modal, SectionHeader, Spinner, StatusBadge, Stepper } from "./ui";

type Kind = "add" | "wastage";
const WASTAGE_REASONS = ["Expired", "Damaged", "Quality issue", "Other"];

export function StockAdjustmentModal({ kind, sessionId, onClose, onDone }: {
  kind: Kind; sessionId: number; onClose: () => void; onDone: () => void;
}) {
  const { products, status } = useApp();
  const [productId, setProductId] = useState("");
  const [qty, setQty] = useState(1);
  const [reason, setReason] = useState("");
  const [other, setOther] = useState("");
  const [photo, setPhoto] = useState<PickedImage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ message: string; issues?: string[] } | null>(null);

  const finalReason = kind === "wastage" ? (reason === "Other" ? other.trim() : reason) : "";
  const valid = productId && qty > 0 && photo && (kind === "add" || finalReason);

  const submit = async () => {
    if (!photo) return;
    setBusy(true);
    setError(null);
    try {
      await api.createAdjustment(sessionId, { type: kind, product_id: productId, quantity: qty, reason: finalReason, source: photo.source, evidence: photo.blob });
      onDone();
    } catch (e) {
      const err = e as ApiError;
      setError({ message: err.message, issues: err.issues });
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title={kind === "add" ? "Add Stock" : "Record Wastage"}
      footer={
        <>
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={!valid || busy} onClick={submit}>{busy && <Spinner />} Submit</button>
        </>
      }>
      <div className="space-y-4">
        <div>
          <label className="label" htmlFor="adj-product">Product</label>
          <select id="adj-product" className="field h-11" value={productId} onChange={(e) => setProductId(e.target.value)}>
            <option value="" disabled>Select product</option>
            {products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}
          </select>
        </div>
        <div>
          <span className="label">Quantity</span>
          <Stepper value={qty} onChange={setQty} min={1} />
        </div>
        {kind === "wastage" && (
          <div>
            <span className="label">Reason</span>
            <div className="flex flex-wrap gap-2">
              {WASTAGE_REASONS.map((r) => (
                <button key={r} type="button" onClick={() => setReason(r)}
                  className={cx("h-9 px-3.5 rounded-full border text-sm transition-colors",
                    reason === r ? "border-accent bg-accent-soft text-accent-strong font-medium" : "border-line-strong text-ink-2 hover:bg-canvas")}>
                  {r}
                </button>
              ))}
            </div>
            {reason === "Other" && (
              <input className="field mt-2" maxLength={300} value={other} onChange={(e) => setOther(e.target.value)} aria-label="Other reason" autoFocus />
            )}
          </div>
        )}
        <div>
          <span className="label">Photo evidence</span>
          {photo ? (
            <div className="relative rounded-lg border border-line overflow-hidden bg-canvas">
              <img src={photo.url} alt="" className="w-full max-h-48 object-contain" />
              <button className="absolute top-2 right-2 icon-btn bg-surface/90 shadow-sm" onClick={() => { URL.revokeObjectURL(photo.url); setPhoto(null); }} aria-label="Remove photo">
                <X className="size-4" />
              </button>
            </div>
          ) : (
            <PhotoButtons compact onPick={setPhoto} allowUpload={!!status?.allow_upload} />
          )}
        </div>
        {error && <Message items={error.issues}>{error.message}</Message>}
      </div>
    </Modal>
  );
}

export function AdjustmentsTable({ items, onChanged, reviewable = true }: { items: Adjustment[]; onChanged: () => void; reviewable?: boolean }) {
  const { user } = useApp();
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<Adjustment | null>(null);

  const decide = async (id: number, approve: boolean) => {
    setBusy(id);
    setError(null);
    try {
      await api.decideAdjustment(id, approve);
      onChanged();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <div className="overflow-x-auto -mx-4 sm:mx-0">
        <table className="w-full">
          <thead>
            <tr className="border-b border-line">
              <th className="th">Product</th>
              <th className="th">Type</th>
              <th className="th num">Quantity</th>
              <th className="th">Time</th>
              <th className="th">Status</th>
              <th className="th"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {items.map((a) => (
              <tr key={a.id}>
                <td className="td font-medium">{a.name}</td>
                <td className="td">
                  <span className={cx("inline-flex items-center gap-1.5", a.type === "add" ? "text-accent-strong" : "text-ink-2")}>
                    {a.type === "add" ? <PackagePlus className="size-4" /> : <Trash2 className="size-4" />}
                    {a.type === "add" ? "Added" : "Wastage"}
                  </span>
                  {a.reason && <span className="block text-xs text-muted">{a.reason}</span>}
                </td>
                <td className="td num font-medium">{a.type === "add" ? "+" : "−"}{a.quantity}</td>
                <td className="td text-muted">{fmtTime(a.created_at)}</td>
                <td className="td"><StatusBadge status={a.status} /></td>
                <td className="td">
                  <div className="flex items-center justify-end gap-1">
                    <button className="icon-btn" onClick={() => setEvidence(a)} aria-label="View evidence"><ImageIcon className="size-4" /></button>
                    {reviewable && a.status === "pending" && canReview(user, a.created_by) && (
                      <>
                        <button className="icon-btn text-ok" disabled={busy === a.id} onClick={() => decide(a.id, true)} aria-label="Approve"><ThumbsUp className="size-4" /></button>
                        <button className="icon-btn text-bad" disabled={busy === a.id} onClick={() => decide(a.id, false)} aria-label="Reject"><ThumbsDown className="size-4" /></button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {error && <div className="mt-3"><Message>{error}</Message></div>}
      {evidence && (
        <ImageViewer open onClose={() => setEvidence(null)} imageId={evidence.evidence_image_id}
          title={`${evidence.name} · ${evidence.type === "add" ? "Added" : "Wastage"} ${evidence.quantity}`} />
      )}
    </>
  );
}

export function StockAdjustments({ sessionId, items, enabled, readOnly, onChanged }: {
  sessionId: number; items: Adjustment[]; enabled: boolean; readOnly: boolean; onChanged: () => void;
}) {
  const [modal, setModal] = useState<Kind | null>(null);
  return (
    <section className="panel">
      <SectionHeader icon={ArrowLeftRight} step={2} title="Stock Adjustments"
        right={!readOnly && (
          <>
            <button className="btn-secondary h-9 px-3" disabled={!enabled} onClick={() => setModal("add")}>
              <PackagePlus className="size-4" /><span className="hidden sm:inline">Add Stock</span>
            </button>
            <button className="btn-secondary h-9 px-3" disabled={!enabled} onClick={() => setModal("wastage")}>
              <Trash2 className="size-4" /><span className="hidden sm:inline">Record Wastage</span>
            </button>
          </>
        )} />
      <div className="px-4 sm:px-5 py-3">
        {items.length === 0 ? (
          <p className="py-3 text-sm text-muted text-center">No adjustments</p>
        ) : (
          <AdjustmentsTable items={items} onChanged={onChanged} reviewable={!readOnly} />
        )}
      </div>
      {modal && (
        <StockAdjustmentModal kind={modal} sessionId={sessionId} onClose={() => setModal(null)}
          onDone={() => { setModal(null); onChanged(); }} />
      )}
    </section>
  );
}
