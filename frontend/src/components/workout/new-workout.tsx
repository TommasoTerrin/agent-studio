"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { createConversation, type AgentInfo } from "@/lib/studio";
import {
  pendingDraftKey,
  workoutLimits,
  WORKOUT_AGENT,
  type WorkoutLimits,
} from "@/lib/workouts";

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

function validate(description: string, limits: WorkoutLimits): string | null {
  const text = description.trim();
  if (text.length < limits.description.min) return "Describe the workout first.";
  if (description.length > limits.description.max) {
    return `Keep the description within ${limits.description.max.toLocaleString("en")} characters.`;
  }
  return null;
}

// Creates the workout conversation, then hands the first description to the conversation page,
// which sends it and streams the draft (the chat hook lives there).
export function NewWorkout({ agent, balance }: { agent: AgentInfo; balance: number }) {
  const router = useRouter();
  const limits = useMemo(() => workoutLimits(agent), [agent]);
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const cost = agent.credit_cost;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = validate(description, limits);
    setError(found);
    if (found) return;
    setPending(true);
    const id = await createConversation(WORKOUT_AGENT);
    if (!id) {
      setError("The conversation could not be created. Try again in a moment.");
      setPending(false);
      return;
    }
    sessionStorage.setItem(pendingDraftKey(id), description.trim());
    router.push(`/workouts/c/${id}`);
  }

  return (
    <div className="max-w-2xl">
      <h1 className="text-3xl sm:text-4xl">New workout plan</h1>
      <p className="mt-3 max-w-[60ch] text-muted-foreground">{agent.description}</p>
      <form onSubmit={submit} noValidate className="mt-8 flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="description">Workout description</Label>
          <Textarea
            id="description"
            name="description"
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
              if (error) setError(null);
            }}
            rows={8}
            aria-describedby="description-hint"
            aria-invalid={error ? true : undefined}
            placeholder={"Push day: bench press 4x8 at 60 kg, dips 3x10, plank 3x45s"}
            disabled={pending}
          />
          <div
            id="description-hint"
            className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm text-muted-foreground"
          >
            <p className="max-w-[52ch]">
              Write it the way you would tell a training partner. Values you do not mention stay
              empty and are flagged for you to fill in.
            </p>
            <p className="tabular-nums">
              {description.length.toLocaleString("en")} /{" "}
              {limits.description.max.toLocaleString("en")}
            </p>
          </div>
        </div>
        {error ? (
          <p role="alert" className="border-l-2 border-destructive pl-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Button type="submit" size="lg" className="px-4" disabled={pending}>
            {pending ? "Opening the draft…" : "Draft plan"}
          </Button>
          <p className="text-sm text-muted-foreground">
            Drafting costs {credits(cost)} · your balance is {balance}
          </p>
        </div>
      </form>
    </div>
  );
}
