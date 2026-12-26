import { useEffect, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, CircleHelp, Clock, LoaderCircle, X, XCircle, type LucideIcon } from "lucide-react";
import { cx } from "../format";

export function Modal({ open, onClose, title, children, footer, size = "md" }: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open, onClose]);
  if (!open) return null;
  const width = { sm: "sm:max-w-sm", md: "sm:max-w-md", lg: "sm:max-w-2xl", xl: "sm:max-w-5xl" }[size];
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-ink/40" onClick={onClose} />
      <div className={cx("relative w-full bg-surface shadow-xl flex flex-col max-h-[92dvh] rounded-t-2xl sm:rounded-2xl sm:mx-4", width)}>
        <div className="flex items-center justify-between gap-3 px-5 h-14 border-b border-line shrink-0">
          <h2 className="text-base font-semibold truncate">{title}</h2>
          <button className="icon-btn -mr-2" onClick={onClose} aria-label="Close">
            <X className="size-5" />
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-4 grow">{children}</div>
        {footer && <div className="flex justify-end gap-2 px-5 py-3 border-t border-line shrink-0">{footer}</div>}
      </div>
    </div>
  );
}

type Tone = "ok" | "bad" | "warn" | "neutral" | "accent";
const toneClass: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok",
  bad: "bg-bad-soft text-bad",
  warn: "bg-warn-soft text-warn",
  neutral: "bg-canvas text-muted border border-line",
  accent: "bg-accent-soft text-accent-strong",
};

export function Badge({ tone, icon: Icon, children }: { tone: Tone; icon?: LucideIcon; children: ReactNode }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap", toneClass[tone])}>
      {Icon && <Icon className="size-3.5" aria-hidden />}
      {children}
    </span>
  );
}

const statusMap: Record<string, { tone: Tone; icon: LucideIcon; label?: string }> = {
  Matched: { tone: "ok", icon: CheckCircle2 },
  Shortage: { tone: "bad", icon: AlertTriangle },
  Excess: { tone: "warn", icon: AlertTriangle },
  Incomplete: { tone: "neutral", icon: Clock },
  "Verification Required": { tone: "warn", icon: CircleHelp },
  pending: { tone: "warn", icon: Clock, label: "Pending" },
  approved: { tone: "ok", icon: CheckCircle2, label: "Approved" },
  rejected: { tone: "neutral", icon: XCircle, label: "Rejected" },
  confirmed: { tone: "ok", icon: CheckCircle2, label: "Confirmed" },
  open: { tone: "bad", icon: AlertTriangle, label: "Open" },
  acknowledged: { tone: "warn", icon: Clock, label: "Acknowledged" },
  resolved: { tone: "ok", icon: CheckCircle2, label: "Resolved" },
};

export function StatusBadge({ status }: { status: string }) {
  const s = statusMap[status] || { tone: "neutral" as Tone, icon: Clock };
  return <Badge tone={s.tone} icon={s.icon}>{s.label || status}</Badge>;
}

export function SectionHeader({ icon: Icon, title, step, right }: { icon: LucideIcon; title: string; step?: number; right?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 px-4 sm:px-5 h-14 border-b border-line">
      <div className="flex items-center gap-2.5 min-w-0">
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-strong">
          <Icon className="size-4.5" aria-hidden />
        </span>
        <h2 className="text-[15px] font-semibold truncate">
          {step !== undefined && <span className="text-faint font-medium mr-1.5">{step}</span>}
          {title}
        </h2>
      </div>
      {right && <div className="flex items-center gap-2 shrink-0">{right}</div>}
    </div>
  );
}

export function Message({ tone = "bad", children, items }: { tone?: "bad" | "warn" | "ok"; children: ReactNode; items?: string[] }) {
  const Icon = tone === "ok" ? CheckCircle2 : AlertTriangle;
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={cx("rounded-lg px-3 py-2 text-sm", toneClass[tone])}>
      <div className="flex items-start gap-2">
        <Icon className="size-4 mt-0.5 shrink-0" aria-hidden />
        <div className="min-w-0">
          <div className="font-medium">{children}</div>
          {items && items.length > 0 && (
            <ul className="mt-1 space-y-0.5 text-[13px] opacity-90">
              {items.map((i) => <li key={i}>{i}</li>)}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle className={cx("animate-spin", className || "size-4")} aria-hidden />;
}

export function PageLoading() {
  return (
    <div className="flex items-center justify-center py-24 text-muted">
      <Spinner className="size-6" />
    </div>
  );
}

export function EmptyState({ icon: Icon, title, action }: { icon: LucideIcon; title: string; action?: ReactNode }) {
  return (
    <div className="panel flex flex-col items-center justify-center text-center gap-4 px-6 py-16">
      <span className="flex size-14 items-center justify-center rounded-2xl bg-accent-soft text-accent-strong">
        <Icon className="size-7" aria-hidden />
      </span>
      <p className="text-base font-medium text-ink-2">{title}</p>
      {action}
    </div>
  );
}

export function Stepper({ value, onChange, min = 0, max = 9999 }: { value: number; onChange: (v: number) => void; min?: number; max?: number }) {
  const clamp = (v: number) => Math.max(min, Math.min(max, v));
  return (
    <div className="flex items-center h-11 rounded-lg border border-line-strong overflow-hidden w-40">
      <button type="button" className="h-full w-11 text-lg text-ink-2 hover:bg-canvas disabled:opacity-40" disabled={value <= min}
        onClick={() => onChange(clamp(value - 1))} aria-label="Decrease">−</button>
      <input type="number" inputMode="numeric" className="h-full w-full text-center text-base font-medium tabular-nums focus:outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none"
        value={Number.isFinite(value) ? value : ""} min={min} max={max}
        onChange={(e) => onChange(clamp(parseInt(e.target.value || "0", 10)))} />
      <button type="button" className="h-full w-11 text-lg text-ink-2 hover:bg-canvas disabled:opacity-40" disabled={value >= max}
        onClick={() => onChange(clamp(value + 1))} aria-label="Increase">+</button>
    </div>
  );
}
