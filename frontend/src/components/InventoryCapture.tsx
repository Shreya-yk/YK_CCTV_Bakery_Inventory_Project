import { useEffect, useState } from "react";
import { Check, Clock, Lock, PenLine, RotateCcw, ScanSearch, ThumbsDown, ThumbsUp, type LucideIcon } from "lucide-react";
import { api, ApiError } from "../api";
import { canReview, useApp } from "../context";
import { fmtTime } from "../format";
import type { Capture, Phase } from "../types";
import { PhotoButtons, type PickedImage } from "./ImageCapture";
import { LocalPreview, StoredImage } from "./ImagePreview";
import { ProductCountTable } from "./ProductCountTable";
import { Badge, Message, Modal, SectionHeader, Spinner, Stepper } from "./ui";

type Step = "idle" | "validating" | "analysing" | "preparing" | "done";
const STEP_LABEL: Record<Step, string> = {
  idle: "", validating: "Validating image", analysing: "Analysing inventory", preparing: "Preparing results", done: "Analysis complete",
};

function AnalysisProgress({ step }: { step: Step }) {
  const order: Step[] = ["validating", "analysing", "preparing", "done"];
  const index = order.indexOf(step);
  return (
    <div className="space-y-2" role="status" aria-live="polite">
      <div className="flex items-center gap-2 text-sm font-medium text-ink-2">
        {step === "done" ? <Check className="size-4 text-ok" /> : <Spinner className="size-4 text-accent" />}
        {STEP_LABEL[step]}
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {order.map((s, i) => (
          <div key={s} className="h-1.5 rounded-full bg-line overflow-hidden">
            {i < index || step === "done" ? <div className="h-full bg-accent" /> :
              i === index ? <div className="h-full w-1/3 bg-accent progress-indeterminate" /> : null}
          </div>
        ))}
      </div>
    </div>
  );
}

function preload(url: string) {
  return new Promise<void>((resolve) => {
    const img = new Image();
    img.onload = img.onerror = () => resolve();
    img.src = url;
  });
}

function CorrectionModal({ capture, onClose, onDone }: { capture: Capture; onClose: () => void; onDone: () => void }) {
  const { products } = useApp();
  const [productId, setProductId] = useState(capture.items[0]?.product_id || products[0]?.product_id || "");
  const current = capture.items.find((i) => i.product_id === productId)?.quantity ?? 0;
  const [qty, setQty] = useState(current);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setQty(current), [productId, current]);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.requestCorrection(capture.id, productId, qty, reason);
      onDone();
    } catch (e) {
      setError((e as ApiError).message);
      setBusy(false);
    }
  };

  return (
    <Modal open onClose={onClose} title="Request Correction" size="sm"
      footer={
        <>
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || !productId || qty === current || reason.trim().length < 3} onClick={submit}>
            {busy && <Spinner />} Submit
          </button>
        </>
      }>
      <div className="space-y-4">
        <div>
          <label className="label" htmlFor="corr-product">Product</label>
          <select id="corr-product" className="field" value={productId} onChange={(e) => setProductId(e.target.value)}>
            {products.map((p) => <option key={p.product_id} value={p.product_id}>{p.name}</option>)}
          </select>
        </div>
        <div className="flex items-end gap-6">
          <div>
            <span className="label">Recorded</span>
            <span className="block h-11 leading-[44px] text-lg font-medium tabular-nums text-muted">{current}</span>
          </div>
          <div>
            <span className="label">Correct quantity</span>
            <Stepper value={qty} onChange={setQty} />
          </div>
        </div>
        <div>
          <label className="label" htmlFor="corr-reason">Reason</label>
          <input id="corr-reason" className="field" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        {error && <Message>{error}</Message>}
      </div>
    </Modal>
  );
}

