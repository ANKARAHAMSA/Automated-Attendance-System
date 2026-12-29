import { useQuery } from "@tanstack/react-query";
import { ImageOff } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { type AlertKind, type DoorAlert, api, refresh } from "../api";
import { Empty, Problem, useAction } from "../components/ui";
import { clock, longDay } from "../format";

const ADVICE: Record<AlertKind, string> = {
  unknown_face: "If they belong here, enrol their face from the People page.",
  liveness_failed: "This can be a photo held up to the camera, or someone who walked off early.",
  no_id: "Attendance was not recorded.",
  wrong_badge: "Attendance was not recorded. Check who owns the badge.",
};

export function Alerts() {
  const query = useQuery({
    queryKey: ["alerts"],
    queryFn: () => api<{ open: number; alerts: DoorAlert[] }>("/alerts"),
    refetchInterval: 10_000,
  });
  const [all, setAll] = useState(false);
  const { busy, error, run } = useAction();
  if (!query.data) return <Problem error={query.error} />;
  const shown = query.data.alerts.filter((a) => all || !a.reviewed);
  const days = [...new Set(shown.map((a) => a.at.slice(0, 10)))];
  const review = (path: string) =>
    run(async () => {
      await api(path, "POST");
      await refresh();
    });

  return (
    <>
      <header className="page-head">
        <h1>Alerts</h1>
        <div className="toolbar">
          <div className="segmented" role="group" aria-label="Show">
            <button aria-pressed={!all} onClick={() => setAll(false)}>
              To review
            </button>
            <button aria-pressed={all} onClick={() => setAll(true)}>
              All
            </button>
          </div>
          {query.data.open > 0 && (
            <button disabled={busy} onClick={() => review("/alerts/review-all")}>
              Mark all reviewed
            </button>
          )}
        </div>
      </header>
      <Problem error={error} />
      {!shown.length && (
        <Empty title="Nothing to review">
          <p>Strangers, failed checks and missing badges at the door show up here.</p>
        </Empty>
      )}
      {days.map((day) => (
        <section key={day} className="alert-day">
          <h2>{longDay(day)}</h2>
          <ul className="alerts">
            {shown
              .filter((a) => a.at.startsWith(day))
              .map((a) => (
                <li key={a.id} className={a.reviewed ? "reviewed" : ""}>
                  <Snapshot url={a.snapshot} />
                  <div>
                    <p>
                      <time>{clock(a.at)}</time>{" "}
                      {a.person_id ? (
                        <Link to={`/people/${a.person_id}`}>{a.detail}</Link>
                      ) : (
                        a.detail
                      )}
                    </p>
                    <p className="quiet">{ADVICE[a.kind]}</p>
                  </div>
                  {!a.reviewed && (
                    <button disabled={busy} onClick={() => review(`/alerts/${a.id}/review`)}>
                      Mark reviewed
                    </button>
                  )}
                </li>
              ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Snapshot({ url }: { url: string | null }) {
  const [gone, setGone] = useState(!url);
  return gone ? (
    <span className="alert-photo" title="The picture has been deleted">
      <ImageOff size={20} aria-label="No picture" />
    </span>
  ) : (
    <a href={url!} target="_blank" rel="noreferrer">
      <img className="alert-photo" src={url!} alt="At the door" onError={() => setGone(true)} />
    </a>
  );
}
