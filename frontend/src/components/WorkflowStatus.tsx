import { Check, ClipboardList, Moon, Scale, Sun, type LucideIcon } from "lucide-react";
import { cx } from "../format";
import type { SessionState, StageState } from "../types";

const STAGES: { key: keyof SessionState["stages"]; label: string; icon: LucideIcon }[] = [
  { key: "opening", label: "Opening Inventory", icon: Sun },
  { key: "operations", label: "Daily Operations", icon: ClipboardList },
  { key: "closing", label: "Closing Inventory", icon: Moon },
  { key: "reconciliation", label: "Reconciliation", icon: Scale },
];

export function WorkflowStatus({ stages }: { stages: SessionState["stages"] }) {
  return (
    <ol className="panel grid grid-cols-4 px-2 sm:px-4 py-3" aria-label="Daily workflow">
      {STAGES.map(({ key, label, icon: Icon }, i) => {
        const state: StageState = stages[key];
        return (
          <li key={key} className="relative flex flex-col sm:flex-row items-center gap-1.5 sm:gap-2.5 px-1 min-w-0" aria-current={state === "active" ? "step" : undefined}>
            {i > 0 && (
              <span className={cx("hidden sm:block absolute left-0 top-1/2 -translate-x-1/2 w-3 h-px", state === "waiting" ? "bg-line" : "bg-accent/40")} aria-hidden />
            )}
            <span className={cx("flex size-9 shrink-0 items-center justify-center rounded-full border transition-colors",
              state === "complete" && "bg-ok border-ok text-white",
              state === "active" && "bg-accent-soft border-accent text-accent-strong",
              state === "waiting" && "bg-surface border-line text-faint")}>
              {state === "complete" ? <Check className="size-4.5" strokeWidth={2.5} /> : <Icon className="size-4.5" />}
            </span>
            <span className={cx("text-[11px] sm:text-sm leading-tight text-center sm:text-left truncate max-w-full",
              state === "waiting" ? "text-muted" : "text-ink font-medium")}>
              {label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
