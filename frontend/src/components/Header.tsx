import { Bell, Box, CalendarDays, Cpu, FlaskConical, Menu, Store } from "lucide-react";
import { fmtBusinessDate } from "../format";
import type { SystemStatus, User } from "../types";

export function Header({ title, user, status, alertCount, businessDate, onBusinessDate, onMenu, onBell }: {
  title: string;
  user: User;
  status: SystemStatus | null;
  alertCount: number;
  businessDate: string | null;
  /** Set only in POC test mode on the audit page. */
  onBusinessDate?: (day: string) => void;
  onMenu: () => void;
  onBell: () => void;
}) {
  const det = status?.detector;
  const modelDown = det && det.state !== "ready";
  const testMode = !!status?.test_mode;
  const day = businessDate || status?.today;
  const datePicker = testMode && onBusinessDate && day ? (
    <input type="date" className="h-8 px-2 rounded-lg border border-line text-xs text-ink-2 bg-surface" value={day}
      onChange={(e) => e.target.value && onBusinessDate(e.target.value)} aria-label="Test business date" />
  ) : null;
  return (
    <header className="sticky top-0 z-20 bg-surface/95 backdrop-blur border-b border-line">
      <div className="flex items-center gap-3 h-16 px-4 sm:px-6">
        <button className="icon-btn -ml-2 lg:hidden" onClick={onMenu} aria-label="Open menu"><Menu className="size-5" /></button>
        <h1 className="text-lg font-semibold tracking-tight truncate">{title}</h1>
        <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
          {modelDown && (
            <span className="hidden sm:inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg bg-warn-soft text-warn text-xs font-medium"
              title={det?.error || undefined}>
              <Cpu className="size-3.5" />{det?.state === "loading" ? "Model loading" : "Model unavailable"}
            </span>
          )}
          {testMode && (
            <span className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg bg-warn-soft text-warn text-xs font-medium"
              title="Isolated test data. Not official inventory records.">
              <FlaskConical className="size-3.5" />Test mode
            </span>
          )}
          {datePicker ? <span className="hidden md:inline-flex">{datePicker}</span> : day && (
            <span className="hidden md:inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg border border-line text-xs text-ink-2">
              <CalendarDays className="size-3.5 text-muted" />{fmtBusinessDate(day)}
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg border border-line text-xs text-ink-2">
            <Store className="size-3.5 text-muted" />{user.store_id}
          </span>
          <span className="hidden sm:inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg border border-line text-xs text-ink-2">
            <Box className="size-3.5 text-muted" />{user.cabinet_id}
          </span>
          <button className="icon-btn relative" onClick={onBell} aria-label={`Alerts${alertCount ? `, ${alertCount} open` : ""}`}>
            <Bell className="size-5" />
            {alertCount > 0 && <span className="absolute top-1.5 right-1.5 size-2.5 rounded-full bg-bad ring-2 ring-surface" />}
          </button>
        </div>
      </div>
      {status && (
        <div className="md:hidden flex items-center gap-3 px-4 pb-2 -mt-1 text-xs text-muted">
          {datePicker || (day && <span className="inline-flex items-center gap-1"><CalendarDays className="size-3.5" />{fmtBusinessDate(day)}</span>)}
          <span className="sm:hidden inline-flex items-center gap-1"><Box className="size-3.5" />{user.cabinet_id}</span>
          {modelDown && <span className="sm:hidden inline-flex items-center gap-1 text-warn"><Cpu className="size-3.5" />Model unavailable</span>}
        </div>
      )}
    </header>
  );
}
