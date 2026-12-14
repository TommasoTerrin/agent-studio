"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

/**
 * Adds `topup_max` credits to the signed-in wallet. The idempotency key is minted when the page
 * renders and kept until a top-up succeeds, so a retried click cannot credit twice.
 */
export function TopUpButton({ amount }: { amount: number }) {
  const router = useRouter();
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function topUp() {
    setPending(true);
    setError(null);
    try {
      const response = await fetch("/api/v1/credits/top-ups", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ amount, idempotency_key: key }),
      });
      if (!response.ok) {
        setError(
          response.status === 422
            ? "That top-up amount is not allowed right now."
            : "The top-up could not be completed. Try again in a moment.",
        );
        return;
      }
      setKey(crypto.randomUUID()); // the next click is a new top-up, not a replay
      router.refresh();
    } catch {
      setError("The connection was interrupted. Reload to see your balance.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <Button type="button" disabled={pending} onClick={() => void topUp()}>
        {pending ? "Adding credits…" : `Add ${credits(amount)}`}
      </Button>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
