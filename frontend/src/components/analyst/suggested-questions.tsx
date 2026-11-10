"use client";

export function SuggestedQuestions({
  questions,
  onSelect,
  className,
  title,
}: {
  questions: string[];
  onSelect?: (question: string) => void;
  className?: string;
  title?: string;
}) {
  if (questions.length === 0) return null;
  return (
    <div className={className}>
      {title ? (
        <h2 className="mb-2 text-sm font-medium text-muted-foreground">{title}</h2>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {questions.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => onSelect?.(q)}
            className="rounded-full border border-border bg-surface px-3.5 py-1.5 text-sm text-muted-foreground transition-colors hover:border-border-strong hover:text-foreground"
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}
