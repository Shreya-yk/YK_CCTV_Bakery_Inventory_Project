import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "./api";
import { AppContext, type Page } from "./context";
import type { Product, SystemStatus, User } from "./types";
import { Header } from "./components/Header";
import { Sidebar } from "./components/Sidebar";
import { Message, Modal, PageLoading, Spinner } from "./components/ui";
import { fmtBusinessDate } from "./format";
import { RotateCcw } from "lucide-react";
import { AlertsPage } from "./pages/AlertsPage";
import { AuditPage } from "./pages/AuditPage";
import { DashboardPage } from "./pages/DashboardPage";

const TITLES: Record<Page, string> = { audit: "Inventory Audit", dashboard: "Dashboard", alerts: "Alerts" };
const pageFromHash = (): Page => {
  const h = window.location.hash.replace(/^#\/?/, "");
  return h === "dashboard" || h === "alerts" ? h : "audit";
};

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [userError, setUserError] = useState<string | null>(null);
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [page, setPage] = useState<Page>(pageFromHash);
  const [alertCount, setAlertCount] = useState(0);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("sidebar-collapsed") === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [testDate, setTestDate] = useState<string | null>(null);
  const [newAuditOpen, setNewAuditOpen] = useState(false);
  const [newAuditBusy, setNewAuditBusy] = useState(false);
  const [newAuditError, setNewAuditError] = useState<string | null>(null);
  const [auditKey, setAuditKey] = useState(0);

  useEffect(() => {
    api.me().then(setUser).catch((e: Error) => setUserError(e.message));
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshAlerts = useCallback(() => {
    api.alerts("active").then((r) => setAlertCount(r.open_count)).catch(() => undefined);
  }, []);

  // System status (incl. detection model state) and products; poll while the model is loading.
  useEffect(() => {
    if (!user) return;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const s = await api.status();
        setStatus(s);
        setStatusError(null);
        if (s.detector.state === "ready") setProducts(await api.products());
        timer = window.setTimeout(poll, s.detector.state === "loading" || s.detector.state === "not_loaded" ? 3000 : 60000);
      } catch (e) {
        setStatusError((e as Error).message);
        timer = window.setTimeout(poll, 10000);
      }
    };
    poll();
    refreshAlerts();
    const alertTimer = window.setInterval(refreshAlerts, 60000);
    return () => { window.clearTimeout(timer); window.clearInterval(alertTimer); };
  }, [user, refreshAlerts]);

  const navigate = useCallback((p: Page) => {
    window.location.hash = `/${p}`;
    setPage(p);
    setMobileOpen(false);
    window.scrollTo({ top: 0 });
  }, []);

  const toggle = () => setCollapsed((c) => { localStorage.setItem("sidebar-collapsed", c ? "0" : "1"); return !c; });

  // Production always follows the server's business date; only POC test mode lets the date be chosen.
  const businessDate = status ? (status.test_mode ? testDate || status.today : status.today) : null;

  const ctx = useMemo(() => (user ? { user, status, products, refreshAlerts, navigate, businessDate, setBusinessDate: setTestDate } : null),
    [user, status, products, refreshAlerts, navigate, businessDate]);

  // Logo click: confirm, then clear today's audit so new photos can be tested.
  const openNewAudit = () => {
    setMobileOpen(false);
    if (!status?.allow_reset) return navigate("audit");
    setNewAuditError(null);
    setNewAuditOpen(true);
  };
  const startNewAudit = async () => {
    setNewAuditBusy(true);
    setNewAuditError(null);
    try {
      await api.resetAudit(status?.test_mode ? businessDate : null);
      setNewAuditOpen(false);
      setAuditKey((k) => k + 1);
      navigate("audit");
      refreshAlerts();
    } catch (e) {
      setNewAuditError((e as ApiError).message);
    } finally {
      setNewAuditBusy(false);
    }
  };

  if (!user || !ctx) {
    return userError
      ? <div className="max-w-md mx-auto p-6"><Message>{userError}</Message></div>
      : <PageLoading />;
  }

  return (
    <AppContext.Provider value={ctx}>
      <div className="flex min-h-dvh">
        <Sidebar page={page} onNavigate={navigate} onLogo={openNewAudit} collapsed={collapsed} onToggle={toggle} mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpen(false)} alertCount={alertCount} />
        <div className="flex-1 min-w-0 flex flex-col">
          <Header title={TITLES[page]} user={user} status={status} alertCount={alertCount}
            businessDate={businessDate} onBusinessDate={page === "audit" ? setTestDate : undefined}
            onMenu={() => setMobileOpen(true)} onBell={() => navigate("alerts")} />
          <main className="flex-1 w-full max-w-6xl mx-auto px-3 sm:px-6 py-4 sm:py-6 pb-[max(1.5rem,env(safe-area-inset-bottom))]">
            {statusError && <div className="mb-4"><Message>{statusError}</Message></div>}
            {page === "audit" && <AuditPage key={auditKey} />}
            {page === "dashboard" && <DashboardPage />}
            {page === "alerts" && <AlertsPage />}
          </main>
        </div>
      </div>
      <Modal open={newAuditOpen} onClose={() => setNewAuditOpen(false)} title="Clear Today's Audit" size="sm"
        footer={
          <>
            <button className="btn-ghost" onClick={() => setNewAuditOpen(false)}>Cancel</button>
            <button className="btn-primary" onClick={startNewAudit} disabled={newAuditBusy}>
              {newAuditBusy ? <Spinner /> : <RotateCcw className="size-4" />} Clear and Start Again
            </button>
          </>
        }>
        <div className="space-y-3">
          <p className="text-sm text-ink-2">
            Deletes {businessDate ? `${fmtBusinessDate(businessDate)}'s` : "today's"} photos, counts and sales so you can test new data. Other days are not affected.
          </p>
          {newAuditError && <Message>{newAuditError}</Message>}
        </div>
      </Modal>
    </AppContext.Provider>
  );
}
