import type { Metadata } from "next";
import { TopUpButton } from "@/components/account/top-up-button";
import { backendGet } from "@/lib/backend";

export const metadata: Metadata = { title: "Account" };

type CreditEntry = {
  id: string;
  type: string;
  amount: number;
  balance_after: number;
  reason: string | null;
  run_id: string | null;
  created_at: string;
};

type Credits = {
  balance: number;
  entries: CreditEntry[];
  page: number;
  page_size: number;
  total: number;
  topup_max: number;
};

const TYPE_LABELS: Record<string, string> = {
  signup_grant: "Signup grant",
  admin_grant: "Admin grant",
  run_debit: "Run",
  run_refund: "Refund",
  self_topup: "Top-up",
};

const formatDate = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" });

export default async function AccountPage() {
  const credits = await backendGet<Credits>("/api/v1/credits");
  if (!credits.data) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-8 sm:px-8">
        <h1 className="font-heading text-3xl tracking-tight">Account</h1>
        <p role="status" className="mt-8 rounded-md border border-border bg-muted px-4 py-3">
          Your credit balance is unavailable right now. Reload in a moment.
        </p>
      </div>
    );
  }
  const { balance, entries, topup_max } = credits.data;
  return (
    <div className="mx-auto w-full max-w-3xl px-5 py-8 sm:px-8">
      <h1 className="font-heading text-3xl tracking-tight">Account</h1>
      <p className="mt-2 max-w-prose text-muted-foreground">
        Credits are a local counter for this app: no payment is involved, and each run is charged
        when it starts and refunded if it fails.
      </p>
      <section
        aria-labelledby="balance-heading"
        className="mt-8 rounded-xl border border-border bg-surface px-5 py-4"
      >
        <h2 id="balance-heading" className="text-sm text-muted-foreground">
          Balance
        </h2>
        <p className="mt-1 font-heading text-4xl tracking-tight tabular-nums">
          {balance}{" "}
          <span className="text-lg text-muted-foreground">
            {balance === 1 ? "credit" : "credits"}
          </span>
        </p>
        <div className="mt-4">
          <TopUpButton amount={topup_max} />
        </div>
      </section>
      <section aria-labelledby="history-heading" className="mt-10">
        <h2 id="history-heading" className="font-heading text-xl tracking-tight">
          History
        </h2>
        {entries.length === 0 ? (
          <p className="mt-4 text-muted-foreground">No credit movements yet.</p>
        ) : (
          <table className="mt-4 w-full border-collapse text-sm">
            <caption className="sr-only">
              Credit movements, newest first: date, type, amount and balance after.
            </caption>
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th scope="col" className="py-2 pr-3 font-medium">
                  Date
                </th>
                <th scope="col" className="py-2 pr-3 font-medium">
                  Type
                </th>
                <th scope="col" className="py-2 pr-3 text-right font-medium">
                  Amount
                </th>
                <th scope="col" className="py-2 text-right font-medium">
                  Balance after
                </th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id} className="border-b border-border/60 last:border-b-0">
                  <td className="py-2 pr-3 align-top whitespace-nowrap">
                    <time dateTime={entry.created_at} suppressHydrationWarning>
                      {formatDate.format(new Date(entry.created_at))}
                    </time>
                  </td>
                  <td className="py-2 pr-3 align-top">
                    {TYPE_LABELS[entry.type] ?? entry.type}
                    {entry.reason ? (
                      <span className="block text-xs text-muted-foreground">{entry.reason}</span>
                    ) : null}
                  </td>
                  <td className="py-2 pr-3 text-right align-top tabular-nums">
                    {entry.amount > 0 ? "+" : "−"}
                    {Math.abs(entry.amount)}
                  </td>
                  <td className="py-2 text-right align-top tabular-nums">
                    {entry.balance_after}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