function Corrections({ capture, onChanged }: { capture: Capture; onChanged: () => void }) {
  const { user } = useApp();
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (capture.corrections.length === 0) return null;
  const decide = async (id: number, approve: boolean) => {
    setBusy(id);
    setError(null);
    try {
      await api.decideCorrection(id, approve);
      onChanged();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="space-y-2">
      {capture.corrections.map((c) => (
        <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-3 py-2 text-sm">
          <div className="min-w-0">
            <span className="font-medium">{c.name}</span>
            <span className="text-muted tabular-nums"> {c.previous_quantity} → {c.requested_quantity}</span>
            <span className="block text-xs text-muted truncate">{c.reason}</span>
          </div>
          <div className="flex items-center gap-1.5">
            {c.status === "pending" && canReview(user, c.requested_by) ? (
              <>
                <button className="icon-btn text-ok" disabled={busy === c.id} onClick={() => decide(c.id, true)} aria-label="Approve"><ThumbsUp className="size-4" /></button>
                <button className="icon-btn text-bad" disabled={busy === c.id} onClick={() => decide(c.id, false)} aria-label="Reject"><ThumbsDown className="size-4" /></button>
              </>
            ) : (
              <Badge tone={c.status === "approved" ? "ok" : c.status === "pending" ? "warn" : "neutral"} icon={c.status === "pending" ? Clock : undefined}>
                {c.status === "pending" ? "Correction pending" : c.status === "approved" ? "Corrected" : "Rejected"}
              </Badge>
            )}
          </div>
        </div>
      ))}
      {error && <Message>{error}</Message>}
    </div>
  );
}

export function InventoryCapture({ phase, step, icon, sessionId, capture, locked, lockedReason, readOnly, onChanged }: {
  phase: Phase;
  step: number;
  icon: LucideIcon;
  sessionId: number;
  capture: Capture | null;
  locked?: boolean;
  lockedReason?: string;
  readOnly?: boolean;
  onChanged: () => void;
}) {
  const { status } = useApp();
  const [picked, setPicked] = useState<(PickedImage & { imageId?: number }) | null>(null);
  const [progress, setProgress] = useState<Step>("idle");
  const [error, setError] = useState<{ message: string; issues?: string[] } | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [retaking, setRetaking] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [correcting, setCorrecting] = useState(false);

  const title = phase === "opening" ? "Opening Inventory" : "Closing Inventory";
  const confirmed = capture?.status === "confirmed";
  const analysed = capture?.status === "analysed" && !retaking;
  const detector = status?.detector;
  const modelReady = detector?.state === "ready";
  const busy = progress !== "idle" && progress !== "done";

  const pickedUrl = picked?.url;
  useEffect(() => () => { if (pickedUrl) URL.revokeObjectURL(pickedUrl); }, [pickedUrl]);

  const pick = (img: PickedImage) => {
    setPicked(img);
    setError(null);
    setWarning(null);
    setProgress("idle");
  };

  const analyse = async () => {
    if (!picked) return;
    setError(null);
    try {
      let imageId = picked.imageId;
      if (!imageId) {
        setProgress("validating");
        const image = await api.uploadInventoryImage(sessionId, phase, picked.source, picked.blob);
        imageId = image.id;
        setWarning(image.warning);
        setPicked({ ...picked, imageId });
      }
      setProgress("analysing");
      const result = await api.analyse(sessionId, phase, imageId);
      setProgress("preparing");
      await preload(`/api/images/${result.image_id}?variant=annotated`);
      setProgress("done");
      setPicked(null);
      setRetaking(false);
      onChanged();
      setTimeout(() => setProgress("idle"), 1200);
    } catch (e) {
      const err = e as ApiError;
      setProgress("idle");
      setError({ message: err.message, issues: err.issues });
    }
  };

  const confirm = async () => {
    if (!capture) return;
    setConfirming(true);
    setError(null);
    try {
      await api.confirm(capture.id);
      onChanged();
    } catch (e) {
      const err = e as ApiError;
      // The business day ended while this result was open: reload into today's audit.
      if (err.code === "not_business_date") return onChanged();
      setError({ message: err.message });
    } finally {
      setConfirming(false);
    }
  };

  const headerRight = confirmed ? (
    <Badge tone="ok" icon={Lock}>Confirmed {fmtTime(capture!.confirmed_at)}</Badge>
  ) : analysed ? (
    <Badge tone="warn" icon={Clock}>Awaiting confirmation</Badge>
  ) : locked ? (
    <Badge tone="neutral" icon={Lock}>Locked</Badge>
  ) : null;

  return (
    <section className="panel">
      <SectionHeader icon={icon} step={step} title={title} right={headerRight} />
      <div className="p-4 sm:p-5">
        {locked && !capture ? (
          <p className="text-sm text-muted flex items-center gap-2"><Lock className="size-4" />{lockedReason}</p>
        ) : capture && (confirmed || analysed) ? (
          <div className="grid gap-5 md:grid-cols-2">
            <StoredImage key={capture.image_id} imageId={capture.image_id} hasAnnotated={capture.image.has_annotated}
              width={capture.image.width} height={capture.image.height} title={title} />
            <div className="space-y-3">
              <ProductCountTable items={capture.items} total={capture.total} showAi={confirmed}
                totalLabel={phase === "opening" ? "Total detected" : "Total remaining"} />
              <p className="text-xs text-muted">
                Captured {fmtTime(capture.image.captured_at)}{capture.image.source === "upload" ? " · Uploaded" : ""}
                {capture.low_conf_count > 0 && <span className="text-warn"> · {capture.low_conf_count} uncertain</span>}
                {capture.flagged && <span className="text-warn"> · Similar to an earlier photo</span>}
              </p>
              {confirmed && <Corrections capture={capture} onChanged={onChanged} />}
              {error && <Message items={error.issues}>{error.message}</Message>}
              {analysed && !readOnly && (
                <div className="flex flex-wrap gap-2 pt-1">
                  <button className="btn-primary btn-lg grow sm:grow-0" onClick={confirm} disabled={confirming}>
                    {confirming ? <Spinner /> : <Check className="size-5" />} Confirm Inventory
                  </button>
                  <button className="btn-secondary btn-lg" onClick={() => { setRetaking(true); setPicked(null); }} disabled={confirming}>
                    <RotateCcw className="size-4" /> Retake
                  </button>
                </div>
              )}
              {confirmed && !readOnly && (
                <button className="btn-ghost -ml-2" onClick={() => setCorrecting(true)}>
                  <PenLine className="size-4" /> Request Correction
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {picked ? (
              <div className="grid gap-5 md:grid-cols-2">
                <LocalPreview url={picked.url} />
                <div className="flex flex-col justify-between gap-4">
                  {busy || progress === "done" ? <AnalysisProgress step={progress} /> : (
                    <div className="flex flex-wrap gap-2">
                      <button className="btn-primary btn-lg grow sm:grow-0" onClick={analyse} disabled={!modelReady}>
                        <ScanSearch className="size-5" /> Analyse Image
                      </button>
                      <button className="btn-secondary btn-lg" onClick={() => setPicked(null)}>
                        <RotateCcw className="size-4" /> Retake
                      </button>
                    </div>
                  )}
                  {!modelReady && !busy && <Message tone="warn">{detector?.state === "loading" ? "Detection model is loading." : "Detection model unavailable."}</Message>}
                  {warning && <Message tone="warn">{warning}</Message>}
                  {error && <Message items={error.issues}>{error.message}</Message>}
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-4 rounded-lg border border-dashed border-line-strong bg-canvas/50 px-4 py-8">
                <PhotoButtons onPick={pick} allowUpload={!!status?.allow_upload} disabled={readOnly} />
                {retaking && capture && (
                  <button className="btn-ghost text-sm" onClick={() => setRetaking(false)}>Back to result</button>
                )}
                {error && <Message items={error.issues}>{error.message}</Message>}
              </div>
            )}
          </div>
        )}
      </div>
      {correcting && capture && (
        <CorrectionModal capture={capture} onClose={() => setCorrecting(false)} onDone={() => { setCorrecting(false); onChanged(); }} />
      )}
    </section>
  );
}
