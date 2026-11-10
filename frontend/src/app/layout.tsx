import type { Metadata } from "next";
import { cookies } from "next/headers";
import { Geist, Geist_Mono } from "next/font/google";

import { AppShell } from "@/components/layout/app-shell";
import { ThemeProvider } from "@/components/theme/theme-provider";
import { normalizeThemePreference, THEME_COOKIE } from "@/lib/theme";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "Souly",
    template: "%s · Souly",
  },
  description:
    "Ask questions about your business data and get verified analysis, visualizations, and actionable insights.",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const cookieStore = await cookies();
  const preference = normalizeThemePreference(
    cookieStore.get(THEME_COOKIE)?.value,
  );
  // An explicit theme is painted by the server. "system" leaves the attribute
  // off so the prefers-color-scheme media query owns the first paint.
  const themeAttribute = preference === "system" ? undefined : preference;

  return (
    <html lang="en" data-theme={themeAttribute} suppressHydrationWarning>
      <body
        className={`${geistSans.variable} ${geistMono.variable} antialiased`}
      >
        <ThemeProvider initialPreference={preference}>
          <AppShell>{children}</AppShell>
        </ThemeProvider>
      </body>
    </html>
  );
}
