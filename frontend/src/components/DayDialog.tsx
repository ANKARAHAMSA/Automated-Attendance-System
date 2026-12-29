import { useState } from "react";
import { type DayRecord, api, refresh } from "../api";
import { clock, longDay, statusWord } from "../format";
import { Mark } from "./Mark";
import { Dialog, Field, Problem, useAction, useToast } from "./ui";

type Choice = "auto" | "absent" | "excused";

const SOURCES = {
  kiosk: "Recorded at the door",
  manual: "Entered by hand",
  import: "From version 1",
};

/** Look at one person's day and correct it. */
export function DayDialog({
  person,
  day,
  record,
  onClose,
}: {
  person: { id: number; name: string };
  day: string;
  record: DayRecord;
  onClose: () => void;
}) {
  const recorded = record.source !== null;
  const timeless =
    recorded && !record.check_in && (record.status === "present" || record.status === "late");
  const [choice, setChoice] = useState<Choice>(
    record.status === "excused" || (recorded && record.status === "absent")
      ? (record.status as Choice)
      : "auto",
  );
  const [arrived, setArrived] = useState(clock(record.check_in));
  const [left, setLeft] = useState(clock(record.check_out));
  const [note, setNote] = useState(record.note);
  const { busy, error, run, submit } = useAction();
  const toast = useToast();
  const url = `/people/${person.id}/days/${day}`;

  const save = async () => {
    // An imported day has no times. Editing only its note must not demand one.
    const status = choice === "auto" && timeless && !arrived ? record.status : choice;
    await api(url, "PUT", { status, check_in: arrived || null, check_out: left || null, note });
    await refresh();
    toast(`Saved ${person.name}, ${longDay(day)}`);
    onClose();
  };
  const clear = async () => {
    await api(url, "DELETE");
    await refresh();
    toast(`Cleared ${person.name}, ${longDay(day)}`);
    onClose();
  };

  return (
    <Dialog title={person.name} onClose={onClose}>
      <p className="day-line">
        <Mark status={record.status} left={!!record.check_out} /> {statusWord[record.status]},{" "}
        {longDay(day)}
      </p>
      {record.snapshot && (
        <img
          className="snapshot"
          src={record.snapshot}
          alt={`${person.name} arriving`}
          onError={(event) => event.currentTarget.remove()}
        />
      )}
      {record.source && <p className="quiet">{SOURCES[record.source]}.</p>}
      <form onSubmit={submit(save)}>
        <fieldset className="choices">
          <legend className="sr-only">What happened</legend>
          {(
            [
              ["auto", "Came in"],
              ["excused", "Excused"],
              ["absent", "Absent"],
            ] as const
          ).map(([value, label]) => (
            <label key={value}>
              <input
                type="radio"
                name="status"
                checked={choice === value}
                onChange={() => setChoice(value)}
              />
              {label}
            </label>
          ))}
        </fieldset>
        {choice === "auto" && (
          <div className="pair">
            <Field label="Arrived">
              <input
                type="time"
                value={arrived}
                required={!timeless}
                onChange={(e) => setArrived(e.target.value)}
              />
            </Field>
            <Field label="Left">
              <input type="time" value={left} onChange={(e) => setLeft(e.target.value)} />
            </Field>
          </div>
        )}
        <Field label="Note">
          <input
            value={note}
            maxLength={300}
            onChange={(e) => setNote(e.target.value)}
            placeholder={choice === "excused" ? "Medical appointment" : ""}
          />
        </Field>
        <Problem error={error} />
        <footer className="actions">
          <button className="primary" disabled={busy}>
            Save day
          </button>
          {recorded && (
            <button
              type="button"
              className="plain danger"
              disabled={busy}
              onClick={() => run(clear)}
            >
              Clear this day
            </button>
          )}
        </footer>
      </form>
    </Dialog>
  );
}
