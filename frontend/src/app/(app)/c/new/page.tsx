import type { Metadata } from "next";
import { NewProspect } from "@/components/chat/new-prospect";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import type { AgentInfo } from "@/lib/studio";

export const metadata: Metadata = { title: "New prospect" };

export default async function NewProspectPage() {
  const [session, agents] = await Promise.all([
    getSession(),
    backendGet<AgentInfo[]>("/api/v1/agents"),
  ]);
  const agent = agents.data?.[0];
  if (!agent) {
    return (
      <p role="alert" className="p-6 text-destructive">
        The agent catalogue is unavailable right now. Reload in a moment.
      </p>
    );
  }
  return <NewProspect agent={agent} balance={session?.credits ?? 0} />;
}
