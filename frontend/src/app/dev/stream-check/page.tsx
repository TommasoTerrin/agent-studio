import type { Metadata } from "next";
import { StreamCheck } from "./stream-check";

export const metadata: Metadata = { title: "Streaming check" };

// Temporary development page, removed once the chat UI proves streaming itself.
export default function StreamCheckPage() {
  return (
    <section className="max-w-2xl">
      <h1 className="text-4xl sm:text-5xl">Streaming check</h1>
      <p className="mt-4 text-muted-foreground">
        Reads <code className="font-mono text-sm">/api/v1/system/stream-check</code> through this
        site&apos;s proxy. Events should appear about one second apart, not all at once.
      </p>
      <StreamCheck />
    </section>
  );
}
