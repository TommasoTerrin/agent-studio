"use client";

import { PlusIcon, Trash2Icon } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { RewritePanel } from "./proposals";
import {
  CharCounter,
  DetailsEditor,
  ItemFrame,
  RowToolbar,
  SelectField,
  StringListEditor,
  SummaryCounter,
  TextAreaField,
  TextField,
} from "./fields";
import {
  blankEducation,
  blankExperience,
  blankLanguage,
  blankPractices,
  blankProject,
  blankSkillGroup,
  FIELD_LIMITS,
  moveAt,
  removeAt,
  replaceAt,
  type Draft,
  type ErrorAt,
  type Limits,
} from "./types";

type Props = {
  profile: Draft;
  onChange: (next: Draft) => void;
  limits: Limits;
  errorAt: ErrorAt;
  /** Ids the last up-to-date preview would assign, keyed by dotted item path. */
  assigned: Record<string, string>;
  disabled?: boolean;
};

function Section({
  id,
  title,
  count,
  description,
  error,
  children,
}: {
  id: string;
  title: string;
  count?: string;
  description?: ReactNode;
  error?: string | undefined;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-b border-border pb-1.5">
        <h2 id={id} className="font-heading text-2xl">
          {title}
        </h2>
        {count ? <span className="text-sm tabular-nums text-muted-foreground">{count}</span> : null}
      </div>
      {description ? (
        <p className="max-w-prose text-sm text-muted-foreground">{description}</p>
      ) : null}
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      {children}
    </section>
  );
}

function AddButton({
  label,
  onClick,
  disabled,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean | undefined;
}) {
  return (
    <div>
      <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={onClick}>
        <PlusIcon aria-hidden /> {label}
      </Button>
    </div>
  );
}

export function HeadlineSection({ profile, onChange, limits, errorAt, disabled }: Props) {
  const options = profile.headline_options;
  const headline = profile.identity.headline;
  const setOptions = (next: string[]) => onChange({ ...profile, headline_options: next });
  return (
    <Section
      id="section-headline"
      title="Headline & options"
      error={errorAt("headline_options")}
      description="The headline is printed under your name and must be one of the approved options. Add the options you might switch to."
    >
      <TextField
        label="Headline"
        value={headline}
        disabled={disabled}
        error={errorAt("identity", "headline")}
        meta={<CharCounter value={headline} max={FIELD_LIMITS.headline} />}
        onChange={(value) => onChange({ ...profile, identity: { headline: value } })}
      />
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <span className="text-sm font-medium">Options</span>
          <span className="text-xs tabular-nums text-muted-foreground">
            {options.length} / {limits.headline_options}
          </span>
        </div>
        <ol className="flex flex-col gap-3">
          {options.map((option, index) => {
            const selected = option !== "" && option === headline;
            return (
              <li key={index} className="flex flex-wrap items-end gap-2">
                <TextField
                  className="min-w-0 flex-1 basis-64"
                  label={`Option ${index + 1}`}
                  value={option}
                  disabled={disabled}
                  error={errorAt("headline_options", index)}
                  meta={<CharCounter value={option} max={FIELD_LIMITS.headlineOption} />}
                  onChange={(value) => setOptions(replaceAt(options, index, value))}
                />
                <div className="flex items-center gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    aria-label={`Use option ${index + 1} as headline`}
                    disabled={disabled || selected || option.trim() === ""}
                    onClick={() => onChange({ ...profile, identity: { headline: option } })}
                  >
                    {selected ? "Headline" : "Use as headline"}
                  </Button>
                  <RowToolbar
                    name={`option ${index + 1}`}
                    index={index}
                    count={options.length}
                    disabled={disabled}
                    removeLabel={`Remove option ${index + 1}`}
                    onMove={(delta) => setOptions(moveAt(options, index, delta))}
                    onRemove={() => setOptions(removeAt(options, index))}
                  />
                </div>
              </li>
            );
          })}
        </ol>
        <AddButton
          label="Add option"
          disabled={disabled || options.length >= limits.headline_options}
          onClick={() => setOptions([...options, ""])}
        />
      </div>
    </Section>
  );
}

