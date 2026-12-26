import { createContext, useContext } from "react";
import type { Product, SystemStatus, User } from "./types";

export interface AppCtx {
  user: User;
  status: SystemStatus | null;
  products: Product[];
  refreshAlerts: () => void;
  navigate: (page: Page) => void;
  /** Business date of the audit on screen: the server's today, or the chosen date in POC test mode. */
  businessDate: string | null;
  setBusinessDate: (day: string) => void;
}

export type Page = "audit" | "dashboard" | "alerts";

export const AppContext = createContext<AppCtx | null>(null);

export function useApp(): AppCtx {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("AppContext missing");
  return ctx;
}

export const isManager = (u: User) => u.role === "manager" || u.role === "admin";
/** Managers review others' submissions; admins may review any. */
export const canReview = (u: User, submittedBy: number) => isManager(u) && (u.role === "admin" || u.id !== submittedBy);
