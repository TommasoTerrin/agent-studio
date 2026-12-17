"use client";

import { CheckIcon, PencilIcon } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import type {
  Priority,
  ProposalSentence,
  RenderCvInput,
  RequirementStatus,
  SummaryProposalData,
} from "@/lib/studio";

/** The backend refuses a CV summary over these limits (`app/profile/schema.py`). */
export const MAX_SUMMARY_WORDS = 90;
export const MAX_SUMMARY_CHARS = 650;

const wordCount = (text: string) => {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
};

const priorityLabel = (priority: Priority) =>
  priority === "must_have" ? "must-have" : "nice-to-have";

function StatusChip({ status }: { status: RequirementStatus }) {
  return (
    <span
      className={cn(
        "inline-block rounded-md px-1.5 py-0.5 text-[0.7rem] leading-none",
        status === "met" && "bg-secondary text-primary",
        status === "partial" && "bg-muted text-foreground",
        status === "missing" && "border border-border text-muted-foreground",
      )}
    >
      {status}
    </span>
  );
}

function WhyRow({ sentence }: { sentence: ProposalSentence }) {
  const dropped = [
    ...sentence.dropped_ids,
    ...sentence.dropped_refs.map((ref) => `R${ref}`),
  ];
  return (
    <tr className="border-t border-border align-top">
      <th scope="row" className="py-2.5 pr-4 text-left font-normal">
        {sentence.text}
        {dropped.length > 0 ? (
          <span className="mt-1 block text-xs text-muted-foreground">
            Dropped: {dropped.join(", ")}
          </span>
        ) : null}
      </th>
      <td className="py-2.5 pr-4">
        {sentence.requirements.length === 0 ? (
          <span className="text-muted-foreground">None</span>
        ) : (
          <ul className="flex flex-col gap-1.5">
            {sentence.requirements.map((requirement) => (
              <li key={requirement.ref}>
                <span>{requirement.requirement}</span>{" "}
                <span className="whitespace-nowrap text-muted-foreground">
                  R{requirement.ref} · {priorityLabel(requirement.priority)}
                </span>{" "}
                <StatusChip status={requirement.status} />
              </li>
            ))}
          </ul>
        )}
      </td>
      <td className="py-2.5">
        {sentence.evidence.length === 0 ? (
          <span className="text-muted-foreground">None</span>
        ) : (
          <ul className="flex flex-col gap-1">
            {sentence.evidence.map((item) => (
              <li key={item.id}>
                <span className="font-mono text-xs text-muted-foreground">{item.id}</span>{" "}
                {item.label}
              </li>
            ))}
          </ul>
        )}
      </td>
    </tr>
  );
}

/**
 * A tailor result: the proposed headline and summary for one posting, the why table mapping each
 * sentence to the requirements it addresses and the evidence it cites, and the three actions.
 * Editing is local; nothing is sent until Create CV, which renders exactly the text shown here.
 */
