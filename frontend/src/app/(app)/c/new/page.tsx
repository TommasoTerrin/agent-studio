import type { Metadata } from "next";
import { NewScreening } from "@/components/chat/new-screening";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import type { AgentInfo } from "@/lib/studio";

export const metadata: Metadata = { title: "New screening" };

export default async function NewScreeningPage() {
  const [session, agents] = await Promise.all([
    getSession(),
    backendGet<AgentInfo[]>("/api/v1/agents"),
  ]);
  const agent = agents.data?.find((a) => a.id === "job-screening");
  if (!agent) {
    return (
      <p role="alert" className="p-6 text-destructive">
        The agent catalogue is unavailable right now. Reload in a moment.
      </p>
    );
  }
  return <NewScreening agent={agent} balance={session?.credits ?? 0} />;
}
