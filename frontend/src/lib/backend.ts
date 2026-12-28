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

// Probe a backend resource with the visitor's cookie and return only its status (body discarded).
export async function backendStatus(path: string): Promise<number> {
  const cookieHeader = (await cookies()).toString();
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base || !cookieHeader) return 401;
  try {
    const response = await fetch(`${base.replace(/\/$/, "")}${path}`, {
      headers: { cookie: cookieHeader },
      cache: "no-store",
    });
    await response.arrayBuffer(); // drain the body so the connection is released
    return response.status;
  } catch {
    return 502;
  }
}

// Fetch a public backend resource without the visitor's cookie: the tracker link is the only
// credential there, so a signed-in owner and a phone without a session see the same answer.
export async function backendPublicGet<T>(
  path: string,
): Promise<{ status: number; data: T | null }> {
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base) return { status: 502, data: null };
  try {
    const response = await fetch(`${base.replace(/\/$/, "")}${path}`, {
      headers: { accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return { status: response.status, data: null };
    return { status: response.status, data: (await response.json()) as T };
  } catch {
    return { status: 502, data: null };
  }
}
