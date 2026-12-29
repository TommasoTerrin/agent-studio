"use client";

import { PenLineIcon } from "lucide-react";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { CharCounter, TextField } from "./fields";
import {
  targetKey,
  wordCount,
  type RewriteProposal,
  type RewriteTarget,
} from "./types";

const INSTRUCTION_MAX = 300;

export type ProposalEntry =
  | { phase: "starting"; key: string; target: RewriteTarget }
  | {
      phase: "running";
      key: string;
      target: RewriteTarget;
      runId: string;
      conversationId: string;
    }
  | { phase: "done"; key: string; target: RewriteTarget; proposal: RewriteProposal }
  | { phase: "failed"; key: string; target: RewriteTarget; message: string };

export type RewriteContextValue = {
  entries: Record<string, ProposalEntry>;
  cost: number;
  version: string;
  running: boolean;
  hasTarget: (target: RewriteTarget) => boolean;
  draftText: (target: RewriteTarget) => string | undefined;
  start: (target: RewriteTarget, instruction: string) => void;
  accept: (key: string, text: string) => void;
  reject: (key: string) => void;
};

const RewriteContext = createContext<RewriteContextValue | null>(null);

export function RewriteProvider({
  value,
  children,
}: {
  value: RewriteContextValue;
  children: ReactNode;
}) {
  return <RewriteContext.Provider value={value}>{children}</RewriteContext.Provider>;
}

export function useRewrite(): RewriteContextValue {
  const value = useContext(RewriteContext);
  if (!value) throw new Error("RewritePanel needs a RewriteProvider");
  return value;
}

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

export type DiffToken = { kind: "same" | "add" | "remove"; text: string };

/** Word-level diff (longest common subsequence) of the current and the proposed text. */
export function wordDiff(before: string, after: string): DiffToken[] {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  const n = a.length;
  const m = b.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      const row = dp[i];
      const next = dp[i + 1];
      if (!row || !next) continue;
      const diagonal = next[j + 1] ?? 0;
      row[j] = a[i] === b[j] ? diagonal + 1 : Math.max(next[j] ?? 0, row[j + 1] ?? 0);
    }
  }
  const tokens: DiffToken[] = [];
  const push = (kind: DiffToken["kind"], text: string) => {
    const last = tokens[tokens.length - 1];
    if (last && last.kind === kind) last.text = `${last.text} ${text}`;
    else tokens.push({ kind, text });
  };
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    const word = a[i] ?? "";
    if (word === b[j]) {
      push("same", word);
      i += 1;
      j += 1;
      continue;
    }
    const skipA = dp[i + 1]?.[j] ?? 0;
    const skipB = dp[i]?.[j + 1] ?? 0;
    if (skipA >= skipB) {
      push("remove", word);
      i += 1;
    } else {
      push("add", b[j] ?? "");
      j += 1;
    }
  }
  for (; i < n; i += 1) push("remove", a[i] ?? "");
  for (; j < m; j += 1) push("add", b[j] ?? "");
  return tokens;
}

function DiffText({ before, after }: { before: string; after: string }) {
  const tokens = useMemo(() => wordDiff(before, after), [before, after]);
  return (
    <p className="text-sm leading-relaxed">
      {tokens.map((token, index) =>
        token.kind === "same" ? (
          <span key={index}>{token.text} </span>
        ) : token.kind === "add" ? (
          <ins key={index} className="rounded-sm bg-secondary px-0.5 text-primary no-underline">
            {token.text}{" "}
          </ins>
        ) : (
          <del key={index} className="text-muted-foreground decoration-destructive/50">
            {token.text}{" "}
          </del>
        ),
      )}
    </p>
  );
}

export type RewriteLimit = { chars: number; words?: number | undefined };

