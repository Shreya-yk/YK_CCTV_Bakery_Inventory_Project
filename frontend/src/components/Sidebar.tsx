import { Bell, ClipboardCheck, LayoutDashboard, PanelLeftClose, PanelLeftOpen, type LucideIcon } from "lucide-react";
import type { Page } from "../context";
import { cx } from "../format";

const NAV: { page: Page; label: string; icon: LucideIcon }[] = [
  { page: "audit", label: "Inventory Audit", icon: ClipboardCheck },
  { page: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { page: "alerts", label: "Alerts", icon: Bell },
];

export function Sidebar({ page, onNavigate, onLogo, collapsed, onToggle, mobileOpen, onCloseMobile, alertCount }: {
  page: Page;
  onNavigate: (p: Page) => void;
  /** Logo click: clear today's audit for a new test. */
  onLogo: () => void;
  collapsed: boolean;
  onToggle: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  alertCount: number;
}) {
  const narrow = collapsed && !mobileOpen;
  return (
    <>
      {mobileOpen && <div className="fixed inset-0 z-30 bg-ink/30 lg:hidden" onClick={onCloseMobile} />}
      <aside className={cx(
        "fixed inset-y-0 left-0 z-40 flex flex-col bg-surface border-r border-line transition-[width,transform] duration-200",
        "lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
        mobileOpen ? "translate-x-0 w-64" : "-translate-x-full",
        narrow ? "lg:w-[68px]" : "lg:w-60",
      )}>
        <button type="button" onClick={onLogo} title="Clear today's audit"
          className={cx("flex w-full items-center h-16 px-5 border-b border-line text-left hover:bg-canvas transition-colors", narrow && "lg:justify-center lg:px-0")}>
          <div className={cx("flex flex-col gap-1", narrow && "lg:hidden")}>
            <img src="/yatrikart-logo.png" alt="Yatrikart" className="h-[18px] w-auto self-start" />
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-accent-strong">Inventory Tracker</span>
          </div>
          {narrow && <img src="/yatrikart-mark.png" alt="Yatrikart" className="hidden lg:block h-6 w-auto" />}
        </button>
        <nav className="flex-1 p-3 space-y-1" aria-label="Main">
          {NAV.map(({ page: p, label, icon: Icon }) => {
            const active = p === page;
            return (
              <button key={p} onClick={() => onNavigate(p)} title={narrow ? label : undefined}
                aria-current={active ? "page" : undefined}
                className={cx("relative w-full flex items-center gap-3 h-11 rounded-lg px-3 text-sm font-medium transition-colors",
                  narrow && "lg:justify-center lg:px-0",
                  active ? "bg-accent-soft text-accent-strong" : "text-ink-2 hover:bg-canvas")}>
                <Icon className="size-5 shrink-0" />
                <span className={cx(narrow && "lg:hidden")}>{label}</span>
                {p === "alerts" && alertCount > 0 && (
                  <span className={cx("ml-auto min-w-5 h-5 px-1.5 rounded-full bg-bad text-white text-[11px] font-semibold flex items-center justify-center tabular-nums",
                    narrow && "lg:absolute lg:top-1 lg:right-1.5 lg:ml-0")}>
                    {alertCount > 99 ? "99+" : alertCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
        <div className="hidden lg:block p-3 border-t border-line">
          <button onClick={onToggle} className={cx("hidden lg:flex w-full items-center gap-3 h-10 rounded-lg px-3 text-sm text-muted hover:bg-canvas", narrow && "lg:justify-center lg:px-0")}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen className="size-4.5" /> : <><PanelLeftClose className="size-4.5" /><span>Collapse</span></>}
          </button>
        </div>
      </aside>
    </>
  );
}
