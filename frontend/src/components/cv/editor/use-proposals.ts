"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { fetchConversation, fetchRun, startProposal } from "./api";
import type { ProposalEntry } from "./proposals";
import {
  targetKey,
  type Draft,
  type Evidence,
  type RewriteProposal,
  type RewriteTarget,
  type WhyRow,
} from "./types";

type Options = {
  draft: Draft;
  setDraft: Dispatch<SetStateAction<Draft>>;
  version: string;
  onNotice: (text: string) => void;
  onConflict: (version: string | null) => void;
};

const POLL_MS = 1000;

function isTarget(value: unknown): value is RewriteTarget {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  if (record.type === "summary") return true;
  return (
    (record.type === "experience" || record.type === "project") && typeof record.id === "string"
  );
}

function asEvidence(value: unknown): Evidence | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  if (
    typeof record.id !== "string" ||
    typeof record.kind !== "string" ||
    typeof record.label !== "string"
  ) {
    return null;
  }
  return { id: record.id, kind: record.kind, label: record.label };
}

function asWhyRow(value: unknown): WhyRow | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  if (typeof record.sentence !== "string" || !Array.isArray(record.evidence)) return null;
  if (!Array.isArray(record.dropped_ids)) return null;
  if (!record.dropped_ids.every((id): id is string => typeof id === "string")) return null;
  const evidence: Evidence[] = [];
  for (const item of record.evidence) {
    const parsed = asEvidence(item);
    if (!parsed) return null;
    evidence.push(parsed);
  }
  return { sentence: record.sentence, evidence, dropped_ids: record.dropped_ids };
}

function asProposal(value: unknown): RewriteProposal | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  if (
    typeof record.run_id !== "string" ||
    typeof record.base_version !== "string" ||
    typeof record.before !== "string" ||
    typeof record.text !== "string" ||
    typeof record.words !== "number" ||
    typeof record.chars !== "number" ||
    !Array.isArray(record.why) ||
    !isTarget(record.target)
  ) {
    return null;
  }
  const why: WhyRow[] = [];
  for (const row of record.why) {
    const parsed = asWhyRow(row);
    if (!parsed) return null;
    why.push(parsed);
  }
  return {
    run_id: record.run_id,
    target: record.target,
    base_version: record.base_version,
    before: record.before,
    text: record.text,
    why,
    words: record.words,
    chars: record.chars,
  };
}

function applyText(draft: Draft, target: RewriteTarget, text: string): Draft | null {
  if (target.type === "summary") return { ...draft, summary: text };
  if (target.type === "experience") {
    if (!draft.experience.some((item) => item.id === target.id)) return null;
    return {
      ...draft,
      experience: draft.experience.map((item) =>
        item.id === target.id ? { ...item, description: text } : item,
      ),
    };
  }
  if (!draft.projects.some((item) => item.id === target.id)) return null;
  return {
    ...draft,
    projects: draft.projects.map((item) =>
      item.id === target.id ? { ...item, description: text } : item,
    ),
  };
}

function findProposal(
  detail: Awaited<ReturnType<typeof fetchConversation>>,
  runId: string,
): RewriteProposal | null {
  for (const message of detail?.messages ?? []) {
    for (const part of message.parts) {
      if (part.type !== "data-rewrite-proposal") continue;
      const proposal = asProposal(part.data);
      if (proposal && proposal.run_id === runId) return proposal;
    }
  }
  return null;
}

function failureText(
  detail: Awaited<ReturnType<typeof fetchConversation>>,
  runId: string,
  errorCode: string | null,
): string {
  for (const message of detail?.messages ?? []) {
    if (message.role !== "assistant" || message.run_id !== runId) continue;
    for (const part of message.parts) {
      if (part.type === "text" && part.text) return part.text;
    }
  }
  return `The rewrite failed (${errorCode ?? "run_failed"}). Your credit has been refunded.`;
}

/**
 * The rewrite proposals of the editor: start one run per target, poll `GET /runs/{id}` every
 * second until it ends, read the proposal (or the failure message) from the hidden conversation,
 * and apply an accepted text to the draft only.
 */
