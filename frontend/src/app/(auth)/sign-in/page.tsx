import type { Metadata } from "next";
import { AuthForm } from "../auth-form";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <section>
      <h1 className="text-4xl sm:text-5xl">Sign in</h1>
      <p className="mt-3 text-muted-foreground">Use the email and password you registered with.</p>
      <AuthForm mode="sign-in" />
    </section>
  );
}
