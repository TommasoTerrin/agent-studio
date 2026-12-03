import { cache } from "react";
import { cookies } from "next/headers";

export type Session = { id: string; email: string; role: string; credits: number };

// Server-side session check: forwards the session cookie to FastAPI, which stays the only
// authority. Memoised per request so the header and the layouts share one call.
export const getSession = cache(async (): Promise<Session | null> => {
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base) return null;
  const cookieHeader = (await cookies()).toString();
  if (!cookieHeader) return null;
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
