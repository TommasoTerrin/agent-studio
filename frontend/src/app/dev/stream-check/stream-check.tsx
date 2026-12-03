"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";

type Row = { text: string; atMs: number };
type Status = "idle" | "running" | "done" | "error";

export function StreamCheck() {
  const [rows, setRows] = useState<Row[]>([]);
  const [status, setStatus] = useState<Status>("idle");

  async function start() {
    setRows([]);
    setStatus("running");
    const startedAt = performance.now();
    try {
      const response = await fetch("/api/v1/system/stream-check", {
        headers: { accept: "text/event-stream" },
        cache: "no-store",
      });
      if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);

      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";
        const atMs = Math.round(performance.now() - startedAt);
        const arrived = frames
          .map((frame) => frame.split("\n").find((line) => line.startsWith("data: ")))
          .filter((line): line is string => Boolean(line) && line !== "data: {}")
          .map((line) => ({ text: line.slice("data: ".length), atMs }));
        if (arrived.length) setRows((previous) => [...previous, ...arrived]);
      }
      setStatus("done");
    } catch {
      setStatus("error");
    }
  }

  return (
    <div className="mt-8">
      <Button onClick={start} disabled={status === "running"}>
        {status === "running" ? "Streaming…" : "Start check"}
      </Button>
      <ol className="mt-6 divide-y divide-border border-y border-border font-mono text-sm" aria-live="polite">
        {rows.map((row, index) => (
          <li key={index} className="flex justify-between gap-4 py-2">
            <span>{row.text}</span>
            <span className="text-muted-foreground">{row.atMs} ms</span>
          </li>
        ))}
      </ol>
      {status === "done" ? (
        <p className="mt-4 text-sm text-muted-foreground">Stream finished.</p>
      ) : null}
      {status === "error" ? (
        <p role="alert" className="mt-4 text-sm text-destructive">
          The stream could not be read. Check that the backend is running and that ENVIRONMENT is
          not production.
        </p>
      ) : null}
    </div>
  );
}