export function SummaryProposalCard({
  proposal,
  busy,
  onCreate,
}: {
  proposal: SummaryProposalData;
  busy: boolean;
  /** Starts the Create CV run; null when the conversation is read-only. */
  onCreate: ((input: RenderCvInput, text: string) => void) | null;
}) {
  const ids = useId();
  const [summary, setSummary] = useState(proposal.summary);
  const [headline, setHeadline] = useState(proposal.headline);
  const [editing, setEditing] = useState(false);
  const [accepted, setAccepted] = useState(false);

  const words = wordCount(summary);
  const chars = summary.trim().length;
  const blank = words === 0;
  const tooLong = words > MAX_SUMMARY_WORDS || chars > MAX_SUMMARY_CHARS;
  const valid = !blank && !tooLong;
  const edited = headline !== proposal.headline || summary.trim() !== proposal.summary.trim();
  const options = proposal.headline_options.includes(proposal.headline)
    ? proposal.headline_options
    : [proposal.headline, ...proposal.headline_options];

  const summaryId = `${ids}-summary`;
  const summaryCountId = `${ids}-summary-count`;
  const headlineId = `${ids}-headline`;

  function accept() {
    setSummary(proposal.summary);
    setHeadline(proposal.headline);
    setEditing(false);
    setAccepted(true);
  }

  function edit() {
    setEditing((current) => !current);
    setAccepted(false);
  }

  function createCv() {
    if (!onCreate || busy || !valid) return;
    onCreate(
      { kind: "render_cv", source_run_id: proposal.run_id, summary: summary.trim(), headline },
      `Create CV for ${proposal.posting_name}`,
    );
  }

  return (
    <article
      aria-label={`Tailored summary for ${proposal.posting_name}`}
      className="flex w-full max-w-2xl flex-col rounded-lg border border-border bg-surface"
    >
      <header className="flex flex-col gap-1 px-4 pt-4 pb-3">
        <p className="text-sm text-muted-foreground">
          Tailored CV for {proposal.posting_name} · score{" "}
          <span className="tabular-nums">{proposal.posting_score}/100</span>
        </p>
        {editing ? (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={headlineId}>Headline</Label>
            <select
              id={headlineId}
              name={headlineId}
              value={headline}
              disabled={busy}
              onChange={(event) => {
                setHeadline(event.target.value);
                setAccepted(false);
              }}
              className="h-9 w-full min-w-0 rounded-lg border border-input bg-surface px-3 text-base transition-colors outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 md:text-sm"
            >
              {options.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <>
            <h3 className="font-heading text-xl leading-snug text-foreground">{headline}</h3>
            <p className="text-sm text-muted-foreground">Approved headline from your profile</p>
          </>
        )}
      </header>

      <div className="flex flex-col gap-2 px-4 pb-4">
        {editing ? (
          <>
            <Label htmlFor={summaryId}>Summary</Label>
            <Textarea
              id={summaryId}
              name={summaryId}
              value={summary}
              rows={7}
              disabled={busy}
              aria-invalid={blank || tooLong ? (true as const) : undefined}
              aria-describedby={summaryCountId}
              onChange={(event) => {
                setSummary(event.target.value);
                setAccepted(false);
              }}
            />
          </>
        ) : (
          <p className="text-[0.95rem] leading-relaxed whitespace-pre-line text-foreground">
            {summary}
          </p>
        )}
        <p
          id={summaryCountId}
          aria-live="polite"
          className={cn(
            "text-sm tabular-nums",
            blank || tooLong ? "text-destructive" : "text-muted-foreground",
          )}
        >
          {words} / {MAX_SUMMARY_WORDS} words · {chars} / {MAX_SUMMARY_CHARS} characters
        </p>
        {blank ? (
          <p role="alert" className="text-sm text-destructive">
            The summary cannot be empty.
          </p>
        ) : null}
        {tooLong ? (
          <p role="alert" className="text-sm text-destructive">
            A CV summary is limited to {MAX_SUMMARY_WORDS} words and {MAX_SUMMARY_CHARS}{" "}
            characters. Shorten it to enable Create CV.
          </p>
        ) : null}
      </div>

      {proposal.sentences.length > 0 ? (
        <div className="overflow-x-auto border-t border-border px-4 py-3">
          <table className="w-full min-w-[34rem] border-collapse text-left text-sm">
            <caption className="pb-2 text-left font-heading text-base">
              Why these sentences
            </caption>
            <thead className="text-muted-foreground">
              <tr>
                <th scope="col" className="w-2/5 pr-4 pb-1.5 font-medium">
                  Sentence
                </th>
                <th scope="col" className="pr-4 pb-1.5 font-medium">
                  Requirements
                </th>
                <th scope="col" className="pb-1.5 font-medium">
                  Evidence
                </th>
              </tr>
            </thead>
            <tbody>
              {proposal.sentences.map((sentence, index) => (
                <WhyRow key={index} sentence={sentence} />
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {onCreate ? (
        <footer className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3">
          <Button type="button" variant="outline" disabled={busy} onClick={accept}>
            <CheckIcon aria-hidden /> Accept
          </Button>
          <Button
            type="button"
            variant="outline"
            aria-pressed={editing}
            disabled={busy}
            onClick={edit}
          >
            <PencilIcon aria-hidden /> {editing ? "Done" : "Edit"}
          </Button>
          <Button type="button" disabled={busy || !valid} onClick={createCv}>
            Create CV
          </Button>
          <p aria-live="polite" className="basis-full text-sm text-muted-foreground">
            {accepted
              ? "Accepted as proposed."
              : edited
                ? "Edited locally: Create CV uses this text."
                : "Accept as is or edit the summary and headline before creating the CV."}
          </p>
        </footer>
      ) : null}
    </article>
  );
}
