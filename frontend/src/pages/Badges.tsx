import { ArrowLeft, Printer } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Empty, Face, Problem } from "../components/ui";
import { DepartmentSelect, usePeople } from "./People";

export function Badges({ organisation }: { organisation: string }) {
  const [params] = useSearchParams();
  const only = params.get("person");
  const people = usePeople();
  const [department, setDepartment] = useState("");
  const shown = people.data?.filter((p) =>
    only ? String(p.id) === only : p.active && (!department || p.department === department),
  );
  return (
    <main className="badges-page">
      <header className="page-head no-print">
        <div>
          <Link className="back" to={only ? `/people/${only}` : "/people"}>
            <ArrowLeft size={17} aria-hidden="true" /> Back
          </Link>
          <h1>Badges</h1>
          <p className="lede small">
            Prints ten to an A4 page, at bank card size. Cut along the lines.
          </p>
        </div>
        <div className="toolbar">
          {!only && <DepartmentSelect value={department} onChange={setDepartment} />}
          <button className="primary" onClick={() => window.print()}>
            <Printer size={18} aria-hidden="true" /> Print
          </button>
        </div>
      </header>
      <Problem error={people.error} />
      {shown?.length === 0 && <Empty title="No badges to print" />}
      <div className="badges">
        {shown?.map((p) => (
          <article key={p.id} className="badge">
            <header>{organisation || "Attendance"}</header>
            <div>
              <Face name={p.name} photo={p.photo} size={46} />
              <strong>{p.name}</strong>
              <span>{p.department}</span>
              <span className="num">{p.code}</span>
            </div>
            <img src={`/api/people/${p.id}/badge.svg`} alt={`Badge code for ${p.name}`} />
          </article>
        ))}
      </div>
    </main>
  );
}
