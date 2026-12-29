import { ArrowLeft, ArrowRight, LockOpen } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { type AlertKind, ApiError, type DoorView, api, queryClient } from "../api";
import { Mark } from "../components/Mark";
import { CameraPicker, useCamera } from "../components/camera";
import { Dialog, Field, Problem, useAction } from "../components/ui";
import { clock } from "../format";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const FRAME_GAP = 90;

const reloadState = () => queryClient.invalidateQueries({ queryKey: ["state"] });

export function Kiosk({ locked }: { locked: boolean }) {
  return locked ? <Door /> : <Start />;
}

function Start() {
  const camera = useCamera(true);
  const { busy, error, run } = useAction();
  const start = () =>
    run(async () => {
      // Asked for first: browsers only allow it straight after the click.
      await document.documentElement.requestFullscreen?.().catch(() => {});
      await api("/auth/lock", "POST");
      await reloadState();
    });
  return (
    <main className="door start">
      <div className="door-camera">
        <video ref={camera.video} muted playsInline />
        {camera.error && (
          <div className="viewfinder-note">
            <p>{camera.error}</p>
            <button onClick={camera.retry}>Try again</button>
          </div>
        )}
      </div>
      <div className="door-panel">
        <h1>Door screen</h1>
        <p>
          Place this screen at the entrance with the camera at eye level and light on people's
          faces. Starting locks this browser to the door. Your password unlocks it.
        </p>
        <CameraPicker camera={camera} />
        <Problem error={error} />
        <div className="toolbar">
          <button className="primary large" disabled={busy || !camera.ready} onClick={start}>
            Start and lock
          </button>
          <Link className="button large" to="/">
            Back
          </Link>
        </div>
      </div>
    </main>
  );
}

interface Session {
  camera: string;
  organisation: string;
  voice: boolean;
  enrolled: boolean;
}

interface Words {
  title: string;
  detail: string;
  tone: "calm" | "ask" | "good" | "bad";
}

const FAILED: Record<AlertKind, (name: string) => { title: string; detail: string }> = {
  liveness_failed: () => ({
    title: "That didn't work",
    detail: "Step back, then look at the camera and try again.",
  }),
  no_id: (name) => ({
    title: `${name}, no ID seen`,
    detail: "You are not checked in. Try again with your ID.",
  }),
  wrong_badge: () => ({
    title: "That badge isn't yours",
    detail: "You are not checked in. Use your own badge.",
  }),
  unknown_face: () => ({
    title: "I don't know you yet",
    detail: "Ask the office to enrol your face.",
  }),
};

function words(view: DoorView | null, enrolled: boolean): Words {
  const name = view?.name?.split(" ")[0] ?? "";
  switch (view?.step) {
    case "closer":
      return { title: "Come a little closer", detail: "", tone: "calm" };
    case "matching":
      return { title: "Look at the camera", detail: "", tone: "calm" };
    case "unknown":
      return { ...FAILED.unknown_face(name), tone: "bad" };
    case "liveness":
      return { title: `${name}, turn your head to your ${view.turn}`, detail: "", tone: "ask" };
    case "id":
      return view.id_check === "badge"
        ? {
            title: `${name}, hold up your badge`,
            detail: "Keep it flat, beside your face.",
            tone: "ask",
          }
        : { title: `${name}, show your ID card`, detail: "", tone: "ask" };
    case "failed":
      return { ...FAILED[view.problem ?? "liveness_failed"](name), tone: "bad" };
    case "done": {
      const result = view.result;
      if (result?.action === "out") {
        return {
          title: `Goodbye, ${name}`,
          detail: `You left at ${clock(result.check_out)}.`,
          tone: "good",
        };
      }
      if (result?.action === "already") {
        return {
          title: `You're already in, ${name}`,
          detail: `You arrived at ${clock(result.check_in)}.`,
          tone: "good",
        };
      }
      const late = result?.status === "late" ? " You are late today." : "";
      return {
        title: `Welcome, ${name}`,
        detail: result ? `You arrived at ${clock(result.check_in)}.${late}` : "You are checked in.",
        tone: "good",
      };
    }
    default:
      return {
        title: enrolled ? "Look at the camera to check in" : "No one is enrolled yet",
        detail: enrolled ? "" : "Unlock this screen, then enrol faces from the People page.",
        tone: "calm",
      };
  }
}

