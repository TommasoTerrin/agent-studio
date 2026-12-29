"use client";

import { ExternalLinkIcon, PrinterIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { measureSheets, overflowWarning, type SheetMeasurement } from "@/lib/sheets";

const CV_URL = "/api/v1/cv";

export function CvPreview() {
  const frame = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [printFallback, setPrintFallback] = useState(false);
  const [measurement, setMeasurement] = useState<SheetMeasurement | null>(null);

  function measure() {
    const doc = frame.current?.contentDocument;
    if (!doc || !doc.body) return;
    try {
      setMeasurement(measureSheets(doc));
    } catch {
      setMeasurement(null);
    }
  }

  // The page is server-rendered, so the frame can finish loading before hydration attaches
  // onLoad; in that case the load event is never seen and the placeholder would stay.
  useEffect(() => {
    const doc = frame.current?.contentDocument;
    if (doc && doc.readyState === "complete" && doc.URL !== "about:blank") {
      setLoaded(true);
      measure();
    }
  }, []);

  const warning = overflowWarning(measurement);

  function print() {
    const target = frame.current?.contentWindow;
    if (target) {
      target.focus();
      target.print();
    } else {
      setPrintFallback(true);
    }
  }

  return (
    <section aria-label="CV preview" className="mt-6">
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" onClick={print}>
          <PrinterIcon aria-hidden /> Print / Save as PDF
        </Button>
        <a
          href={CV_URL}
          target="_blank"
          rel="noopener"
          className={buttonVariants({ variant: "outline", size: "sm" }) + " no-underline"}
        >
          <ExternalLinkIcon aria-hidden /> Open in new tab
        </a>
        <p className="text-sm text-muted-foreground">
          Choose A4 and default margins; “Save as PDF” keeps the links.
        </p>
      </div>
      {printFallback ? (
        <p role="status" className="mt-3 text-sm">
          Printing from here is not available in this browser. Use “Open in new tab” and the
          browser&apos;s print command.
        </p>
      ) : null}
      {warning ? (
        <p
          role="status"
          className="mt-3 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
        >
          {warning}
        </p>
      ) : null}
      <div className="relative mt-4 h-[70vh] min-h-[28rem] overflow-hidden rounded-md border border-border bg-muted">
        {loaded ? null : (
          // pointer-events-none: never block scrolling of the frame underneath.
          <p className="pointer-events-none absolute inset-0 grid place-items-center text-sm text-muted-foreground">
            Loading CV…
          </p>
        )}
        {/* No allow-scripts: the document is inert and its CSP forbids scripts. allow-popups lets
            profile links open in a new tab from the preview. */}
        <iframe
          ref={frame}
          title="CV"
          src={CV_URL}
          sandbox="allow-same-origin allow-modals allow-popups allow-popups-to-escape-sandbox"
          onLoad={() => {
            setLoaded(true);
            measure();
          }}
          className="size-full border-0 bg-white"
        />
      </div>
    </section>
  );
}
