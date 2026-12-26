import { ChevronRight } from "lucide-react";
import { cx, fmtDiff, fmtNum } from "../format";
import type { ReconRow } from "../types";
import { StatusBadge } from "./ui";

export function ReconciliationTable({ rows, onSelect }: { rows: ReconRow[]; onSelect: (r: ReconRow) => void }) {
  if (rows.length === 0) return <p className="px-5 py-8 text-center text-sm text-muted">No products recorded</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b border-line bg-canvas/50">
            <th className="th pl-4 sm:pl-5">Product</th>
            <th className="th num">Opening</th>
            <th className="th num">Added</th>
            <th className="th num">Sold</th>
            <th className="th num">Wasted</th>
            <th className="th num">Expected</th>
            <th className="th num">Actual</th>
            <th className="th num">Difference</th>
            <th className="th">Status</th>
            <th className="th pr-4"><span className="sr-only">View</span></th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.product_id} onClick={() => onSelect(r)} tabIndex={0}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(r)}
              className="cursor-pointer hover:bg-canvas/70 focus:bg-canvas/70 focus:outline-none">
              <td className="td pl-4 sm:pl-5 font-medium">{r.name}</td>
              <td className="td num">{fmtNum(r.opening)}</td>
              <td className="td num">{fmtNum(r.added)}</td>
              <td className="td num">{fmtNum(r.sold)}</td>
              <td className="td num">{fmtNum(r.wasted)}</td>
              <td className="td num">{fmtNum(r.expected)}</td>
              <td className="td num">{fmtNum(r.actual)}</td>
              <td className={cx("td num font-semibold",
                r.difference === null || r.difference === 0 ? "text-ink" : r.status === "Shortage" ? "text-bad" : "text-warn")}>
                {fmtDiff(r.difference)}
              </td>
              <td className="td"><StatusBadge status={r.status} /></td>
              <td className="td pr-4 text-faint"><ChevronRight className="size-4" /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
