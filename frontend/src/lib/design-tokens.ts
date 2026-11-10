/**
 * Typography, spacing, radius and motion tokens.
 *
 * Colors live in globals.css so they can switch with the theme. These strings
 * are the shared class vocabulary for layout and type so components do not
 * invent a new scale for every screen.
 */

export const type = {
  display:
    "text-display font-semibold tracking-[-0.045em] text-foreground",
  pageTitle:
    "text-page font-semibold tracking-[-0.035em] text-foreground",
  sectionTitle:
    "text-section font-semibold tracking-[-0.02em] text-foreground",
  cardTitle: "text-card font-semibold tracking-[-0.01em] text-foreground",
  body: "text-body leading-6 text-foreground",
  secondary: "text-body leading-6 text-muted-foreground",
  metadata: "text-meta text-muted-foreground",
  eyebrow:
    "text-[11px] font-medium uppercase tracking-[0.12em] text-subtle-foreground",
  numeric: "tabular-nums tracking-[-0.03em]",
} as const;

/** 4px base scale. Kept explicit for shared layout decisions. */
export const space = {
  xs: "4px",
  sm: "8px",
  md: "12px",
  lg: "16px",
  xl: "24px",
  "2xl": "32px",
  "3xl": "48px",
  "4xl": "64px",
} as const;

export const radius = {
  xs: "4px",
  control: "8px",
  panel: "12px",
  pill: "999px",
} as const;

export const motion = {
  fast: "120ms",
  standard: "180ms",
  easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
} as const;

export const layout = {
  sidebarExpanded: 248,
  sidebarCollapsed: 68,
  header: 56,
  contentMax: 1240,
  proseMax: 680,
} as const;
