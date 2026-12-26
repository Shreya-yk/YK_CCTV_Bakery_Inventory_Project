import { useEffect, useMemo, useRef, useState } from "react";
import type { ReconRow } from "../types";
import { Spinner } from "./ui";

// Validated pair (dataviz palette check: CVD ΔE 19.3, both ≥ 3:1 on white).
const EXPECTED = "#6366f1";
const ACTUAL = "#0d9488";

type PlotlyLib = {
  react: (el: HTMLElement, data: unknown[], layout: unknown, config: unknown) => Promise<unknown>;
  purge: (el: HTMLElement) => void;
  Plots: { resize: (el: HTMLElement) => void };
};

export function ComparisonChart({ rows }: { rows: ReconRow[] }) {
  const el = useRef<HTMLDivElement>(null);
  const [lib, setLib] = useState<PlotlyLib | null>(null);
  const data = useMemo(() => rows.filter((r) => r.expected !== null && r.actual !== null), [rows]);

  useEffect(() => {
    import("plotly.js-basic-dist-min").then((m) => setLib((m.default || m) as unknown as PlotlyLib));
  }, []);

  useEffect(() => {
    if (!lib || !el.current || data.length === 0) return;
    const names = data.map((r) => r.name);
    const max = Math.max(1, ...data.flatMap((r) => [r.expected ?? 0, r.actual ?? 0]));
    const dtick = max <= 10 ? 1 : max <= 50 ? 5 : undefined;
    const hover = "<b>%{x}</b><br>%{fullData.name}: %{y}<extra></extra>";
    lib.react(
      el.current,
      [
        { type: "bar", name: "Expected", x: names, y: data.map((r) => r.expected), marker: { color: EXPECTED, cornerradius: 4 }, hovertemplate: hover },
        { type: "bar", name: "Actual", x: names, y: data.map((r) => r.actual), marker: { color: ACTUAL, cornerradius: 4 }, hovertemplate: hover },
      ],
      {
        barmode: "group",
        bargap: 0.35,
        bargroupgap: 0.06,
        margin: { l: 44, r: 12, t: 8, b: 56 },
        height: 300,
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "Inter, ui-sans-serif, system-ui, sans-serif", size: 12, color: "#334155" },
        legend: { orientation: "h", x: 0, y: 1.12, font: { size: 12 } },
        xaxis: { tickfont: { color: "#64748b" }, linecolor: "#cfd5dc", fixedrange: true, automargin: true },
        yaxis: { gridcolor: "#eef0f2", zeroline: true, zerolinecolor: "#cfd5dc", tickfont: { color: "#64748b" }, rangemode: "tozero", fixedrange: true, tickformat: "d", dtick, title: { text: "Units", font: { size: 12, color: "#64748b" } } },
        hoverlabel: { bgcolor: "#0f1b2d", bordercolor: "#0f1b2d", font: { color: "#ffffff", size: 12 } },
      },
      { displayModeBar: false, responsive: true },
    );
  }, [lib, data]);

  useEffect(() => {
    const node = el.current;
    return () => { if (lib && node) lib.purge(node); };
  }, [lib]);

  if (data.length === 0) {
    return <div className="h-[300px] flex items-center justify-center text-sm text-muted">Available after closing inventory and sales</div>;
  }
  return (
    <div className="relative min-h-[300px]">
      {!lib && <div className="absolute inset-0 flex items-center justify-center text-muted"><Spinner className="size-5" /></div>}
      <div ref={el} role="img" aria-label="Expected stock versus actual stock by product" />
    </div>
  );
}
