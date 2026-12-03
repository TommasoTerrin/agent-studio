import { redirect } from "next/navigation";
import { getSession } from "@/lib/session";

// Every page in this group requires a session; the backend decides what a valid one is.
export default async function AppLayout({ children }: LayoutProps<"/">) {
  if (!(await getSession())) redirect("/sign-in");
  return children;
}