export function SummarySection({ profile, onChange, limits, errorAt, disabled }: Props) {
  return (
    <Section
      id="section-summary"
      title="Summary"
      description="Two or three sentences printed at the top of the CV. A rewrite proposal targets this text."
    >
      <TextAreaField
        label="Summary text"
        rows={4}
        value={profile.summary}
        disabled={disabled}
        error={errorAt("summary")}
        meta={
          <SummaryCounter
            value={profile.summary}
            maxWords={limits.summary_words}
            maxChars={limits.summary_chars}
          />
        }
        onChange={(summary) => onChange({ ...profile, summary })}
      />
      <RewritePanel
        target={{ type: "summary" }}
        limit={{ chars: limits.summary_chars, words: limits.summary_words }}
      />
    </Section>
  );
}

const KIND_OPTIONS = [
  { value: "job", label: "Job" },
  { value: "research_collaboration", label: "Research collaboration" },
];

export function ExperienceSection({ profile, onChange, limits, errorAt, assigned, disabled }: Props) {
  const items = profile.experience;
  const setItems = (next: typeof items) => onChange({ ...profile, experience: next });
  const update = (index: number, patch: Partial<(typeof items)[number]>) =>
    setItems(replaceAt(items, index, { ...items[index], ...patch }));
  return (
    <Section
      id="section-experience"
      title="Experience"
      count={`${items.length} / ${limits.experience}`}
      error={errorAt("experience")}
      description="Printed newest first. Deleting an item retires its id and the ids of its details on save."
    >
      {items.map((item, index) => {
        const name = `experience ${item.id ?? index + 1}`;
        const heading =
          [item.role, item.org].filter((part) => part.trim() !== "").join(" at ") ||
          `Experience ${index + 1}`;
        return (
          <ItemFrame
            key={item.id ?? `new-${index}`}
            title={heading}
            name={name}
            index={index}
            count={items.length}
            id={item.id}
            assigned={assigned[`experience.${index}`]}
            onMove={(delta) => setItems(moveAt(items, index, delta))}
            onRemove={() => setItems(removeAt(items, index))}
            removeLabel={`Remove ${name} from the draft`}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Role"
                value={item.role}
                disabled={disabled}
                error={errorAt("experience", index, "role")}
                meta={<CharCounter value={item.role} max={FIELD_LIMITS.role} />}
                onChange={(role) => update(index, { role })}
              />
              <TextField
                label="Organisation"
                value={item.org}
                disabled={disabled}
                error={errorAt("experience", index, "org")}
                meta={<CharCounter value={item.org} max={FIELD_LIMITS.org} />}
                onChange={(org) => update(index, { org })}
              />
              <SelectField
                label="Kind"
                value={item.kind}
                options={KIND_OPTIONS}
                disabled={disabled}
                error={errorAt("experience", index, "kind")}
                onChange={(value) =>
                  update(index, { kind: value === "research_collaboration" ? value : "job" })
                }
              />
              <div className="grid grid-cols-2 gap-3">
                <TextField
                  label="Start"
                  value={item.start}
                  placeholder="2024-01"
                  mono
                  disabled={disabled}
                  error={errorAt("experience", index, "start")}
                  onChange={(start) => update(index, { start })}
                />
                <TextField
                  label="End"
                  value={item.end ?? ""}
                  placeholder="2024-12"
                  mono
                  disabled={disabled}
                  hint="Empty for the current role"
                  error={errorAt("experience", index, "end")}
                  onChange={(end) => update(index, { end: end === "" ? null : end })}
                />
              </div>
            </div>
            <TextAreaField
              label="Description"
              rows={3}
              value={item.description}
              disabled={disabled}
              error={errorAt("experience", index, "description")}
              meta={<CharCounter value={item.description} max={FIELD_LIMITS.description} />}
              onChange={(description) => update(index, { description })}
            />
            <DetailsEditor
              details={item.details}
              onChange={(details) => update(index, { details })}
              errorAt={errorAt}
              basePath={["experience", index]}
              assigned={assigned}
              max={limits.details}
              disabled={disabled}
            />
            {item.id ? (
              <RewritePanel
                target={{ type: "experience", id: item.id }}
                limit={{ chars: FIELD_LIMITS.description }}
              />
            ) : null}
          </ItemFrame>
        );
      })}
      <AddButton
        label="Add experience"
        disabled={disabled || items.length >= limits.experience}
        onClick={() => setItems([...items, blankExperience()])}
      />
    </Section>
  );
}

