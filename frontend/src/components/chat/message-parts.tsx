"use client";

import { FileTextIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { MessageResponse } from "@/components/chat/message";
import { ScreeningPostings } from "@/components/chat/screening-postings";
import { SummaryProposalCard } from "@/components/chat/summary-proposal-card";
import {
  type ArtifactData,
  type RunInput,
  type RunStatus,
  type StudioMessage,
} from "@/lib/studio";

type PhaseKind = RunInput["kind"];

const PHASES: Record<PhaseKind, Record<RunStatus | "starting", string>> = {
  screen: {
    starting: "Starting the run",
    running: "Reading the postings and comparing them with the profile",
    rendering: "Writing the report",
    succeeded: "Report ready",
    failed: "The run failed",
  },
  tailor: {
    starting: "Starting the run",
    running: "Drafting a tailored summary from the screening",
    rendering: "Drafting a tailored summary from the screening",
    succeeded: "Proposal ready",
    failed: "The run failed",
  },
  render_cv: {
    starting: "Starting the run",
    running: "Rendering the CV",
    rendering: "Rendering the CV",
    succeeded: "CV ready",
    failed: "The run failed",
  },
};

export function latestRunStatus(message: StudioMessage): RunStatus | null {
  let status: RunStatus | null = null;
  for (const part of message.parts) if (part.type === "data-run") status = part.data.status;
  return status;
}

/** The kind of run a message belongs to: its stored data parts, or the run in progress. */
export function messageKind(message: StudioMessage, fallback: PhaseKind | null): PhaseKind {
  for (const part of message.parts) {
    if (part.type === "data-screening") return "screen";
    if (part.type === "data-summary-proposal") return "tailor";
  }
  return fallback ?? "screen";
}

/**
 * The kind of the latest action a user message asked for: the stored brief's kind, or the text
 * the workspace writes for tailor and Create CV actions. Used for the live status phases.
 */
export function lastActionKind(messages: StudioMessage[]): PhaseKind {
  for (const message of [...messages].reverse()) {
    if (message.role !== "user") continue;
    for (const part of message.parts) {
      if (part.type === "data-brief") {
        const kind = (part.data as { kind?: string } | undefined)?.kind;
        if (kind === "screen" || kind === "tailor" || kind === "render_cv") return kind;
      }
    }
    for (const part of message.parts) {
      if (part.type !== "text") continue;
      if (part.text.startsWith("Tailor CV for ")) return "tailor";
      if (part.text.startsWith("Create CV for ")) return "render_cv";
    }
    return "screen";
  }
  return "screen";
}

export function RunStatusLine({
  status,
  kind = "screen",
}: {
  status: RunStatus | "starting";
  kind?: PhaseKind;
}) {
  const label = PHASES[kind][status];
  const active = status === "starting" || status === "running" || status === "rendering";
  return (
    <p
      role="status"
      className={cn(
        "flex items-center gap-2 text-sm",
        status === "failed" ? "text-destructive" : "text-muted-foreground",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "size-2 rounded-full",
          active ? "animate-pulse bg-primary" : status === "failed" ? "bg-destructive" : "bg-primary",
        )}
      />
      {label}
      {active ? "…" : null}
    </p>
  );
}

export function ArtifactCard({
  artifact,
  selected,
  onOpen,
}: {
  artifact: ArtifactData;
  selected: boolean;
  onOpen: (artifact: ArtifactData) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(artifact)}
      aria-pressed={selected}
      className={cn(
        "flex w-full max-w-md items-center gap-3 rounded-lg border bg-surface px-4 py-3 text-left transition-colors hover:bg-muted focus-visible:outline-2",
        selected ? "border-primary" : "border-border",
      )}
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-md bg-secondary text-primary">
        <FileTextIcon aria-hidden className="size-5" />
      </span>
      <span className="min-w-0">
        <span className="block truncate font-medium">{artifact.title}</span>
        <span className="block text-sm text-muted-foreground">
          Printable HTML document · open the preview
        </span>
      </span>
    </button>
  );
}

export function AssistantParts({
  message,
  kind,
  openArtifactId,
  onOpenArtifact,
  busy,
  balance,
  tailorCost,
  onRun,
}: {
  message: StudioMessage;
  kind: PhaseKind;
  openArtifactId: string | null;
  onOpenArtifact: (artifact: ArtifactData) => void;
  busy: boolean;
  balance: number;
  tailorCost: number;
  /** Starts a run; null when the conversation's agent is retired (read-only). */
  onRun: ((input: RunInput, text: string) => void) | null;
}) {
  const status = latestRunStatus(message);
  return (
    <>
      {status && status !== "succeeded" ? <RunStatusLine status={status} kind={kind} /> : null}
      {message.parts.map((part, index) => {
        if (part.type === "text") {
          return part.text ? <MessageResponse key={index}>{part.text}</MessageResponse> : null;
        }
        if (part.type === "data-artifact") {
          return (
            <ArtifactCard
              key={index}
              artifact={part.data}
              selected={openArtifactId === part.data.id}
              onOpen={onOpenArtifact}
            />
          );
        }
        if (part.type === "data-summary-proposal") {
          return (
            <SummaryProposalCard
              key={index}
              proposal={part.data}
              busy={busy}
              onCreate={onRun ? (input, text) => onRun(input, text) : null}
            />
          );
        }
        return null;
      })}
      {message.parts.map((part, index) =>
        part.type === "data-screening" ? (
          <ScreeningPostings
            key={index}
            data={part.data}
            tailorCost={tailorCost}
            balance={balance}
            disabled={busy}
            onTailor={
              onRun
                ? (posting) =>
                    onRun(
                      {
                        kind: "tailor",
                        source_run_id: part.data.run_id,
                        posting_index: posting.index,
                      },
                      `Tailor CV for ${posting.name}`,
                    )
                : null
            }
          />
        ) : null,
      )}
    </>
  );
}

export function UserParts({ message }: { message: StudioMessage }) {
  return (
    <>
      {message.parts.map((part, index) =>
        part.type === "text" ? (
          <p key={index} className="whitespace-pre-wrap">
            {part.text}
          </p>
        ) : null,
      )}
    </>
  );
}
