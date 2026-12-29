import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { type RollEntry, type Status, type Today, api } from "../api";
import { DayDialog } from "../components/DayDialog";
import { Mark } from "../components/Mark";
import { Empty, Face, Problem } from "../components/ui";
import { clock, count, longDay, statusWord } from "../format";

const PARTS: Status[] = ["present", "late", "waiting", "absent", "excused"];
const FILTERS: [string, Status[] | null][] = [
  ["Everyone", null],
  ["Not here", ["waiting", "absent"]],
  ["Late", ["late"]],
];

function summary(today: Today): string {
  const of = (status: Status) => today.people.filter((p) => p.status === status).length;
  const here = of("present") + of("late");
  if (!today.workday) {
    const why = today.holiday ? `Closed for ${today.holiday}.` : "Nobody is expected today.";
    return here ? `${why} ${count(here, "person", "people")} came in anyway.` : why;
  }
  const total = today.people.length - of("excused");
  const rest = [
    of("late") && `${of("late")} came late`,
    of("waiting") && `${of("waiting")} not here yet`,
    of("absent") && `${of("absent")} absent`,
    of("excused") && `${of("excused")} excused`,
  ].filter(Boolean);
  const first = here === total && total > 0 ? "Everyone is in." : `${here} of ${total} are in.`;
  return rest.length ? `${first} ${rest.join(", ")}.` : first;
}

export function TodayPage() {
  const query = useQuery({
    queryKey: ["today"],
    queryFn: () => api<Today>("/today"),
    refetchInterval: 10_000,
  });
  const [filter, setFilter] = useState(0);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<RollEntry | null>(null);
  const today = query.data;
  if (!today) return <Problem error={query.error} />;

  if (!today.people.length) {
    return (
      <>
        <h1>{longDay(today.day)}</h1>
        <Empty title="The register is empty">
          <p>Add the people you want to keep attendance for, then enrol their faces.</p>
          <Link className="button primary" to="/people">
            Add people
          </Link>
        </Empty>
      </>
    );
  }

  const wanted = FILTERS[filter][1];
  const words = search.trim().toLowerCase();
  const shown = today.people.filter(
    (p) =>
      (!wanted || wanted.includes(p.status)) &&
      (!words || `${p.name} ${p.code}`.toLowerCase().includes(words)),
  );
  const departments = [...new Set(shown.map((p) => p.department))].sort();
  const movements = today.people
    .flatMap((p) => [
      { person: p, at: p.check_in, verb: p.status === "late" ? "arrived late" : "arrived" },
      { person: p, at: p.check_out, verb: "left" },
    ])
    .filter((m): m is typeof m & { at: string } => !!m.at)
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 12);

  return (
    <>
      <h1>{longDay(today.day)}</h1>
      <p className="lede">{summary(today)}</p>
      {today.workday && <DayBar people={today.people} />}

      <div className="today">
        <section aria-label="Roll">
          <div className="toolbar">
            <div className="segmented" role="group" aria-label="Show">
              {FILTERS.map(([label], index) => (
                <button
                  key={label}
                  aria-pressed={filter === index}
                  onClick={() => setFilter(index)}
                >
                  {label}
                </button>
              ))}
            </div>
            <label className="search">
              <Search size={17} aria-hidden="true" />
              <input
                type="search"
                placeholder="Find someone"
                aria-label="Find someone"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
          </div>
          {!shown.length && (
            <Empty title="Nobody here matches">
              <p>Try another name, or choose Everyone.</p>
            </Empty>
          )}
          {departments.map((department) => (
            <div key={department} className="roll-group">
              {(departments.length > 1 || department) && <h2>{department || "No department"}</h2>}
              <ul className="roll">
                {shown
                  .filter((p) => p.department === department)
                  .map((p) => (
                    <li key={p.id}>
                      <button onClick={() => setOpen(p)}>
                        <Mark status={p.status} left={!!p.check_out} size={22} />
                        <span className="roll-name">{p.name}</span>
                        <span className="roll-time">
                          {clock(p.check_in) || (p.status === "excused" ? p.note || "Excused" : "")}
                          {p.check_out && `–${clock(p.check_out)}`}
                        </span>
                      </button>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </section>

        <aside aria-label="Latest at the door">
          <h2>Latest at the door</h2>
          {movements.length ? (
            <ol className="movements">
              {movements.map((m) => (
                <li key={`${m.person.id}-${m.verb}`}>
                  <time>{clock(m.at)}</time>
                  <Face name={m.person.name} photo={m.person.photo} size={32} />
                  <span>
                    <Link to={`/people/${m.person.id}`}>{m.person.name}</Link> {m.verb}
                  </span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="quiet">Arrivals show up here as they happen.</p>
          )}
        </aside>
      </div>
      {open && (
        <DayDialog person={open} day={today.day} record={open} onClose={() => setOpen(null)} />
      )}
    </>
  );
}

function DayBar({ people }: { people: RollEntry[] }) {
  const parts = PARTS.map((status) => ({
    status,
    n: people.filter((p) => p.status === status).length,
  })).filter((part) => part.n);
  return (
    <figure className="daybar">
      <div
        className="daybar-parts"
        role="img"
        aria-label={parts.map((p) => `${statusWord[p.status]} ${p.n}`).join(", ")}
      >
        {parts.map((part) => (
          <span
            key={part.status}
            className={`part part-${part.status}`}
            style={{ flexGrow: part.n }}
            title={`${statusWord[part.status]}: ${part.n}`}
          >
            {part.n / people.length > 0.04 ? part.n : ""}
          </span>
        ))}
      </div>
      <figcaption className="key">
        {parts.map((part) => (
          <span key={part.status}>
            <i className={`part-${part.status}`} /> {statusWord[part.status]}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}
