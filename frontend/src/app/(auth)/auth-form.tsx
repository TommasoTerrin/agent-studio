"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { postJson, type ApiFailure } from "@/lib/api";

type Mode = "sign-in" | "sign-up";

const COPY = {
  "sign-in": {
    endpoint: "/api/v1/auth/login",
    submit: "Sign in",
    pending: "Signing in…",
    alternate: { text: "No account yet?", label: "Create one", href: "/sign-up" },
    autocomplete: "current-password",
  },
  "sign-up": {
    endpoint: "/api/v1/auth/register",
    submit: "Create account",
    pending: "Creating account…",
    alternate: { text: "Already registered?", label: "Sign in", href: "/sign-in" },
    autocomplete: "new-password",
  },
} as const;

export function AuthForm({ mode }: { mode: Mode }) {
  const copy = COPY[mode];
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiFailure | null>(null);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    const result = await postJson(copy.endpoint, {
      email: String(data.get("email") ?? "").trim(),
      password: String(data.get("password") ?? ""),
    });
    if (result.ok) {
      router.push("/");
      router.refresh();
      return;
    }
    setError(result.failure);
    setPending(false);
  }

  const emailError = error?.fields.email;
  const passwordError = error?.fields.password;
  const formError = error && !emailError && !passwordError ? error.message : null;

  return (
    <form onSubmit={onSubmit} noValidate className="mt-8 flex max-w-sm flex-col gap-5">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="email">Email</Label>
        <Input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          maxLength={254}
          aria-invalid={emailError ? true : undefined}
          aria-describedby={emailError ? "email-error" : undefined}
        />
        {emailError ? (
          <p id="email-error" className="text-sm text-destructive">
            {emailError}
          </p>
        ) : null}
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="password">Password</Label>
        <Input
          id="password"
          name="password"
          type="password"
          autoComplete={copy.autocomplete}
          required
          minLength={mode === "sign-up" ? 10 : undefined}
          maxLength={128}
          aria-invalid={passwordError ? true : undefined}
          aria-describedby={passwordError || mode === "sign-up" ? "password-hint" : undefined}
        />
        <p
          id="password-hint"
          className={passwordError ? "text-sm text-destructive" : "text-sm text-muted-foreground"}
        >
          {passwordError ?? (mode === "sign-up" ? "At least 10 characters." : "")}
        </p>
      </div>
      {formError ? (
        <p role="alert" className="border-l-2 border-destructive pl-3 text-sm text-destructive">
          {formError}
        </p>
      ) : null}
      <Button type="submit" size="lg" disabled={pending} className="self-start px-4">
        {pending ? copy.pending : copy.submit}
      </Button>
      <p className="border-t border-border pt-4 text-sm text-muted-foreground">
        {copy.alternate.text}{" "}
        <Link href={copy.alternate.href} className="text-primary underline">
          {copy.alternate.label}
        </Link>
      </p>
    </form>
  );
}
