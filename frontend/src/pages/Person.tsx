import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ScanFace, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { type DayRecord, type PersonDetail, api, refresh } from "../api";
import { DayDialog } from "../components/DayDialog";
import { Enrol } from "../components/Enrol";
import { Mark } from "../components/Mark";
import { Dialog, Face, Field, Problem, Switch, useAction, useToast } from "../components/ui";
import { clock, count, longDay, parseDay, percent, shortDay, statusWord } from "../format";
import { DepartmentField, usePeople } from "./People";

export function PersonPage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const query = useQuery({
    queryKey: ["people", id],
    queryFn: () => api<PersonDetail>(`/people/${id}`),
  });
  const [day, setDay] = useState<(DayRecord & { day: string }) | null>(null);
  const [deleting, setDeleting] = useState(false);
  const { error, run } = useAction();
  const person = query.data;
  if (!person) return <Problem error={query.error} />;
  const { totals } = person;
  const enrolling = params.has("enrol");
  const came = totals.present + totals.late;

  return (
    <>
      <Link className="back" to="/people">
        <ArrowLeft size={17} aria-hidden="true" /> People
      </Link>
      <header className="person-head">
        <Face name={person.name} photo={person.photo} size={88} />
        <div>
          <h1>{person.name}</h1>
          <p className="lede small">
            {person.active
              ? totals.rate === null
                ? "No attendance recorded yet."
                : `${percent(totals.rate)} attendance over 12 weeks: ${count(came, "day")} in, ${totals.late} late, ${totals.absent} absent, ${person.hours} hours.`
              : `Left on ${shortDay(person.ends_on!)}.`}
          </p>
        </div>
      </header>

      <div className="person">
        <div className="column">
          <section>
            <h2>Last 12 weeks</h2>
            <Weeks days={person.days} onPick={setDay} />
          </section>

          <Details key={`${person.id}-${person.active}`} person={person} />
        </div>
        <div className="column">
          <section>
            <h2>Face</h2>
            {person.samples.length ? (
              <ul className="samples">
                {person.samples.map((sample) => (
                  <li key={sample.id}>
                    <img src={sample.photo} alt={`${person.name}, ${sample.pose}`} />
                    <button
                      className="icon-button"
                      aria-label="Delete this picture"
                      onClick={() =>
                        run(async () => {
                          await api(`/people/${person.id}/faces/${sample.id}`, "DELETE");
                          await refresh();
                        })
                      }
                    >
                      <Trash2 size={15} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="quiet">
                Not enrolled, so the door will not recognise {person.name}. It takes about ten
                seconds.
              </p>
            )}
            <Problem error={error} />
            <button
              className={person.samples.length ? "" : "primary"}
              onClick={() => setParams({ enrol: "" }, { replace: true })}
            >
              <ScanFace size={18} aria-hidden="true" />{" "}
              {person.samples.length ? "Add more pictures" : "Enrol face"}
            </button>
          </section>

          <section>
            <h2>Badge</h2>
            <BadgeCode person={person} />
          </section>
        </div>
      </div>

      <section className="danger-zone">
        <button className="plain danger" onClick={() => setDeleting(true)}>
          <Trash2 size={17} aria-hidden="true" /> Delete {person.name}
        </button>
      </section>

      {day && <DayDialog person={person} day={day.day} record={day} onClose={() => setDay(null)} />}
      {enrolling && <Enrol person={person} onClose={() => setParams({}, { replace: true })} />}
      {deleting && <DeletePerson person={person} onClose={() => setDeleting(false)} />}
    </>
  );
}

function Weeks({
  days,
  onPick,
}: {
  days: PersonDetail["days"];
  onPick: (day: PersonDetail["days"][number]) => void;
}) {
  // Columns are weeks, rows are Monday to Sunday.
  const lead = (parseDay(days[0].day).getDay() + 6) % 7;
  return (
    <div className="weeks">
      {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((name, index) => (
        <span key={name} style={{ gridRow: index + 1, gridColumn: 1 }}>
          {name}
        </span>
      ))}
      {days.map((d, index) => {
        const times = [clock(d.check_in), clock(d.check_out)].filter(Boolean).join(" to ");
        const label = `${longDay(d.day)}: ${statusWord[d.status]}${times && `, ${times}`}`;
        return (
          <button
            key={d.day}
            title={label}
            aria-label={label}
            style={{
              gridRow: ((index + lead) % 7) + 1,
              gridColumn: Math.floor((index + lead) / 7) + 2,
            }}
            onClick={() => onPick(d)}
          >
            <Mark status={d.status} left={!!d.check_out || d.source === "import"} />
          </button>
        );
      })}
    </div>
  );
}

function Details({ person }: { person: PersonDetail }) {
  const saved = {
    name: person.name,
    code: person.code,
    department: person.department,
    email: person.email,
    starts_on: person.starts_on,
    active: person.active,
  };
  const [form, setForm] = useState(saved);
  const { busy, error, submit } = useAction();
  const toast = useToast();
  const people = usePeople();
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [key]: event.target.value });
  const changed = JSON.stringify(form) !== JSON.stringify(saved);

  const save = async () => {
    await api(`/people/${person.id}`, "PUT", form);
    await refresh();
    toast(`Saved ${form.name}`);
  };

  return (
    <section>
      <h2>Details</h2>
      <form onSubmit={submit(save)}>
        <div className="pair">
          <Field label="Name">
            <input value={form.name} onChange={set("name")} required maxLength={120} />
          </Field>
          <Field label="ID">
            <input value={form.code} onChange={set("code")} required maxLength={120} />
          </Field>
        </div>
        <div className="pair">
          <DepartmentField
            value={form.department}
            onChange={set("department")}
            people={people.data}
          />
          <Field label="Starts on">
            <input type="date" value={form.starts_on} onChange={set("starts_on")} required />
          </Field>
        </div>
        <Field label="Email">
          <input type="email" value={form.email} onChange={set("email")} maxLength={120} />
        </Field>
        <Switch
          label="Active"
          hint="Turn off when someone leaves. Their history stays, and the door stops knowing them."
          checked={form.active}
          onChange={(active) => setForm({ ...form, active })}
        />
        <Problem error={error} />
        <button className="primary" disabled={busy || !changed}>
          Save details
        </button>
      </form>
    </section>
  );
}

