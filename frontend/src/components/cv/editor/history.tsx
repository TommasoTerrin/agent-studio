"use client";

import { ArrowLeftIcon, XIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { historyList, restoreSnapshot, snapshotDetail, type ApiResult } from "./api";
import type { Snapshot, SnapshotDetail } from "./types";

const stamp = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "medium" });

function formatStamp(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : stamp.format(date);
}

function problemsOf(result: Extract<ApiResult<never>, { ok: false }>): string[] {
  return [...result.general, ...Object.values(result.problems)];
}

type Banner = { text: string; details?: string[] };

function ChangesTable({ changes }: { changes: SnapshotDetail["changes"] }) {
  if (changes.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No differences: this snapshot matches the current profile.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">What restoring this snapshot would change</caption>
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="py-1 pr-3 font-medium">
              Field
            </th>
            <th scope="col" className="py-1 pr-3 font-medium">
              Current
            </th>
            <th scope="col" className="py-1 font-medium">
              In this snapshot
            </th>
          </tr>
        </thead>
        <tbody>
          {changes.map((change) => (
            <tr key={change.path} className="border-t border-border align-top">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                {change.label}
                <span className="mt-0.5 block font-mono text-xs text-muted-foreground">
                  {change.path}
                </span>
              </th>
              <td className="py-2 pr-3 whitespace-pre-wrap text-muted-foreground">
                {change.before ?? <span className="italic">empty</span>}
              </td>
              <td className="py-2 whitespace-pre-wrap">
                {change.after ?? <span className="italic text-muted-foreground">removed</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The history drawer: every snapshot of the profile file (newest first), one snapshot with its
 * changes against the current profile, and Restore behind a confirmation. Restoring saves a new
 * version through the backend, so the page reloads on success to show the restored state.
 */
export function HistoryDrawer({
  history,
  version,
  onClose,
  onConflict,
}: {
  history: Snapshot[];
  version: string;
  onClose: () => void;
  onConflict: (version: string | null) => void;
}) {
  const [snapshots, setSnapshots] = useState<Snapshot[]>(history);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SnapshotDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  const refreshList = useCallback(async () => {
    const result = await historyList();
    if (!result.ok) {
      setBanner({ text: result.message });
      return;
    }
    setSnapshots(result.data.history);
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => void refreshList(), 0);
    return () => clearTimeout(timer);
  }, [refreshList]);

  useEffect(() => {
    closeButton.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function openSnapshot(id: string) {
    setSelectedId(id);
    setDetail(null);
    setConfirming(false);
    setBanner(null);
    setLoadingDetail(true);
    const result = await snapshotDetail(id);
    setLoadingDetail(false);
    if (!result.ok) {
      setBanner({ text: result.message });
      if (result.code === "snapshot_not_found") void refreshList();
      return;
    }
    setDetail(result.data);
  }

  async function restore() {
    if (!selectedId || restoring) return;
    setRestoring(true);
    setBanner(null);
    const result = await restoreSnapshot(version, selectedId);
    if (!result.ok) {
      setRestoring(false);
      setConfirming(false);
      if (result.code === "profile_conflict") {
        onConflict(result.version);
        setBanner({ text: result.message });
        return;
      }
      setBanner({ text: result.message, details: problemsOf(result) });
      if (result.code === "snapshot_not_found") await refreshList();
      return;
    }
    // The restored file is a new version with a new profile: reload shows the editor state.
    window.location.reload();
  }

  const selected = snapshots.find((snapshot) => snapshot.id === selectedId) ?? null;
  const invalid = detail !== null && (detail.profile === null || detail.problems.length > 0);

  return (
    <div className="fixed inset-0 z-40">
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-foreground/25"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="history-title"
        className="absolute top-0 right-0 flex h-full w-full max-w-lg flex-col border-l border-border bg-surface shadow-xl"
      >
        <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
          <div className="flex items-center gap-2">
            {selectedId ? (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="Back to all snapshots"
                onClick={() => {
                  setSelectedId(null);
                  setDetail(null);
                  setConfirming(false);
                  setBanner(null);
                }}
              >
                <ArrowLeftIcon aria-hidden />
              </Button>
            ) : null}
            <h2 id="history-title" className="font-heading text-xl">
              {selected
                ? `Snapshot ${formatStamp(selected.timestamp)}`
                : "Profile history"}
            </h2>
          </div>
          <Button
            ref={closeButton}
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Close history"
            onClick={onClose}
          >
            <XIcon aria-hidden />
          </Button>
        </header>

        <div className="flex-1 overflow-y-auto px-4 py-4">
          {banner ? (
            <div
              role="alert"
              className="mb-4 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
            >
              <p>{banner.text}</p>
              {banner.details && banner.details.length > 0 ? (
                <ul className="mt-1 list-disc pl-5">
                  {banner.details.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}

          {selectedId ? (
            <div className="flex flex-col gap-4">
              {selected ? (
                <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                  Version <span className="font-mono text-foreground">{selected.version}</span>
                  {selected.current ? (
                    <span className="rounded-sm bg-secondary px-1.5 py-0.5 text-xs text-secondary-foreground">
                      matches the current profile
                    </span>
                  ) : null}
                  <span className="block basis-full font-mono text-xs">{selected.id}</span>
                </p>
              ) : null}
              {loadingDetail ? (
                <p role="status" className="text-sm text-muted-foreground">
                  Loading snapshot…
                </p>
              ) : null}
              {detail ? (
                <>
                  {invalid ? (
                    <div
                      role="status"
                      className="rounded-md border border-border bg-muted px-3 py-2 text-sm"
                    >
                      <p className="font-medium">
                        This snapshot does not validate under the current schema, so it cannot be
                        restored.
                      </p>
                      <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                        {detail.problems.map((problem, index) => (
                          <li key={index}>{problem.msg}</li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <>
                      <p className="text-sm text-muted-foreground">
                        Restoring would change the profile as follows; the CV and the version
                        update only when you confirm.
                      </p>
                      <ChangesTable changes={detail.changes} />
                      {confirming ? (
                        <div className="rounded-md border border-border bg-background p-3 text-sm">
                          <p>
                            Restore this snapshot as a new version? The current file is kept in the
                            history folder. Items added after this snapshot are removed and their
                            ids retired: the current state can then no longer be restored from here,
                            only copied back by hand from that folder.
                          </p>
                          <div className="mt-3 flex flex-wrap gap-2">
                            <Button
                              type="button"
                              size="sm"
                              disabled={restoring}
                              onClick={() => void restore()}
                            >
                              {restoring ? "Restoring…" : "Restore this snapshot"}
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              disabled={restoring}
                              onClick={() => setConfirming(false)}
                            >
                              Cancel
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setConfirming(true)}
                          >
                            Restore this snapshot
                          </Button>
                        </div>
                      )}
                    </>
                  )}
                </>
              ) : null}
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-muted-foreground">
                Each snapshot is the file a save replaced, kept next to the profile. Newest first.
              </p>
              {snapshots.length === 0 ? (
                <p role="status" className="rounded-md border border-border bg-muted px-3 py-2 text-sm">
                  No snapshots yet. Saving an edit stores the replaced file here.
                </p>
              ) : (
                <ol className="flex flex-col gap-2">
                  {snapshots.map((snapshot) => (
                    <li
                      key={snapshot.id}
                      className={cn(
                        "flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2",
                      )}
                    >
                      <div className="min-w-0">
                        <p className="text-sm">{formatStamp(snapshot.timestamp)}</p>
                        <p className="text-xs text-muted-foreground">
                          <span className="font-mono">{snapshot.version}</span>
                          {snapshot.current ? " · matches the current profile" : ""}
                        </p>
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        aria-label={`View snapshot ${formatStamp(snapshot.timestamp)}`}
                        onClick={() => void openSnapshot(snapshot.id)}
                      >
                        View
                      </Button>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
