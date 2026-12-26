import { AlertTriangle, PackageCheck, PackageMinus, PackagePlus, Receipt, Sun, type LucideIcon } from "lucide-react";
import { cx, fmtNum } from "../format";
import type { Totals } from "../types";

export function SummaryCards({ totals }: { totals: Totals | null }) {
  const t = totals;
  const short = t?.shortage_units ?? null;
  const cards: { label: string; value: number | null; icon: LucideIcon; danger?: boolean }[] = [
    { label: "Opening Stock", value: t?.opening ?? null, icon: Sun },
    { label: "Stock Added", value: t?.added ?? null, icon: PackagePlus },
    { label: "Recorded Sales", value: t?.sold ?? null, icon: Receipt },
    { label: "Approved Wastage", value: t?.wasted ?? null, icon: PackageMinus },
    { label: "Closing Stock", value: t?.closing ?? null, icon: PackageCheck },
    { label: "Unaccounted Stock", value: short, icon: AlertTriangle, danger: short !== null && short > 0 },
  ];
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
      {cards.map(({ label, value, icon: Icon, danger }) => (
        <div key={label} className={cx("panel px-4 py-3.5", danger && "border-bad/30 bg-bad-soft")}>
          <div className="flex items-center justify-between gap-2">
            <span className={cx("text-xs font-medium", danger ? "text-bad" : "text-muted")}>{label}</span>
            <Icon className={cx("size-4", danger ? "text-bad" : "text-faint")} aria-hidden />
          </div>
          {value === null ? (
            <span className="block mt-1.5 text-2xl font-semibold text-faint" aria-label="Pending">—</span>
          ) : (
            <span className={cx("block mt-1.5 text-[28px] leading-9 font-semibold tabular-nums", danger ? "text-bad" : "text-ink")}>{fmtNum(value)}</span>
          )}
        </div>
      ))}
    </div>
  );
}
