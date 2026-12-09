"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { Brief, FieldLimits } from "@/lib/studio";

type Props = {
  initial: Brief;
  limits: FieldLimits;
  cost: number;
  balance: number;
  disabled?: boolean;
  submitLabel?: string;
  onSubmit: (brief: Brief) => void;
};

type Errors = Partial<Record<keyof Brief, string>>;

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

function validate(brief: Brief, limits: FieldLimits): Errors {
  const errors: Errors = {};
  const labels: Record<keyof Brief, string> = {
    company_name: "Company name",
    company_context: "Company context",
    role_title: "Role title",
    job_description: "Job description",
    additional_instructions: "Instructions",
  };
  for (const key of Object.keys(limits) as (keyof Brief)[]) {
    const length = brief[key].trim().length;
    const { min, max } = limits[key];
    if (brief[key].length > max) errors[key] = `${labels[key]} is limited to ${max} characters.`;
    else if (min > 0 && length === 0) errors[key] = `${labels[key]} is required.`;
    else if (length < min) {
      errors[key] = `${labels[key]} needs at least ${min} characters (now ${length}).`;
    }
  }
  return errors;
}

export function BriefForm({
  initial,
  limits,
  cost,
  balance,
  disabled,
  submitLabel = "Generate prospect",
  onSubmit,
}: Props) {
  const [brief, setBrief] = useState<Brief>(initial);
  const [errors, setErrors] = useState<Errors>({});

  const set = (key: keyof Brief) => (event: { target: { value: string } }) =>
    setBrief((current) => ({ ...current, [key]: event.target.value }));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = validate(brief, limits);
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    onSubmit(brief);
  }

  const field = (key: keyof Brief) => ({
    id: key,
    name: key,
    value: brief[key],
    onChange: set(key),
    disabled,
    "aria-invalid": errors[key] ? (true as const) : undefined,
    "aria-describedby": errors[key] ? `${key}-error` : undefined,
  });
  const fieldError = (key: keyof Brief) =>
    errors[key] ? (
      <p id={`${key}-error`} role="alert" className="text-sm text-destructive">
        {errors[key]}
      </p>
    ) : null;
  const descriptionLeft = limits.job_description.max - brief.job_description.length;

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="company_name">Company</Label>
          <Input {...field("company_name")} autoComplete="organization" />
          {fieldError("company_name")}
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="role_title">Role</Label>
          <Input {...field("role_title")} autoComplete="off" />
          {fieldError("role_title")}
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="company_context">About the company (optional)</Label>
        <Textarea {...field("company_context")} rows={2} className="min-h-16" />
        {fieldError("company_context")}
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="job_description">Job description</Label>
        <Textarea {...field("job_description")} rows={6} />
        <p
          className={
            descriptionLeft < 0 ? "text-sm text-destructive" : "text-sm text-muted-foreground"
          }
        >
          {brief.job_description.length.toLocaleString("en")} /{" "}
          {limits.job_description.max.toLocaleString("en")} characters, at least{" "}
          {limits.job_description.min}.
        </p>
        {fieldError("job_description")}
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="additional_instructions">Instructions (optional)</Label>
        <Textarea
          {...field("additional_instructions")}
          rows={2}
          className="min-h-16"
          placeholder="Tone or emphasis only, for example “keep it brief”."
        />
        {fieldError("additional_instructions")}
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-border pt-4">
        <Button type="submit" size="lg" disabled={disabled} className="px-4">
          {submitLabel}
        </Button>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          This run costs {credits(cost)}. Your balance is{" "}
          <span className="tabular-nums text-foreground">{balance}</span>. A failed run is refunded.
        </p>
      </div>
    </form>
  );
}