function Door() {
  const camera = useCamera(true);
  const { grab, ready } = camera;
  const [session, setSession] = useState<Session | null>(null);
  const [view, setView] = useState<DoorView | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [unlocking, setUnlocking] = useState(false);

  const connect = useCallback(async () => {
    const opened = await api<Session>("/kiosk/cameras", "POST");
    setSession(opened);
    return opened;
  }, []);

  // One frame at a time: the next is sent only when the last has been answered.
  useEffect(() => {
    if (!ready) return;
    let live = true;
    (async () => {
      let current: Session | null = null;
      while (live) {
        try {
          current ??= await connect();
          const picture = await grab(640);
          if (picture && live) {
            const next = await api<DoorView>(
              `/kiosk/cameras/${current.camera}/frame`,
              "POST",
              picture,
            );
            if (!live) return;
            setView(next);
            setTrouble(null);
          }
          await wait(FRAME_GAP);
        } catch (error) {
          if (!live) return;
          // The server restarted or forgot this screen: open a new one.
          if (error instanceof ApiError && error.status === 410) {
            current = null;
            continue;
          }
          setView(null);
          setTrouble((error as Error).message);
          await wait(2000);
        }
      }
    })();
    return () => {
      live = false;
    };
  }, [ready, grab, connect]);

  useWakeLock();
  const say = words(view, session?.enrolled ?? true);
  useVoice(session?.voice ?? false, view, say);
  const result = view?.step === "done" ? view.result : null;

  return (
    <main className={`door tone-${trouble ? "bad" : say.tone}`}>
      <div className="door-camera">
        <video ref={camera.video} muted playsInline />
        <FaceFrame video={camera.video} box={view?.box ?? null} />
        {view?.step === "liveness" && (
          // The picture is mirrored, so a person's own left is on the left of the screen.
          <span className={`turn turn-${view.turn}`} aria-hidden="true">
            {view.turn === "left" ? <ArrowLeft /> : <ArrowRight />}
          </span>
        )}
        {camera.error && (
          <div className="viewfinder-note">
            <p>{camera.error}</p>
            <button onClick={camera.retry}>Try again</button>
          </div>
        )}
      </div>
      <div className="door-panel">
        <header>
          <span>{session?.organisation}</span>
          <button
            className="icon-button"
            aria-label="Unlock this screen"
            onClick={() => setUnlocking(true)}
          >
            <LockOpen size={20} />
          </button>
        </header>
        <div className="door-say" aria-live="assertive">
          {result && (
            <Mark status={result.status} left={result.action === "out"} size={104} title="" />
          )}
          <h1>{trouble ? "The door is paused" : say.title}</h1>
          <p>{trouble ?? say.detail}</p>
        </div>
        <Clock />
      </div>
      {unlocking && <Unlock onClose={() => setUnlocking(false)} />}
    </main>
  );
}

/** Corner marks around the face, placed over a video that fills its box ("object-fit: cover"). */
function FaceFrame({
  video,
  box,
}: {
  video: React.RefObject<HTMLVideoElement | null>;
  box: DoorView["box"];
}) {
  const source = video.current;
  if (!box || !source?.videoWidth) return null;
  const { clientWidth: w, clientHeight: h, videoWidth, videoHeight } = source;
  const scale = Math.max(w / videoWidth, h / videoHeight);
  const [fullW, fullH] = [videoWidth * scale, videoHeight * scale];
  const [bx, by, bw, bh] = box;
  const grow = 0.12;
  const left = (1 - bx - bw - bw * grow) * fullW - (fullW - w) / 2; // mirrored
  const top = (by - bh * grow) * fullH - (fullH - h) / 2;
  return (
    <div
      className="face-frame"
      style={{
        transform: `translate(${left}px, ${top}px)`,
        width: bw * (1 + 2 * grow) * fullW,
        height: bh * (1 + 2 * grow) * fullH,
      }}
    />
  );
}

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="door-clock">
      <time>{now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</time>
      <span>
        {now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}
      </span>
    </div>
  );
}

function Unlock({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState("");
  const { busy, error, submit } = useAction();
  return (
    <Dialog title="Unlock this screen" onClose={onClose}>
      <form
        onSubmit={submit(async () => {
          await api("/auth/unlock", "POST", { password });
          if (document.fullscreenElement) await document.exitFullscreen();
          window.history.replaceState(null, "", "/");
          window.location.reload();
        })}
      >
        <Field label="Your password">
          <input
            type="password"
            autoComplete="current-password"
            required
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <Problem error={error} />
        <footer className="actions">
          <button className="primary" disabled={busy}>
            Unlock
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

function useVoice(on: boolean, view: DoorView | null, say: Words) {
  const last = useRef("");
  const speaks = !!view && ["unknown", "liveness", "id", "done", "failed"].includes(view.step);
  // Someone still standing there after checking in is not greeted again.
  const silent = !on || !speaks || (view.step === "done" && !view.result);
  useEffect(() => {
    if (!view || view.step === "idle") last.current = "";
    if (silent || say.title === last.current || !window.speechSynthesis) return;
    last.current = say.title;
    window.speechSynthesis.cancel();
    const line = new SpeechSynthesisUtterance(say.title);
    line.lang = "en-GB";
    window.speechSynthesis.speak(line);
  }, [silent, view, say.title]);
}

function useWakeLock() {
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    const hold = () => {
      if (document.visibilityState !== "visible") return;
      navigator.wakeLock?.request("screen").then(
        (held) => {
          lock = held;
        },
        () => {}, // not supported or battery saver: the screen may dim
      );
    };
    hold();
    document.addEventListener("visibilitychange", hold);
    return () => {
      document.removeEventListener("visibilitychange", hold);
      void lock?.release();
    };
  }, []);
}
