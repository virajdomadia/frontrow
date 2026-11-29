import type { Layout } from "@/components/seat-map/core";
import { SEAT } from "@/components/seat-map/core";

type HeatSeat = { seat_id: string; sold: number; heat: number };

/**
 * A5 · Which seats sell first: the screen's own seat plan, each seat shaded by how early it sells
 * across the last month's shows (darker = sooner). Drawn from the layout, read-only, no client JS.
 */
export function SeatHeatmap({ layout, seats, shows }: { layout: Layout; seats: HeatSeat[]; shows: number }) {
  const by = new Map(seats.map((s) => [s.seat_id, s]));
  const top = Math.max(0.0001, ...seats.map((s) => s.heat));
  const half = SEAT / 2;
  const names = new Map<string, string>();
  for (const section of layout.sections) for (const row of section.rows) for (const s of row.seats) names.set(s.id, `${row.label}${s.n}`);
  const hottest = [...seats].sort((a, b) => b.heat - a.heat).slice(0, 8);

  return (
    <div className="grid gap-3">
      <svg
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        role="img"
        aria-label={`Seat heatmap over ${shows} shows. Sells first: ${hottest.map((s) => names.get(s.seat_id)).join(", ") || "no sales yet"}.`}
        className="h-auto max-h-[460px] w-full rounded-card border border-border bg-plum-2 p-2"
      >
        <rect x={layout.stage.x} y={layout.stage.y - 12} width={layout.stage.w} height={24} rx={6} className="fill-ink/15" />
        <text x={layout.stage.x + layout.stage.w / 2} y={layout.stage.y + 5} textAnchor="middle" className="fill-ink-2 text-[13px] font-semibold tracking-[.2em] uppercase">
          {layout.stage.label}
        </text>
        {layout.sections.flatMap((section) =>
          section.rows.flatMap((row) =>
            row.seats.map((s) => {
              const h = by.get(s.id);
              const t = h ? h.heat / top : 0;
              return (
                <rect
                  key={s.id}
                  x={s.x - half}
                  y={s.y - half}
                  width={SEAT}
                  height={SEAT}
                  rx={3}
                  fill="var(--red-dark)"
                  fillOpacity={h ? 0.12 + 0.88 * t : 0.05}
                  className="stroke-ink/15"
                >
                  <title>
                    {`${row.label}${s.n}: ${h ? `sold at ${h.sold} of ${shows} shows, ${t > 0.66 ? "among the first to go" : t > 0.33 ? "mid-way" : "late"}` : "not sold"}`}
                  </title>
                </rect>
              );
            }),
          ),
        )}
      </svg>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-ink-2">
        <span className="flex items-center gap-2">
          Sells later
          <i aria-hidden="true" className="inline-block h-2.5 w-28 rounded-[2px] bg-linear-to-r from-red-dark/10 to-red-dark" />
          Sells first
        </span>
        {hottest.length > 0 && <span>First to go: {hottest.map((s) => names.get(s.seat_id)).join(", ")}</span>}
      </div>
    </div>
  );
}
