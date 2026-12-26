import { useCallback, useEffect, useState } from "react";
import { BarChart3, ChevronLeft, ChevronRight, ClipboardCheck, Download, Images, Table2 } from "lucide-react";
import { api, ApiError } from "../api";
import { useApp } from "../context";
import { fmtTime } from "../format";
import type { Dashboard, ReconRow } from "../types";
import { ComparisonChart } from "../components/ComparisonChart";
import { CaptureEvidence, EvidenceModal } from "../components/EvidenceModal";
import { ReconciliationTable } from "../components/ReconciliationTable";
import { SummaryCards } from "../components/SummaryCards";
import { Badge, EmptyState, Message, PageLoading, SectionHeader } from "../components/ui";

const shift = (day: string, delta: number) => {
  const d = new Date(`${day}T00:00:00`);
  d.setDate(d.getDate() + delta);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export function DashboardPage() {
  const { status, navigate, businessDate } = useApp();
  const today = status?.today || "";
  const [day, setDay] = useState(businessDate || today);
  useEffect(() => { if (!day && today) setDay(today); }, [day, today]);
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReconRow | null>(null);

  const load = useCallback(async () => {
    if (!day) return;
    setData(null);
    try {
      setData(await api.dashboard(day));
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [day]);
  useEffect(() => { load(); }, [load]);

  const reconciled = !!data?.reconciled_at;

  const toolbar = (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-1">
        <button className="icon-btn" onClick={() => setDay(shift(day, -1))} aria-label="Previous day"><ChevronLeft className="size-5" /></button>
        <input type="date" className="field h-9 w-auto" value={day} max={today} onChange={(e) => e.target.value && setDay(e.target.value)} aria-label="Business date" />
        <button className="icon-btn" onClick={() => setDay(shift(day, 1))} disabled={day >= today} aria-label="Next day"><ChevronRight className="size-5" /></button>
        {data?.session && (reconciled
          ? <Badge tone="ok">Reconciled {fmtTime(data.reconciled_at)}</Badge>
          : <Badge tone="warn">In progress</Badge>)}
      </div>
      <a className={`btn-secondary ${reconciled ? "" : "pointer-events-none opacity-45"}`} href={reconciled ? api.exportUrl(day) : undefined}
        aria-disabled={!reconciled} download>
        <Download className="size-4" /> Download CSV
      </a>
    </div>
  );

  if (error) return <div className="space-y-4">{toolbar}<Message>{error}</Message></div>;
  if (!data) return <div className="space-y-4">{toolbar}<PageLoading /></div>;
  if (!data.session) {
    return (
      <div className="space-y-4">
        {toolbar}
        <EmptyState icon={ClipboardCheck} title="No inventory data for this date"
          action={day === today && <button className="btn-primary" onClick={() => navigate("audit")}>Start Inventory Audit</button>} />
      </div>
    );
  }

  const rows = data.rows || [];
  return (
    <div className="space-y-4 sm:space-y-5">
      {toolbar}
      <SummaryCards totals={data.totals || null} />

      <section className="panel overflow-hidden">
        <SectionHeader icon={Table2} title="Product Reconciliation" />
        <ReconciliationTable rows={rows} onSelect={setSelected} />
      </section>

      <div className="grid gap-4 sm:gap-5 xl:grid-cols-2">
        <section className="panel">
          <SectionHeader icon={Images} title="Inventory Images" />
          <div className="grid gap-4 sm:grid-cols-2 p-4 sm:p-5">
            <CaptureEvidence label="Morning" capture={data.opening} />
            <CaptureEvidence label="Evening" capture={data.closing} />
          </div>
        </section>
        <section className="panel">
          <SectionHeader icon={BarChart3} title="Expected vs Actual Stock" />
          <div className="p-3 sm:p-4">
            <ComparisonChart rows={rows} />
          </div>
        </section>
      </div>

      {selected && (
        <EvidenceModal row={selected} sessionId={data.session.id} opening={data.opening} closing={data.closing}
          adjustments={data.adjustments || []} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}
