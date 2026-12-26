const parse = (iso: string) => new Date(iso);

export const fmtTime = (iso: string | null | undefined) =>
  iso ? parse(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "—";

export const fmtDateTime = (iso: string | null | undefined) =>
  iso
    ? parse(iso).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
    : "—";

export const fmtBusinessDate = (day: string) =>
  new Date(`${day}T00:00:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year: "numeric" });

export const fmtNum = (n: number | null | undefined) => (n === null || n === undefined ? "—" : n.toLocaleString());

export const fmtDiff = (n: number | null | undefined) =>
  n === null || n === undefined ? "—" : n > 0 ? `+${n}` : String(n);

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");
