"use client";

import { HistoryIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { editorState, previewDraft, saveDraft } from "./api";
import { HistoryDrawer } from "./history";
import { PreviewPanel, type PreviewState } from "./preview";
import { RewriteProvider, type RewriteContextValue } from "./proposals";
import {
  EducationSection,
  ExperienceSection,
  HeadlineSection,
  LanguagesSection,
  PracticesSection,
  ProjectsSection,
  SkillsSection,
  SummarySection,
} from "./sections";
import {
  assignedIds,
  draftHasTarget,
  draftSignature,
  draftText,
  errorLookup,
  type Draft,
  type EditorState,
  type Preview,
  type Problems,
} from "./types";
import { useProposals } from "./use-proposals";

type Banner = {
  kind: "error" | "conflict" | "status";
  text: string;
  details?: string[];
};

/**
 * The CV editor: the profile draft in eight sections, a preview of the rendered CV against the
 * current one, and Save. Save is enabled only after a successful preview of exactly this draft,
 * because the preview is what validates the draft against the file on disk.
 */
export function CvEditor({ initial }: { initial: EditorState }) {
  const [draft, setDraft] = useState<Draft>(initial.profile);
  const [version, setVersion] = useState(initial.version);
  const [savedSignature, setSavedSignature] = useState(() =>
    draftSignature(initial.profile),
  );
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewedSignature, setPreviewedSignature] = useState<string | null>(
    null,
  );
  const [problems, setProblems] = useState<Problems>({});
  const [banner, setBanner] = useState<Banner | null>(null);
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState<"preview" | "save" | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const anchor = useRef<HTMLDivElement>(null);

  const notice = useCallback(
    (text: string) => setBanner({ kind: "status", text }),
    [],
  );
  const conflictNotice = useCallback((now: string | null) => {
    setConflict(true);
    setBanner({
      kind: "conflict",
      text: `The profile changed on disk${now ? ` (now ${now})` : ""}. Reload to get the latest version.`,
    });
  }, []);
  const proposals = useProposals({
    draft,
    setDraft,
    version,
    onNotice: notice,
    onConflict: conflictNotice,
  });
  const rewrite = useMemo<RewriteContextValue>(
    () => ({
      entries: proposals.entries,
      cost: initial.proposal_cost,
      version,
      running: proposals.running,
      hasTarget: (target) => draftHasTarget(draft, target),
      draftText: (target) => draftText(draft, target),
      start: proposals.start,
      accept: proposals.accept,
      reject: proposals.reject,
    }),
    [
      proposals.entries,
      proposals.running,
      proposals.start,
      proposals.accept,
      proposals.reject,
      initial.proposal_cost,
      version,
      draft,
    ],
  );

  const signature = draftSignature(draft);
  const dirty = signature !== savedSignature;
  const upToDate = preview !== null && previewedSignature === signature;
  const previewState: PreviewState = upToDate
    ? "current"
    : preview && previewedSignature === null && !dirty
      ? "saved"
      : "outdated";
  const canSave = upToDate && busy === null && !conflict;
  const assigned = assignedIds(preview, upToDate);
  const errorAt = useMemo(() => errorLookup(problems), [problems]);

  // Bring a fresh preview into view (the button lives in the side rail, the panel at the top).
  useEffect(() => {
    if (preview)
      anchor.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [preview]);

  async function runPreview() {
    setBusy("preview");
    setBanner(null);
    const current = draft;
    const currentSignature = draftSignature(current);
    const result = await previewDraft(current);
    setBusy(null);
    if (!result.ok) {
      setPreview(null);
      setPreviewedSignature(null);
      setProblems(result.problems);
      if (result.code === "profile_conflict") {
        setConflict(true);
        setBanner({ kind: "conflict", text: result.message });
      } else {
        setBanner({
          kind: "error",
          text: result.message,
          details: result.general,
        });
      }
      return;
    }
    setProblems({});
    setPreview(result.data);
    setPreviewedSignature(currentSignature);
  }

  async function runSave() {
    if (!upToDate || conflict || busy !== null) return;
    setBusy("save");
    setBanner(null);
    const result = await saveDraft(version, draft);
    if (!result.ok) {
      setBusy(null);
      setProblems(result.problems);
      if (result.code === "profile_conflict") {
        setConflict(true);
        setBanner({ kind: "conflict", text: result.message });
        return;
      }
      setBanner({
        kind: "error",
        text: result.message,
        details: result.general,
      });
      return;
    }
    // The saved file is the new draft: it carries the ids the save assigned. Keeping the old
    // draft would send new items without an id again and retire the first ones.
    const saved = await editorState();
    if (!saved.ok) {
      window.location.reload();
      return;
    }
    setBusy(null);
    setDraft(saved.data.profile);
    setVersion(saved.data.version);
    setSavedSignature(draftSignature(saved.data.profile));
    setPreviewedSignature(null);
    setBanner({
      kind: "status",
      text: `Saved. The CV is now version ${result.data.version}; the previous file is in the history folder.`,
    });
  }

  const sectionProps = {
    profile: draft,
    onChange: setDraft,
    limits: initial.limits,
    errorAt,
    assigned,
    disabled: busy === "save",
  };

  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-8">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">CV</h1>
          <p className="mt-2 max-w-prose text-muted-foreground">
            Edit the candidate profile that renders the CV. Edits stay a draft
            until you preview and save them; each save keeps the replaced file
            in the history folder.
          </p>
        </div>
        <p className="flex items-baseline gap-2 text-sm text-muted-foreground">
          Version <span className="font-mono text-foreground">{version}</span>
        </p>
      </div>

      {banner ? (
        <div
          role={banner.kind === "status" ? "status" : "alert"}
          className={cn(
            "mt-6 rounded-md border px-4 py-3 text-sm",
            banner.kind === "status"
              ? "border-border bg-secondary text-secondary-foreground"
              : "border-destructive/40 bg-destructive/5",
          )}
        >
          <p>{banner.text}</p>
          {banner.details && banner.details.length > 0 ? (
            <ul className="mt-1 list-disc pl-5">
              {banner.details.map((detail) => (
                <li key={detail}>{detail}</li>
              ))}
            </ul>
          ) : null}
          {banner.kind === "conflict" ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-2"
              onClick={() => window.location.reload()}
            >
              Reload the editor
            </Button>
          ) : null}
        </div>
      ) : null}

      <div ref={anchor} className="scroll-mt-4">
        {preview ? (
          <div className="mt-6">
            <PreviewPanel preview={preview} state={previewState} />
          </div>
        ) : null}
      </div>

      <div className="mt-8 grid gap-8 lg:grid-cols-[minmax(0,1fr)_16rem]">
        <RewriteProvider value={rewrite}>
          <div className="order-2 flex min-w-0 flex-col gap-10 lg:order-1">
            <HeadlineSection {...sectionProps} />
            <SummarySection {...sectionProps} />
            <ExperienceSection {...sectionProps} />
            <ProjectsSection {...sectionProps} />
            <SkillsSection {...sectionProps} />
            <EducationSection {...sectionProps} />
            <LanguagesSection {...sectionProps} />
            <PracticesSection {...sectionProps} />
          </div>
        </RewriteProvider>
        <aside
          aria-label="Save and preview"
          className="order-1 flex h-fit flex-col gap-3 rounded-md border border-border bg-surface p-4 lg:order-2 lg:sticky lg:top-6"
        >
          <Button
            type="button"
            variant="outline"
            className="h-10 w-full"
            disabled={busy !== null || conflict}
            onClick={runPreview}
          >
            {busy === "preview"
              ? "Previewing…"
              : preview
                ? "Preview again"
                : "Preview changes"}
          </Button>
          <Button
            type="button"
            className="h-10 w-full"
            disabled={!canSave}
            onClick={runSave}
          >
            {busy === "save" ? "Saving…" : "Save"}
          </Button>
          <p className="text-xs text-muted-foreground">
            Save stays disabled until the draft has been previewed as it is now.
            A preview writes nothing and costs no credits.
          </p>
          <Button
            type="button"
            variant="outline"
            className="h-9 w-full justify-center"
            onClick={() => setHistoryOpen(true)}
          >
            <HistoryIcon aria-hidden /> History
          </Button>
          <dl className="flex flex-col gap-1 border-t border-border pt-3 text-sm">
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">Draft</dt>
              <dd>{dirty ? "Unsaved changes" : "Saved"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">Preview</dt>
              <dd>
                {upToDate ? "Up to date" : preview ? "Out of date" : "None yet"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-muted-foreground">Version</dt>
              <dd className="font-mono">{version}</dd>
            </div>
          </dl>
        </aside>
      </div>

      {historyOpen ? (
        <HistoryDrawer
          history={initial.history}
          version={version}
          onClose={() => setHistoryOpen(false)}
          onConflict={conflictNotice}
        />
      ) : null}
    </div>
  );
}
