"use client";

/*
 * Adapted from vercel/chatbot `components/ai-elements/message.tsx` (commit a8989b5),
 * Copyright 2024 Vercel, Inc., Apache License 2.0. See frontend/THIRD_PARTY_NOTICES.md.
 * Changes: kept only Message, MessageContent and MessageResponse (Streamdown markdown);
 * dropped actions, branching and tooltips; user messages sit on a tinted surface.
 */

import type { UIMessage } from "ai";
import type { ComponentProps, HTMLAttributes } from "react";
import { memo } from "react";
import { Streamdown } from "streamdown";
import "streamdown/styles.css";
import { cn } from "@/lib/utils";

export function Message({
  className,
  from,
  ...props
}: HTMLAttributes<HTMLDivElement> & { from: UIMessage["role"] }) {
  return (
    <div
      data-role={from}
      className={cn(
        "group flex w-full max-w-[95%] flex-col gap-2",
        from === "user" ? "ml-auto items-end" : "mr-auto items-start",
        className,
      )}
      {...props}
    />
  );
}

export function MessageContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "flex min-w-0 max-w-full flex-col gap-3 text-[0.95rem] leading-relaxed text-foreground",
        "group-data-[role=user]:rounded-lg group-data-[role=user]:border group-data-[role=user]:border-border group-data-[role=user]:bg-surface group-data-[role=user]:px-4 group-data-[role=user]:py-3",
        className,
      )}
      {...props}
    />
  );
}

export const MessageResponse = memo(
  function MessageResponse({ className, ...props }: ComponentProps<typeof Streamdown>) {
    return (
      <Streamdown
        className={cn("size-full [&>*:first-child]:mt-0 [&>*:last-child]:mb-0", className)}
        {...props}
      />
    );
  },
  (previous, next) => previous.children === next.children,
);