function WhyTable({ why }: { why: RewriteProposal["why"] }) {
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Sentences of the proposal and the evidence they cite</caption>
      <thead>
        <tr className="text-left text-xs text-muted-foreground">
          <th scope="col" className="py-1 pr-3 font-medium">
            Sentence
          </th>
          <th scope="col" className="py-1 font-medium">
            Evidence
          </th>
        </tr>
      </thead>
      <tbody>
        {why.map((row, index) => (
          <tr key={index} className="border-t border-border align-top">
            <th scope="row" className="py-2 pr-3 text-left font-normal">
              {row.sentence}
              {row.dropped_ids.length > 0 ? (
                <span className="mt-1 block text-xs text-muted-foreground">
                  Dropped: {row.dropped_ids.join(", ")}
                </span>
              ) : null}
            </th>
            <td className="py-2">
              {row.evidence.length === 0 ? (
                <span className="text-muted-foreground">None</span>
              ) : (
                <ul className="flex flex-col gap-1">
                  {row.evidence.map((item) => (
                    <li key={item.id}>
                      <span className="font-mono text-xs text-muted-foreground">{item.id}</span>{" "}
                      {item.label}
                    </li>
                  ))}
                </ul>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ProposalCard({
  entry,
  limit,
}: {
  entry: Extract<ProposalEntry, { phase: "done" }>;
  limit: RewriteLimit;
}) {
  const rewrite = useRewrite();
  const proposal = entry.proposal;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(proposal.text);
  const [localError, setLocalError] = useState<string | null>(null);

  const outdated = proposal.base_version !== rewrite.version;
  const targetGone = !rewrite.hasTarget(entry.target);
  const blocked = outdated || targetGone;
  const unsaved = !targetGone && rewrite.draftText(entry.target) !== proposal.before;
  const words = wordCount(text);
  const chars = text.length;
  const over = words > (limit.words ?? Number.POSITIVE_INFINITY) || chars > limit.chars;

  function acceptEdited() {
    if (text.trim() === "") {
      setLocalError("The rewritten text cannot be blank.");
      return;
    }
    if (over) {
      setLocalError("The text is over the limit of this field.");
      return;
    }
    rewrite.accept(entry.key, text);
  }

  return (
    <div className="rounded-md border border-l-2 border-border border-l-primary bg-background p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h4 className="font-heading text-lg">Rewrite proposal</h4>
        <span className="text-xs text-muted-foreground">
          {proposal.words} words · {proposal.chars} characters · cost {credits(rewrite.cost)}
        </span>
      </div>
      {outdated ? (
        <p
          role="status"
          className="mt-2 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
        >
          Outdated: the profile was saved after this proposal was written, so it no longer matches
          the file. Accept is disabled; reject it and ask again if you still want it.
        </p>
      ) : null}
      {targetGone ? (
        <p
          role="status"
          className="mt-2 rounded-md border border-border bg-muted px-3 py-2 text-sm"
        >
          The item this proposal targets is no longer in the draft. Accept is disabled.
        </p>
      ) : null}
      {unsaved && !outdated ? (
        <p
          role="status"
          className="mt-2 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
        >
          You have unsaved edits in this field. The proposal was written from the saved text:
          accepting it replaces your edits.
        </p>
      ) : null}
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div>
          <h5 className="text-xs font-medium text-muted-foreground">Current text</h5>
          <p className="mt-1 whitespace-pre-wrap text-sm">{proposal.before}</p>
        </div>
        <div>
          <h5 className="text-xs font-medium text-muted-foreground">
            Proposed text, word changes marked
          </h5>
          <DiffText before={proposal.before} after={proposal.text} />
        </div>
      </div>
      <div className="mt-4">
        <h5 className="text-xs font-medium text-muted-foreground">Why</h5>
        <WhyTable why={proposal.why} />
      </div>
      {editing ? (
        <div className="mt-4 flex flex-col gap-2">
          <label htmlFor={`edit-${entry.key}`} className="sr-only">
            Edited proposal
          </label>
          <Textarea
            id={`edit-${entry.key}`}
            value={text}
            rows={4}
            aria-invalid={localError ? true : undefined}
            onChange={(event) => {
              setText(event.target.value);
              setLocalError(null);
            }}
          />
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="text-xs text-muted-foreground">
              {limit.words
                ? `${words} / ${limit.words} words · ${chars} / ${limit.chars} characters`
                : `${chars} / ${limit.chars} characters`}
            </span>
            {localError ? <p className="text-xs text-destructive">{localError}</p> : null}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" disabled={blocked} onClick={acceptEdited}>
              Accept edited text
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setEditing(false);
                setText(proposal.text);
                setLocalError(null);
              }}
            >
              Cancel editing
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            disabled={blocked}
            onClick={() => rewrite.accept(entry.key, proposal.text)}
          >
            Accept
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={blocked}
            onClick={() => setEditing(true)}
          >
            Edit then accept
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={() => rewrite.reject(entry.key)}>
            Reject
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * "Rewrite with AI" for one item: the optional instruction, the in-flight note, the failure box
 * and the proposal card. Everything lives in the editor's draft until the administrator accepts.
 */
export function RewritePanel({ target, limit }: { target: RewriteTarget; limit: RewriteLimit }) {
  const rewrite = useRewrite();
  const key = targetKey(target);
  const entry = rewrite.entries[key];
  const [open, setOpen] = useState(false);
  const [instruction, setInstruction] = useState("");

  if (entry) {
    return (
      <div className="mt-1 flex flex-col gap-2">
        {entry.phase === "starting" || entry.phase === "running" ? (
          <p role="status" className="text-sm text-muted-foreground">
            {entry.phase === "starting"
              ? "Starting the rewrite…"
              : "Writing a proposal… this can take a few seconds."}
          </p>
        ) : null}
        {entry.phase === "failed" ? (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
          >
            <p>{entry.message}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Cost {credits(rewrite.cost)} · refunded
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-2"
              onClick={() => rewrite.reject(entry.key)}
            >
              Dismiss
            </Button>
          </div>
        ) : null}
        {entry.phase === "done" ? (
          <ProposalCard key={entry.proposal.run_id} entry={entry} limit={limit} />
        ) : null}
      </div>
    );
  }

  if (open) {
    const tooLong = instruction.length > INSTRUCTION_MAX;
    return (
      <div className="mt-1 flex flex-col gap-2 rounded-md border border-border bg-background/60 p-3">
        <TextField
          label="Instruction (optional)"
          value={instruction}
          placeholder="e.g. Lead with the backend work; keep it to two sentences."
          disabled={rewrite.running}
          meta={<CharCounter value={instruction} max={INSTRUCTION_MAX} />}
          onChange={setInstruction}
        />
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            disabled={rewrite.running || tooLong}
            onClick={() => {
              rewrite.start(target, instruction);
              setOpen(false);
              setInstruction("");
            }}
          >
            <PenLineIcon aria-hidden /> Start rewrite
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setOpen(false);
              setInstruction("");
            }}
          >
            Cancel
          </Button>
          <span className="text-xs text-muted-foreground">
            Costs {credits(rewrite.cost)}; refunded if the run fails. The draft changes only if you
            accept.
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="mt-1 flex flex-wrap items-center gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={!rewrite.hasTarget(target)}
        title={
          rewrite.hasTarget(target)
            ? undefined
            : "Save the profile first: a rewrite targets the item by its id."
        }
        onClick={() => setOpen(true)}
      >
        <PenLineIcon aria-hidden /> Rewrite with AI
      </Button>
      <span className="text-xs text-muted-foreground">
        {credits(rewrite.cost)} · optional instruction · nothing is saved without you
      </span>
    </div>
  );
}
