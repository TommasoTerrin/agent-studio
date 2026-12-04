import type { Metadata } from "next";
import { getSession } from "@/lib/session";

export const metadata: Metadata = { title: "Studio" };

export default async function StudioPage() {
  const session = await getSession();
  const credits = session?.credits ?? 0;
  return (
    <section className="max-w-2xl">
      <h1 className="text-4xl sm:text-5xl">Welcome back</h1>
      <p className="mt-4 text-muted-foreground">
        You have {credits} {credits === 1 ? "credit" : "credits"}. Each agent run costs one. The chat that spends
        them arrives in a later release.
      </p>
    </section>
  );
}
