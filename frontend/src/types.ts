export type Role = "vendor" | "manager" | "admin";

export interface User {
  id: number;
  username: string;
  display_name: string;
  role: Role;
  store_id: string;
  cabinet_id: string;
}

export interface DetectorStatus {
  state: "not_loaded" | "loading" | "ready" | "unavailable";
  error: string | null;
  model: string | null;
  products: number;
}

export interface SystemStatus {
  /** Business date from the server, in the store timezone. */
  today: string;
  timezone: string;
  server_time: string;
  /** Isolated POC test environment (server setting). */
  test_mode: boolean;
  /** Logo click may clear today's audit (model testing). */
  allow_reset: boolean;
  detector: DetectorStatus;
  allow_upload: boolean;
  low_confidence: number;
}

export interface Product {
  product_id: string;
  name: string;
}

export interface Session {
  id: number;
  store_id: string;
  cabinet_id: string;
  business_date: string;
  status: "open" | "reconciled";
  created_at: string;
  reconciled_at: string | null;
}

export type Phase = "opening" | "closing";
export type StageState = "complete" | "active" | "waiting";

export interface CaptureItem {
  product_id: string;
  name: string;
  ai_quantity: number;
  quantity: number;
  low_conf_count: number;
  avg_confidence?: number | null;
  min_confidence?: number | null;
}

export interface Correction {
  id: number;
  product_id: string;
  name: string;
  ai_quantity: number;
  previous_quantity: number;
  requested_quantity: number;
  reason: string;
  status: "pending" | "approved" | "rejected";
  requested_by: number;
  requested_by_name: string;
  requested_at: string;
}

export interface Capture {
  id: number;
  phase: Phase;
  status: "analysed" | "confirmed";
  image_id: number;
  image: { id: number; source: string; width: number; height: number; captured_at: string; has_annotated: boolean };
  analysed_at: string;
  confirmed_at: string | null;
  ai_total: number;
  total: number;
  low_conf_count: number;
  flagged: string | null;
  items: CaptureItem[];
  corrections: Correction[];
}

export interface Adjustment {
  id: number;
  type: "add" | "wastage";
  product_id: string;
  name: string;
  quantity: number;
  reason: string | null;
  evidence_image_id: number;
  status: "pending" | "approved" | "rejected";
  created_by: number;
  created_by_name: string;
  created_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
}

export interface SalesSummary {
  imported: boolean;
  imports: { id: number; filename: string; row_count: number; total_quantity: number; source: string; imported_at: string; imported_by_name: string }[];
  total_quantity: number | null;
  transactions: number;
  by_product: { product_id: string; name: string; quantity: number; transactions: number }[];
}

export interface Transaction {
  transaction_id: string;
  product_id: string;
  name: string;
  quantity: number;
  sold_at: string;
  filename?: string;
  source?: string;
}

export type RowStatus = "Matched" | "Shortage" | "Excess" | "Incomplete" | "Verification Required";

export interface ReconRow {
  product_id: string;
  name: string;
  opening: number | null;
  added: number;
  sold: number | null;
  wasted: number;
  expected: number | null;
  actual: number | null;
  difference: number | null;
  status: RowStatus;
}

export interface Totals {
  opening: number | null;
  added: number | null;
  sold: number | null;
  wasted: number | null;
  expected: number | null;
  closing: number | null;
  shortage_units: number | null;
  excess_units: number | null;
}

export interface Reconciliation {
  id: number;
  created_at: string;
  totals: Totals;
  rows: ReconRow[];
  status_counts: Partial<Record<RowStatus, number>>;
}

export interface Issue {
  category: string;
  message: string;
}

export interface SessionState {
  session: Session;
  stages: Record<"opening" | "operations" | "closing" | "reconciliation", StageState>;
  opening: Capture | null;
  closing: Capture | null;
  adjustments: Adjustment[];
  sales: SalesSummary;
  readiness: { ready: boolean; issues: Issue[] };
  reconciliation: Reconciliation | null;
}

export interface Dashboard {
  session: Session | null;
  rows?: ReconRow[];
  totals?: Totals;
  reconciled_at?: string | null;
  opening?: Capture | null;
  closing?: Capture | null;
  adjustments?: Adjustment[];
}

export type AlertStatus = "open" | "acknowledged" | "resolved";

export interface Alert {
  id: number;
  store_id: string;
  cabinet_id: string;
  session_id: number | null;
  business_date: string;
  category: string;
  category_label: string;
  product_id: string | null;
  product_name: string | null;
  quantity: number | null;
  message: string;
  refs: Record<string, number>;
  status: AlertStatus;
  created_at: string;
  updated_at: string;
}

export interface AlertDetail extends Alert {
  history: { action: string; note: string | null; created_at: string; user_name: string | null }[];
  evidence: {
    opening?: Capture | null;
    closing?: Capture | null;
    adjustments?: Adjustment[];
    transactions?: Transaction[];
    reconciliation_row?: ReconRow | null;
    image_ids: number[];
  };
}

export interface DetectionBox {
  product_id: string;
  confidence: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}
