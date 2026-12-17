import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const buildUrl = (import.meta.env.VITE_SB_URL || import.meta.env.VITE_SUPABASE_URL || "").trim();
const buildKey = (import.meta.env.VITE_SB_KEY || import.meta.env.VITE_SUPABASE_ANON_KEY || "").trim();
const buildSiteUrl = (import.meta.env.VITE_SITE_URL || "").trim();

export let isSupabaseConfigured = Boolean(buildUrl && buildKey);
export let supabase: SupabaseClient = createClient(
  buildUrl || "https://placeholder.supabase.co",
  buildKey || "placeholder-anon-key"
);

let runtimeSiteUrl = "";
let initPromise: Promise<boolean> | null = null;

function isLocalHostname(hostname: string): boolean {
  const h = (hostname || "").trim().toLowerCase().replace(/^\[|\]$/g, "");
  return !h || h === "localhost" || h === "0.0.0.0" || h === "::1" || h.startsWith("127.") || h.endsWith(".localhost");
}

function normalizePublicOrigin(raw: string): string | null {
  if (!raw) return null;
  try {
    const u = new URL(raw);
    if ((u.protocol === "https:" || u.protocol === "http:") && !isLocalHostname(u.hostname)) {
      return u.origin;
    }
  } catch {
    // Ignore invalid URL
  }
  return null;
}

/**
 * Returns the live public website origin for auth/verification links.
 * Strictly blocks localhost and 127.0.0.1.
 */
export function getPublicOrigin(): string | null {
  return (
    normalizePublicOrigin(buildSiteUrl) ||
    normalizePublicOrigin(runtimeSiteUrl) ||
    normalizePublicOrigin(typeof window !== "undefined" ? window.location.origin : "")
  );
}

/**
 * Load public Supabase URL + publishable key + SITE_URL from Worker /api/config at runtime.
 */
export function ensureSupabaseReady(): Promise<boolean> {
  if (isSupabaseConfigured && (runtimeSiteUrl || buildSiteUrl)) return Promise.resolve(true);
  if (initPromise) return initPromise;

  initPromise = fetch("/api/config")
    .then((r) => (r.ok ? r.json() : null))
    .then((data: { supabaseUrl?: string; supabaseKey?: string; siteUrl?: string | null } | null) => {
      if (data?.siteUrl) {
        runtimeSiteUrl = data.siteUrl;
      }
      if (!isSupabaseConfigured && data?.supabaseUrl && data?.supabaseKey) {
        supabase = createClient(data.supabaseUrl, data.supabaseKey);
        isSupabaseConfigured = true;
      }
      return isSupabaseConfigured;
    })
    .catch(() => isSupabaseConfigured);

  return initPromise;
}
