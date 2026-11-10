import { NextResponse } from "next/server";

import { safeNextPath } from "@/lib/auth";
import { getSupabaseServerClient } from "@/lib/supabase/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/** Exchanges an email-confirmation or recovery code for a cookie session. */
export async function GET(request: Request) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  const next = safeNextPath(url.searchParams.get("next"));

  if (code) {
    const supabase = await getSupabaseServerClient();
    if (supabase) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (!error) {
        return NextResponse.redirect(new URL(next, url.origin));
      }
    }
  }

  const login = new URL("/login", url.origin);
  login.searchParams.set("error", "callback");
  return NextResponse.redirect(login);
}
