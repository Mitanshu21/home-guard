import type { Kind, Subject, Zone } from "@/lib/api";

export type Box = [subject: Subject, conf: number, x1: number, y1: number, x2: number, y2: number];
export interface Frame {
  at: number; // when the detector received the picture, on this browser's performance clock
  boxes: Box[];
  alerts: string[];
  zones: LiveZone[];
}
/** Where a zone is in one frame, and whether the detector has lost sight of it. */
export type LiveZone = [id: string, lost: 0 | 1, corners: number[]]; // x, y, x, y… in 1/10000

export const ZONE_COLOR: Record<Kind, string> = { furniture: "#ffaa00", surface: "#00c8ff", danger: "#ff3c3c" };
const LOST_COLOR = "#b4b4b4";
const HOLD_MS = 1000; // without a newer frame, keep showing the last boxes this long

const middle = (b: Box) => [(b[2] + b[4]) / 2, (b[3] + b[5]) / 2];

/** Boxes and zones at time `at`: between two analysed frames each box glides to the nearest one of its kind in the next. */
export function overlayAt(frames: Frame[], at: number): Omit<Frame, "at"> {
  const next = frames.findIndex((f) => f.at > at);
  const a = next === -1 ? frames.at(-1) : frames[next - 1];
  if (!a || at - a.at > HOLD_MS) return { boxes: [], alerts: [], zones: a?.zones ?? [] };
  const b = frames[next];
  if (next === -1 || !b) return a;
  const k = (at - a.at) / (b.at - a.at);
  const free = [...b.boxes];
  const boxes = a.boxes.map((box) => {
    const [x = 0, y = 0] = middle(box);
    let best = -1;
    let nearest = Math.max(box[4] - box[2], box[5] - box[3]); // further than its own size is something else
    free.forEach((f, i) => {
      const [fx = 0, fy = 0] = middle(f);
      const d = Math.hypot(fx - x, fy - y);
      if (f[0] === box[0] && d < nearest) [best, nearest] = [i, d];
    });
    const to = best === -1 ? undefined : free.splice(best, 1)[0];
    if (!to) return box;
    const mix = (i: 2 | 3 | 4 | 5) => box[i] + (to[i] - box[i]) * k;
    return [box[0], box[1], mix(2), mix(3), mix(4), mix(5)] as Box;
  });
  const zones = a.zones.map((z): LiveZone => {
    const to = b.zones.find((n) => n[0] === z[0])?.[2];
    return to?.length === z[2].length ? [z[0], z[1], z[2].map((v, i) => v + ((to[i] ?? v) - v) * k)] : z;
  });
  return { boxes, alerts: a.alerts, zones };
}

function tag(c: CanvasRenderingContext2D, text: string, x: number, y: number, color: string, size = 12) {
  c.font = `600 ${size}px system-ui, sans-serif`;
  const w = c.measureText(text).width + 10;
  const top = Math.max(0, y - size - 8);
  c.fillStyle = color;
  c.fillRect(x, top, w, size + 8);
  c.fillStyle = "#0f0f0f";
  c.fillText(text, x + 5, top + size + 2);
}

/** Zones, boxes and alert banners over a picture that fills w × h. `zones` are the stored ones, `now` says where they are. */
export function draw(c: CanvasRenderingContext2D, w: number, h: number, zones: Zone[], now: Omit<Frame, "at">) {
  const { boxes, alerts } = now;
  c.lineWidth = 2;
  for (const z of zones) {
    if (!z.enabled) continue;
    const live = now.zones.find((n) => n[0] === z.id);
    const lost = live?.[1] === 1;
    const flat = live ? live[2].map((v) => v / 10000) : z.points.flat();
    const xs = flat.filter((_, i) => i % 2 === 0).map((x) => x * w);
    const ys = flat.filter((_, i) => i % 2 === 1).map((y) => y * h);
    if (Math.max(...xs) < 0 || Math.min(...xs) > w || Math.max(...ys) < 0 || Math.min(...ys) > h) continue; // out of view
    const color = lost ? LOST_COLOR : ZONE_COLOR[z.kind];
    c.beginPath();
    xs.forEach((x, i) => {
      c.lineTo(x, ys[i] ?? 0);
    });
    c.closePath();
    c.globalAlpha = lost ? 0 : 0.18;
    c.fillStyle = color;
    c.fill();
    c.globalAlpha = 1;
    c.strokeStyle = color;
    c.setLineDash(lost ? [8, 6] : []);
    c.stroke();
    c.setLineDash([]);
    tag(c, lost ? `${z.name}: lost, last seen here` : z.name, Math.max(0, Math.min(...xs)), Math.min(...ys), color);
  }
  for (const [subject, conf, x1, y1, x2, y2] of boxes) {
    c.strokeStyle = "#50e678";
    c.lineWidth = 3;
    c.strokeRect(x1 * w, y1 * h, (x2 - x1) * w, (y2 - y1) * h);
    tag(c, `${subject.toUpperCase()} ${Math.round(conf * 100)}%`, x1 * w, y1 * h, "#50e678");
  }
  alerts.forEach((text, i) => {
    tag(c, `ALERT  ${text}`, 12, 40 + i * 32, "#ff3c3c", 15);
  });
}
