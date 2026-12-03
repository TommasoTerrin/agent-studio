import Link from "next/link";

export function SiteHeader() {
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-baseline justify-between gap-x-6 gap-y-1 px-5 py-4 sm:px-8">
        <Link href="/" className="font-heading text-xl tracking-tight no-underline">
          Agent Studio
        </Link>
        {/* Placeholder: replaced by the signed-in user and credit balance in identity-and-credits. */}
        <div data-slot="account" className="text-sm text-muted-foreground">
          Not signed in
        </div>
      </div>
    </header>
  );
}
