import * as React from "react";
import { Search } from "lucide-react";

import { cn } from "@/lib/utils";
import { Input } from "./input";

export interface SearchInputProps extends React.ComponentProps<"input"> {
  shortcut?: string;
}

export function SearchInput({
  className,
  shortcut,
  ...props
}: SearchInputProps) {
  return (
    <div className={cn("relative", className)}>
      <Search
        className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-subtle-foreground"
        aria-hidden
      />
      <Input className="pl-9 pr-16" type="search" {...props} />
      {shortcut ? (
        <kbd className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-border bg-surface-muted px-1.5 py-0.5 font-mono text-[10px] text-subtle-foreground">
          {shortcut}
        </kbd>
      ) : null}
    </div>
  );
}
