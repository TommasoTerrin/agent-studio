"use client";

import { MenuIcon, PlusIcon, XIcon } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import type { ConversationSummary } from "@/lib/studio";
import { cn } from "@/lib/utils";

const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

function relativeTime(iso: string): string {
  const seconds = (Date.parse(iso) - Date.now()) / 1000;
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, size] of steps) {
    if (Math.abs(seconds) >= size) return formatter.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

export function WorkspaceShell({
  conversations,
  children,
}: {
  conversations: ConversationSummary[];
  children: ReactNode;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const activeId = useParams<{ id?: string }>().id;
  const close = () => setMenuOpen(false);

  return (
    <div
      data-workspace
      className="relative flex min-h-0 flex-1 overflow-hidden"
    >
      {menuOpen ? (
        <button
          type="button"
          aria-label="Close conversation list"
          onClick={close}
          className="fixed inset-0 z-40 bg-foreground/30 lg:hidden"
        />
      ) : null}
      <aside
        id="conversation-list"
        aria-label="Conversations"
        className={cn(
          "w-72 shrink-0 flex-col border-r border-border bg-surface",
          menuOpen ? "fixed inset-y-0 left-0 z-50 flex w-[85%] max-w-xs" : "hidden lg:flex",
        )}
      >
        <div className="flex items-center gap-2 border-b border-border p-3">
          <Link
            href="/c/new"
            onClick={close}
            className={buttonVariants({ size: "lg" }) + " flex-1 justify-center no-underline"}
          >
            <PlusIcon aria-hidden /> New screening
          </Link>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={close}
            aria-label="Close conversation list"
          >
            <XIcon aria-hidden />
          </Button>
        </div>
        <nav aria-label="Conversation history" className="min-h-0 flex-1 overflow-y-auto p-2">
          {conversations.length === 0 ? (
            <p className="px-2 py-3 text-sm text-muted-foreground">
              Your screenings will be listed here.
            </p>
          ) : (
            <ul className="flex flex-col gap-0.5">
              {conversations.map((conversation) => {
                const active = conversation.id === activeId;
                return (
                  <li key={conversation.id}>
                    <Link
                      href={`/c/${conversation.id}`}
                      onClick={close}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "block rounded-md px-3 py-2 no-underline hover:bg-muted",
                        active ? "bg-secondary" : null,
                      )}
                    >
                      <span className="block truncate text-sm font-medium">
                        {conversation.title}
                      </span>
                      <time
                        dateTime={conversation.updated_at}
                        suppressHydrationWarning
                        className="block text-xs text-muted-foreground"
                      >
                        {relativeTime(conversation.updated_at)}
                      </time>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-border px-3 py-2 lg:hidden">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={menuOpen}
            aria-controls="conversation-list"
            onClick={() => setMenuOpen(true)}
          >
            <MenuIcon aria-hidden /> Screenings
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}
