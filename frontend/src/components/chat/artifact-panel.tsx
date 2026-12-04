"use client";

import { DownloadIcon, PrinterIcon, XIcon } from "lucide-react";
import { useRef, useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import type { ArtifactData } from "@/lib/studio";

export function ArtifactPanel({
  artifact,
  onClose,
}: {
  artifact: ArtifactData;
  onClose: () => void;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [printFallback, setPrintFallback] = useState(false);
  const base = `/api/v1/artifacts/${artifact.id}`;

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
    <section
      aria-label={`Preview: ${artifact.title}`}
      className="fixed inset-0 z-40 flex flex-col bg-background lg:static lg:inset-auto lg:z-auto lg:w-[46%] lg:max-w-3xl lg:shrink-0 lg:border-l lg:border-border"
    >
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-3">
        <h2 className="min-w-0 flex-1 truncate font-heading text-lg" title={artifact.title}>
          {artifact.title}
        </h2>
        <a
          href={`${base}/download`}
          className={buttonVariants({ variant: "outline", size: "sm" }) + " no-underline"}
        >
          <DownloadIcon aria-hidden /> Download
        </a>
        <Button type="button" variant="outline" size="sm" onClick={print}>
          <PrinterIcon aria-hidden /> Print
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          onClick={onClose}
          aria-label="Close preview"
        >
          <XIcon aria-hidden />
        </Button>
      </header>
      {printFallback ? (
        <p role="status" className="border-b border-border px-4 py-2 text-sm">
          Printing from here is not available in this browser.{" "}
          <a
            href={`${base}/content`}
            target="_blank"
            rel="noopener"
            className="text-primary underline"
          >
            Open the document in a new tab
          </a>{" "}
          and use the browser&apos;s print command.
        </p>
      ) : null}
      <div className="relative min-h-0 flex-1 bg-muted">
        {loaded ? null : (
          <p className="absolute inset-0 grid place-items-center text-sm text-muted-foreground">
            Loading document…
          </p>
        )}
        {/* No allow-scripts: the document is inert, and the response CSP forbids scripts as well. */}
        <iframe
          ref={frame}
          title={artifact.title}
          src={`${base}/content`}
          sandbox="allow-same-origin allow-modals"
          onLoad={() => setLoaded(true)}
          className="size-full border-0 bg-white"
        />
      </div>
    </section>
  );
}