export function useProposals({ draft, setDraft, version, onNotice, onConflict }: Options) {
  const [entries, setEntries] = useState<Record<string, ProposalEntry>>({});
  const entriesRef = useRef(entries);

  useEffect(() => {
    entriesRef.current = entries;
  }, [entries]);

  const update = useCallback(
    (key: string, make: (current: ProposalEntry | undefined) => ProposalEntry | null) => {
      setEntries((current) => {
        const next = make(current[key]);
        const copy = { ...current };
        if (next === null) delete copy[key];
        else copy[key] = next;
        return copy;
      });
    },
    [],
  );

  const start = useCallback(
    async (target: RewriteTarget, instruction: string) => {
      const key = targetKey(target);
      if (entriesRef.current[key]) return;
      update(key, () => ({ phase: "starting", key, target }));
      const trimmed = instruction.trim();
      const result = await startProposal(target, trimmed === "" ? null : trimmed, version);
      if (!result.ok) {
        if (result.code === "profile_conflict") {
          update(key, () => null);
          onConflict(result.version);
          return;
        }
        update(key, () => ({ phase: "failed", key, target, message: result.message }));
        return;
      }
      const { run_id: runId, conversation_id: conversationId } = result.data;
      update(key, (current) =>
        current?.key === key ? { phase: "running", key, target, runId, conversationId } : current ?? null,
      );
    },
    [version, onConflict, update],
  );

  const activeRunIds = useMemo(
    () =>
      Object.values(entries)
        .filter((entry) => entry.phase === "running")
        .map((entry) => entry.runId)
        .sort()
        .join(","),
    [entries],
  );

  useEffect(() => {
    if (!activeRunIds) return;
    let cancelled = false;
    const finish = async (
      entry: Extract<ProposalEntry, { phase: "running" }>,
      ok: boolean,
      errorCode: string | null,
    ) => {
      const detail = await fetchConversation(entry.conversationId);
      if (cancelled) return;
      if (ok) {
        const proposal = findProposal(detail, entry.runId);
        if (!proposal) return; // not persisted yet: the next tick asks again
        update(entry.key, (current) =>
          current?.phase === "running" && current.runId === entry.runId
            ? { phase: "done", key: entry.key, target: entry.target, proposal }
            : (current ?? null),
        );
        return;
      }
      const message = failureText(detail, entry.runId, errorCode);
      update(entry.key, (current) =>
        current?.phase === "running" && current.runId === entry.runId
          ? { phase: "failed", key: entry.key, target: entry.target, message }
          : (current ?? null),
      );
    };
    const poll = async () => {
      for (const entry of Object.values(entriesRef.current)) {
        if (entry.phase !== "running") continue;
        const info = await fetchRun(entry.runId);
        if (cancelled || !info) continue;
        if (info.status === "succeeded") await finish(entry, true, info.error_code);
        else if (info.status === "failed") await finish(entry, false, info.error_code);
      }
    };
    const timer = setInterval(() => void poll(), POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [activeRunIds, update]);

  const accept = useCallback(
    (key: string, text: string) => {
      const entry = entriesRef.current[key];
      if (!entry || entry.phase !== "done") return;
      if (entry.proposal.base_version !== version) return;
      const next = applyText(draft, entry.target, text);
      if (!next) return;
      setDraft(next);
      update(key, () => null);
      onNotice("Proposal applied to the draft. Preview and save to keep it.");
    },
    [draft, version, setDraft, update, onNotice],
  );

  const reject = useCallback(
    (key: string) => {
      update(key, () => null);
    },
    [update],
  );

  const running = useMemo(
    () =>
      Object.values(entries).some(
        (entry) => entry.phase === "starting" || entry.phase === "running",
      ),
    [entries],
  );

  const startEntry = useCallback(
    (target: RewriteTarget, instruction: string) => {
      void start(target, instruction);
    },
    [start],
  );

  return { entries, running, start: startEntry, accept, reject };
}