const PROJECT_GROUP_OPTIONS = [
  { value: "selected_ai", label: "Selected AI work" },
  { value: "software_oss", label: "Software / open source" },
];

export function ProjectsSection({ profile, onChange, limits, errorAt, assigned, disabled }: Props) {
  const items = profile.projects;
  const setItems = (next: typeof items) => onChange({ ...profile, projects: next });
  const update = (index: number, patch: Partial<(typeof items)[number]>) =>
    setItems(replaceAt(items, index, { ...items[index], ...patch }));
  return (
    <Section
      id="section-projects"
      title="Projects"
      count={`${items.length} / ${limits.projects}`}
      error={errorAt("projects")}
      description="Grouped as selected AI work and software / open source on the CV."
    >
      {items.map((item, index) => {
        const name = `project ${item.id ?? index + 1}`;
        return (
          <ItemFrame
            key={item.id ?? `new-${index}`}
            title={item.name.trim() || `Project ${index + 1}`}
            name={name}
            index={index}
            count={items.length}
            id={item.id}
            assigned={assigned[`projects.${index}`]}
            onMove={(delta) => setItems(moveAt(items, index, delta))}
            onRemove={() => setItems(removeAt(items, index))}
            removeLabel={`Remove ${name} from the draft`}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Name"
                value={item.name}
                disabled={disabled}
                error={errorAt("projects", index, "name")}
                meta={<CharCounter value={item.name} max={FIELD_LIMITS.projectName} />}
                onChange={(value) => update(index, { name: value })}
              />
              <SelectField
                label="Group"
                value={item.group}
                options={PROJECT_GROUP_OPTIONS}
                disabled={disabled}
                error={errorAt("projects", index, "group")}
                onChange={(value) =>
                  update(index, { group: value === "software_oss" ? value : "selected_ai" })
                }
              />
            </div>
            <TextField
              label="Link (optional)"
              value={item.url ?? ""}
              placeholder="https://…"
              mono
              disabled={disabled}
              error={errorAt("projects", index, "url")}
              hint="An http or https address; shown as a link on the CV."
              meta={<CharCounter value={item.url ?? ""} max={FIELD_LIMITS.projectUrl} />}
              onChange={(url) => update(index, { url: url === "" ? null : url })}
            />
            <TextAreaField
              label="Description"
              rows={3}
              value={item.description}
              disabled={disabled}
              error={errorAt("projects", index, "description")}
              meta={<CharCounter value={item.description} max={FIELD_LIMITS.description} />}
              onChange={(value) => update(index, { description: value })}
            />
            <DetailsEditor
              details={item.details}
              onChange={(details) => update(index, { details })}
              errorAt={errorAt}
              basePath={["projects", index]}
              assigned={assigned}
              max={limits.details}
              disabled={disabled}
            />
            {item.id ? (
              <RewritePanel
                target={{ type: "project", id: item.id }}
                limit={{ chars: FIELD_LIMITS.description }}
              />
            ) : null}
          </ItemFrame>
        );
      })}
      <AddButton
        label="Add project"
        disabled={disabled || items.length >= limits.projects}
        onClick={() => setItems([...items, blankProject()])}
      />
    </Section>
  );
}

