import { useState } from "react";
import { api, queryClient } from "../api";
import { Mark } from "../components/Mark";
import { Field, Problem, useAction } from "../components/ui";

/* Five days of a register: the marks fill in once, when the page opens. */
const WEEKS = [
  ["present", "present", "late", "present", "present"],
  ["present", "excused", "present", "present", "present"],
  ["late", "present", "present", "absent", "present"],
  ["present", "present", "present", "present", "late"],
  ["present", "present", "present", "present", "present"],
] as const;

export function Entry({ setup, organisation }: { setup: boolean; organisation: string }) {
  const [form, setForm] = useState({ organisation: "", username: "", password: "" });
  const { busy, error, submit } = useAction();
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm({ ...form, [key]: event.target.value });

  const send = async () => {
    const { username, password } = form;
    await (setup
      ? api("/auth/setup", "POST", form)
      : api("/auth/sign-in", "POST", { username, password }));
    await queryClient.invalidateQueries({ queryKey: ["state"] });
  };

  return (
    <main className="entry">
      <div className="entry-board" aria-hidden="true">
        {WEEKS.flat().map((status, index) => (
          <span key={index} style={{ animationDelay: `${index * 45}ms` }}>
            <Mark status={status} left={index < 20} size={56} />
          </span>
        ))}
      </div>
      <form className="entry-form" onSubmit={submit(send)}>
        <h1>{setup ? "Set up attendance" : organisation || "Attendance"}</h1>
        <p>
          {setup
            ? "Create the administrator account. You can add people straight after this."
            : "Sign in to see the register."}
        </p>
        {setup && (
          <Field label="School or company name">
            <input
              value={form.organisation}
              onChange={set("organisation")}
              maxLength={80}
              autoFocus
            />
          </Field>
        )}
        <Field label="Username">
          <input
            value={form.username}
            onChange={set("username")}
            autoComplete="username"
            autoCapitalize="none"
            minLength={2}
            maxLength={40}
            required
            autoFocus={!setup}
          />
        </Field>
        <Field label="Password" hint={setup ? "At least 8 characters." : undefined}>
          <input
            type="password"
            value={form.password}
            onChange={set("password")}
            autoComplete={setup ? "new-password" : "current-password"}
            minLength={setup ? 8 : undefined}
            required
          />
        </Field>
        <Problem error={error} />
        <button className="primary large" disabled={busy}>
          {setup ? "Create account" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
