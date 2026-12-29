import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import { Link } from "react-router";
import { type Brief, type DayRecord, type Register as RegisterData, api } from "../api";
import { DayDialog } from "../components/DayDialog";
import { Mark, MarkKey } from "../components/Mark";
import { Empty, Problem } from "../components/ui";
import { clock, isoDay, longDay, monthName, percent, statusWord, weekdayInitial } from "../format";
import { DepartmentSelect } from "./People";

const shift = (month: string, by: number) => {
  const [y, m] = month.split("-").map(Number);
  return isoDay(new Date(y, m - 1 + by, 1)).slice(0, 7);
};

export function Register() {
  const today = isoDay(new Date());
  const [month, setMonth] = useState(today.slice(0, 7));
  const [department, setDepartment] = useState("");
  const [open, setOpen] = useState<{ person: Brief; day: string; record: DayRecord } | null>(null);
  const query = useQuery({
    queryKey: ["register", month, department],
    queryFn: () =>
      api<RegisterData>(`/register?month=${month}&department=${encodeURIComponent(department)}`),
    placeholderData: keepPreviousData,
  });
  const data = query.data;

  // The grid is one tab stop; arrow keys move inside it.
  const move = (event: KeyboardEvent<HTMLTableElement>) => {
    const step = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[
      event.key
    ];
    const cell = (event.target as HTMLElement).dataset;
    if (!step || !cell.row) return;
    event.preventDefault();
    const [row, column] = [Number(cell.row) + step[0], Number(cell.column) + step[1]];
    event.currentTarget
      .querySelector<HTMLElement>(`[data-row="${row}"][data-column="${column}"]`)
      ?.focus();
  };

  return (
    <>
      <header className="page-head">
        <h1>{monthName(month)}</h1>
        <div className="toolbar">
          <div className="stepper">
            <button aria-label="Previous month" onClick={() => setMonth(shift(month, -1))}>
              <ChevronLeft size={18} />
            </button>
            <button onClick={() => setMonth(today.slice(0, 7))}>This month</button>
            <button aria-label="Next month" onClick={() => setMonth(shift(month, 1))}>
              <ChevronRight size={18} />
            </button>
          </div>
          <DepartmentSelect value={department} onChange={setDepartment} />
        </div>
      </header>
      <Problem error={query.error} />
      {data && !data.people.length && (
        <Empty title="Nobody was on the register this month">
          <p>Choose another month, or check the start dates on the People page.</p>
        </Empty>
      )}
      {!!data?.people.length && (
        <>
          <div className="register-scroll">
            <table className="register" onKeyDown={move}>
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  {data.days.map((d) => (
                    <th
                      key={d.day}
                      scope="col"
                      className={`${d.workday ? "" : "closed"} ${d.day === today ? "now" : ""}`}
                      title={d.holiday ?? longDay(d.day)}
                    >
                      <span>{weekdayInitial(d.day)}</span>
                      {Number(d.day.slice(8))}
                    </th>
                  ))}
                  <th
                    scope="col"
                    className="total"
                    title="Days they came, out of days they were due"
                  >
                    Rate
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.people.map((person, row) => (
                  <tr key={person.id}>
                    <th scope="row">
                      <Link to={`/people/${person.id}`}>{person.name}</Link>
                    </th>
                    {person.days.map((record, column) => {
                      const { day, workday } = data.days[column];
                      const times = [clock(record.check_in), clock(record.check_out)]
                        .filter(Boolean)
                        .join(" to ");
                      const label = `${longDay(day)}: ${statusWord[record.status]}${times && `, ${times}`}${record.note && `. ${record.note}`}`;
                      return (
                        <td
                          key={day}
                          className={`${workday ? "" : "closed"} ${day === today ? "now" : ""}`}
                        >
                          <button
                            data-row={row}
                            data-column={column}
                            tabIndex={row === 0 && column === 0 ? 0 : -1}
                            title={label}
                            aria-label={`${person.name}, ${label}`}
                            onClick={() => setOpen({ person, day, record })}
                          >
                            <Mark
                              status={record.status}
                              left={!!record.check_out || record.source === "import"}
                            />
                          </button>
                        </td>
                      );
                    })}
                    <td className="total">{percent(person.totals.rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <MarkKey
            statuses={[
              ["present", "Arrived"],
              ["present", "Arrived and left", true],
              ["late", "Late"],
              ["absent", "Absent"],
              ["excused", "Excused"],
              ["waiting", "Not here yet"],
              ["off", "Day off"],
            ]}
          />
        </>
      )}
      {open && <DayDialog {...open} onClose={() => setOpen(null)} />}
    </>
  );
}
