import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { type Report, api } from "../api";
import { ArrivalChart, DailyChart, toColumns } from "../components/charts";
import { Empty, Field, Problem } from "../components/ui";
import { addDays, isoDay, percent } from "../format";
import { DepartmentSelect } from "./People";

type SortKey = "name" | "present" | "late" | "absent" | "excused" | "rate" | "hours";
const COLUMNS: [SortKey, string][] = [
  ["name", "Name"],
  ["present", "On time"],
  ["late", "Late"],
  ["absent", "Absent"],
  ["excused", "Excused"],
  ["hours", "Hours"],
  ["rate", "Attendance"],
];

function presets(today: string): [string, string, string][] {
  const monthStart = `${today.slice(0, 7)}-01`;
  const lastMonthEnd = addDays(monthStart, -1);
  return [
    ["Last 30 days", addDays(today, -29), today],
    ["This month", monthStart, today],
    ["Last month", `${lastMonthEnd.slice(0, 7)}-01`, lastMonthEnd],
    ["Last 90 days", addDays(today, -89), today],
  ];
}

export function Reports() {
  const ranges = presets(isoDay(new Date()));
  const [start, setStart] = useState(ranges[0][1]);
  const [end, setEnd] = useState(ranges[0][2]);
  const [department, setDepartment] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; down: boolean }>({ key: "rate", down: false });
  const search = new URLSearchParams({ start, end, department }).toString();
  const query = useQuery({
    queryKey: ["report", search],
    queryFn: () => api<Report>(`/reports?${search}`),
    enabled: !!start && !!end,
    placeholderData: keepPreviousData,
  });
  const report = query.data;

  const people = [...(report?.people ?? [])].sort((a, b) => {
    const [x, y] = [a[sort.key], b[sort.key]];
    // People with nothing to measure go last whichever way it is sorted.
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    const order = typeof x === "string" ? x.localeCompare(y as string) : x - (y as number);
    return (sort.down ? -order : order) || a.name.localeCompare(b.name);
  });
  const recorded = report && report.totals.rate !== null;
  const { columns, weekly } = toColumns(report?.days ?? []);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Reports</h1>
          {recorded && (
            <p className="lede small">
              {percent(report.totals.rate)} attendance. {report.totals.late.toLocaleString("en-GB")}{" "}
              late arrivals and {report.totals.absent.toLocaleString("en-GB")} absences.
            </p>
          )}
        </div>
        <div className="toolbar">
          <a className="button primary" href={`/api/reports/export.xlsx?${search}`} download>
            <FileSpreadsheet size={18} aria-hidden="true" /> Export Excel
          </a>
          <a className="button" href={`/api/reports/export.csv?${search}`} download>
            <FileText size={18} aria-hidden="true" /> Export CSV
          </a>
        </div>
      </header>

      <div className="toolbar filters">
        <div className="segmented" role="group" aria-label="Date range">
          {ranges.map(([label, from, to]) => (
            <button
              key={label}
              aria-pressed={start === from && end === to}
              onClick={() => {
                setStart(from);
                setEnd(to);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <Field label="From">
          <input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="To">
          <input type="date" value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
        </Field>
        <DepartmentSelect value={department} onChange={setDepartment} />
      </div>
      <Problem error={query.error} />

      {report && !recorded && (
        <Empty title="Nothing recorded in these dates">
          <p>Choose a longer range or another department.</p>
        </Empty>
      )}
      {recorded && (
        <>
          <div className="charts">
            <section>
              <h2>{weekly ? "Average day, by week" : "Each day"}</h2>
              <DailyChart days={report.days} />
              <details>
                <summary>Show as a table</summary>
                <table className="list compact">
                  <thead>
                    <tr>
                      {[weekly ? "Week" : "Day", "On time", "Late", "Excused", "Absent"].map(
                        (h) => (
                          <th key={h} scope="col">
                            {h}
                          </th>
                        ),
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {columns.map((c) => (
                      <tr key={c.key}>
                        <td>{c.title}</td>
                        <td className="num">{c.values.present}</td>
                        <td className="num">{c.values.late}</td>
                        <td className="num">{c.values.excused}</td>
                        <td className="num">{c.values.absent}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </section>
            {report.arrivals.length > 0 && (
              <section>
                <h2>When people arrive</h2>
                <ArrivalChart arrivals={report.arrivals} lateAfter={report.late_after} />
              </section>
            )}
          </div>

          <section className="sheet">
            <div className="table-scroll">
              <table className="list sortable">
                <thead>
                  <tr>
                    {COLUMNS.map(([key, label]) => (
                      <th
                        key={key}
                        scope="col"
                        aria-sort={
                          sort.key === key ? (sort.down ? "descending" : "ascending") : undefined
                        }
                      >
                        <button
                          onClick={() =>
                            setSort({ key, down: sort.key === key ? !sort.down : key !== "name" })
                          }
                        >
                          {label}
                          <span aria-hidden="true">
                            {sort.key === key ? (sort.down ? "▾" : "▴") : ""}
                          </span>
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {people.map((p) => (
                    <tr key={p.id}>
                      <td>
                        <Link to={`/people/${p.id}`}>{p.name}</Link>
                      </td>
                      <td className="num">{p.present}</td>
                      <td className="num">{p.late}</td>
                      <td className="num">{p.absent}</td>
                      <td className="num">{p.excused}</td>
                      <td className="num">{p.hours}</td>
                      <td className="rate">
                        <span className="meter" aria-hidden="true">
                          <i style={{ width: `${(p.rate ?? 0) * 100}%` }} />
                        </span>
                        <span className="num">{percent(p.rate)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}