export function SkillsSection({ profile, onChange, limits, errorAt, assigned, disabled }: Props) {
  const items = profile.skill_groups;
  const setItems = (next: typeof items) => onChange({ ...profile, skill_groups: next });
  const update = (index: number, patch: Partial<(typeof items)[number]>) =>
    setItems(replaceAt(items, index, { ...items[index], ...patch }));
  return (
    <Section
      id="section-skills"
      title="Skills"
      count={`${items.length} / ${limits.skill_groups}`}
      error={errorAt("skill_groups")}
      description={`Each group holds up to ${limits.skill_items} skills of at most ${FIELD_LIMITS.skillItem} characters.`}
    >
      {items.map((item, index) => {
        const name = `skill group ${item.id ?? index + 1}`;
        return (
          <ItemFrame
            key={index}
            title={item.label.trim() || `Skill group ${index + 1}`}
            name={name}
            index={index}
            count={items.length}
            id={item.id}
            assigned={assigned[`skill_groups.${index}`]}
            onMove={(delta) => setItems(moveAt(items, index, delta))}
            onRemove={() => setItems(removeAt(items, index))}
            removeLabel={`Remove ${name} from the draft`}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Group label"
                value={item.label}
                disabled={disabled}
                error={errorAt("skill_groups", index, "label")}
                meta={<CharCounter value={item.label} max={FIELD_LIMITS.skillLabel} />}
                onChange={(label) => update(index, { label })}
              />
              <TextField
                label="Note (optional)"
                value={item.note ?? ""}
                disabled={disabled}
                error={errorAt("skill_groups", index, "note")}
                meta={<CharCounter value={item.note ?? ""} max={FIELD_LIMITS.skillNote} />}
                onChange={(note) => update(index, { note: note === "" ? null : note })}
              />
            </div>
            <StringListEditor
              items={item.items}
              onChange={(skills) => update(index, { items: skills })}
              errorAt={errorAt}
              basePath={["skill_groups", index, "items"]}
              max={limits.skill_items}
              addLabel="Add skill"
              itemLabel="Skill"
              disabled={disabled}
            />
            <DetailsEditor
              details={item.details}
              onChange={(details) => update(index, { details })}
              errorAt={errorAt}
              basePath={["skill_groups", index]}
              assigned={assigned}
              max={limits.details}
              disabled={disabled}
            />
          </ItemFrame>
        );
      })}
      <AddButton
        label="Add skill group"
        disabled={disabled || items.length >= limits.skill_groups}
        onClick={() => setItems([...items, blankSkillGroup()])}
      />
    </Section>
  );
}

export function EducationSection({ profile, onChange, limits, errorAt, disabled }: Props) {
  const items = profile.education;
  const setItems = (next: typeof items) => onChange({ ...profile, education: next });
  const update = (index: number, patch: Partial<(typeof items)[number]>) =>
    setItems(replaceAt(items, index, { ...items[index], ...patch }));
  return (
    <Section
      id="section-education"
      title="Education"
      count={`${items.length} / ${limits.education}`}
      error={errorAt("education")}
      description="A badge image stays with its item when you reorder; it is not edited here."
    >
      <ol className="flex flex-col gap-3">
        {items.map((item, index) => (
          <li key={index} className="rounded-md border border-border bg-surface p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-heading text-lg leading-snug">
                {item.institution.trim() || item.degree.trim() || `Education ${index + 1}`}
              </h3>
              <RowToolbar
                name={`education ${index + 1}`}
                index={index}
                count={items.length}
                disabled={disabled}
                removeLabel={`Remove education ${index + 1} from the draft`}
                onMove={(delta) => setItems(moveAt(items, index, delta))}
                onRemove={() => setItems(removeAt(items, index))}
              />
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <TextField
                label="Institution"
                value={item.institution}
                disabled={disabled}
                error={errorAt("education", index, "institution")}
                meta={<CharCounter value={item.institution} max={FIELD_LIMITS.institution} />}
                onChange={(institution) => update(index, { institution })}
              />
              <TextField
                label="Degree"
                value={item.degree}
                disabled={disabled}
                error={errorAt("education", index, "degree")}
                meta={<CharCounter value={item.degree} max={FIELD_LIMITS.degree} />}
                onChange={(degree) => update(index, { degree })}
              />
              <TextField
                label="Date"
                value={item.date}
                placeholder="2020-07"
                mono
                disabled={disabled}
                error={errorAt("education", index, "date")}
                onChange={(date) => update(index, { date })}
              />
            </div>
          </li>
        ))}
      </ol>
      <AddButton
        label="Add education"
        disabled={disabled || items.length >= limits.education}
        onClick={() => setItems([...items, blankEducation()])}
      />
    </Section>
  );
}

