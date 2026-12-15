"use client";

import { FileTextIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { MessageResponse } from "@/components/chat/message";
import type { ArtifactData, RunStatus, StudioMessage } from "@/lib/studio";

const PHASES: Record<RunStatus, string> = {
  running: "Reading the postings and comparing them with the profile",
  rendering: "Writing the report",
  succeeded: "Report ready",
  failed: "The run failed",
};

export function latestRunStatus(message: StudioMessage): RunStatus | null {
  let status: RunStatus | null = null;
  for (const part of message.parts) if (part.type === "data-run") status = part.data.status;
  return status;
}

export function RunStatusLine({ status }: { status: RunStatus | "starting" }) {
  const label = status === "starting" ? "Starting the run" : PHASES[status];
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
  openArtifactId,
  onOpenArtifact,
}: {
  message: StudioMessage;
  openArtifactId: string | null;
  onOpenArtifact: (artifact: ArtifactData) => void;
}) {
  const status = latestRunStatus(message);
  return (
    <>
      {status && status !== "succeeded" ? <RunStatusLine status={status} /> : null}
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
        return null;
      })}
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
