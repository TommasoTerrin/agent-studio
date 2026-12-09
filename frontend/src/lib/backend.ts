import { cookies } from "next/headers";

// Server-side read of the FastAPI backend with the visitor's session cookie. FastAPI stays the
// only authority: this only forwards the cookie and reports the status.
export async function backendGet<T>(path: string): Promise<{ status: number; data: T | null }> {
  const cookieHeader = (await cookies()).toString();
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base || !cookieHeader) return { status: 401, data: null };
  try {
    const response = await fetch(`${base.replace(/\/$/, "")}${path}`, {
      headers: { cookie: cookieHeader, accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return { status: response.status, data: null };
    return { status: response.status, data: (await response.json()) as T };
  } catch {
    return { status: 502, data: null };
  }
}
