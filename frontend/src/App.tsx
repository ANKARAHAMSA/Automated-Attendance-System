import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  CalendarCheck,
  ChartColumn,
  LogOut,
  Moon,
  ScanFace,
  Settings2,
  Sun,
  SunMoon,
  Table2,
  Users,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Navigate, Outlet, Route, Routes } from "react-router";
import { type AppState, type Today, api, queryClient } from "./api";
import { Mark } from "./components/Mark";
import { Problem } from "./components/ui";
import { Alerts } from "./pages/Alerts";
import { Badges } from "./pages/Badges";
import { Entry } from "./pages/Entry";
import { Kiosk } from "./pages/Kiosk";
import { People } from "./pages/People";
import { PersonPage } from "./pages/Person";
import { Register } from "./pages/Register";
import { Reports } from "./pages/Reports";
import { SettingsPage } from "./pages/Settings";
import { TodayPage } from "./pages/Today";
import { type Theme, applyTheme, currentTheme } from "./theme";

export function App() {
  const state = useQuery({ queryKey: ["state"], queryFn: () => api<AppState>("/auth/state") });
  if (state.isError) {
    return (
      <main className="entry">
        <div className="entry-form">
          <Problem error={state.error} />
          <button className="primary" onClick={() => state.refetch()}>
            Try again
          </button>
        </div>
      </main>
    );
  }
  if (!state.data) return null;
  if (!state.data.scope)
    return <Entry setup={state.data.needs_setup} organisation={state.data.organisation} />;
  // A locked browser shows the door screen whatever address is typed.
  if (state.data.scope === "kiosk") return <Kiosk locked />;
  return (
    <Routes>
      <Route path="/door" element={<Kiosk locked={false} />} />
      <Route path="/badges" element={<Badges organisation={state.data.organisation} />} />
      <Route element={<Shell state={state.data} />}>
        <Route index element={<TodayPage />} />
        <Route path="/register" element={<Register />} />
        <Route path="/people" element={<People />} />
        <Route path="/people/:id" element={<PersonPage />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/alerts" element={<Alerts />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

const PAGES = [
  ["/", "Today", CalendarCheck],
  ["/register", "Register", Table2],
  ["/people", "People", Users],
  ["/reports", "Reports", ChartColumn],
  ["/alerts", "Alerts", Bell],
  ["/settings", "Settings", Settings2],
] as const;

const THEMES = { auto: ["light", SunMoon], light: ["dark", Sun], dark: ["auto", Moon] } as const;

function Shell({ state }: { state: AppState }) {
  const today = useQuery({
    queryKey: ["today"],
    queryFn: () => api<Today>("/today"),
    refetchInterval: 10_000,
  });
  const alerts = today.data?.open_alerts ?? 0;
  const [theme, setTheme] = useState<Theme>(currentTheme);
  const [next, ThemeIcon] = THEMES[theme];

  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <nav className="nav" aria-label="Main">
        <div className="brand">
          <Mark status="present" size={26} title="" />
          <span>{state.organisation || "Attendance"}</span>
        </div>
        <ul>
          {PAGES.map(([to, label, Icon]) => (
            <li key={to}>
              <NavLink to={to} end={to === "/"}>
                <Icon size={19} aria-hidden="true" />
                <span>{label}</span>
                {to === "/alerts" && alerts > 0 && (
                  <b className="badge-count" aria-label={`${alerts} to review`}>
                    {alerts}
                  </b>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        <NavLink to="/door" className="door-link">
          <ScanFace size={19} aria-hidden="true" />
          <span>Open door screen</span>
        </NavLink>
        <div className="nav-foot">
          <span>{state.username}</span>
          <button
            className="icon-button"
            aria-label={`Colour theme: ${theme}. Switch to ${next}`}
            title={`Theme: ${theme}`}
            onClick={() => {
              applyTheme(next);
              setTheme(next);
            }}
          >
            <ThemeIcon size={18} />
          </button>
          <button
            className="icon-button"
            aria-label="Sign out"
            title="Sign out"
            onClick={async () => {
              await api("/auth/sign-out", "POST");
              queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "state" });
              await queryClient.invalidateQueries({ queryKey: ["state"] });
            }}
          >
            <LogOut size={18} />
          </button>
        </div>
      </nav>
      <main id="content" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
