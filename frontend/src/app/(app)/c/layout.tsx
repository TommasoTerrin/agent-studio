import { WorkspaceShell } from "@/components/chat/workspace-shell";
import { backendGet } from "@/lib/backend";
import type { ConversationSummary } from "@/lib/studio";

// The history sidebar. `router.refresh()` after a run re-renders this layout, so titles and
// ordering stay current.
export default async function WorkspaceLayout({ children }: LayoutProps<"/c">) {
  const list = await backendGet<{ items: ConversationSummary[] }>(
    "/api/v1/conversations?page_size=100",
  );
  return <WorkspaceShell conversations={list.data?.items ?? []}>{children}</WorkspaceShell>;
}
