const REASONS: Record<string, string> = {
  synthetic:
    "The active profile is the synthetic example profile. It is never edited: add your own profile instead.",
  public:
    "The active profile is the committed public profile. It is never edited: add your own profile instead.",
  outside_private:
    "The active profile file is not inside a profiles/private folder, so the editor will not write it.",
  unsupported_yaml:
    "The profile file uses YAML the editor cannot rewrite without losing it (anchors, aliases or flow collections).",
  not_writable: "The profile file or its folder is not writable by the application.",
  admin_only: "Editing the profile is limited to administrators on this deployment.",
  unavailable: "The active profile is not editable from this account.",
};

/** Why the CV is read-only, with the README section that explains how to use your own profile. */
export function ReadOnlyNotice({
  reason,
  readmeUrl,
}: {
  reason: string | null;
  readmeUrl: string;
}) {
  const explanation = (reason && REASONS[reason]) || "The active profile cannot be edited here.";
  return (
    <div role="note" className="mt-6 rounded-md border border-border bg-muted px-4 py-3 text-sm">
      <p className="font-medium">This profile is read-only.</p>
      <p className="mt-1 text-muted-foreground">
        {explanation}{" "}
        <a href={readmeUrl} className="text-primary underline" rel="noopener noreferrer">
          Use your own CV
        </a>{" "}
        in the README explains how to point the app at a profile you can edit.
      </p>
    </div>
  );
}
