import type { Metadata } from "next";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { LoadChart, SessionsChart } from "@/components/workout/insight-charts";
import { PlanLinks } from "@/components/workout/plan-links";
import { backendGet } from "@/lib/backend";
import type { Insights, RecordOut, WorkoutList } from "@/lib/workouts";

export const metadata: Metadata = { title: "Workouts" };

const DAY = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
const day = (iso: string) => DAY.format(new Date(iso));

function bestLoadText(record: RecordOut): string {
  const best = record.best_load;
  if (!best) return "—";
  if (best.reps !== null) return `${best.load_kg} kg × ${best.reps} reps on ${day(best.at)}`;
  if (best.seconds !== null) return `${best.load_kg} kg × ${best.seconds} s on ${day(best.at)}`;
  return `${best.load_kg} kg on ${day(best.at)}`;
}

function oneRepMaxText(record: RecordOut): string {
  const estimate = record.estimated_1rm;
  if (!estimate) return "—";
  return `${estimate.value_kg} kg (from ${estimate.reps} reps at ${estimate.load_kg} kg)`;
}

function longestText(record: RecordOut): string {
  const longest = record.longest_time;
  if (!longest) return "—";
  return `${longest.seconds} s on ${day(longest.at)}`;
}

export default async function WorkoutsPage() {
  const [list, insights] = await Promise.all([
    backendGet<WorkoutList>("/api/v1/workouts"),
    backendGet<Insights>("/api/v1/workouts/insights"),
  ]);
  if (!list.data) {
    return (
      <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-8">
        <h1 className="font-heading text-3xl tracking-tight">Workouts</h1>
        <p role="status" className="mt-8 rounded-md border border-border bg-muted px-4 py-3">
          Your workouts are unavailable right now. Reload in a moment.
        </p>
      </div>
    );
  }
  const { plans, drafts } = list.data;
  const report = insights.data;

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">Workouts</h1>
          <p className="mt-2 max-w-prose text-muted-foreground">
            Plans you saved, drafts still open, and how your training is going.
          </p>
        </div>
        <Link href="/workouts/new" className={buttonVariants()}>
          New plan
        </Link>
      </header>

      <section aria-labelledby="plans-heading" className="mt-10">
        <h2 id="plans-heading" className="font-heading text-xl tracking-tight">
          Plans
        </h2>
        {plans.length === 0 ? (
          <p className="mt-3 text-muted-foreground">
            No plans yet. Describe a workout to draft your first plan.
          </p>
        ) : (
          <ul className="mt-4 flex flex-col gap-3">
            {plans.map((plan) => (
              <li
                key={plan.id}
                data-testid="plan-row"
                className="rounded-xl border border-border bg-surface px-5 py-4"
              >
                <h3 className="font-heading text-lg tracking-tight">{plan.title}</h3>
                <p className="mt-1 text-sm text-muted-foreground">
                  {plan.exercise_count} {plan.exercise_count === 1 ? "exercise" : "exercises"} ·{" "}
                  {plan.session_count} {plan.session_count === 1 ? "session" : "sessions"}
                  {plan.last_session_at
                    ? ` · last on ${day(plan.last_session_at)}`
                    : " · no sessions yet"}
                </p>
                <a
                  data-testid="plan-link"
                  href={plan.link}
                  className="mt-3 block font-mono text-sm break-all text-primary underline-offset-4 hover:underline"
                >
                  {plan.link}
                </a>
                <div className="mt-3">
                  <PlanLinks planId={plan.id} link={plan.link} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="drafts-heading" className="mt-10">
        <h2 id="drafts-heading" className="font-heading text-xl tracking-tight">
          Drafts
        </h2>
        {drafts.length === 0 ? (
          <p className="mt-3 text-muted-foreground">No unsaved drafts.</p>
        ) : (
          <ul className="mt-4 flex flex-col gap-2">
            {drafts.map((entry) => (
              <li
                key={entry.run_id}
                data-testid="draft-row"
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 rounded-xl border border-border bg-surface px-5 py-3"
              >
                <Link
                  href={`/workouts/c/${entry.conversation_id}`}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {entry.title}
                </Link>
                <span className="text-sm text-muted-foreground">
                  drafted <time dateTime={entry.created_at}>{day(entry.created_at)}</time>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="insights-heading" className="mt-10">
        <h2 id="insights-heading" className="font-heading text-xl tracking-tight">
          Insights
        </h2>
        {!report ? (
          <p role="status" className="mt-3 rounded-md border border-border bg-muted px-4 py-3">
            Your insights are unavailable right now. Reload in a moment.
          </p>
        ) : report.sessions.length === 0 ? (
          <p
            data-testid="insights-empty"
            className="mt-3 max-w-prose text-muted-foreground"
          >
            Insights appear after your first session logged from a tracker link. Open a plan&apos;s
            link above on your phone to start.
          </p>
        ) : (
          <>
            <div className="mt-4 flex flex-col gap-4">
              {report.series.length === 0 ? (
                <p className="text-muted-foreground">
                  No loaded sets yet, so there is no load progression to chart.
                </p>
              ) : (
                report.series.map((series) => <LoadChart key={series.name_key} series={series} />)
              )}
              <SessionsChart weeks={report.weeks} />
            </div>

            <h3 className="mt-10 font-heading text-lg tracking-tight">Records</h3>
            <ul data-testid="records" className="mt-3 grid gap-3 sm:grid-cols-2">
              {report.records.map((record) => (
                <li
                  key={record.name_key}
                  data-testid="record-row"
                  className="rounded-xl border border-border bg-surface px-5 py-4"
                >
                  <p className="font-medium">{record.name}</p>
                  <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                    <dt className="text-muted-foreground">Best load</dt>
                    <dd className="tabular-nums">{bestLoadText(record)}</dd>
                    <dt className="text-muted-foreground">Est. 1RM</dt>
                    <dd className="tabular-nums">{oneRepMaxText(record)}</dd>
                    <dt className="text-muted-foreground">Longest</dt>
                    <dd className="tabular-nums">{longestText(record)}</dd>
                  </dl>
                </li>
              ))}
            </ul>

            <h3 className="mt-10 font-heading text-lg tracking-tight">Completed sessions</h3>
            <ul data-testid="sessions" className="mt-3 flex flex-col gap-2">
              {report.sessions.map((entry) => (
                <li
                  key={entry.session_id}
                  data-testid="session-row"
                  className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 rounded-xl border border-border bg-surface px-5 py-3 text-sm"
                >
                  <span>
                    <time dateTime={entry.at} className="font-medium">
                      {day(entry.at)}
                    </time>{" "}
                    <span className="text-muted-foreground">{entry.plan_title}</span>
                  </span>
                  <span className="tabular-nums">
                    {entry.logged_sets}/{entry.planned_sets} sets, {entry.below_target} below target
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
