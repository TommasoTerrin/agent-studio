"use client";

import { ChevronDownIcon, ChevronUpIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { useId, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import {
  blankDetail,
  FIELD_LIMITS,
  removeAt,
  replaceAt,
  wordCount,
  type DetailDraft,
  type ErrorAt,
} from "./types";

const inputClass =
  "h-9 w-full min-w-0 rounded-lg border border-input bg-surface px-3 py-1 text-sm transition-colors outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20";

export function CharCounter({ value, max }: { value: string; max: number }) {
  const length = value.length;
  return (
    <span className={cn("tabular-nums", length > max && "font-medium text-destructive")}>
      {length} / {max} characters
    </span>
  );
}

export function SummaryCounter({
  value,
  maxWords,
  maxChars,
}: {
  value: string;
  maxWords: number;
  maxChars: number;
}) {
  const words = wordCount(value);
  const chars = value.length;
  const over = words > maxWords || chars > maxChars;
  return (
    <span className={cn("tabular-nums", over && "font-medium text-destructive")}>
      {words} / {maxWords} words · {chars} / {maxChars} characters
    </span>
  );
}

/**
 * A stable id, read-only: evidence is cited by id and ids outlive edits. An item without an id
 * shows the id the last preview would assign it, or that it will get one on preview.
 */
export function IdChip({ id, assigned }: { id: string | null; assigned?: string | undefined }) {
  if (id) {
    return (
      <span
        className="rounded-sm border border-border bg-background px-1.5 py-0.5 font-mono text-xs leading-none text-muted-foreground"
        title="Stable id, cited as evidence"
      >
        {id}
      </span>
    );
  }
  return (
    <span
      className="rounded-sm border border-dashed border-border px-1.5 py-0.5 font-mono text-xs leading-none text-muted-foreground"
      title="New item: an id is assigned on preview and save"
    >
      {assigned ? `new · ${assigned}` : "new · id on preview"}
    </span>
  );
}

type FrameProps = {
  className?: string;
  meta?: ReactNode;
  error?: string | undefined;
  hint?: string | undefined;
};

function FieldFrame({
  htmlFor,
  label,
  meta,
  error,
  hint,
  className,
  children,
}: FrameProps & { htmlFor: string; label: ReactNode; children: ReactNode }) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <Label htmlFor={htmlFor}>{label}</Label>
        {meta ? <span className="text-xs text-muted-foreground">{meta}</span> : null}
      </div>
      {children}
      {error ? (
        <p id={`${htmlFor}-error`} className="text-xs text-destructive">
          {error}
        </p>
      ) : hint ? (
        <p className="text-xs text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}

type TextFieldProps = FrameProps & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  mono?: boolean;
  disabled?: boolean;
};

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  mono,
  disabled,
  meta,
  error,
  hint,
  className,
}: TextFieldProps) {
  const id = useId();
  return (
    <FieldFrame
      htmlFor={id}
      label={label}
      meta={meta}
      error={error}
      hint={hint}
      className={className}
    >
      <Input
        id={id}
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={cn(mono && "font-mono text-sm")}
      />
    </FieldFrame>
  );
}

type TextAreaFieldProps = FrameProps & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  rows?: number;
  placeholder?: string;
  disabled?: boolean;
};

export function TextAreaField({
  label,
  value,
  onChange,
  rows = 3,
  placeholder,
  disabled,
  meta,
  error,
  hint,
  className,
}: TextAreaFieldProps) {
  const id = useId();
  return (
    <FieldFrame
      htmlFor={id}
      label={label}
      meta={meta}
      error={error}
      hint={hint}
      className={className}
    >
      <Textarea
        id={id}
        value={value}
        rows={rows}
        placeholder={placeholder}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => onChange(event.target.value)}
      />
    </FieldFrame>
  );
}

type SelectFieldProps = FrameProps & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  disabled?: boolean;
};

export function SelectField({
  label,
  value,
  onChange,
  options,
  disabled,
  meta,
  error,
  hint,
  className,
}: SelectFieldProps) {
  const id = useId();
  return (
    <FieldFrame
      htmlFor={id}
      label={label}
      meta={meta}
      error={error}
      hint={hint}
      className={className}
    >
      <select
        id={id}
        value={value}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={inputClass}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </FieldFrame>
  );
}

/** One item of a list: heading, id chip, move and remove controls. */
export function ItemFrame({
  title,
  name,
  index,
  count,
  id,
  assigned,
  onMove,
  onRemove,
  removeLabel,
  actions,
  children,
}: {
  title: string;
  name: string;
  index: number;
  count: number;
  id: string | null;
  assigned?: string | undefined;
  onMove: (delta: -1 | 1) => void;
  onRemove: () => void;
  removeLabel: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <article className="rounded-md border border-border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h3 className="font-heading text-lg leading-snug">{title}</h3>
          <IdChip id={id} assigned={assigned} />
        </div>
        <div className="flex items-center gap-1">
          {actions}
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`Move ${name} up`}
            disabled={index === 0}
            onClick={() => onMove(-1)}
          >
            <ChevronUpIcon aria-hidden />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`Move ${name} down`}
            disabled={index === count - 1}
            onClick={() => onMove(1)}
          >
            <ChevronDownIcon aria-hidden />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={removeLabel}
            onClick={onRemove}
          >
            <Trash2Icon aria-hidden />
          </Button>
        </div>
      </div>
      <div className="mt-3 flex flex-col gap-3">{children}</div>
    </article>
  );
}

