// Same-origin proxy: browser -> Next.js -> FastAPI. No business logic lives here.
// The backend URL is read at request time so one image works in any environment.

export const dynamic = "force-dynamic";

const FORWARDED_REQUEST_HEADERS = [
  "cookie",
  "origin",
  "content-type",
  "accept",
  // Forwarded as received. It is client-controlled unless a trusted reverse proxy in front
  // overwrites it, so the backend must not rate-limit on it without that guarantee.
  "x-forwarded-for",
] as const;

// fetch() transparently decodes the body, so these no longer describe what we send back.
const DROPPED_RESPONSE_HEADERS = new Set([
  "content-encoding",
  "content-length",
  "transfer-encoding",
  "connection",
  "keep-alive",
  "set-cookie", // re-added individually below
]);

type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(request: Request, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const base = process.env.BACKEND_INTERNAL_URL;
  if (!base) {
    return problem(500, "proxy_misconfigured", "Backend URL is not configured");
  }

  if (path.some((segment) => segment === "" || segment === "." || segment === "..")) {
    return problem(400, "bad_request", "Invalid path");
  }

  const incoming = new URL(request.url);
  const target = `${base.replace(/\/$/, "")}/api/${path.join("/")}${incoming.search}`;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      // Required by Node's fetch when streaming a request body.
      ...(hasBody ? { duplex: "half" } : {}),
      redirect: "manual",
      cache: "no-store",
      signal: request.signal, // client disconnect cancels the upstream stream
    } as RequestInit);
  } catch {
    return problem(502, "bad_gateway", "Backend unavailable");
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!DROPPED_RESPONSE_HEADERS.has(name.toLowerCase())) responseHeaders.set(name, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("set-cookie", cookie);
  }

  // Streamed through untouched so SSE events reach the browser as they are produced.
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

function problem(status: number, code: string, title: string): Response {
  return new Response(
    JSON.stringify({ type: `urn:agent-studio:problem:${code}`, title, status, code }),
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

export {
  proxy as GET,
  proxy as POST,
  proxy as PUT,
  proxy as PATCH,
  proxy as DELETE,
  proxy as HEAD,
  proxy as OPTIONS,
};
