"use client";

import { Button } from "@/components/ui/button";
import type { ScreeningPosting, ScreeningPostingsData } from "@/lib/studio";

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

/**
 * Lists the postings of a finished screening in rank order with a "Tailor CV" action each, under
 * the report card. Nothing is tailored until the user picks one posting.
 */
export function ScreeningPostings({
  data,
  tailorCost,
  balance,
  disabled,
  onTailor,
}: {
  data: ScreeningPostingsData;
  tailorCost: number;
  balance: number;
  disabled: boolean;
  onTailor: ((posting: ScreeningPosting) => void) | null;
}) {
  if (!onTailor) return null;
  const postings = [...data.postings].sort((a, b) => a.rank - b.rank);
  return (
    <section
      aria-label="Tailor the CV to one posting"
      className="w-full max-w-xl rounded-lg border border-border bg-surface"
    >
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-border px-4 py-2.5">
        <h3 className="font-heading text-base">Tailor the CV to one posting</h3>
        <p className="text-sm text-muted-foreground">
          {credits(tailorCost)} per posting · balance{" "}
          <span className="tabular-nums text-foreground">{balance}</span>
        </p>
      </header>
      <ol className="divide-y divide-border">
        {postings.map((posting) => (
          <li
            key={posting.index}
            className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5"
          >
            <span className="w-5 shrink-0 text-sm tabular-nums text-muted-foreground">
              {posting.rank}.
            </span>
            <span className="min-w-48 flex-1">
              <span className="block truncate font-medium" title={posting.name}>
                {posting.name}
              </span>
              <span className="block text-sm tabular-nums text-muted-foreground">
                {posting.score}/100
              </span>
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={disabled}
              onClick={() => onTailor(posting)}
            >
              Tailor CV · {credits(tailorCost)}
            </Button>
          </li>
        ))}
      </ol>
    </section>
  );
}
