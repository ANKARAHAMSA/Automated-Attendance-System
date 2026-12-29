import { useEffect, useRef, useState } from "react";
import type { Report, Status } from "../api";
import { addDays, longDay, minutesToClock, parseDay, shortDay, statusWord } from "../format";

const STACK: Status[] = ["present", "late", "excused", "absent"];
const HEIGHT = 230;
const PAD = { top: 14, right: 18, bottom: 26, left: 34 };

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Round steps, at most five lines, whole numbers only: these are counts of people. */
function ticks(max: number): number[] {
  const step =
    [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => max / s <= 4) ?? max / 4;
  const top = Math.max(1, Math.ceil(max / step));
  return Array.from({ length: top + 1 }, (_, index) => index * step);
}

function Grid({ values, width, y }: { values: number[]; width: number; y: (v: number) => number }) {
  return (
    <g className="grid">
      {values.map((v) => (
        <g key={v}>
          <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} />
          <text x={PAD.left - 8} y={y(v)} dy="0.32em" textAnchor="end">
            {v.toLocaleString("en-GB")}
          </text>
        </g>
      ))}
    </g>
  );
}

const roundedTop = (x: number, y: number, w: number, h: number) => {
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h}v${r - h}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}v${h - r}z`;
};

interface Column {
  key: string;
  label: string;
  title: string;
  values: Record<string, number>;
}

/** Weeks once there are too many days to tell apart. */
export function toColumns(days: Report["days"]): { columns: Column[]; weekly: boolean } {
  const weekly = days.length > 45;
  if (!weekly) {
    return {
      weekly,
      columns: days.map((d) => ({
        key: d.day,
        label: shortDay(d.day),
        title: longDay(d.day),
        values: { present: d.present, late: d.late, excused: d.excused, absent: d.absent },
      })),
    };
  }
  const weeks = new Map<string, Report["days"]>();
  for (const d of days) {
    const monday = addDays(d.day, -((parseDay(d.day).getDay() + 6) % 7));
    weeks.set(monday, [...(weeks.get(monday) ?? []), d]);
  }
  return {
    weekly,
    columns: [...weeks].map(([monday, group]) => ({
      key: monday,
      label: shortDay(monday),
      title: `Week of ${shortDay(monday)}`,
      values: Object.fromEntries(
        STACK.map((s) => [
          s,
          Math.round((group.reduce((sum, d) => sum + d[s as "present"], 0) / group.length) * 10) /
            10,
        ]),
      ),
    })),
  };
}

export function DailyChart({ days }: { days: Report["days"] }) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);
  const { columns } = toColumns(days);
  const max = Math.max(1, ...columns.map((c) => STACK.reduce((sum, s) => sum + c.values[s], 0)));
  const lines = ticks(max);
  const y = (v: number) =>
    HEIGHT - PAD.bottom - (v / lines[lines.length - 1]) * (HEIGHT - PAD.top - PAD.bottom);
  const band = (width - PAD.left - PAD.right) / columns.length;
  const bar = Math.max(2, Math.min(24, band * 0.7));
  const every = Math.ceil(columns.length / Math.max(2, Math.floor(width / 72)));
  const shown = active === null ? null : columns[active];

  return (
    <div className="chart" ref={ref}>
      <svg width={width} height={HEIGHT} role="img" aria-label="People by status, over time">
        <Grid values={lines} width={width} y={y} />
        {columns.map((column, index) => {
          const x = PAD.left + band * index + (band - bar) / 2;
          let base = 0;
          const parts = STACK.filter((s) => column.values[s] > 0);
          return (
            <g key={column.key} className={active !== null && active !== index ? "dim" : ""}>
              {parts.map((status, place) => {
                const bottom = y(base);
                base += column.values[status];
                const top = y(base);
                const last = place === parts.length - 1;
                // Two pixels of page show between touching parts.
                const h = Math.max(1, bottom - top - (last ? 0 : 2));
                return last ? (
                  <path
                    key={status}
                    className={`part-${status}`}
                    d={roundedTop(x, bottom - h, bar, h)}
                  />
                ) : (
                  <rect
                    key={status}
                    className={`part-${status}`}
                    x={x}
                    y={bottom - h}
                    width={bar}
                    height={h}
                  />
                );
              })}
              {index % every === 0 && (
                <text className="axis" x={x + bar / 2} y={HEIGHT - 8} textAnchor="middle">
                  {column.label}
                </text>
              )}
              <rect
                className="hit"
                x={PAD.left + band * index}
                y={0}
                width={band}
                height={HEIGHT - PAD.bottom}
                onPointerEnter={() => setActive(index)}
                onPointerLeave={() => setActive(null)}
              />
            </g>
          );
        })}
      </svg>
      {shown && active !== null && (
        <Tip x={PAD.left + band * (active + 0.5)} width={width}>
          <strong>{shown.title}</strong>
          {STACK.map((s) => (
            <span key={s}>
              <i className={`part-${s}`} /> {statusWord[s]} <b>{shown.values[s]}</b>
            </span>
          ))}
        </Tip>
      )}
      <div className="key">
        {STACK.map((s) => (
          <span key={s}>
            <i className={`part-${s}`} /> {statusWord[s]}
          </span>
        ))}
      </div>
    </div>
  );
}

function Tip({ x, width, children }: { x: number; width: number; children: React.ReactNode }) {
  const left = Math.min(Math.max(x, 80), width - 80);
  return (
    <div className="tip" style={{ left }} aria-hidden="true">
      {children}
    </div>
  );
}

export function ArrivalChart({
  arrivals,
  lateAfter,
}: {
  arrivals: Report["arrivals"];
  lateAfter: number;
}) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);
  const first = Math.floor(arrivals[0].minute / 60) * 60;
  const last = Math.ceil((arrivals[arrivals.length - 1].minute + 15) / 60) * 60;
  const counts = new Map(arrivals.map((a) => [a.minute, a.count]));
  const slots = Array.from({ length: (last - first) / 15 }, (_, index) => first + index * 15);
  const lines = ticks(Math.max(...arrivals.map((a) => a.count)));
  const y = (v: number) =>
    HEIGHT - PAD.bottom - (v / lines[lines.length - 1]) * (HEIGHT - PAD.top - PAD.bottom);
  const x = (minute: number) =>
    PAD.left + ((minute - first) / (last - first)) * (width - PAD.left - PAD.right);
  const band = x(first + 15) - x(first);
  const bar = Math.max(2, Math.min(24, band - 2));
  const hours = (last - first) / 60;
  const every = Math.ceil(hours / Math.max(2, Math.floor(width / 64)));
  const inRange = lateAfter > first && lateAfter < last;
  const labelLeft = x(lateAfter) > width - 110;

  return (
    <div className="chart" ref={ref}>
      <svg
        width={width}
        height={HEIGHT}
        role="img"
        aria-label="Arrivals in each quarter of an hour"
      >
        <Grid values={lines} width={width} y={y} />
        {slots.map((minute, index) => {
          const n = counts.get(minute) ?? 0;
          return (
            <g key={minute} className={active !== null && active !== index ? "dim" : ""}>
              {n > 0 && (
                <path
                  className="part-present"
                  d={roundedTop(x(minute) + (band - bar) / 2, y(n), bar, y(0) - y(n))}
                />
              )}
              <rect
                className="hit"
                x={x(minute)}
                y={0}
                width={band}
                height={HEIGHT - PAD.bottom}
                onPointerEnter={() => setActive(index)}
                onPointerLeave={() => setActive(null)}
              />
            </g>
          );
        })}
        {Array.from(
          { length: Math.floor(hours / every) + 1 },
          (_, index) => first + index * every * 60,
        ).map((minute) => (
          <text key={minute} className="axis" x={x(minute)} y={HEIGHT - 8} textAnchor="middle">
            {minutesToClock(minute)}
          </text>
        ))}
        {inRange && (
          <g className="limit">
            <line x1={x(lateAfter)} x2={x(lateAfter)} y1={PAD.top} y2={HEIGHT - PAD.bottom} />
            <text
              x={x(lateAfter) + (labelLeft ? -6 : 6)}
              y={PAD.top + 8}
              textAnchor={labelLeft ? "end" : "start"}
            >
              Late after {minutesToClock(lateAfter)}
            </text>
          </g>
        )}
      </svg>
      {active !== null && (
        <Tip x={x(slots[active] + 7.5)} width={width}>
          <strong>
            {minutesToClock(slots[active])} to {minutesToClock(slots[active] + 15)}
          </strong>
          <span>
            Arrivals <b>{counts.get(slots[active]) ?? 0}</b>
          </span>
        </Tip>
      )}
    </div>
  );
}
