"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { Button, type ButtonProps } from "./button";

export interface IconButtonProps extends Omit<ButtonProps, "size" | "children"> {
  label: string;
  children: React.ReactNode;
}

/** A square, 36px control with a required accessible name. */
const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ label, className, children, variant = "ghost", ...props }, ref) => (
    <Button
      ref={ref}
      size="icon"
      variant={variant}
      aria-label={label}
      title={label}
      className={cn("rounded-control", className)}
      {...props}
    >
      {children}
    </Button>
  ),
);
IconButton.displayName = "IconButton";

export { IconButton };
