"use client";

import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import type { ExerciseSeries, WeekOut } from "@/lib/workouts";

// Charts format dates in UTC so the server render and the browser hydration agree on the text.
const dayFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
const weekFormat = new Intl.DateTimeFormat("en", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

const day = (iso: string) => dayFormat.format(new Date(iso));
const week = (isoDate: string) => weekFormat.format(new Date(`${isoDate}T00:00:00Z`));

/** The heaviest added load per session for one exercise, with a text alternative. */
export function LoadChart({ series }: { series: ExerciseSeries }) {
  const config = {
    load: { label: `${series.name} (kg)`, color: "var(--chart-1)" },
  } satisfies ChartConfig;
  const data = series.points.map((point) => ({ day: day(point.at), load: point.load_kg }));
  const first = series.points[0];
  const latest = series.points[series.points.length - 1];
  return (
    <figure
      data-testid="load-chart"
      className="rounded-xl border border-border bg-surface px-4 py-4"
    >
      <figcaption className="font-heading text-lg tracking-tight">
        {series.name} — max load per session
      </figcaption>
      <ChartContainer config={config} className="mt-3 aspect-auto h-48 w-full">
        <LineChart data={data} margin={{ left: 0, right: 8, top: 4, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="day" tickLine={false} axisLine={false} tickMargin={8} minTickGap={12} />
          <YAxis width={36} tickLine={false} axisLine={false} domain={["auto", "auto"]} />
          <ChartTooltip content={<ChartTooltipContent />} />
          <Line
            type="monotone"
            dataKey="load"
            stroke="var(--color-load)"
            strokeWidth={2}
            dot={{ r: 3 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ChartContainer>
      <p className="mt-2 text-sm text-muted-foreground" data-testid="load-chart-summary">
        Latest: {latest.load_kg} kg on {day(latest.at)}. {series.points.length} completed{" "}
        {series.points.length === 1 ? "session" : "sessions"} from {first.load_kg} kg to{" "}
        {latest.load_kg} kg.
      </p>
    </figure>
  );
}

/** Completed sessions per ISO week for the last 12 weeks, with a text alternative. */
export function SessionsChart({ weeks }: { weeks: WeekOut[] }) {
  const config = {
    sessions: { label: "Sessions", color: "var(--chart-2)" },
  } satisfies ChartConfig;
  const data = weeks.map((entry) => ({ week: week(entry.week_start), sessions: entry.sessions }));
  const total = weeks.reduce((sum, entry) => sum + entry.sessions, 0);
  const latest = weeks[weeks.length - 1];
  const previous = weeks[weeks.length - 2];
  const busiest = weeks.reduce((best, entry) => (entry.sessions > best.sessions ? entry : best));
  return (
    <figure
      data-testid="weeks-chart"
      className="rounded-xl border border-border bg-surface px-4 py-4"
    >
      <figcaption className="font-heading text-lg tracking-tight">
        Sessions per week — last 12 weeks
      </figcaption>
      <ChartContainer config={config} className="mt-3 aspect-auto h-44 w-full">
        <BarChart data={data} margin={{ left: 0, right: 8, top: 4, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="week"
            tickLine={false}
            axisLine={false}
            tickMargin={8}
            interval="preserveStartEnd"
          />
          <YAxis width={24} allowDecimals={false} tickLine={false} axisLine={false} />
          <ChartTooltip content={<ChartTooltipContent />} />
          <Bar dataKey="sessions" fill="var(--color-sessions)" radius={4} isAnimationActive={false} />
        </BarChart>
      </ChartContainer>
      <p className="mt-2 text-sm text-muted-foreground" data-testid="weeks-chart-summary">
        {total} {total === 1 ? "session" : "sessions"} in the last 12 weeks. This week:{" "}
        {latest.sessions}; last week: {previous.sessions}; busiest week: {busiest.sessions} (week of{" "}
        {week(busiest.week_start)}).
      </p>
    </figure>
  );
}
