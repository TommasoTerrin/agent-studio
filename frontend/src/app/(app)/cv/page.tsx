import type { Metadata } from "next";
import { CvPreview } from "@/components/cv/cv-preview";
import { CvEditor } from "@/components/cv/editor/editor";
import type { EditorState } from "@/components/cv/editor/types";
import { ReadOnlyNotice } from "@/components/cv/read-only-notice";
import { backendGet, backendStatus } from "@/lib/backend";

export const metadata: Metadata = { title: "CV" };

function readmeUrl(): string {
  const repo = process.env.NEXT_PUBLIC_REPO_URL;
  if (!repo) return "#use-your-own-cv";
  return `${repo.replace(/\/$/, "")}#use-your-own-cv`;
}

export default async function CvPage() {
  // Administrators get the editor state; everyone else gets 403/404 here and only the CV below.
  const edit = await backendGet<EditorState>("/api/v1/profile/edit");
  if (edit.data?.editable) return <CvEditor initial={edit.data} />;

  const status = edit.data ? 200 : await backendStatus("/api/v1/cv");
  // Read-only reasons: the state endpoint's reason for administrators, or the refusal itself.
  const reason = edit.data
    ? edit.data.reason
    : edit.status === 403
      ? "admin_only"
      : edit.status === 404
        ? "unavailable"
        : null;
  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-8">
      <h1 className="font-heading text-3xl tracking-tight">CV</h1>
      <p className="mt-2 max-w-prose text-muted-foreground">
        Your CV, rendered from the candidate profile on two A4 pages.
      </p>
      {status === 200 && reason ? <ReadOnlyNotice reason={reason} readmeUrl={readmeUrl()} /> : null}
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
