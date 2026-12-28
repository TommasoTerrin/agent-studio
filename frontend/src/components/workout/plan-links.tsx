"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { regenerateToken } from "@/lib/workouts";

/**
 * Actions on one plan's tracker link: copy it, or replace it after a confirmation. Replacing the
 * token leaves the plan and its sessions untouched; the old link stops answering at once.
 */
export function PlanLinks({ planId, link }: { planId: string; link: string }) {
  const router = useRouter();
  const [copied, setCopied] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function copy() {
    setError(null);
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${link}`);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Copy failed. Select the link and copy it by hand.");
    }
  }

  async function replace() {
    setPending(true);
    setError(null);
    const plan = await regenerateToken(planId);
    setPending(false);
    if (!plan) {
      setError("The link could not be replaced. Try again in a moment.");
      return;
    }
    setConfirming(false);
    router.refresh();
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {confirming ? (
        <>
          <span role="status" className="text-sm text-muted-foreground">
            Replace the link? The old one stops working.
          </span>
          <Button
            type="button"
            size="sm"
            variant="destructive"
            disabled={pending}
            onClick={() => void replace()}
          >
            {pending ? "Replacing…" : "Replace link"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={pending}
            onClick={() => setConfirming(false)}
          >
            Cancel
          </Button>
        </>
      ) : (
        <>
          <Button type="button" size="sm" variant="outline" onClick={() => void copy()}>
            {copied ? "Copied" : "Copy link"}
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setConfirming(true)}>
            Replace link
          </Button>
        </>
      )}
      {error ? (
        <p role="alert" className="w-full text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
