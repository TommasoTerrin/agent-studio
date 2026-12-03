const repoUrl = process.env.NEXT_PUBLIC_REPO_URL;

export function SiteFooter() {
  return (
    <footer className="border-t border-border">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-baseline justify-between gap-x-6 gap-y-1 px-5 py-5 text-sm text-muted-foreground sm:px-8">
        <p>A candidate-side tool. It does not rank or screen people.</p>
        {repoUrl ? (
          <a href={repoUrl} className="text-primary underline" rel="noopener noreferrer">
            Source code on GitHub
          </a>
        ) : null}
      </div>
    </footer>
  );
}
