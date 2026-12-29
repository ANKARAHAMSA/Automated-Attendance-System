import { useQuery } from "@tanstack/react-query";
import { IdCard, Search, Upload, UserPlus } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { type Person, api, refresh } from "../api";
import { Dialog, Empty, Face, Field, Problem, useAction, useToast } from "../components/ui";
import { count, isoDay, shortDay } from "../format";

export const usePeople = () =>
  useQuery({ queryKey: ["people"], queryFn: () => api<Person[]>("/people") });

export function DepartmentSelect({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  const people = usePeople();
  const names = [...new Set(people.data?.map((p) => p.department).filter(Boolean))].sort();
  if (!names.length) return null;
  return (
    <select aria-label="Department" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All departments</option>
      {names.map((name) => (
        <option key={name}>{name}</option>
      ))}
    </select>
  );
}

export function People() {
  const people = usePeople();
  const [search, setSearch] = useState("");
  const [former, setFormer] = useState(false);
  const [adding, setAdding] = useState(false);
  const [skipped, setSkipped] = useState<string[]>([]);
  const file = useRef<HTMLInputElement>(null);
  const action = useAction();
  const toast = useToast();

  if (!people.data) return <Problem error={people.error} />;
  const words = search.trim().toLowerCase();
  const shown = people.data.filter(
    (p) =>
      p.active !== former &&
      `${p.name} ${p.code} ${p.department} ${p.email}`.toLowerCase().includes(words),
  );
  const gone = people.data.filter((p) => !p.active).length;
  const noFace = people.data.filter((p) => p.active && !p.faces).length;

  const upload = (picked: File | undefined) => {
    if (!picked) return;
    void action.run(async () => {
      const body = new Blob([picked], { type: "text/csv" });
      const result = await api<{ added: number; skipped: string[] }>(
        "/people/import",
        "POST",
        body,
      );
      setSkipped(result.skipped);
      await refresh();
      toast(`Added ${count(result.added, "person", "people")}`);
    });
    if (file.current) file.current.value = "";
  };

  return (
    <>
      <header className="page-head">
        <div>
          <h1>People</h1>
          {noFace > 0 && !former && (
            <p className="lede small">
              {count(noFace, "person needs", "people need")} a face enrolled before the door knows
              them.
            </p>
          )}
        </div>
        <div className="toolbar">
          <button className="primary" onClick={() => setAdding(true)}>
            <UserPlus size={18} aria-hidden="true" /> Add person
          </button>
          <button onClick={() => file.current?.click()} disabled={action.busy}>
            <Upload size={18} aria-hidden="true" /> Import CSV
          </button>
          <input
            ref={file}
            type="file"
            accept=".csv,text/csv"
            hidden
            aria-label="CSV file of people"
            onChange={(e) => upload(e.target.files?.[0])}
          />
          <Link className="button" to="/badges">
            <IdCard size={18} aria-hidden="true" /> Print badges
          </Link>
        </div>
      </header>
      <Problem error={action.error} />
      {skipped.length > 0 && (
        <div className="problem" role="alert">
          <p>These rows were left out:</p>
          <ul>
            {skipped.slice(0, 10).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {skipped.length > 10 && <p>And {skipped.length - 10} more.</p>}
        </div>
      )}

      {people.data.length ? (
        <section className="sheet">
          <div className="toolbar">
            <label className="search">
              <Search size={17} aria-hidden="true" />
              <input
                type="search"
                placeholder="Name, ID or department"
                aria-label="Find a person"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            {gone > 0 && (
              <div className="segmented" role="group" aria-label="Show">
                <button aria-pressed={!former} onClick={() => setFormer(false)}>
                  Current
                </button>
                <button aria-pressed={former} onClick={() => setFormer(true)}>
                  Left
                </button>
              </div>
            )}
          </div>
          <table className="list">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">ID</th>
                <th scope="col" className="wide-only">
                  Department
                </th>
                <th scope="col">{former ? "Left on" : "Face"}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id}>
                  <td>
                    <Link className="who" to={`/people/${p.id}`}>
                      <Face name={p.name} photo={p.photo} />
                      <span>{p.name}</span>
                    </Link>
                  </td>
                  <td className="num">{p.code}</td>
                  <td className="wide-only">{p.department}</td>
                  <td>
                    {former ? (
                      p.ends_on && shortDay(p.ends_on)
                    ) : p.faces ? (
                      "Enrolled"
                    ) : (
                      <Link to={`/people/${p.id}?enrol`}>Enrol face</Link>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!shown.length && <Empty title="No one matches that search" />}
        </section>
      ) : (
        <Empty title="No one here yet">
          <p>
            Add people one at a time, or import a CSV with a <b>name</b> column. <b>code</b>,{" "}
            <b>department</b> and <b>email</b> columns are optional.
          </p>
        </Empty>
      )}
      {adding && <AddPerson onClose={() => setAdding(false)} />}
    </>
  );
}

function AddPerson({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState({
    name: "",
    code: "",
    department: "",
    email: "",
    starts_on: isoDay(new Date()),
  });
  const { busy, error, submit } = useAction();
  const navigate = useNavigate();
  const people = usePeople();
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [key]: event.target.value });

  const save = async () => {
    const person = await api<Person>("/people", "POST", {
      ...form,
      starts_on: form.starts_on || null,
    });
    await refresh();
    navigate(`/people/${person.id}?enrol`);
  };

  return (
    <Dialog title="Add person" onClose={onClose}>
      <form onSubmit={submit(save)}>
        <Field label="Name">
          <input value={form.name} onChange={set("name")} required maxLength={120} autoFocus />
        </Field>
        <div className="pair">
          <Field label="ID" hint="Leave empty for the next number.">
            <input value={form.code} onChange={set("code")} maxLength={120} />
          </Field>
          <Field label="Starts on">
            <input type="date" value={form.starts_on} onChange={set("starts_on")} required />
          </Field>
        </div>
        <DepartmentField
          value={form.department}
          onChange={set("department")}
          people={people.data}
        />
        <Field label="Email">
          <input type="email" value={form.email} onChange={set("email")} maxLength={120} />
        </Field>
        <Problem error={error} />
        <footer className="actions">
          <button className="primary" disabled={busy}>
            Add person
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

export function DepartmentField({
  value,
  onChange,
  people,
}: {
  value: string;
  onChange: (event: { target: { value: string } }) => void;
  people: Person[] | undefined;
}) {
  const names = [...new Set(people?.map((p) => p.department).filter(Boolean))].sort();
  return (
    <Field label="Department">
      <input value={value} onChange={onChange} maxLength={120} list="departments" />
      <datalist id="departments">
        {names.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
    </Field>
  );
}
