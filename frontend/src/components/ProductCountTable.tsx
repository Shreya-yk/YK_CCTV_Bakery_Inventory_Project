import { CircleHelp } from "lucide-react";
import type { CaptureItem } from "../types";

export function ProductCountTable({ items, total, totalLabel, showAi }: {
  items: CaptureItem[];
  total: number;
  totalLabel: string;
  showAi?: boolean;
}) {
  const corrected = showAi && items.some((i) => i.ai_quantity !== i.quantity);
  return (
    <div className="rounded-lg border border-line overflow-hidden">
      <div className="flex items-end justify-between px-4 py-3 bg-canvas/60 border-b border-line">
        <span className="text-xs font-medium text-muted">{totalLabel}</span>
        <span className="text-3xl font-semibold tabular-nums leading-none">{total}</span>
      </div>
      {items.length === 0 ? (
        <p className="px-4 py-6 text-sm text-center text-muted">No products detected</p>
      ) : (
        <div className="max-h-72 overflow-y-auto">
          <table className="w-full">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-line">
                <th className="th">Product</th>
                {corrected && <th className="th num">AI count</th>}
                <th className="th num">Quantity</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {items.map((i) => (
                <tr key={i.product_id}>
                  <td className="td">
                    <span className="inline-flex items-center gap-1.5">
                      {i.name}
                      {i.low_conf_count > 0 && (
                        <CircleHelp className="size-3.5 text-warn" aria-label={`${i.low_conf_count} uncertain`} />
                      )}
                    </span>
                  </td>
                  {corrected && <td className="td num text-muted">{i.ai_quantity}</td>}
                  <td className="td num font-medium">{i.quantity}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
