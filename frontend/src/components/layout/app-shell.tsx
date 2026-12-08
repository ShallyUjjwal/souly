"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";

import { GuestSessionBanner } from "@/components/guest/guest-session-banner";
import { MobileSidebar, Sidebar } from "./sidebar";
import { TopBar } from "./top-bar";

const WITHOUT_SHELL = [
  "/welcome",
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
  "/reports/shared",
];

const SIDEBAR_KEY = "souly.sidebar.collapsed";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    try {
      setCollapsed(window.localStorage.getItem(SIDEBAR_KEY) === "1");
    } catch {
      // Local storage may be disabled; the expanded default still works.
    }
  }, []);

  useEffect(() => {
    function onSessionExpired() {
      const next = `${window.location.pathname}${window.location.search}`;
      router.replace(`/login?expired=1&next=${encodeURIComponent(next)}`);
    }
    window.addEventListener("souly:session-expired", onSessionExpired);
    return () => window.removeEventListener("souly:session-expired", onSessionExpired);
  }, [router]);

  function toggleSidebar() {
    setCollapsed((value) => {
      const next = !value;
      try {
        window.localStorage.setItem(SIDEBAR_KEY, next ? "1" : "0");
      } catch {
        // Best-effort preference only.
      }
      return next;
    });
  }

  const publicPage = WITHOUT_SHELL.some(
    (base) => pathname === base || pathname.startsWith(`${base}/`),
  );
  if (publicPage) return <>{children}</>;

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <Sidebar collapsed={collapsed} onToggle={toggleSidebar} />
      <MobileSidebar open={mobileOpen} onClose={() => setMobileOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenuClick={() => setMobileOpen(true)} />
        <GuestSessionBanner />
        <main className="flex-1 overflow-y-auto" id="main">
          {children}
        </main>
      </div>
    </div>
  );
}
