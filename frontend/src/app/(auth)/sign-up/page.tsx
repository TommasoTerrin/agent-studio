import type { Metadata } from "next";
import { AuthForm } from "../auth-form";

export const metadata: Metadata = { title: "Create account" };

export default function SignUpPage() {
  return (
    <section>
      <h1 className="text-4xl sm:text-5xl">Create your account</h1>
      <p className="mt-3 max-w-[52ch] text-muted-foreground">
        New accounts start with 10 credits. Each agent run costs one.
      </p>
      <AuthForm mode="sign-up" />
    </section>
  );
}
