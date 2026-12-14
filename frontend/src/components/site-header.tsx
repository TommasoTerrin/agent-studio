import Link from "next/link";
import { SignOutButton } from "@/components/sign-out-button";
import { getSession } from "@/lib/session";

const repoUrl = process.env.NEXT_PUBLIC_REPO_URL;

export async function SiteHeader() {
  const session = await getSession();
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 py-4 sm:px-8">
        <Link href="/" className="font-heading text-xl tracking-tight no-underline">
          Agent Studio
        </Link>
        <div data-slot="account" className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
          {repoUrl ? (
            <a href={repoUrl} className="text-muted-foreground underline" rel="noopener noreferrer">
              Source
            </a>
          ) : null}
          {session ? (
            <>
              <Link href="/cv" className="text-primary underline">
                CV
              </Link>
              <Link href="/account" className="text-muted-foreground underline">
                {session.email}
              </Link>
              <span aria-label={`${session.credits} credits`} className="tabular-nums">
                {session.credits} {session.credits === 1 ? "credit" : "credits"}
              </span>
              <SignOutButton />
            </>
          ) : (
            <>
              <Link href="/sign-in" className="text-primary underline">
                Sign in
              </Link>
              <Link href="/sign-up" className="text-primary underline">
                Create account
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
