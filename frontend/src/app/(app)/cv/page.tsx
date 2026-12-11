import type { Metadata } from "next";
import { CvPreview } from "@/components/cv/cv-preview";
import { backendStatus } from "@/lib/backend";

export const metadata: Metadata = { title: "CV" };

export default async function CvPage() {
  const status = await backendStatus("/api/v1/cv");
  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-8">
      <h1 className="font-heading text-3xl tracking-tight">CV</h1>
      <p className="mt-2 max-w-prose text-muted-foreground">
        Your CV, rendered from the candidate profile on two A4 pages.
      </p>
      {status === 200 ? (
        <CvPreview />
      ) : (
        <p role="status" className="mt-8 rounded-md border border-border bg-muted px-4 py-3">
          No CV is available. The configured profile is not published to this account, or the
          backend could not be reached.
        </p>
      )}
    </div>
  );
}
