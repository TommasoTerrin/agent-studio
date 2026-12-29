// Shapes mirrored from `app/profile/editing/models.py` (`EditableProfile`) and the editing
// endpoints' responses and problem bodies. Only presentation helpers live here.

export type DetailDraft = { id: string | null; text: string };

export type ExperienceDraft = {
  id: string | null;
  kind: "job" | "research_collaboration";
  org: string;
  role: string;
  start: string;
  end: string | null;
  description: string;
  details: DetailDraft[];
};

export type EducationDraft = {
  /** Position in the saved profile (null for a new item): the badge travels with the item. */
  source_index: number | null;
  institution: string;
  degree: string;
  date: string;
};
export type LanguageDraft = { name: string; level: string };

export type SkillGroupDraft = {
  id: string | null;
  label: string;
  items: string[];
  note: string | null;
  details: DetailDraft[];
};

export type ProjectDraft = {
  id: string | null;
  group: "selected_ai" | "software_oss";
  name: string;
  description: string;
  url: string | null;
  details: DetailDraft[];
};

export type PracticesDraft = { title: string; items: string[] };

export type Draft = {
  identity: { headline: string };
  summary: string;
  headline_options: string[];
  experience: ExperienceDraft[];
  education: EducationDraft[];
  languages: LanguageDraft[];
  skill_groups: SkillGroupDraft[];
  projects: ProjectDraft[];
  practices: PracticesDraft | null;
};

/** Schema limits, sent by `GET /api/v1/profile/edit` so the counters never drift from the backend. */
export type Limits = {
  headline_options: number;
  experience: number;
  education: number;
  languages: number;
  skill_groups: number;
  skill_items: number;
  projects: number;
  details: number;
  practice_items: number;
  summary_words: number;
  summary_chars: number;
};

export type Snapshot = { id: string; timestamp: string; version: string; current: boolean };

export type EditorState = {
  editable: boolean;
  reason: string | null;
  version: string;
  profile: Draft;
  limits: Limits;
  history: Snapshot[];
  /** Credits one rewrite proposal costs (`CREDITS_CV_EDIT_COST`). */
  proposal_cost: number;
};

/** The item a rewrite proposal targets; matches `app/agents/cv_editor/schemas.py`. */
export type RewriteTarget =
  | { type: "summary" }
  | { type: "experience"; id: string }
  | { type: "project"; id: string };

export type Evidence = { id: string; kind: string; label: string };

export type WhyRow = { sentence: string; evidence: Evidence[]; dropped_ids: string[] };

/** The `data-rewrite-proposal` part of a succeeded cv-editor run. */
export type RewriteProposal = {
  run_id: string;
  target: RewriteTarget;
  base_version: string;
  before: string;
  text: string;
  why: WhyRow[];
  words: number;
  chars: number;
};

export const targetKey = (target: RewriteTarget): string =>
  target.type === "summary" ? "summary" : `${target.type}:${target.id}`;

/** Whether the draft still has the item a target names (the summary always exists). */
export function draftHasTarget(draft: Draft, target: RewriteTarget): boolean {
  if (target.type === "summary") return true;
  if (target.type === "experience") return draft.experience.some((item) => item.id === target.id);
  return draft.projects.some((item) => item.id === target.id);
}

/** The text a proposal would replace, as the draft has it now. */
export function draftText(draft: Draft, target: RewriteTarget): string | undefined {
  if (target.type === "summary") return draft.summary;
  const items = target.type === "experience" ? draft.experience : draft.projects;
  return items.find((item) => item.id === target.id)?.description;
}

/** One history snapshot as the drawer shows it: the snapshot, its draft and its diff to now. */
export type SnapshotDetail = {
  snapshot: Snapshot;
  profile: Draft | null;
  changes: Change[];
  problems: ServerProblem[];
};

export type Change = { path: string; label: string; before: string | null; after: string | null };
export type NewId = { path: string; id: string };
export type Preview = { html: string; changes: Change[]; new_ids: NewId[]; version: string };
export type ServerProblem = { loc: (string | number)[]; msg: string };

/** Server field errors keyed by `locationKey(loc)`; `errorAt` reads them by path. */
export type Problems = Record<string, string>;
export type ErrorAt = (...path: (string | number)[]) => string | undefined;

/** Schema field limits of the editable models (not sent by the backend; same constants). */
export const FIELD_LIMITS = {
  headline: 300,
  headlineOption: 300,
  org: 200,
  role: 200,
  description: 900,
  detail: 500,
  institution: 200,
  degree: 200,
  language: 60,
  skillLabel: 100,
  skillItem: 60,
  skillNote: 300,
  projectName: 200,
  projectUrl: 500,
  practicesTitle: 100,
  practiceItem: 300,
} as const;

export const locationKey = (...loc: (string | number)[]) => loc.join("/");

export const errorLookup = (problems: Problems): ErrorAt =>
  (...path) =>
    problems[locationKey(...path)];

export const wordCount = (text: string) => {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
};

export const draftSignature = (draft: Draft) => JSON.stringify(draft);

/** Ids a preview would assign, keyed by the dotted item path the backend reports. */
export function assignedIds(preview: Preview | null, upToDate: boolean): Record<string, string> {
  if (!preview || !upToDate) return {};
  return Object.fromEntries(preview.new_ids.map((item) => [item.path, item.id]));
}

export const blankDetail = (): DetailDraft => ({ id: null, text: "" });
export const blankExperience = (): ExperienceDraft => ({
  id: null,
  kind: "job",
  org: "",
  role: "",
  start: "",
  end: null,
  description: "",
  details: [],
});
export const blankProject = (): ProjectDraft => ({
  id: null,
  group: "selected_ai",
  name: "",
  description: "",
  url: null,
  details: [],
});
export const blankSkillGroup = (): SkillGroupDraft => ({
  id: null,
  label: "",
  items: [""],
  note: null,
  details: [],
});
export const blankEducation = (): EducationDraft => ({
  source_index: null,
  institution: "",
  degree: "",
  date: "",
});
export const blankLanguage = (): LanguageDraft => ({ name: "", level: "" });
export const blankPractices = (): PracticesDraft => ({ title: "", items: [""] });

/** Immutable list helpers for the move / remove / add controls. */
export function replaceAt<T>(list: T[], index: number, value: T): T[] {
  return list.map((item, position) => (position === index ? value : item));
}

export function removeAt<T>(list: T[], index: number): T[] {
  return list.filter((_, position) => position !== index);
}

export function moveAt<T>(list: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (target < 0 || target >= list.length) return list;
  const next = [...list];
  const item = next[index];
  const other = next[target];
  if (item === undefined || other === undefined) return list;
  next[index] = other;
  next[target] = item;
  return next;
}
