import { useCallback, useEffect, useRef, useState } from "react";

const CAMERA_KEY = "attendance-camera";

function explain(error: unknown): string {
  if (!navigator.mediaDevices) {
    return "Browsers only allow the camera on this computer (localhost) or over HTTPS.";
  }
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") {
    return "The camera is blocked. Allow it in the browser's address bar, then try again.";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return "No camera found. Connect one, then try again.";
  }
  if (name === "NotReadableError")
    return "Another app is using the camera. Close it, then try again.";
  return "The camera could not start. Unplug it and plug it back in, then try again.";
}

export function useCamera(on: boolean) {
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [device, setDevice] = useState(() => localStorage.getItem(CAMERA_KEY) ?? "");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!on) return;
    let stream: MediaStream | null = null;
    let cancelled = false;
    setError(null);
    setReady(false);
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            width: { ideal: 1280 },
            height: { ideal: 720 },
            // Not "exact": if the remembered camera is unplugged, use another one.
            ...(device ? { deviceId: { ideal: device } } : { facingMode: "user" }),
          },
        });
        if (cancelled || !video.current) {
          for (const track of stream.getTracks()) track.stop();
          return;
        }
        stream.getVideoTracks()[0].addEventListener("ended", () => {
          setReady(false);
          setError("The camera was disconnected. Connect it, then try again.");
        });
        video.current.srcObject = stream;
        await video.current.play();
        if (cancelled) return;
        setReady(true);
        const all = await navigator.mediaDevices.enumerateDevices();
        if (!cancelled) setDevices(all.filter((d) => d.kind === "videoinput"));
      } catch (caught) {
        if (!cancelled) setError(explain(caught));
      }
    })();
    return () => {
      cancelled = true;
      for (const track of stream?.getTracks() ?? []) track.stop();
    };
  }, [on, device, attempt]);

  /** The current picture as a JPEG, not mirrored, or null if there is none yet. */
  const grab = useCallback((width = 640): Promise<Blob | null> => {
    const source = video.current;
    if (!source || source.readyState < 2 || !source.videoWidth) return Promise.resolve(null);
    canvas.current ??= document.createElement("canvas");
    const scale = Math.min(1, width / source.videoWidth);
    canvas.current.width = Math.round(source.videoWidth * scale);
    canvas.current.height = Math.round(source.videoHeight * scale);
    canvas.current
      .getContext("2d")
      ?.drawImage(source, 0, 0, canvas.current.width, canvas.current.height);
    return new Promise((resolve) => canvas.current?.toBlob(resolve, "image/jpeg", 0.85));
  }, []);

  const choose = (id: string) => {
    localStorage.setItem(CAMERA_KEY, id);
    setDevice(id);
  };

  return {
    video,
    error,
    ready,
    grab,
    devices,
    device,
    choose,
    retry: () => setAttempt((n) => n + 1),
  };
}

export type Camera = ReturnType<typeof useCamera>;

export function CameraPicker({ camera }: { camera: Camera }) {
  if (camera.devices.length < 2) return null;
  return (
    <select
      aria-label="Camera"
      value={camera.device || camera.devices[0].deviceId}
      onChange={(event) => camera.choose(event.target.value)}
    >
      {camera.devices.map((d, index) => (
        <option key={d.deviceId} value={d.deviceId}>
          {d.label || `Camera ${index + 1}`}
        </option>
      ))}
    </select>
  );
}
