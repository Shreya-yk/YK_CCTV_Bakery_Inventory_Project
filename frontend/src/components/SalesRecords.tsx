import { useEffect, useRef, useState } from "react";
import { FileSpreadsheet, List, Receipt, Upload } from "lucide-react";
import { api, ApiError } from "../api";
import { fmtTime } from "../format";
import type { SalesSummary, Transaction } from "../types";
import { Badge, Message, Modal, PageLoading, SectionHeader, Spinner } from "./ui";

function TransactionsModal({ sessionId, onClose }: { sessionId: number; onClose: () => void }) {
  const [items, setItems] = useState<Transaction[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.transactions(sessionId).then(setItems).catch((e: ApiError) => setError(e.message));
  }, [sessionId]);
  return (
    <Modal open onClose={onClose} title="Transactions" size="lg">
      {error ? <Message>{error}</Message> : !items ? <PageLoading /> : items.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted">No transactions</p>
      ) : (
        <div className="overflow-x-auto -mx-5">
          <table className="w-full">
            <thead><tr className="border-b border-line">
              <th className="th pl-5">Transaction</th><th className="th">Time</th><th className="th">Product</th><th className="th num pr-5">Qty</th>
            </tr></thead>
            <tbody className="divide-y divide-line">
              {items.map((t) => (
                <tr key={`${t.transaction_id}-${t.product_id}`}>
                  <td className="td pl-5 font-mono text-xs">{t.transaction_id}</td>
                  <td className="td text-muted">{fmtTime(t.sold_at)}</td>
                  <td className="td">{t.name}</td>
                  <td className="td num pr-5 font-medium">{t.quantity}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

export function SalesRecords({ sessionId, sales, readOnly, onChanged }: {
  sessionId: number; sales: SalesSummary; readOnly: boolean; onChanged: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string; issues?: string[] } | null>(null);
  const [showTx, setShowTx] = useState(false);

  const doImport = async () => {
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      await api.importSales(sessionId, file);
      setResult({ ok: true, message: `Imported ${file.name}` });
      setFile(null);
      onChanged();
    } catch (e) {
      const err = e as ApiError;
      setResult({ ok: false, message: err.message, issues: err.issues });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <SectionHeader icon={Receipt} step={4} title="Sales Records"
        right={sales.imported && <Badge tone="accent" icon={FileSpreadsheet}>Billing CSV</Badge>} />
      <div className="p-4 sm:p-5 space-y-4">
        {!readOnly && (
          <div className="flex flex-col sm:flex-row sm:items-center gap-2.5">
            <button className="btn-secondary" onClick={() => input.current?.click()} disabled={busy}>
              <Upload className="size-4" /> Upload CSV
            </button>
            <input ref={input} type="file" accept=".csv,text/csv" hidden
              onChange={(e) => { setFile(e.target.files?.[0] || null); setResult(null); e.target.value = ""; }} />
            {file && (
              <>
                <span className="flex items-center gap-2 min-w-0 text-sm text-ink-2">
                  <FileSpreadsheet className="size-4 shrink-0 text-muted" />
                  <span className="truncate">{file.name}</span>
                </span>
                <button className="btn-primary sm:ml-auto" onClick={doImport} disabled={busy}>
                  {busy ? <><Spinner /> Validating</> : "Import"}
                </button>
              </>
            )}
          </div>
        )}
        {result && <Message tone={result.ok ? "ok" : "bad"} items={result.issues}>{result.message}</Message>}

        {sales.imported ? (
          <div className="grid gap-4 sm:grid-cols-[180px_1fr]">
            <div className="rounded-lg bg-canvas/60 border border-line px-4 py-3">
              <span className="text-xs font-medium text-muted">Total recorded sales</span>
              <span className="block text-3xl font-semibold tabular-nums mt-1">{sales.total_quantity}</span>
              <span className="text-xs text-muted">{sales.transactions} transactions</span>
            </div>
            <div className="min-w-0">
              {sales.by_product.length === 0 ? (
                <p className="text-sm text-muted py-3">No sales lines</p>
              ) : (
                <ul className="divide-y divide-line max-h-44 overflow-y-auto">
                  {sales.by_product.map((p) => (
                    <li key={p.product_id} className="flex justify-between py-2 text-sm">
                      <span>{p.name}</span>
                      <span className="tabular-nums font-medium">{p.quantity}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2 mt-2">
                <span className="text-xs text-muted truncate">
                  {sales.imports.map((i) => i.filename).join(", ")} · {fmtTime(sales.imports[sales.imports.length - 1].imported_at)}
                </span>
                <button className="btn-ghost h-8 px-2 -mr-2 text-accent-strong" onClick={() => setShowTx(true)}>
                  <List className="size-4" /> View Transactions
                </button>
              </div>
            </div>
          </div>
        ) : (
          !file && !result && <p className="text-sm text-muted">No sales imported</p>
        )}
      </div>
      {showTx && <TransactionsModal sessionId={sessionId} onClose={() => setShowTx(false)} />}
    </section>
  );
}
