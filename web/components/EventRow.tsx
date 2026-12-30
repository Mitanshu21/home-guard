"use client";

import { EVENT_LABEL, type HgEvent, media } from "@/lib/api";
import { KindBadge, StatusText, timeAgo } from "./ui";

export function EventRow({ e, onOpen }: { e: HgEvent; onOpen?: (e: HgEvent) => void }) {
  const body = (
    <>
      <div className="aspect-video w-32 shrink-0 overflow-hidden rounded-md bg-black">
        {/* biome-ignore lint/performance/noImgElement: authenticated media from the API */}
        {e.snapshot && <img src={media(e.snapshot)} alt="" className="h-full w-full object-cover" />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <KindBadge kind={e.kind}>{EVENT_LABEL[e.kind]}</KindBadge>
          {e.severity === "critical" && <span className="text-xs font-semibold text-danger">CRITICAL</span>}
          {!e.acknowledged_at && e.status !== "suppressed" && <span className="size-2 rounded-full bg-detect" title="New" />}
        </div>
        <div className="mt-1 truncate font-medium">{e.title}</div>
        <div className="text-xs text-neutral-500">
          {e.camera_name} · {timeAgo(e.created_at)} · {Math.round(e.confidence * 100)}% · <StatusText status={e.status} />
        </div>
      </div>
    </>
  );
  const cls = "flex w-full items-center gap-4 rounded-lg p-2 text-left hover:bg-white/5";
  return onOpen ? (
    <button type="button" onClick={() => onOpen(e)} className={cls}>
      {body}
    </button>
  ) : (
    <div className={cls}>{body}</div>
  );
}
