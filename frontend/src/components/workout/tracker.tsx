"use client";

import { CheckIcon } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  DRAFT_LIMITS,
  finishSession,
  logSet,
  startSession,
  undoLastSet,
  type ExerciseKind,
  type TrackerExercise,
  type TrackerResult,
  type TrackerState,
} from "@/lib/workouts";

function kg(value: number): string {
  return `${value.toLocaleString("en", { maximumFractionDigits: 2 })} kg`;
}

/** A logged set as one phrase: `8 × 60 kg`, `12 reps`, `45 s`, `45 s · 10 kg`. */
function describeSet(
  set: { reps: number | null; seconds: number | null; load_kg: number | null },
  kind: ExerciseKind,
): string {
  const load = set.load_kg !== null ? ` · ${kg(set.load_kg)}` : "";
  if (kind === "time") return `${set.seconds ?? 0} s${load}`;
  if (set.load_kg !== null) return `${set.reps ?? 0} × ${kg(set.load_kg)}`;
  return `${set.reps ?? 0} reps`;
}

/** The plan's target for one exercise: `4 × 8 @ 60 kg`, `3 × 45 s`, `4 × 8–10 @ 60 kg`. */
function targetOf(exercise: TrackerExercise): string {
  const sets = exercise.sets !== null ? String(exercise.sets) : "?";
  if (exercise.kind === "time") {
    return `${sets} × ${exercise.seconds !== null ? `${exercise.seconds} s` : "?"}`;
  }
  let reps = "?";
  if (exercise.reps_min !== null) {
    const high = exercise.reps_max ?? exercise.reps_min;
    reps = high !== exercise.reps_min ? `${exercise.reps_min}–${high}` : String(exercise.reps_min);
  }
  const load = exercise.load_kg !== null ? ` @ ${kg(exercise.load_kg)}` : "";
  return `${sets} × ${reps}${load}`;
}

function restOf(exercise: TrackerExercise): string | null {
  return exercise.rest_s !== null && exercise.rest_s > 0 ? `rest ${exercise.rest_s} s` : null;
}

/** One planned set of an exercise: `8 @ 60 kg`, `8–10 @ 60 kg`, `45 s`. */
function perSetTarget(exercise: TrackerExercise): string {
  const load = exercise.load_kg !== null ? ` @ ${kg(exercise.load_kg)}` : "";
  if (exercise.kind === "time") {
    return `${exercise.seconds !== null ? `${exercise.seconds} s` : "?"}${load}`;
  }
  if (exercise.reps_min === null) return `?${load}`;
  const high = exercise.reps_max ?? exercise.reps_min;
  const reps = high !== exercise.reps_min ? `${exercise.reps_min}–${high}` : String(exercise.reps_min);
  return `${reps}${load}`;
}

function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString("en", { hour: "2-digit", minute: "2-digit" });
}

/** A typed number or `null` when empty; `NaN` when the text is not a number. */
function parse(raw: string): number | null {
  const cleaned = raw.trim().replace(",", ".");
  if (!cleaned) return null;
  return Number(cleaned);
}

type Run = (action: () => Promise<TrackerResult>, onSuccess?: () => void) => void;

