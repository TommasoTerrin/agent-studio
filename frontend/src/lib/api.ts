// Browser-side helper for the same-origin proxy. The backend stays the only authority:
// this only shapes requests and turns problem+json answers into messages for people.

export type FieldErrors = Partial<Record<"email" | "password", string>>;

export type ApiFailure = { code: string; message: string; fields: FieldErrors };

type Problem = {
  code?: string;
  title?: string;
  errors?: { loc: (string | number)[]; msg: string }[];
};

const MESSAGES: Record<string, string> = {
  email_taken: "An account with this email already exists. Sign in instead.",
  invalid_credentials: "Email or password is incorrect.",
  csrf_failed: "This request was blocked. Reload the page and try again.",
  bad_gateway: "The service is unavailable right now. Try again in a moment.",
};

export async function postJson(
  path: string,
  body: unknown,
): Promise<{ ok: true } | { ok: false; failure: ApiFailure }> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    return failure("bad_gateway");
  }
  if (response.ok) return { ok: true };

  const problem: Problem = await response.json().catch(() => ({}));
  const fields: FieldErrors = {};
  for (const error of problem.errors ?? []) {
    const field = error.loc[error.loc.length - 1];
    if (field === "email") fields.email = "Enter a valid email address.";
    if (field === "password") fields.password = "Use 10 to 128 characters.";
  }
  return failure(problem.code ?? "unknown", fields);
}

function failure(code: string, fields: FieldErrors = {}): { ok: false; failure: ApiFailure } {
  const message = MESSAGES[code] ?? "Something went wrong. Try again.";
  return { ok: false, failure: { code, message, fields } };
}
