import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { type Preferences, type Settings, api, queryClient, refresh } from "../api";
import { Field, Problem, Switch, useAction, useToast } from "../components/ui";
import { isoDay, longDay } from "../format";

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const NOTICES: [Preferences["notify"][number], string][] = [
  ["check_in", "Every arrival and departure"],
  ["unknown_face", "Someone who is not enrolled"],
  ["liveness_failed", "A failed live-person check"],
  ["no_id", "No ID shown"],
  ["wrong_badge", "Someone else's badge"],
];

export function SettingsPage() {
  const query = useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
  if (!query.data) return <Problem error={query.error} />;
  return (
    <>
      <h1>Settings</h1>
      <Form settings={query.data} />
      <div className="settings">
        <Holidays />
        <Password />
      </div>
    </>
  );
}

function Form({ settings }: { settings: Settings }) {
  const [prefs, setPrefs] = useState(settings.preferences);
  const { busy, error, submit } = useAction();
  const test = useAction();
  const toast = useToast();
  const set = <K extends keyof Preferences>(key: K, value: Preferences[K]) =>
    setPrefs({ ...prefs, [key]: value });
  const changed = JSON.stringify(prefs) !== JSON.stringify(settings.preferences);

  const save = async () => {
    const saved = await api<Settings>("/settings", "PUT", prefs);
    setPrefs(saved.preferences);
    await refresh();
    await queryClient.invalidateQueries({ queryKey: ["state"] });
    toast("Settings saved");
  };

  return (
    <form className="settings" onSubmit={submit(save)}>
      <div className="column">
        <section>
          <h2>The day</h2>
          <Field label="School or company name">
            <input
              value={prefs.organisation}
              maxLength={80}
              onChange={(e) => set("organisation", e.target.value)}
            />
          </Field>
          <div className="pair">
            <Field label="Starts at">
              <input
                type="time"
                required
                value={prefs.work_start.slice(0, 5)}
                onChange={(e) => set("work_start", e.target.value)}
              />
            </Field>
            <Field label="Ends at">
              <input
                type="time"
                required
                value={prefs.work_end.slice(0, 5)}
                onChange={(e) => set("work_end", e.target.value)}
              />
            </Field>
          </div>
          <div className="pair">
            <Field label="Minutes before it counts as late">
              <NumberInput
                value={prefs.grace_minutes}
                min={0}
                max={240}
                onChange={(n) => set("grace_minutes", n)}
              />
            </Field>
            <Field label="Minutes before being seen again counts as leaving">
              <NumberInput
                value={prefs.checkout_after_minutes}
                min={1}
                max={720}
                onChange={(n) => set("checkout_after_minutes", n)}
              />
            </Field>
          </div>
          <fieldset className="choices days">
            <legend>Working days</legend>
            {WEEK.map((name, index) => (
              <label key={name}>
                <input
                  type="checkbox"
                  checked={prefs.workdays.includes(index)}
                  onChange={(e) =>
                    set(
                      "workdays",
                      e.target.checked
                        ? [...prefs.workdays, index].sort()
                        : prefs.workdays.filter((d) => d !== index),
                    )
                  }
                />
                {name}
              </label>
            ))}
          </fieldset>
        </section>

        <section>
          <h2>Telegram messages</h2>
          {settings.telegram_ready ? (
            <>
              {settings.telegram_error && (
                <Problem error={`The last message failed. ${settings.telegram_error}`} />
              )}
              {NOTICES.map(([kind, label]) => (
                <Switch
                  key={kind}
                  label={label}
                  checked={prefs.notify.includes(kind)}
                  onChange={(on) =>
                    set(
                      "notify",
                      on ? [...prefs.notify, kind] : prefs.notify.filter((k) => k !== kind),
                    )
                  }
                />
              ))}
              <Switch
                label="Summary at the end of the day"
                checked={prefs.notify_summary}
                onChange={(on) => set("notify_summary", on)}
              />
              <Switch
                label="Attach the door picture"
                hint="Sends people's faces to Telegram's servers."
                checked={prefs.notify_photos}
                onChange={(on) => set("notify_photos", on)}
              />
              <Problem error={test.error} />
              <button
                type="button"
                disabled={test.busy}
                onClick={() =>
                  test.run(async () => {
                    await api("/settings/test-message", "POST");
                    toast("Test message sent");
                  })
                }
              >
                Send test message
              </button>
            </>
          ) : (
            <p className="quiet">
              Not connected. Put ATTENDANCE_TELEGRAM_TOKEN and ATTENDANCE_TELEGRAM_CHAT_ID in the
              .env file, then restart.
            </p>
          )}
        </section>
      </div>

      <section>
        <h2>At the door</h2>
        <Switch
          label="Check for a live person"
          hint="Asks people to turn their head, which a printed photo can't do. It does not stop a video played on a screen or several photos swapped quickly."
          checked={prefs.liveness}
          onChange={(on) => set("liveness", on)}
        />
        <Field
          label="ID check"
          hint={
            prefs.id_check === "badge"
              ? "Print badges from the People page. The badge has to belong to the face."
              : prefs.id_check === "model"
                ? "Anything your model detects counts as an ID. It does not check whose it is."
                : settings.id_model_problem &&
                  `To use your own YOLO model: ${settings.id_model_problem}`
          }
        >
          <select
            value={prefs.id_check}
            onChange={(e) => set("id_check", e.target.value as Preferences["id_check"])}
          >
            <option value="off">Face only</option>
            <option value="badge">Face and printed badge</option>
            <option value="model" disabled={!!settings.id_model_problem}>
              Face and ID card (your YOLO model)
            </option>
          </select>
        </Field>
        {prefs.id_check === "model" && (
          <Slider
            label="ID card confidence"
            value={prefs.id_confidence}
            min={0.1}
            max={0.95}
            onChange={(n) => set("id_confidence", n)}
            hint="Raise it if other things are mistaken for ID cards."
          />
        )}
        <Slider
          label="Face match strictness"
          value={prefs.match_threshold}
          min={0.4}
          max={0.8}
          onChange={(n) => set("match_threshold", n)}
          hint="50% suits most places. Raise it if people are mixed up; lower it a little if they are not recognised."
        />
        <Switch
          label="Speak instructions"
          hint="The door screen reads its messages aloud."
          checked={prefs.voice}
          onChange={(on) => set("voice", on)}
        />
        <Field
          label="Days to keep door pictures"
          hint="Older pictures are deleted every day. Attendance records stay."
        >
          <NumberInput
            value={prefs.keep_snapshots_days}
            min={0}
            max={365}
            onChange={(n) => set("keep_snapshots_days", n)}
          />
        </Field>
      </section>

      <div className={changed ? "save-bar show" : "save-bar"}>
        <Problem error={error} />
        <button className="primary" disabled={busy || !changed}>
          Save settings
        </button>
        {changed && (
          <button type="button" className="plain" onClick={() => setPrefs(settings.preferences)}>
            Undo changes
          </button>
        )}
      </div>
    </form>
  );
}

