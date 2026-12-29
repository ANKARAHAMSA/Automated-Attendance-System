import { QueryClient } from "@tanstack/react-query";

export type Status = "present" | "late" | "absent" | "excused" | "waiting" | "off" | "";

export interface DayRecord {
  status: Status;
  check_in: string | null;
  check_out: string | null;
  source: "kiosk" | "manual" | "import" | null;
  note: string;
  snapshot: string | null;
}

export interface Brief {
  id: number;
  code: string;
  name: string;
  department: string;
}

export interface Tally {
  present: number;
  late: number;
  absent: number;
  excused: number;
  rate: number | null;
}

export interface AppState {
  needs_setup: boolean;
  username: string | null;
  scope: "admin" | "kiosk" | null;
  organisation: string;
}

export type RollEntry = Brief & DayRecord & { photo: string | null };

export interface Today {
  day: string;
  now: string;
  workday: boolean;
  holiday: string | null;
  work_start: string;
  work_end: string;
  people: RollEntry[];
  open_alerts: number;
}

export interface Register {
  days: { day: string; workday: boolean; holiday: string | null }[];
  people: (Brief & { days: DayRecord[]; totals: Tally })[];
}

export interface Person extends Brief {
  email: string;
  starts_on: string;
  ends_on: string | null;
  active: boolean;
  faces: number;
  photo: string | null;
}

export interface PersonDetail extends Person {
  samples: { id: number; pose: string; photo: string }[];
  totals: Tally;
  hours: number;
  days: (DayRecord & { day: string })[];
}

export interface Report {
  days: (Tally & { day: string })[];
  arrivals: { minute: number; count: number }[];
  late_after: number;
  people: (Brief & Tally & { hours: number })[];
  totals: Tally;
}

export type AlertKind = "unknown_face" | "liveness_failed" | "no_id" | "wrong_badge";

export interface DoorAlert {
  id: number;
  at: string;
  kind: AlertKind;
  detail: string;
  person_id: number | null;
  snapshot: string | null;
  reviewed: boolean;
}

export interface Preferences {
  organisation: string;
  work_start: string;
  work_end: string;
  grace_minutes: number;
  workdays: number[];
  checkout_after_minutes: number;
  match_threshold: number;
  liveness: boolean;
  id_check: "off" | "badge" | "model";
  id_confidence: number;
  voice: boolean;
  keep_snapshots_days: number;
  notify: (AlertKind | "check_in")[];
  notify_photos: boolean;
  notify_summary: boolean;
}

export interface Settings {
  preferences: Preferences;
  telegram_ready: boolean;
  telegram_error: string | null;
  id_model_problem: string | null;
}

export interface DoorView {
  step: "idle" | "closer" | "matching" | "unknown" | "liveness" | "id" | "done" | "failed";
  name: string | null;
  turn: "left" | "right" | null;
  problem: AlertKind | null;
  id_check: Preferences["id_check"];
  box: [number, number, number, number] | null;
  result: {
    action: "in" | "out" | "already";
    status: Status;
    check_in: string | null;
    check_out: string | null;
  } | null;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Status 0 means the server could not be reached. */
export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const raw = body instanceof Blob;
  const type = raw ? body.type || "application/octet-stream" : "application/json";
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": type },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the attendance server. Check that it is still running.");
  }
  if (!response.ok) {
    const detail = await response.json().then(
      (json) => json.detail,
      () => null,
    );
    if (response.status === 401) queryClient.invalidateQueries({ queryKey: ["state"] });
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : `Something went wrong (error ${response.status}).`,
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      retry: (count, error) => error instanceof ApiError && error.status === 0 && count < 2,
    },
  },
});

/** Everything except the sign-in state, after a change that could affect any page. */
export const refresh = () =>
  queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "state" });
