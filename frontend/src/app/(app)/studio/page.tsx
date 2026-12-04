import { redirect } from "next/navigation";

// The workspace lives under /c; /studio stays as the post-sign-in landing point.
export default function StudioPage() {
  redirect("/c/new");
}