function NumberInput({
  value,
  min,
  max,
  onChange,
}: {
  value: number;
  min: number;
  max: number;
  onChange: (n: number) => void;
}) {
  // Keeps what is typed, so the box can be emptied on the way to another number.
  const [text, setText] = useState(String(value));
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    if (Number(text) !== value) setText(String(value));
  }
  return (
    <input
      type="number"
      required
      min={min}
      max={max}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        if (e.target.value !== "") onChange(Number(e.target.value));
      }}
    />
  );
}

function Slider({
  label,
  hint,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  hint: string;
  value: number;
  min: number;
  max: number;
  onChange: (n: number) => void;
}) {
  return (
    <Field label={`${label}: ${Math.round(value * 100)}%`} hint={hint}>
      <input
        type="range"
        min={min}
        max={max}
        step={0.01}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </Field>
  );
}

function Holidays() {
  const query = useQuery({
    queryKey: ["holidays"],
    queryFn: () => api<{ day: string; name: string }[]>("/holidays"),
  });
  const [day, setDay] = useState(isoDay(new Date()));
  const [name, setName] = useState("");
  const { busy, error, run, submit } = useAction();
  return (
    <section>
      <h2>Days closed</h2>
      <p className="quiet">Nobody counts as absent or late on these days.</p>
      {!!query.data?.length && (
        <ul className="holidays">
          {query.data.map((h) => (
            <li key={h.day}>
              <span>
                <b>{h.name}</b> {longDay(h.day)} {h.day.slice(0, 4)}
              </span>
              <button
                className="icon-button"
                aria-label={`Remove ${h.name}`}
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api(`/holidays/${h.day}`, "DELETE");
                    await refresh();
                  })
                }
              >
                <Trash2 size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        onSubmit={submit(async () => {
          await api("/holidays", "POST", { day, name });
          setName("");
          await refresh();
        })}
      >
        <div className="pair">
          <Field label="Date">
            <input type="date" value={day} required onChange={(e) => setDay(e.target.value)} />
          </Field>
          <Field label="Reason">
            <input value={name} required maxLength={80} onChange={(e) => setName(e.target.value)} />
          </Field>
        </div>
        <Problem error={error} />
        <button disabled={busy}>Add closed day</button>
      </form>
    </section>
  );
}

function Password() {
  const [form, setForm] = useState({ current: "", new: "" });
  const { busy, error, submit } = useAction();
  const toast = useToast();
  return (
    <section>
      <h2>Password</h2>
      <form
        onSubmit={submit(async () => {
          await api("/auth/password", "POST", form);
          setForm({ current: "", new: "" });
          toast("Password changed. Other browsers are signed out.");
        })}
      >
        <Field label="Current password">
          <input
            type="password"
            required
            autoComplete="current-password"
            value={form.current}
            onChange={(e) => setForm({ ...form, current: e.target.value })}
          />
        </Field>
        <Field label="New password" hint="At least 8 characters.">
          <input
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            value={form.new}
            onChange={(e) => setForm({ ...form, new: e.target.value })}
          />
        </Field>
        <Problem error={error} />
        <button disabled={busy}>Change password</button>
      </form>
    </section>
  );
}