export function Tracker({ token, initial }: { token: string; initial: TrackerState }) {
  const [state, setState] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);

  const run: Run = (action, onSuccess) => {
    if (busy) return;
    setBusy(true);
    void action().then((result) => {
      setBusy(false);
      if (result.ok) {
        setState(result.state);
        setNotice(null);
        onSuccess?.();
      } else {
        setNotice(result.message);
      }
    });
  };

  const active = state.session !== null;

  return (
    <div data-workspace className="flex min-h-0 flex-1 flex-col">
      <div className="mx-auto w-full max-w-xl px-4 py-6 sm:px-6 sm:py-10">
        <header className="flex flex-col gap-2">
          <p className="text-sm text-muted-foreground">Workout tracker</p>
          <h1 className="text-2xl leading-snug break-words sm:text-3xl">{state.title}</h1>
          {state.session ? (
            <p className="text-sm text-muted-foreground">
              In progress since{" "}
              <time dateTime={state.session.started_at} suppressHydrationWarning>
                {timeOf(state.session.started_at)}
              </time>
            </p>
          ) : finished ? (
            <p role="status" data-testid="session-finished" className="text-sm text-primary">
              Session finished. Start a new one whenever you are ready.
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">
              Start a session to tick off your sets as you do them.
            </p>
          )}
          {notice ? (
            <p
              role="alert"
              className="mt-2 border-l-2 border-destructive pl-3 text-sm text-destructive"
            >
              {notice}
            </p>
          ) : null}
        </header>

        {!active ? (
          <Button
            type="button"
            size="lg"
            data-testid="start-session"
            className="mt-5 h-12 w-full text-base"
            disabled={busy}
            onClick={() => run(() => startSession(token), () => setFinished(false))}
          >
            {finished ? "Start a new session" : "Start session"}
          </Button>
        ) : null}

        <div className="mt-6 flex flex-col gap-4">
          {state.exercises.map((exercise) => (
            <ExerciseBlock
              key={exercise.id}
              token={token}
              exercise={exercise}
              active={active}
              busy={busy}
              run={run}
            />
          ))}
        </div>

        {active ? (
          <Button
            type="button"
            variant="outline"
            size="lg"
            data-testid="finish-session"
            className="mt-6 h-12 w-full text-base"
            disabled={busy}
            onClick={() => run(() => finishSession(token), () => setFinished(true))}
          >
            Finish session
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function ExerciseBlock({
  token,
  exercise,
  active,
  busy,
  run,
}: {
  token: string;
  exercise: TrackerExercise;
  active: boolean;
  busy: boolean;
  run: Run;
}) {
  const planned = exercise.sets ?? 0;
  const logged = exercise.logged;
  const nextNo = exercise.next.set_no;
  const rest = restOf(exercise);
  const remaining = Array.from(
    { length: Math.max(0, planned - nextNo) },
    (_, index) => nextNo + 1 + index,
  );

  return (
    <section
      data-testid="tracker-exercise"
      className="rounded-xl border border-border bg-surface"
      aria-label={exercise.name}
    >
      <header className="px-4 py-3">
        <h2 className="text-xl leading-snug break-words">{exercise.name}</h2>
        <p className="mt-1 text-sm tabular-nums text-muted-foreground">
          {targetOf(exercise)}
          {rest ? ` · ${rest}` : ""}
        </p>
        {exercise.last_time ? (
          <p data-testid="last-time" className="text-sm text-muted-foreground">
            Last time: {describeSet(exercise.last_time, exercise.kind)}
          </p>
        ) : null}
        {exercise.notes ? (
          <p className="mt-1 max-w-[60ch] text-sm text-muted-foreground break-words">
            {exercise.notes}
          </p>
        ) : null}
      </header>

      {logged.length > 0 || active || planned > 0 ? (
        <ul className="border-t border-border">
          {logged.map((set, index) => (
            <li
              key={set.set_no}
              data-testid="logged-set"
              className="flex min-h-12 items-center justify-between gap-3 border-b border-border px-4 py-2 last:border-b-0"
            >
              <span className="flex min-w-0 items-center gap-3">
                <span
                  aria-hidden
                  className="grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-primary"
                >
                  <CheckIcon className="size-4" />
                </span>
                <span className="min-w-0 text-sm">
                  <span className="font-medium">Set {set.set_no}</span>
                  <span className="ml-2 tabular-nums text-muted-foreground">
                    {describeSet(set, exercise.kind)}
                  </span>
                </span>
              </span>
              {active && index === logged.length - 1 ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-9 shrink-0"
                  aria-label={`Undo set ${set.set_no}`}
                  disabled={busy}
                  onClick={() => run(() => undoLastSet(token, exercise.id))}
                >
                  Undo
                </Button>
              ) : null}
            </li>
          ))}

          {active ? (
            <NextSetRow
              key={nextNo}
              token={token}
              exercise={exercise}
              nextNo={nextNo}
              extra={nextNo > planned}
              busy={busy}
              run={run}
            />
          ) : (
            Array.from({ length: planned }, (_, index) => index + 1).map((setNo) => (
              <li
                key={setNo}
                className="flex min-h-11 items-center gap-3 border-b border-border px-4 py-2 text-sm text-muted-foreground last:border-b-0"
              >
                <span aria-hidden className="size-6 shrink-0 rounded-full border border-border" />
                <span>
                  Set {setNo} · <span className="tabular-nums">{perSetTarget(exercise)}</span>
                </span>
              </li>
            ))
          )}

          {remaining.map((setNo) => (
            <li
              key={setNo}
              className="flex min-h-11 items-center gap-3 border-b border-border px-4 py-2 text-sm text-muted-foreground last:border-b-0"
            >
              <span aria-hidden className="size-6 shrink-0 rounded-full border border-border" />
              <span>
                Set {setNo} · <span className="tabular-nums">{perSetTarget(exercise)}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function NextSetRow({
  token,
  exercise,
  nextNo,
  extra,
  busy,
  run,
}: {
  token: string;
  exercise: TrackerExercise;
  nextNo: number;
  extra: boolean;
  busy: boolean;
  run: Run;
}) {
  const kind = exercise.kind;
  const prefill = kind === "time" ? exercise.next.seconds : exercise.next.reps;
  const [amount, setAmount] = useState(prefill === null ? "" : String(prefill));
  const [load, setLoad] = useState(exercise.next.load_kg === null ? "" : String(exercise.next.load_kg));
  const [error, setError] = useState<string | null>(null);

  const amountLabel = kind === "time" ? "Seconds" : "Reps";
  const limits = kind === "time" ? DRAFT_LIMITS.seconds : DRAFT_LIMITS.reps;
  const amountId = `${exercise.id}-amount`;
  const loadId = `${exercise.id}-load`;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const count = parse(amount);
    if (count === null || Number.isNaN(count) || !Number.isInteger(count)) {
      setError(`Enter the ${amountLabel.toLowerCase()} as a whole number.`);
      return;
    }
    if (count < limits.min || count > limits.max) {
      setError(`${amountLabel} must be between ${limits.min} and ${limits.max}.`);
      return;
    }
    const weight = parse(load);
    if (weight !== null && (Number.isNaN(weight) || weight < 0 || weight > DRAFT_LIMITS.load.max)) {
      setError(`Load must be between 0 and ${DRAFT_LIMITS.load.max} kg.`);
      return;
    }
    setError(null);
    run(() =>
      logSet(token, {
        exercise_id: exercise.id,
        set_no: nextNo,
        ...(kind === "time" ? { seconds: count } : { reps: count }),
        ...(weight === null ? {} : { load_kg: weight }),
      }),
    );
  }

  return (
    <li className="border-b border-border px-4 py-3 last:border-b-0">
      <form onSubmit={submit} noValidate className="flex flex-col gap-2.5">
        <p className="text-sm font-medium">{extra ? `Extra set ${nextNo}` : `Set ${nextNo}`}</p>
        <div className="grid grid-cols-2 gap-x-3 gap-y-2">
          <div className="flex min-w-0 flex-col gap-1">
            <Label htmlFor={amountId} className="font-normal text-muted-foreground">
              {amountLabel}
            </Label>
            <Input
              id={amountId}
              value={amount}
              onChange={(event) => {
                setAmount(event.target.value);
                if (error) setError(null);
              }}
              inputMode="numeric"
              autoComplete="off"
              className="h-11 text-base tabular-nums"
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${amountId}-error` : undefined}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <Label htmlFor={loadId} className="font-normal text-muted-foreground">
              Load (kg)
            </Label>
            <Input
              id={loadId}
              value={load}
              onChange={(event) => {
                setLoad(event.target.value);
                if (error) setError(null);
              }}
              inputMode="decimal"
              autoComplete="off"
              placeholder="none"
              className="h-11 text-base tabular-nums"
            />
          </div>
        </div>
        {error ? (
          <p id={`${amountId}-error`} role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <Button
          type="submit"
          size="lg"
          data-testid="log-set"
          className="h-12 w-full text-base"
          disabled={busy}
        >
          {extra ? `Add set ${nextNo}` : `Log set ${nextNo}`}
        </Button>
      </form>
    </li>
  );
}