function BadgeCode({ person }: { person: PersonDetail }) {
  const [version, setVersion] = useState(0);
  const { busy, error, run } = useAction();
  const toast = useToast();
  return (
    <div className="badge-row">
      <img
        src={`/api/people/${person.id}/badge.svg?v=${version}`}
        alt={`Badge code for ${person.name}`}
        width={116}
        height={116}
      />
      <div>
        <p className="quiet">
          With badge checking on, the door only accepts this code next to {person.name}'s own face.
        </p>
        <div className="toolbar">
          <Link className="button" to={`/badges?person=${person.id}`}>
            Print badge
          </Link>
          <button
            className="plain"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api(`/people/${person.id}/badge`, "POST");
                setVersion(Date.now());
                toast("New badge made. The old one no longer works.");
              })
            }
          >
            Replace lost badge
          </button>
        </div>
        <Problem error={error} />
      </div>
    </div>
  );
}

function DeletePerson({ person, onClose }: { person: PersonDetail; onClose: () => void }) {
  const { busy, error, run } = useAction();
  const navigate = useNavigate();
  const toast = useToast();
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    if (!leaving) return;
    navigate("/people");
    void refresh();
  }, [leaving, navigate]);
  return (
    <Dialog title={`Delete ${person.name}?`} onClose={onClose}>
      <p>
        This erases their face pictures, attendance history and badge. It can't be undone. To keep
        the history, turn off Active instead.
      </p>
      <Problem error={error} />
      <footer className="actions">
        <button
          className="primary danger"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api(`/people/${person.id}`, "DELETE");
              toast(`Deleted ${person.name}`);
              setLeaving(true);
            })
          }
        >
          Delete {person.name}
        </button>
        <button onClick={onClose}>Keep</button>
      </footer>
    </Dialog>
  );
}
