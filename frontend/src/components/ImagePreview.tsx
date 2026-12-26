import { useEffect, useState } from "react";
import { ImageOff, Maximize2 } from "lucide-react";
import { api, imageUrl } from "../api";
import { cx } from "../format";
import type { DetectionBox } from "../types";
import { Modal, Spinner } from "./ui";

type Variant = "original" | "annotated";

function VariantToggle({ value, onChange }: { value: Variant; onChange: (v: Variant) => void }) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-canvas p-0.5 text-xs font-medium" role="tablist">
      {(["original", "annotated"] as Variant[]).map((v) => (
        <button key={v} role="tab" aria-selected={value === v} onClick={() => onChange(v)}
          className={cx("px-2.5 h-7 rounded-md capitalize transition-colors", value === v ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}>
          {v}
        </button>
      ))}
    </div>
  );
}

/** Image with optional detection overlay; keeps the original aspect ratio. */
function FramedImage({ src, width, height, boxes, className }: {
  src: string; width?: number; height?: number; boxes?: DetectionBox[]; className?: string;
}) {
  // Track load state per src: a cached image can fire onLoad before any effect runs.
  const [loaded, setLoaded] = useState<{ src: string; ok: boolean } | null>(null);
  const state = loaded?.src === src ? (loaded.ok ? "ok" : "error") : "loading";
  const setState = (s: "ok" | "error") => setLoaded({ src, ok: s === "ok" });
  return (
    <div className={cx("relative mx-auto bg-canvas flex items-center justify-center overflow-hidden", className)}
      style={width && height ? { aspectRatio: `${width} / ${height}` } : undefined}>
      <img src={src} alt="" onLoad={() => setState("ok")} onError={() => setState("error")}
        className={cx("w-full h-full object-contain", state !== "ok" && "opacity-0")} />
      {boxes && width && height && state === "ok" && (
        <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMid meet">
          {boxes.map((b, i) => (
            <rect key={i} x={b.x1} y={b.y1} width={b.x2 - b.x1} height={b.y2 - b.y1} fill="none"
              stroke="#0d9488" strokeWidth={Math.max(3, width / 300)} rx={4} />
          ))}
        </svg>
      )}
      {state === "loading" && <Spinner className="absolute size-5 text-muted" />}
      {state === "error" && <ImageOff className="absolute size-6 text-faint" />}
    </div>
  );
}

/** Expandable viewer for an inventory image. */
export function ImageViewer({ open, onClose, imageId, title, hasAnnotated, width, height, boxes }: {
  open: boolean; onClose: () => void; imageId: number; title: string; hasAnnotated?: boolean;
  width?: number; height?: number; boxes?: DetectionBox[];
}) {
  const [variant, setVariant] = useState<Variant>(hasAnnotated ? "annotated" : "original");
  return (
    <Modal open={open} onClose={onClose} size="xl"
      title={<span className="flex items-center gap-3">{title}{hasAnnotated && <VariantToggle value={variant} onChange={setVariant} />}</span>}>
      <FramedImage src={imageUrl(imageId, variant)} width={width} height={height}
        boxes={variant === "original" ? boxes : undefined} className="rounded-lg max-h-[75dvh] mx-auto" />
    </Modal>
  );
}

/** Preview of a server-stored image with original/annotated toggle and expand action. */
export function StoredImage({ imageId, hasAnnotated, width, height, title, captureId, productId, defaultVariant }: {
  imageId: number; hasAnnotated?: boolean; width?: number; height?: number; title: string;
  captureId?: number; productId?: string; defaultVariant?: Variant;
}) {
  const [variant, setVariant] = useState<Variant>(defaultVariant || (hasAnnotated ? "annotated" : "original"));
  const [expanded, setExpanded] = useState(false);
  const [boxes, setBoxes] = useState<DetectionBox[] | undefined>();

  useEffect(() => {
    if (captureId && productId) api.detections(captureId, productId).then(setBoxes).catch(() => setBoxes(undefined));
    else setBoxes(undefined);
  }, [captureId, productId]);

  const showBoxes = productId && variant === "original" ? boxes : undefined;
  return (
    <div className="space-y-2">
      <div className="relative group rounded-lg overflow-hidden border border-line">
        <FramedImage src={imageUrl(imageId, variant)} width={width} height={height} boxes={showBoxes} className="max-h-80" />
        <button className="absolute top-2 right-2 icon-btn bg-surface/90 shadow-sm" onClick={() => setExpanded(true)} aria-label="Expand image">
          <Maximize2 className="size-4" />
        </button>
      </div>
      {hasAnnotated && <VariantToggle value={variant} onChange={setVariant} />}
      {expanded && (
        <ImageViewer open onClose={() => setExpanded(false)} imageId={imageId} title={title} hasAnnotated={hasAnnotated}
          width={width} height={height} boxes={boxes} />
      )}
    </div>
  );
}

/** Local preview before upload. */
export function LocalPreview({ url }: { url: string }) {
  return (
    <div className="rounded-lg overflow-hidden border border-line bg-canvas flex items-center justify-center">
      <img src={url} alt="" className="w-full max-h-80 object-contain" />
    </div>
  );
}
