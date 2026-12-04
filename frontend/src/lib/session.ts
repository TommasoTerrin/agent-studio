import { cache } from "react";
import { cookies } from "next/headers";

export type Session = { id: string; email: string; role: string; credits: number };

// Server-side session check: forwards the session cookie to FastAPI, which stays the only
// authority. Memoised per request so the header and the layouts share one call.
// cookies() must run before any early return: it is what marks every caller as dynamic.
// Returning first (e.g. when BACKEND_INTERNAL_URL is unset during `next build`) would let
// Next.js prerender the anonymous result, baking a sign-in redirect into protected pages.
export const getSession = cache(async (): Promise<Session | null> => {
  const cookieHeader = (await cookies()).toString();
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base || !cookieHeader) return null;
  try {
    const response = await fetch(`${base.replace(/\/$/, "")}/api/v1/auth/me`, {
      headers: { cookie: cookieHeader, accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return null;
    return (await response.json()) as Session;
  } catch {
    return null;
  }
});