export function LanguagesSection({ profile, onChange, limits, errorAt, disabled }: Props) {
  const items = profile.languages;
  const setItems = (next: typeof items) => onChange({ ...profile, languages: next });
  const update = (index: number, patch: Partial<(typeof items)[number]>) =>
    setItems(replaceAt(items, index, { ...items[index], ...patch }));
  return (
    <Section
      id="section-languages"
      title="Languages"
      count={`${items.length} / ${limits.languages}`}
      error={errorAt("languages")}
    >
      <ol className="flex flex-col gap-2">
        {items.map((item, index) => (
          <li
            key={index}
            className="flex flex-wrap items-end gap-2 rounded-md border border-border bg-surface p-3"
          >
            <TextField
              className="min-w-0 flex-1 basis-48"
              label={`Language ${index + 1}`}
              value={item.name}
              disabled={disabled}
              error={errorAt("languages", index, "name")}
              meta={<CharCounter value={item.name} max={FIELD_LIMITS.language} />}
              onChange={(name) => update(index, { name })}
            />
            <TextField
              className="min-w-0 flex-1 basis-48"
              label="Level"
              value={item.level}
              placeholder="C1"
              disabled={disabled}
              error={errorAt("languages", index, "level")}
              meta={<CharCounter value={item.level} max={FIELD_LIMITS.language} />}
              onChange={(level) => update(index, { level })}
            />
            <div className="pb-0.5">
              <RowToolbar
                name={`language ${index + 1}`}
                index={index}
                count={items.length}
                disabled={disabled}
                removeLabel={`Remove language ${index + 1} from the draft`}
                onMove={(delta) => setItems(moveAt(items, index, delta))}
                onRemove={() => setItems(removeAt(items, index))}
              />
            </div>
          </li>
        ))}
      </ol>
      <AddButton
        label="Add language"
        disabled={disabled || items.length >= limits.languages}
        onClick={() => setItems([...items, blankLanguage()])}
      />
    </Section>
  );
}

export function PracticesSection({ profile, onChange, limits, errorAt, disabled }: Props) {
  const practices = profile.practices;
  return (
    <Section
      id="section-practices"
      title="Practices"
      error={errorAt("practices")}
      description="An optional short section on how you work: one title and a few lines."
    >
      {practices === null ? (
        <AddButton
          label="Add practices"
          disabled={disabled}
          onClick={() => onChange({ ...profile, practices: blankPractices() })}
        />
      ) : (
        <div className="flex flex-col gap-3 rounded-md border border-border bg-surface p-4">
          <TextField
            label="Title"
            value={practices.title}
            disabled={disabled}
            error={errorAt("practices", "title")}
            meta={<CharCounter value={practices.title} max={FIELD_LIMITS.practicesTitle} />}
            onChange={(title) =>
              onChange({ ...profile, practices: { ...practices, title } })
            }
          />
          <StringListEditor
            items={practices.items}
            onChange={(items) =>
              onChange({ ...profile, practices: { ...practices, items } })
            }
            errorAt={errorAt}
            basePath={["practices", "items"]}
            max={limits.practice_items}
            addLabel="Add practice"
            itemLabel="Practice"
            disabled={disabled}
          />
          <div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => onChange({ ...profile, practices: null })}
            >
              <Trash2Icon aria-hidden /> Remove practices section
            </Button>
          </div>
        </div>
      )}
    </Section>
  );
}