/** Hidden evidence of one item: never printed, cited by the screening and proposals. */
export function DetailsEditor({
  details,
  onChange,
  errorAt,
  basePath,
  assigned,
  max,
  disabled,
}: {
  details: DetailDraft[];
  onChange: (details: DetailDraft[]) => void;
  errorAt: ErrorAt;
  /** Path of the parent item, e.g. ["experience", 0]. */
  basePath: (string | number)[];
  /** Ids a preview would assign, keyed by dotted item path. */
  assigned: Record<string, string>;
  max: number;
  disabled?: boolean;
}) {
  const baseId = useId();
  const dotted = basePath.join(".");
  return (
    <div className="rounded-md border border-border bg-background/60 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h4 className="text-sm font-medium">Hidden details</h4>
        <span className="text-xs tabular-nums text-muted-foreground">
          {details.length} / {max}
        </span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        Never printed on the CV. Screening and rewrite proposals cite them as evidence by id.
      </p>
      {details.length > 0 ? (
        <ol className="mt-3 flex flex-col gap-3">
          {details.map((detail, position) => {
            const id = `${baseId}-${position}`;
            const error =
              errorAt(...basePath, "details", position, "text") ??
              errorAt(...basePath, "details", position, "id");
            return (
              <li key={position} className="flex items-start gap-2">
                <div className="pt-1.5">
                  <IdChip
                    id={detail.id}
                    assigned={assigned[`${dotted}.details.${position}`]}
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <Label htmlFor={id} className="sr-only">
                    Detail {position + 1}
                  </Label>
                  <Textarea
                    id={id}
                    value={detail.text}
                    rows={2}
                    className="min-h-16"
                    disabled={disabled}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? `${id}-error` : undefined}
                    onChange={(event) =>
                      onChange(replaceAt(details, position, { ...detail, text: event.target.value }))
                    }
                  />
                  <div className="mt-1 flex flex-wrap items-baseline justify-between gap-x-3">
                    <span className="text-xs text-muted-foreground">
                      <CharCounter value={detail.text} max={FIELD_LIMITS.detail} />
                    </span>
                    {error ? (
                      <p id={`${id}-error`} className="text-xs text-destructive">
                        {error}
                      </p>
                    ) : null}
                  </div>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Remove detail ${position + 1}`}
                  disabled={disabled}
                  onClick={() => onChange(removeAt(details, position))}
                >
                  <Trash2Icon aria-hidden />
                </Button>
              </li>
            );
          })}
        </ol>
      ) : null}
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="mt-3"
        disabled={disabled || details.length >= max}
        onClick={() => onChange([...details, blankDetail()])}
      >
        <PlusIcon aria-hidden /> Add detail
      </Button>
    </div>
  );
}

/** A plain list of short strings (skill items, practice items) with add and remove controls. */
export function StringListEditor({
  items,
  onChange,
  errorAt,
  basePath,
  max,
  addLabel,
  itemLabel,
  disabled,
}: {
  items: string[];
  onChange: (items: string[]) => void;
  errorAt: ErrorAt;
  basePath: (string | number)[];
  max: number;
  addLabel: string;
  itemLabel: string;
  disabled?: boolean;
}) {
  const baseId = useId();
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="text-sm font-medium">{itemLabel}s</span>
        <span className="text-xs tabular-nums text-muted-foreground">
          {items.length} / {max}
        </span>
      </div>
      {errorAt(...basePath) ? (
        <p className="text-xs text-destructive">{errorAt(...basePath)}</p>
      ) : null}
      <ol className="flex flex-col gap-2">
        {items.map((item, position) => {
          const id = `${baseId}-${position}`;
          const error = errorAt(...basePath, position);
          return (
            <li key={position} className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <Label htmlFor={id} className="sr-only">
                  {itemLabel} {position + 1}
                </Label>
                <Input
                  id={id}
                  value={item}
                  disabled={disabled}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? `${id}-error` : undefined}
                  onChange={(event) => onChange(replaceAt(items, position, event.target.value))}
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Remove ${itemLabel.toLowerCase()} ${position + 1}`}
                  disabled={disabled}
                  onClick={() => onChange(removeAt(items, position))}
                >
                  <Trash2Icon aria-hidden />
                </Button>
              </div>
              {error ? (
                <p id={`${id}-error`} className="text-xs text-destructive">
                  {error}
                </p>
              ) : null}
            </li>
          );
        })}
      </ol>
      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || items.length >= max}
          onClick={() => onChange([...items, ""])}
        >
          <PlusIcon aria-hidden /> {addLabel}
        </Button>
      </div>
    </div>
  );
}

/** Move control for positional lists without ids (education, languages, headline options). */
export function RowToolbar({
  name,
  index,
  count,
  onMove,
  onRemove,
  removeLabel,
  disabled,
  children,
}: {
  name: string;
  index: number;
  count: number;
  onMove: (delta: -1 | 1) => void;
  onRemove: () => void;
  removeLabel: string;
  disabled?: boolean;
  children?: ReactNode;
}) {
  return (
    <div className="flex shrink-0 items-center gap-1">
      {children}
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={`Move ${name} up`}
        disabled={disabled || index === 0}
        onClick={() => onMove(-1)}
      >
        <ChevronUpIcon aria-hidden />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={`Move ${name} down`}
        disabled={disabled || index === count - 1}
        onClick={() => onMove(1)}
      >
        <ChevronDownIcon aria-hidden />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={removeLabel}
        disabled={disabled}
        onClick={onRemove}
      >
        <Trash2Icon aria-hidden />
      </Button>
    </div>
  );
}

export { removeAt, replaceAt };
