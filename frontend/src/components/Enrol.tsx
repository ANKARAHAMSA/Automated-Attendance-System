import { Check, ImageUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, refresh } from "../api";
import { CameraPicker, useCamera } from "./camera";
import { Dialog, Problem } from "./ui";

const STEPS = [
  { pose: "front", ask: "Look straight at the camera" },
  { pose: "left", ask: "Turn your head a little to your left" },
  { pose: "right", ask: "Now a little to your right" },
  { pose: "front", ask: "Straight ahead once more" },
] as const;

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Takes four good pictures by itself, telling the person what to change until each one passes. */
export function Enrol({
  person,
  onClose,
}: {
  person: { id: number; name: string };
  onClose: () => void;
}) {
  const [step, setStep] = useState(0);
  const [hint, setHint] = useState("");
  const [stopped, setStopped] = useState<ApiError | null>(null);
  const [similar, setSimilar] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const done = step >= STEPS.length;
  const camera = useCamera(!done);
  const { grab, ready } = camera;

  useEffect(() => {
    if (!ready || done || stopped) return;
    let live = true;
    (async () => {
      await wait(900); // time to read the instruction and get into position
      while (live) {
        const picture = await grab(960);
        if (picture && live) {
          try {
            const url = `/people/${person.id}/faces?pose=${STEPS[step].pose}&allow_similar=${similar}`;
            await api(url, "POST", picture);
            void refresh();
            if (live) {
              setHint("");
              setStep(step + 1);
            }
            return;
          } catch (error) {
            if (!live) return;
            if (error instanceof ApiError && error.status === 422) setHint(error.message);
            else return setStopped(error as ApiError);
          }
        }
        await wait(250);
      }
    })();
    return () => {
      live = false;
    };
  }, [ready, step, done, stopped, similar, grab, person.id]);

  const upload = async (files: FileList | null) => {
    let added = 0;
    for (const picked of files ?? []) {
      try {
        const body = new Blob([picked], { type: "image/jpeg" });
        await api(`/people/${person.id}/faces?pose=any&allow_similar=${similar}`, "POST", body);
        added += 1;
      } catch (error) {
        const { status, message } = error as ApiError;
        setStopped(new ApiError(status, `${picked.name}: ${message}`));
        break;
      }
    }
    if (added) await refresh();
    if (added && added === files?.length) setStep(STEPS.length);
    if (file.current) file.current.value = "";
  };

  const looksLikeSomeone = stopped?.status === 409 && stopped.message.includes("looks like");

  return (
    <Dialog title={`Enrol ${person.name}`} onClose={onClose} wide>
      {done ? (
        <div className="enrol-done">
          <Check size={40} aria-hidden="true" />
          <p>The door now knows {person.name}.</p>
          <button className="primary" onClick={onClose}>
            Done
          </button>
        </div>
      ) : (
        <>
          <div className="viewfinder">
            <video ref={camera.video} muted playsInline />
            {camera.error && (
              <div className="viewfinder-note">
                <p>{camera.error}</p>
                <button onClick={camera.retry}>Try again</button>
              </div>
            )}
          </div>
          <div className="enrol-say" aria-live="polite">
            <strong>{STEPS[step].ask}</strong>
            <span>{stopped ? "Paused." : hint || "Hold still. The picture takes itself."}</span>
          </div>
          <div
            className="enrol-steps"
            role="img"
            aria-label={`${step} of ${STEPS.length} pictures taken`}
          >
            {STEPS.map((_, index) => (
              <i key={index} className={index < step ? "on" : ""} />
            ))}
          </div>
          {stopped && (
            <div className="stopped">
              <Problem error={stopped} />
              <button
                onClick={() => {
                  if (looksLikeSomeone) setSimilar(true);
                  setStopped(null);
                }}
              >
                {looksLikeSomeone ? "Enrol anyway" : "Try again"}
              </button>
            </div>
          )}
          <footer className="actions">
            <button className="plain" onClick={() => file.current?.click()}>
              <ImageUp size={18} aria-hidden="true" /> Use photos instead
            </button>
            <input
              ref={file}
              type="file"
              accept="image/*"
              multiple
              hidden
              aria-label="Photos of this person"
              onChange={(e) => void upload(e.target.files)}
            />
            <CameraPicker camera={camera} />
          </footer>
        </>
      )}
    </Dialog>
  );
}
