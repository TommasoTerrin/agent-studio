"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { measureSheets, overflowWarning, type SheetMeasurement } from "@/lib/sheets";
import type { Preview } from "./types";

/** Script-less, like the CV preview: the document is inert either way. */
const PREVIEW_SANDBOX =
  "allow-same-origin allow-modals allow-popups allow-popups-to-escape-sandbox";

export type PreviewState = "current" | "outdated" | "saved";

const NOTE: Record<PreviewState, string> = {
  current: "This is the CV the draft would save.",
  outdated: "The draft changed since this preview: preview again before saving.",
  saved: "Saved: this preview is now the live CV.",
};

function Sheet({
  caption,
  title,
  src,
  srcDoc,
}: {
  caption: string;
  title: string;
  src?: string;
  srcDoc?: string;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const source = srcDoc ?? src ?? "";
  // A measurement belongs to the document it measured: a new preview never shows the old warning.
  const [measured, setMeasured] = useState<{ source: string; value: SheetMeasurement } | null>(
    null,
  );

  const measure = useCallback(() => {
    const doc = frame.current?.contentDocument;
    if (!doc || !doc.body) return;
    try {
      setMeasured({ source, value: measureSheets(doc) });
    } catch {
      setMeasured(null);
    }
  }, [source]);

  // The page is server-rendered, so the frame can finish loading before hydration attaches
  // onLoad; in that case the load event is never seen.
  useEffect(() => {
    const doc = frame.current?.contentDocument;
    if (doc && doc.readyState === "complete" && doc.URL !== "about:blank") measure();
  }, [measure]);

  const measurement = measured && measured.source === source ? measured.value : null;
  const warning = overflowWarning(measurement);
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="text-sm font-medium">{caption}</figcaption>
      {warning ? (
        <p
          role="status"
          className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
        >
          {warning}
        </p>
      ) : null}
      <iframe
        ref={frame}
        title={title}
        src={src}
        srcDoc={srcDoc}
        sandbox={PREVIEW_SANDBOX}
        onLoad={measure}
        className="h-[70vh] min-h-[28rem] w-full rounded-md border border-border bg-white"
      />
    </figure>
  );
}

/**
 * The draft preview: the current CV beside the CV the draft would render (both inert frames) and
 * the list of fields the draft changes. `srcDoc` is never inserted into this page's DOM.
 */
export function PreviewPanel({ preview, state }: { preview: Preview; state: PreviewState }) {
  return (
    <section
      aria-labelledby="preview-heading"
      className="rounded-md border border-border bg-surface p-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="preview-heading" className="font-heading text-2xl">
          Preview changes
        </h2>
        <p className="text-sm text-muted-foreground">{NOTE[state]}</p>
      </div>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        {/* The version in the URL makes the frame reload after a save. */}
        <Sheet caption="Current" title="Current CV" src={`/api/v1/cv?v=${preview.version}`} />
        <Sheet caption="After edits" title="CV with the draft changes" srcDoc={preview.html} />
      </div>
      <div className="mt-6">
        <h3 className="font-heading text-xl">
          {preview.changes.length === 1
            ? "1 changed field"
            : `${preview.changes.length} changed fields`}
        </h3>
        {preview.changes.length === 0 ? (
          <p className="mt-2 text-sm text-muted-foreground">
            No changes: the draft matches the saved profile.
          </p>
        ) : (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Fields changed by this draft</caption>
              <thead>
                <tr className="text-left text-xs text-muted-foreground">
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Field
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Current
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    After
                  </th>
                </tr>
              </thead>
              <tbody>
                {preview.changes.map((change) => (
                  <tr key={change.path} className="border-t border-border align-top">
                    <th scope="row" className="py-2.5 pr-4 text-left font-normal">
                      {change.label}
                      <span className="mt-0.5 block font-mono text-xs text-muted-foreground">
                        {change.path}
                      </span>
                    </th>
                    <td className="py-2.5 pr-4 whitespace-pre-wrap text-muted-foreground">
                      {change.before ?? <span className="italic">empty</span>}
                    </td>
                    <td className="py-2.5 whitespace-pre-wrap">
                      {change.after ?? <span className="italic text-muted-foreground">removed</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {preview.new_ids.length > 0 ? (
          <p className="mt-3 text-sm text-muted-foreground">
            New ids: {preview.new_ids.map((item) => `${item.path} → ${item.id}`).join(", ")}
          </p>
        ) : null}
      </div>
    </section>
  );
}
