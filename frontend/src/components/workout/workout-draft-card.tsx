"use client";

import { CheckIcon, CopyIcon, TriangleAlertIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  fetchSavedState,
  savePlan,
  type DraftExercise,
  type MissingField,
  type PlanOut,
  type SaveFailure,
  type WorkoutDraftData,
} from "@/lib/workouts";

const FIELD_LABELS: Record<MissingField, string> = {
  sets: "sets",
  reps_min: "reps",
  seconds: "seconds",
};

function kg(value: number): string {
  return `${value.toLocaleString("en", { maximumFractionDigits: 2 })} kg`;
}

/** The planned target of one exercise as one line: `4 × 8–10 @ 60 kg`, `3 × 45 s`, `3 × 10`. */
export function targetLine(exercise: DraftExercise): string {
  const sets = exercise.sets !== null ? String(exercise.sets) : "?";
  if (exercise.kind === "time") {
    const seconds = exercise.seconds !== null ? `${exercise.seconds} s` : "?";
    return `${sets} × ${seconds}`;
  }
  let reps = "?";
  if (exercise.reps_min !== null) {
    const high = exercise.reps_max ?? exercise.reps_min;
    reps = high !== exercise.reps_min ? `${exercise.reps_min}–${high}` : String(exercise.reps_min);
  }
  const load = exercise.load_kg !== null ? ` @ ${kg(exercise.load_kg)}` : "";
  return `${sets} × ${reps}${load}`;
}

function restLine(exercise: DraftExercise): string | null {
  return exercise.rest_s !== null && exercise.rest_s > 0 ? `rest ${exercise.rest_s} s` : null;
}

type Props = {
  data: WorkoutDraftData;
  /** False while the chat is running another draft: the draft cannot be saved mid-run. */
  idle?: boolean;
};

export function WorkoutDraftCard({ data, idle = true }: Props) {
  const router = useRouter();
  const { draft } = data;
  const [saved, setSaved] = useState<PlanOut | null>(null);
  const [checking, setChecking] = useState(true);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<SaveFailure | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    void fetchSavedState(data.run_id).then((state) => {
      if (!active) return;
      if (state?.saved && state.plan) setSaved(state.plan);
      setChecking(false);
    });
    return () => {
      active = false;
    };
  }, [data.run_id]);

  const missing = data.missing;
  const missingCount = missing.length;
  const missingFor = (index: number) =>
    missing.filter((item) => item.exercise === index).map((item) => item.field);

  async function handleSave() {
    if (saving || missingCount > 0) return;
    setSaving(true);
    setFailure(null);
    const result = await savePlan(data.run_id, { title: draft.title, exercises: draft.exercises });
    setSaving(false);
    if (result.ok) {
      setSaved(result.plan);
      router.refresh();
    } else {
      setFailure(result.failure);
    }
  }

  async function copy(link: string) {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${link}`);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard blocked: the link is still visible and selectable.
    }
  }

  return (
    <article
      data-testid="draft-card"
      className="w-full rounded-xl border border-border bg-surface"
      aria-label={`Draft plan: ${draft.title}`}
    >
      <header className="border-b border-border px-4 py-3">
        <p className="text-sm text-muted-foreground">Draft plan</p>
        <h3 className="mt-0.5 text-xl leading-snug break-words">{draft.title}</h3>
      </header>

      <ol className="divide-y divide-border">
        {draft.exercises.map((exercise, index) => {
          const gaps = missingFor(index);
          const rest = restLine(exercise);
          return (
            <li key={index} data-testid="draft-exercise" className="px-4 py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <h4 className="font-medium break-words">{exercise.name}</h4>
                <p className="tabular-nums text-sm text-muted-foreground">{targetLine(exercise)}</p>
              </div>
              {exercise.notes ? (
                <p className="mt-1 max-w-[60ch] text-sm text-muted-foreground break-words">
                  {exercise.notes}
                </p>
              ) : null}
              {rest ? <p className="mt-1 text-sm text-muted-foreground">{rest}</p> : null}
              {gaps.length > 0 ? (
                <p
                  data-testid="draft-missing"
                  className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-destructive/10 px-2 py-1 text-sm text-destructive"
                >
                  <TriangleAlertIcon aria-hidden className="size-3.5" />
                  Missing: {gaps.map((field) => FIELD_LABELS[field]).join(", ")}
                </p>
              ) : null}
            </li>
          );
        })}
      </ol>

      {data.remarks.length > 0 ? (
        <section className="border-t border-border px-4 py-3" aria-label="Remarks">
          <h4 className="text-sm font-medium">Not in the plan</h4>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
            {data.remarks.map((remark, index) => (
              <li key={index} className="break-words">
                {remark}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <footer className="border-t border-border px-4 py-3">
        {failure ? (
          <p role="alert" className="mb-3 border-l-2 border-destructive pl-3 text-sm text-destructive">
            {failure.message}
          </p>
        ) : null}
        {saved ? (
          <SavedFooter plan={saved} copied={copied} onCopy={() => void copy(saved.link)} />
        ) : checking ? (
          <p className="text-sm text-muted-foreground">Checking whether this draft was saved…</p>
        ) : (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button
              type="button"
              size="lg"
              className="px-4"
              data-testid="draft-save"
              disabled={saving || !idle || missingCount > 0}
              onClick={() => void handleSave()}
            >
              {saving ? "Saving…" : "Save plan"}
            </Button>
            <p className="text-sm text-muted-foreground">
              {missingCount > 0
                ? `Fill the ${missingCount === 1 ? "missing value" : `${missingCount} missing values`} to save the plan.`
                : "Saving is free and creates the tracker link."}
            </p>
          </div>
        )}
      </footer>
    </article>
  );
}

function SavedFooter({
  plan,
  copied,
  onCopy,
}: {
  plan: PlanOut;
  copied: boolean;
  onCopy: () => void;
}) {
  const path = typeof window === "undefined" ? plan.link : `${window.location.origin}${plan.link}`;
  return (
    <div data-testid="draft-saved" className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p className="inline-flex items-center gap-1.5 text-sm font-medium text-primary">
        <CheckIcon aria-hidden className="size-4" />
        Saved
      </p>
      <a
        data-testid="draft-link"
        href={plan.link}
        className="min-w-0 text-sm break-all text-primary underline"
      >
        {path}
      </a>
      <Button type="button" variant="outline" size="sm" data-testid="copy-link" onClick={onCopy}>
        {copied ? (
          <>
            <CheckIcon aria-hidden /> Copied
          </>
        ) : (
          <>
            <CopyIcon aria-hidden /> Copy link
          </>
        )}
      </Button>
    </div>
  );
}
