export default function Loading() {
  return (
    <div className="flex min-h-0 flex-1 flex-col" aria-busy="true">
      <p className="sr-only" role="status">
        Loading the conversation
      </p>
      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 px-4 py-6 sm:px-6">
        <div className="ml-auto h-24 w-3/4 animate-pulse rounded-lg bg-muted" />
        <div className="h-16 w-2/3 animate-pulse rounded-lg bg-muted" />
        <div className="h-14 w-full max-w-md animate-pulse rounded-lg bg-muted" />
      </div>
    </div>
  );
}
