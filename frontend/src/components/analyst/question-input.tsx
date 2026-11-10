"use client";

import * as React from "react";
import { ArrowUp } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

export interface QuestionInputProps {
  onSubmit: (question: string) => void;
  loading?: boolean;
  disabled?: boolean;
  placeholder?: string;
  /** Prefilled value (e.g. clicking a suggested question). */
  value?: string;
  onValueChange?: (value: string) => void;
  autoFocus?: boolean;
  className?: string;
  id?: string;
  hint?: boolean;
}

/**
 * The primary Souly ask box. Enter submits, Shift+Enter adds a newline.
 * Submitting does NOT call the backend in Phase 1 — the parent decides
 * (currently: navigate to a mock analysis).
 */
export function QuestionInput({
  onSubmit,
  loading,
  disabled,
  placeholder = "Ask Souly anything about your data...",
  value,
  onValueChange,
  autoFocus,
  className,
  id,
  hint = true,
}: QuestionInputProps) {
  const innerRef = React.useRef<HTMLTextAreaElement>(null);
  const [innerValue, setInnerValue] = React.useState("");

  // Controlled/uncontrolled bridge so both modes work.
  const text = value ?? innerValue;
  const setText = (next: string) => {
    if (onValueChange) onValueChange(next);
    else setInnerValue(next);
  };

  React.useEffect(() => {
    const el = innerRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  const canSubmit = !disabled && !loading && text.trim().length > 0;

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (canSubmit) {
        onSubmit(text.trim());
        setText("");
      }
    }
  };

  const showHint = hint && !loading;

  return (
    <div className={cn("w-full", className)}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (canSubmit) {
            onSubmit(text.trim());
            setText("");
          }
        }}
      >
        <div
          className={cn(
            "flex items-end gap-2 rounded-xl border border-border bg-surface p-2 pl-4 shadow-xs transition-colors focus-within:border-border-strong",
            disabled && "opacity-60",
          )}
        >
          <textarea
            id={id}
            ref={innerRef}
            rows={1}
            value={text}
            disabled={disabled || loading}
            autoFocus={autoFocus}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={placeholder}
            aria-label="Ask a business question"
            className="max-h-40 min-h-[24px] flex-1 resize-none bg-transparent py-1.5 text-[15px] leading-6 outline-none placeholder:text-subtle-foreground disabled:cursor-not-allowed"
          />
          <Button
            type="submit"
            size="icon"
            aria-label="Submit question"
            disabled={!canSubmit}
            loading={loading}
          >
            {loading ? null : <ArrowUp aria-hidden />}
          </Button>
        </div>
      </form>
      {showHint ? (
        <p className="mt-2 text-xs text-subtle-foreground">
          Enter to analyze · Shift + Enter for newline
        </p>
      ) : null}
    </div>
  );
}
