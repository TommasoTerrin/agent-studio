"use client";

import { CheckIcon, CopyIcon, TriangleAlertIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  DRAFT_LIMITS,
  fetchSavedState,
  savePlan,
  type DraftExercise,
  type ExerciseKind,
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
function targetLine(exercise: DraftExercise): string {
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

/** The editable text of one exercise: every value is a string, empty until the user fills it. */
type EditExercise = {
  name: string;
  notes: string;
  sets: string;
  reps_min: string;
  reps_max: string;
  seconds: string;
  load_kg: string;
  rest_s: string;
};

const text = (value: number | string | null): string => (value === null ? "" : String(value));

function toEdit(exercise: DraftExercise): EditExercise {
  return {
    name: exercise.name,
    notes: exercise.notes ?? "",
    sets: text(exercise.sets),
    reps_min: text(exercise.reps_min),
    reps_max: text(exercise.reps_max),
    seconds: text(exercise.seconds),
    load_kg: text(exercise.load_kg),
    rest_s: text(exercise.rest_s),
  };
}

/** A typed number or `null` when empty; `NaN` when the text is not a number. */
function parse(raw: string): number | null {
  const cleaned = raw.trim().replace(",", ".");
  if (!cleaned) return null;
  return Number(cleaned);
}

/** The required values still empty, checked here as well so Save stays disabled until filled. */
function missingFields(edit: EditExercise, kind: ExerciseKind): MissingField[] {
  const gaps: MissingField[] = [];
  if (!edit.sets.trim()) gaps.push("sets");
  if (kind === "time") {
    if (!edit.seconds.trim()) gaps.push("seconds");
  } else if (!edit.reps_min.trim()) {
    gaps.push("reps_min");
  }
  return gaps;
}

function toExercise(edit: EditExercise, kind: ExerciseKind): DraftExercise {
  const notes = edit.notes.trim();
  const number = (raw: string) => {
    const value = parse(raw);
    return value === null || Number.isNaN(value) ? null : value;
  };
  return {
    name: edit.name.trim(),
    notes: notes || null,
    kind,
    sets: number(edit.sets),
    reps_min: kind === "reps" ? number(edit.reps_min) : null,
    reps_max: kind === "reps" ? number(edit.reps_max) : null,
    seconds: kind === "time" ? number(edit.seconds) : null,
    load_kg: number(edit.load_kg),
    rest_s: number(edit.rest_s),
  };
}

function rangeProblem(raw: string, limits: { min: number; max: number }, whole: boolean): string {
  const value = parse(raw);
  if (value === null) return "";
  if (Number.isNaN(value)) return "Enter a number.";
  if (whole && !Number.isInteger(value)) return "Use a whole number.";
  if (value < limits.min || value > limits.max) {
    return `Between ${limits.min} and ${limits.max}.`;
  }
  return "";
}

/** Client-side problems keyed like the API's 422 field errors (`exercises.3.reps_min`). */
function validateEdits(edits: EditExercise[], kinds: ExerciseKind[]): Record<string, string> {
  const found: Record<string, string> = {};
  edits.forEach((edit, index) => {
    const kind = kinds[index];
    const key = (field: string) => `exercises.${index}.${field}`;
    if (!edit.name.trim()) found[key("name")] = "Name the exercise.";
    else if (edit.name.trim().length > DRAFT_LIMITS.name.max) {
      found[key("name")] = `${DRAFT_LIMITS.name.max} characters at most.`;
    }
    if (edit.notes.trim().length > DRAFT_LIMITS.notes.max) {
      found[key("notes")] = `${DRAFT_LIMITS.notes.max} characters at most.`;
    }
    const checks: [string, string, { min: number; max: number }, boolean][] = [
      ["sets", edit.sets, DRAFT_LIMITS.sets, true],
    ];
    if (kind === "time") checks.push(["seconds", edit.seconds, DRAFT_LIMITS.seconds, true]);
    if (kind === "reps") {
      checks.push(["reps_min", edit.reps_min, DRAFT_LIMITS.reps, true]);
      checks.push(["reps_max", edit.reps_max, DRAFT_LIMITS.reps, true]);
    }
    checks.push(["load_kg", edit.load_kg, DRAFT_LIMITS.load, false]);
    checks.push(["rest_s", edit.rest_s, DRAFT_LIMITS.rest, true]);
    for (const [field, raw, limits, whole] of checks) {
      const problem = rangeProblem(raw, limits, whole);
      if (problem) found[key(field)] = problem;
    }
    if (kind === "reps" && edit.reps_max.trim() && edit.reps_min.trim()) {
      const low = parse(edit.reps_min);
      const high = parse(edit.reps_max);
      if (low !== null && high !== null && high < low) {
        found[key("reps_max")] = "Must not be below the minimum reps.";
      }
    }
  });
  return found;
}

type Props = {
  data: WorkoutDraftData;
  /** False while the chat is running another draft: the draft cannot be saved mid-run. */
  idle?: boolean;
};

export function WorkoutDraftCard({ data, idle = true }: Props) {
  const router = useRouter();
  const { draft } = data;
  const kinds = draft.exercises.map((exercise) => exercise.kind);
  // Unique per run, so two draft cards in one conversation never share input ids.
  const idPrefix = `ex-${data.run_id}`;
  const [edits, setEdits] = useState<EditExercise[]>(() => draft.exercises.map(toEdit));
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

  const exercises = edits.map((edit, index) => toExercise(edit, kinds[index]));
  const gapsPerExercise = edits.map((edit, index) => missingFields(edit, kinds[index]));
  const missingCount = gapsPerExercise.reduce((total, gaps) => total + gaps.length, 0);
  const problems = validateEdits(edits, kinds);
  const hasProblems = Object.keys(problems).length > 0;
  const blocked = missingCount > 0 || hasProblems;

  function update(index: number, field: keyof EditExercise, value: string) {
    setEdits((current) =>
      current.map((item, i) => (i === index ? { ...item, [field]: value } : item)),
    );
    if (failure) setFailure(null);
  }

  function problemFor(index: number, field: string): string | undefined {
    const key = `exercises.${index}.${field}`;
    return problems[key] ?? failure?.fields[key];
  }

  async function handleSave() {
    if (saving || blocked || !idle) return;
    setSaving(true);
    setFailure(null);
    const result = await savePlan(data.run_id, { title: draft.title, exercises });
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
        <h3 className="mt-0.5 text-xl leading-snug break-words">{saved?.title ?? draft.title}</h3>
      </header>

      <ol className="divide-y divide-border">
        {edits.map((edit, index) => {
          const kind = kinds[index];
          const gaps = gapsPerExercise[index];
          const exercise = exercises[index];
          // Once saved, the card shows the plan as stored, not the draft or local edits.
          const stored = saved?.exercises[index];
          return (
            <li key={index} data-testid="draft-exercise" className="flex flex-col gap-2 px-4 py-3">
              {saved ? (
                <SavedExercise
                  exercise={stored ?? exercise}
                  complete={stored !== undefined || gaps.length === 0}
                />
              ) : (
                <>
                  <div className="flex flex-col gap-1">
                    <Label htmlFor={`${idPrefix}-${index}-name`} className="text-muted-foreground">
                      Exercise {index + 1}
                    </Label>
                    <Input
                      id={`${idPrefix}-${index}-name`}
                      value={edit.name}
                      onChange={(event) => update(index, "name", event.target.value)}
                      aria-invalid={problemFor(index, "name") ? true : undefined}
                      aria-describedby={problemFor(index, "name") ? `${idPrefix}-${index}-name-error` : undefined}
                      className="font-medium"
                    />
                    {problemFor(index, "name") ? (
                      <p id={`${idPrefix}-${index}-name-error`} className="text-sm text-destructive">
                        {problemFor(index, "name")}
                      </p>
                    ) : null}
                  </div>

                  <div className="grid grid-cols-2 gap-x-3 gap-y-2 sm:grid-cols-3">
                    <NumberField
                      id={`${idPrefix}-${index}-sets`}
                      label="Sets"
                      value={edit.sets}
                      onChange={(value) => update(index, "sets", value)}
                      problem={problemFor(index, "sets")}
                    />
                    {kind === "time" ? (
                      <NumberField
                        id={`${idPrefix}-${index}-seconds`}
                        label="Seconds"
                        value={edit.seconds}
                        onChange={(value) => update(index, "seconds", value)}
                        problem={problemFor(index, "seconds")}
                      />
                    ) : (
                      <>
                        <NumberField
                          id={`${idPrefix}-${index}-reps-min`}
                          label="Min reps"
                          value={edit.reps_min}
                          onChange={(value) => update(index, "reps_min", value)}
                          problem={problemFor(index, "reps_min")}
                        />
                        <NumberField
                          id={`${idPrefix}-${index}-reps-max`}
                          label="Max reps"
                          value={edit.reps_max}
                          onChange={(value) => update(index, "reps_max", value)}
                          problem={problemFor(index, "reps_max")}
                        />
                      </>
                    )}
                    <NumberField
                      id={`${idPrefix}-${index}-load`}
                      label="Load (kg)"
                      value={edit.load_kg}
                      onChange={(value) => update(index, "load_kg", value)}
                      problem={problemFor(index, "load_kg")}
                      placeholder="none"
                    />
                    <NumberField
                      id={`${idPrefix}-${index}-rest`}
                      label="Rest (s)"
                      value={edit.rest_s}
                      onChange={(value) => update(index, "rest_s", value)}
                      problem={problemFor(index, "rest_s")}
                      placeholder="none"
                    />
                  </div>

                  <div className="flex flex-col gap-1">
                    <Label htmlFor={`${idPrefix}-${index}-notes`} className="font-normal text-muted-foreground">
                      Notes
                    </Label>
                    <Input
                      id={`${idPrefix}-${index}-notes`}
                      value={edit.notes}
                      onChange={(event) => update(index, "notes", event.target.value)}
                      aria-invalid={problemFor(index, "notes") ? true : undefined}
                      aria-describedby={
                        problemFor(index, "notes") ? `${idPrefix}-${index}-notes-error` : undefined
                      }
                      placeholder="Optional"
                    />
                    {problemFor(index, "notes") ? (
                      <p id={`${idPrefix}-${index}-notes-error`} className="text-sm text-destructive">
                        {problemFor(index, "notes")}
                      </p>
                    ) : null}
                  </div>

                  {gaps.length > 0 ? (
                    <p
                      data-testid="draft-missing"
                      className="inline-flex items-center gap-1.5 self-start rounded-md bg-destructive/10 px-2 py-1 text-sm text-destructive"
                    >
                      <TriangleAlertIcon aria-hidden className="size-3.5" />
                      Missing: {gaps.map((field) => FIELD_LABELS[field]).join(", ")}
                    </p>
                  ) : null}
                </>
              )}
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
          <p
            role="alert"
            data-testid="draft-error"
            className="mb-3 border-l-2 border-destructive pl-3 text-sm text-destructive"
          >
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
              disabled={saving || !idle || blocked}
              onClick={() => void handleSave()}
            >
              {saving ? "Saving…" : "Save plan"}
            </Button>
            <p className="text-sm text-muted-foreground">
              {missingCount > 0
                ? `Fill the ${missingCount === 1 ? "missing value" : `${missingCount} missing values`} to save the plan.`
                : hasProblems
                  ? "Fix the highlighted values to save the plan."
                  : "Saving is free and creates the tracker link."}
            </p>
          </div>
        )}
      </footer>
    </article>
  );
}

function NumberField({
  id,
  label,
  value,
  onChange,
  problem,
  placeholder,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  problem: string | undefined;
  placeholder?: string;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <Label htmlFor={id} className="font-normal text-muted-foreground">
        {label}
      </Label>
      <Input
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        inputMode="decimal"
        autoComplete="off"
        placeholder={placeholder}
        className="tabular-nums"
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? `${id}-error` : undefined}
      />
      {problem ? (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {problem}
        </p>
      ) : null}
    </div>
  );
}

/** The plan is immutable once saved: the card shows what was saved instead of inputs. */
function SavedExercise({ exercise, complete }: { exercise: DraftExercise; complete: boolean }) {
  const rest = exercise.rest_s !== null && exercise.rest_s > 0 ? `rest ${exercise.rest_s} s` : null;
  return (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h4 className="font-medium break-words">{exercise.name}</h4>
        {/* Only a fallback without the stored plan can be incomplete: never show a half-empty
            target line. */}
        {complete ? (
          <p className="tabular-nums text-sm text-muted-foreground">{targetLine(exercise)}</p>
        ) : null}
      </div>
      {exercise.notes ? (
        <p className="max-w-[60ch] text-sm text-muted-foreground break-words">{exercise.notes}</p>
      ) : null}
      {rest ? <p className="text-sm text-muted-foreground">{rest}</p> : null}
    </>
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
