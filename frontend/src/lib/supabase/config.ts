/**
 * Public Supabase browser configuration.
 *
 * The URL and anon key are publishable by design (they identify the project
 * and are protected by Supabase row-level security). They are not backend
 * credentials: the Souly API key and any service-role key stay server-only.
 */
export const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() ?? "";
export const SUPABASE_ANON_KEY =
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim() ?? "";

export function isSupabaseConfigured(): boolean {
  return Boolean(SUPABASE_URL && SUPABASE_ANON_KEY);
}
