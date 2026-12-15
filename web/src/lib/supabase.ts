import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const buildUrl = (import.meta.env.VITE_SB_URL || import.meta.env.VITE_SUPABASE_URL || "").trim();
const buildKey = (import.meta.env.VITE_SB_KEY || import.meta.env.VITE_SUPABASE_ANON_KEY || "").trim();

export let isSupabaseConfigured = Boolean(buildUrl && buildKey);
export let supabase: SupabaseClient = createClient(
  buildUrl || "https://placeholder.supabase.co",
  buildKey || "placeholder-anon-key"
);

let initPromise: Promise<boolean> | null = null;

/**
 * Load public Supabase URL + publishable key from Worker /api/config at runtime
 * if they were configured as Cloudflare Runtime Variables instead of Build Variables.
 */
export function ensureSupabaseReady(): Promise<boolean> {
  if (isSupabaseConfigured) return Promise.resolve(true);
  if (initPromise) return initPromise;

  initPromise = fetch("/api/config")
    .then((r) => (r.ok ? r.json() : null))
    .then((data: { supabaseUrl?: string; supabaseKey?: string } | null) => {
      if (data?.supabaseUrl && data?.supabaseKey) {
        supabase = createClient(data.supabaseUrl, data.supabaseKey);
        isSupabaseConfigured = true;
        return true;
      }
      return false;
    })
    .catch(() => false);

  return initPromise;
}
