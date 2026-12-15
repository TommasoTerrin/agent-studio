"use client";

import { PlusIcon, Trash2Icon } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  runCost,
  type AgentInfo,
  type Posting,
  type ScreeningInput,
  type ScreeningLimits,
} from "@/lib/studio";

type Props = {
  initial: ScreeningInput;
  limits: ScreeningLimits;
  agent: AgentInfo;
  balance: number;
  disabled?: boolean;
  submitLabel?: string;
  onSubmit: (input: ScreeningInput) => void;
};

type Errors = { postings: (string | null)[]; context: string | null };

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

const emptyErrors = (count: number): Errors => ({
  postings: Array.from({ length: count }, () => null),
  context: null,
});

function validate(input: ScreeningInput, limits: ScreeningLimits): Errors {
  const errors = emptyErrors(input.postings.length);
  input.postings.forEach((posting, index) => {
    const length = posting.text.trim().length;
    const name = `Posting ${index + 1}`;
    if (posting.text.length > limits.text.max) {
      errors.postings[index] = `${name} is limited to ${limits.text.max.toLocaleString("en")} characters.`;
    } else if (posting.label.length > limits.label.max) {
      errors.postings[index] = `${name} label is limited to ${limits.label.max} characters.`;
    } else if (length < limits.text.min) {
      errors.postings[index] = `${name} needs at least ${limits.text.min} characters (now ${length}).`;
    }
  });
  if (input.context.length > limits.context.max) {
    errors.context = `Context is limited to ${limits.context.max.toLocaleString("en")} characters.`;
  }
  return errors;
}

export function ScreeningForm({
  initial,
  limits,
  agent,
  balance,
  disabled,
  submitLabel = "Screen postings",
  onSubmit,
}: Props) {
  const [input, setInput] = useState<ScreeningInput>(initial);
  const [errors, setErrors] = useState<Errors>(() => emptyErrors(initial.postings.length));

  const count = input.postings.length;
  const cost = runCost(count, agent);
  const atCap = count >= limits.maxPostings;

  function update(index: number, posting: Posting) {
    setInput((current) => ({
      ...current,
      postings: current.postings.map((item, i) => (i === index ? posting : item)),
    }));
  }

  function addPosting() {
    setInput((current) =>
      atCap
        ? current
        : { ...current, postings: [...current.postings, { text: "", label: "" }] },
    );
    setErrors((current) => ({ ...current, postings: [...current.postings, null] }));
  }

  function removePosting(index: number) {
    setInput((current) => ({
      ...current,
      postings: current.postings.filter((_, i) => i !== index),
    }));
    setErrors((current) => ({
      ...current,
      postings: current.postings.filter((_, i) => i !== index),
    }));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = validate(input, limits);
    setErrors(found);
    if (found.postings.some(Boolean) || found.context) return;
    onSubmit(input);
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-5">
      <div className="flex flex-col gap-3">
        {input.postings.map((posting, index) => {
          const left = limits.text.max - posting.text.length;
          const error = errors.postings[index];
          const textId = `posting-${index}-text`;
          const labelId = `posting-${index}-label`;
          return (
            <fieldset
              key={index}
              className="rounded-xl border border-border bg-surface px-4 pt-3 pb-4"
            >
              <legend className="px-1 text-sm font-medium text-muted-foreground">
                Posting {index + 1}
              </legend>
              <div className="flex items-start gap-2">
                <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                  <Label htmlFor={labelId}>Label (optional)</Label>
                  <Input
                    id={labelId}
                    name={labelId}
                    value={posting.label}
                    disabled={disabled}
                    autoComplete="off"
                    placeholder="Senior Platform Engineer · Acme"
                    onChange={(event) => update(index, { ...posting, label: event.target.value })}
                  />
                </div>
                {count > 1 ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="mt-6"
                    disabled={disabled}
                    aria-label={`Remove posting ${index + 1}`}
                    onClick={() => removePosting(index)}
                  >
                    <Trash2Icon aria-hidden />
                  </Button>
                ) : null}
              </div>
              <div className="mt-3 flex flex-col gap-1.5">
                <Label htmlFor={textId}>Posting text</Label>
                <Textarea
                  id={textId}
                  name={textId}
                  value={posting.text}
                  rows={6}
                  disabled={disabled}
                  aria-invalid={error ? (true as const) : undefined}
                  aria-describedby={error ? `${textId}-error` : undefined}
                  placeholder="Paste the posting as published, including requirements and nice-to-haves."
                  onChange={(event) => update(index, { ...posting, text: event.target.value })}
                />
                <p
                  className={
                    left < 0 ? "text-sm text-destructive" : "text-sm text-muted-foreground"
                  }
                >
                  {posting.text.length.toLocaleString("en")} /{" "}
                  {limits.text.max.toLocaleString("en")} characters, at least {limits.text.min}.
                </p>
                {error ? (
                  <p id={`${textId}-error`} role="alert" className="text-sm text-destructive">
                    {error}
                  </p>
                ) : null}
              </div>
            </fieldset>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button
          type="button"
          variant="outline"
          disabled={disabled || atCap}
          onClick={addPosting}
        >
          <PlusIcon aria-hidden /> Add posting
        </Button>
        <p className="text-sm text-muted-foreground">
          {atCap
            ? `Up to ${limits.maxPostings} postings per run.`
            : `${limits.maxPostings} postings per run at most.`}
        </p>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="context">Context (optional)</Label>
        <Textarea
          id="context"
          name="context"
          value={input.context}
          rows={2}
          className="min-h-16"
          disabled={disabled}
          aria-invalid={errors.context ? (true as const) : undefined}
          aria-describedby={errors.context ? "context-error" : undefined}
          placeholder="Anything the postings leave implicit: location, seniority, notes."
          onChange={(event) =>
            setInput((current) => ({ ...current, context: event.target.value }))
          }
        />
        {errors.context ? (
          <p id="context-error" role="alert" className="text-sm text-destructive">
            {errors.context}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-border pt-4">
        <Button type="submit" size="lg" disabled={disabled} className="px-4">
          {submitLabel}
        </Button>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {count} {count === 1 ? "posting" : "postings"} · this run costs {credits(cost)} · balance{" "}
          <span className="tabular-nums text-foreground">{balance}</span> · a failed run is
          refunded.
        </p>
      </div>
    </form>
  );
}
