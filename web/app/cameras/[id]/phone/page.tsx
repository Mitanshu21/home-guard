"use client";

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

const FPS = 5;
const WIDTH = 640;

type State = { kind: "idle" } | { kind: "live" } | { kind: "reconnecting" } | { kind: "error"; message: string };

/**
 * Turns the browser's camera into a home-guard camera: frames go over a websocket to the API as JPEGs.
 * Browsers only allow camera access on HTTPS (or localhost), and pause it when the page is in the background.
 */
export default function PhoneCamera() {
  const { id } = useParams<{ id: string }>();
  const video = useRef<HTMLVideoElement>(null);
  const sent = useRef(0);
  const [count, setCount] = useState(0);
  const [state, setState] = useState<State>({ kind: "idle" });
  const [secure, setSecure] = useState(true);
  const stop = useRef<() => void>(() => {});

  useEffect(() => {
    setSecure(window.isSecureContext);
    const t = setInterval(() => setCount(sent.current), 1000);
    return () => {
      clearInterval(t);
      stop.current();
    };
  }, []);

  async function start() {
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1280 } },
        audio: false,
      });
      const el = video.current;
      if (!el) return;
      el.srcObject = media;
      await el.play();
      const lock = await navigator.wakeLock?.request("screen").catch(() => null);
      const canvas = document.createElement("canvas");
      let ws: WebSocket | undefined;
      let closed = false;

      const connect = () => {
        ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/push/${id}`);
        ws.onopen = () => setState({ kind: "live" });
        ws.onclose = (e) => {
          if (closed) return;
          if (e.code === 4004) return setState({ kind: "error", message: "This camera isn't set up as a phone camera." });
          setState({ kind: "reconnecting" });
          setTimeout(connect, 2000);
        };
      };
      connect();

      const timer = setInterval(() => {
        if (ws?.readyState !== WebSocket.OPEN || ws.bufferedAmount > 1_000_000 || !el.videoWidth) return; // skip frames on a slow network
        canvas.width = WIDTH;
        canvas.height = Math.round((WIDTH * el.videoHeight) / el.videoWidth);
        canvas.getContext("2d")?.drawImage(el, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          (blob) => {
            if (blob && ws?.readyState === WebSocket.OPEN) {
              ws.send(blob);
              sent.current += 1;
            }
          },
          "image/jpeg",
          0.7,
        );
      }, 1000 / FPS);

      stop.current = () => {
        closed = true;
        clearInterval(timer);
        ws?.close();
        for (const track of media.getTracks()) track.stop();
        void lock?.release();
        setState({ kind: "idle" });
      };
    } catch (e) {
      setState({ kind: "error", message: e instanceof Error ? e.message : "Camera unavailable" });
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">Use this phone as a camera</h1>
      {!secure && (
        <p className="card border-danger/40 p-3 text-sm text-danger">
          This page isn't on HTTPS, so the browser won't share the camera. Open home-guard through its HTTPS address (see the README), or
          use an IP camera app instead.
        </p>
      )}
      <video ref={video} muted playsInline className="aspect-video w-full rounded-lg bg-black object-cover" />
      <div className="flex items-center justify-between text-sm">
        <span className={state.kind === "live" ? "text-detect" : state.kind === "error" ? "text-danger" : "text-neutral-400"}>
          {state.kind === "idle" && "Not streaming"}
          {state.kind === "live" && `Streaming · ${count} frames sent`}
          {state.kind === "reconnecting" && "Connection lost, reconnecting…"}
          {state.kind === "error" && state.message}
        </span>
        {state.kind === "idle" || state.kind === "error" ? (
          <button type="button" className="btn-primary" onClick={start}>
            Start camera
          </button>
        ) : (
          <button type="button" className="btn" onClick={() => stop.current()}>
            Stop
          </button>
        )}
      </div>
      <ul className="list-disc space-y-1 pl-5 text-sm text-neutral-500">
        <li>Keep this page open and the screen on. Browsers pause the camera when you switch apps or lock the phone.</li>
        <li>Plug the phone in, and mount it high, looking down at the room.</li>
        <li>For an always-on camera, an IP camera app is more reliable than a browser tab.</li>
      </ul>
    </div>
  );
}
