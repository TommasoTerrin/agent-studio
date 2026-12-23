import { WorkspaceShell } from "@/components/chat/workspace-shell";
import { backendGet } from "@/lib/backend";
import type { ConversationSummary } from "@/lib/studio";

// The history sidebar. `router.refresh()` after a run re-renders this layout, so titles and
// ordering stay current. Workout conversations have their own workspace, so they stay out of this
// list until the `agent-hub` change replaces it with per-agent workspaces.
export default async function WorkspaceLayout({ children }: LayoutProps<"/c">) {
  const list = await backendGet<{ items: ConversationSummary[] }>(
    "/api/v1/conversations?page_size=100&exclude_agent_id=workout",
  );
  return <WorkspaceShell conversations={list.data?.items ?? []}>{children}</WorkspaceShell>;
}
