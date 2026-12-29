import type { Kind, Subject, Zone } from "@/lib/api";

export type Box = [subject: Subject, conf: number, x1: number, y1: number, x2: number, y2: number];
export interface Frame {
  at: number; // when the detector received the picture, on this browser's performance clock
  boxes: Box[];
  alerts: string[];
}

export const ZONE_COLOR: Record<Kind, string> = { furniture: "#ffaa00", surface: "#00c8ff", danger: "#ff3c3c" };
const HOLD_MS = 1000; // without a newer frame, keep showing the last boxes this long

const middle = (b: Box) => [(b[2] + b[4]) / 2, (b[3] + b[5]) / 2];

/** Boxes at time `at`: between two analysed frames each box glides to the nearest one of its kind in the next frame. */
export function boxesAt(frames: Frame[], at: number): { boxes: Box[]; alerts: string[] } {
  const next = frames.findIndex((f) => f.at > at);
  const a = next === -1 ? frames.at(-1) : frames[next - 1];
  if (!a || at - a.at > HOLD_MS) return { boxes: [], alerts: [] };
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
  return { boxes, alerts: a.alerts };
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

/** Zones, boxes and alert banners over a picture that fills w × h. */
export function draw(c: CanvasRenderingContext2D, w: number, h: number, zones: Zone[], boxes: Box[], alerts: string[]) {
  c.lineWidth = 2;
  for (const z of zones) {
    if (!z.enabled) continue;
    const color = ZONE_COLOR[z.kind];
    c.beginPath();
    for (const [x, y] of z.points) c.lineTo(x * w, y * h);
    c.closePath();
    c.globalAlpha = 0.18;
    c.fillStyle = color;
    c.fill();
    c.globalAlpha = 1;
    c.strokeStyle = color;
    c.stroke();
    tag(c, z.name, Math.min(...z.points.map((p) => p[0])) * w, Math.min(...z.points.map((p) => p[1])) * h, color);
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
