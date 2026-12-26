import type {
  AlertDetail, Alert, Capture, Dashboard, DetectionBox, Phase, Product, Reconciliation, SalesSummary,
  SessionState, SystemStatus, Transaction, User,
} from "./types";

export class ApiError extends Error {
  status: number;
  issues: string[];
  code?: string;
  constructor(status: number, message: string, issues: string[] = [], code?: string) {
    super(message);
    this.status = status;
    this.issues = issues;
    this.code = code;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(0, "Server unreachable.");
  }
  if (res.ok) {
    const type = res.headers.get("content-type") || "";
    return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
  }
  let body: { message?: string; issues?: (string | { message: string })[]; code?: string } = {};
  try {
    body = await res.json();
  } catch {
    /* non-JSON error */
  }
  const issues = (body.issues || []).map((i) => (typeof i === "string" ? i : i.message));
  throw new ApiError(res.status, body.message || `Request failed (${res.status}).`, issues, body.code);
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

const form = (fields: Record<string, string | Blob>, filename?: string): RequestInit => {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) {
    if (v instanceof Blob) fd.append(k, v, (v as File).name || filename || "image.jpg");
    else fd.append(k, v);
  }
  return { method: "POST", body: fd };
};

export type ImageSource = "camera" | "upload";

export const api = {
  me: () => request<User>("/auth/me"),
  status: () => request<SystemStatus>("/status"),
  products: () => request<Product[]>("/products"),

  /** Today's audit; `date` is honoured only by a server running in POC test mode. */
  today: (date?: string | null) =>
    request<{ business_date: string; state: SessionState | null }>(`/session/today${date ? `?date=${date}` : ""}`),
  startToday: (date?: string | null) =>
    request<{ business_date: string; state: SessionState }>(`/session/today${date ? `?date=${date}` : ""}`, { method: "POST" }),

  /** Model testing: clear the day's audit (photos, counts, sales) so it starts empty again. */
  resetAudit: (date?: string | null) =>
    request<{ business_date: string; state: SessionState }>(`/session/reset${date ? `?date=${date}` : ""}`, { method: "POST" }),

  uploadInventoryImage: (sessionId: number, phase: Phase, source: ImageSource, image: Blob) =>
    request<{ id: number; warning: string | null; reused: boolean }>(`/sessions/${sessionId}/images`, form({ phase, source, image })),
  analyse: (sessionId: number, phase: Phase, imageId: number) =>
    request<Capture>(`/sessions/${sessionId}/captures`, json("POST", { phase, image_id: imageId })),
  confirm: (captureId: number) => request<Capture>(`/captures/${captureId}/confirm`, { method: "POST" }),
  detections: (captureId: number, productId?: string) =>
    request<DetectionBox[]>(`/captures/${captureId}/detections${productId ? `?product_id=${encodeURIComponent(productId)}` : ""}`),

  requestCorrection: (captureId: number, productId: string, quantity: number, reason: string) =>
    request(`/captures/${captureId}/corrections`, json("POST", { product_id: productId, quantity, reason })),
  decideCorrection: (id: number, approve: boolean, note?: string) =>
    request(`/corrections/${id}/decision`, json("POST", { approve, note })),

  createAdjustment: (sessionId: number, fields: { type: "add" | "wastage"; product_id: string; quantity: number; reason: string; source: ImageSource; evidence: Blob }) =>
    request(`/sessions/${sessionId}/adjustments`, form({ ...fields, quantity: String(fields.quantity) })),
  decideAdjustment: (id: number, approve: boolean, note?: string) =>
    request(`/adjustments/${id}/decision`, json("POST", { approve, note })),

  importSales: (sessionId: number, file: File) => request<SalesSummary>(`/sessions/${sessionId}/sales`, form({ file })),
  transactions: (sessionId: number) => request<Transaction[]>(`/sessions/${sessionId}/sales/transactions`),

  reconcile: (sessionId: number) => request<Reconciliation>(`/sessions/${sessionId}/reconcile`, { method: "POST" }),

  dashboard: (date: string) => request<Dashboard>(`/dashboard?date=${date}`),
  exportUrl: (date: string) => `/api/dashboard/export.csv?date=${date}`,

  alerts: (status: "active" | "resolved" | "all") => request<{ alerts: Alert[]; open_count: number }>(`/alerts?status=${status}`),
  alert: (id: number) => request<AlertDetail>(`/alerts/${id}`),
  acknowledgeAlert: (id: number, note?: string) => request(`/alerts/${id}/acknowledge`, json("POST", { note })),
  resolveAlert: (id: number, note: string) => request(`/alerts/${id}/resolve`, json("POST", { note })),
};

export const imageUrl = (id: number, variant: "original" | "annotated" = "original") =>
  `/api/images/${id}?variant=${variant}`;
