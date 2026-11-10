"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { cn } from "@/lib/utils";
import { SearchInput } from "./search-input";

export interface CommandItem {
  id: string;
  label: string;
  description?: string;
  href?: string;
  group?: string;
  icon?: React.ReactNode;
  keywords?: string;
  onSelect?: () => void;
}

export function CommandBar({
  items,
  placeholder = "Search pages and actions…",
  emptyLabel = "No matching pages or actions",
  onSelect,
  className,
}: {
  items: CommandItem[];
  placeholder?: string;
  emptyLabel?: string;
  onSelect?: (item: CommandItem) => void;
  className?: string;
}) {
  const router = useRouter();
  const [query, setQuery] = React.useState("");
  const [active, setActive] = React.useState(0);

  const filtered = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((item) =>
      `${item.label} ${item.description ?? ""} ${item.keywords ?? ""}`
        .toLowerCase()
        .includes(needle),
    );
  }, [items, query]);

  React.useEffect(() => setActive(0), [query]);

  function choose(item: CommandItem) {
    onSelect?.(item);
    item.onSelect?.();
    if (item.href) router.push(item.href);
  }

  function onKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((index) => Math.min(index + 1, filtered.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === "Enter" && filtered[active]) {
      event.preventDefault();
      choose(filtered[active]);
    }
  }

  let lastGroup = "";

  return (
    <div className={cn("min-w-0", className)}>
      <SearchInput
        autoFocus
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        aria-label={placeholder}
        aria-controls="souly-command-results"
        aria-activedescendant={filtered[active] ? `command-${filtered[active].id}` : undefined}
      />
      <div
        id="souly-command-results"
        role="listbox"
        aria-label="Results"
        className="mt-3 max-h-[52vh] overflow-y-auto"
      >
        {filtered.length === 0 ? (
          <p className="px-3 py-8 text-center text-sm text-muted-foreground">
            {emptyLabel}
          </p>
        ) : (
          filtered.map((item, index) => {
            const showGroup = item.group && item.group !== lastGroup;
            lastGroup = item.group ?? lastGroup;
            return (
              <React.Fragment key={item.id}>
                {showGroup ? (
                  <p className="px-3 pb-1 pt-3 text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground first:pt-0">
                    {item.group}
                  </p>
                ) : null}
                <button
                  id={`command-${item.id}`}
                  type="button"
                  role="option"
                  aria-selected={index === active}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => choose(item)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-control px-3 py-2 text-left transition-colors",
                    index === active ? "bg-surface-muted" : "hover:bg-surface-muted/70",
                  )}
                >
                  {item.icon ? (
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-md border border-border bg-surface text-subtle-foreground [&_svg]:size-3.5">
                      {item.icon}
                    </span>
                  ) : null}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium text-foreground">
                      {item.label}
                    </span>
                    {item.description ? (
                      <span className="block truncate text-xs text-muted-foreground">
                        {item.description}
                      </span>
                    ) : null}
                  </span>
                </button>
              </React.Fragment>
            );
          })
        )}
      </div>
    </div>
  );
}
