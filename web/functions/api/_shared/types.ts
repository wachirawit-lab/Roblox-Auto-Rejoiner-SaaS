export interface Env {
  // Short names (recommended for Cloudflare UI) + long-name fallbacks
  VITE_SB_URL?: string;
  VITE_SB_KEY?: string;
  VITE_SUPABASE_URL?: string;
  VITE_SUPABASE_ANON_KEY?: string;
  SB_URL?: string;
  SB_SECRET_KEY?: string;
  SUPABASE_URL?: string;
  SUPABASE_SERVICE_ROLE_KEY?: string;

  SLIPOK_BRANCH?: string;
  SLIPOK_KEY?: string;
  SLIPOK_BRANCH_ID?: string;
  SLIPOK_API_KEY?: string;

  PP_ID?: string;
  PP_NAME?: string;
  PP_MATCH?: string;
  PROMPTPAY_ID?: string;
  PROMPTPAY_RECEIVER_NAME?: string;
  PROMPTPAY_MATCH_DIGITS?: string;

  HMAC_SECRET?: string;
  LICENSE_HMAC_SECRET?: string;

  HWID_DAYS?: string;
  HWID_RESET_COOLDOWN_DAYS?: string;
  ASSETS?: { fetch: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response> };
}

export function getCfg(env: Env) {
  return {
    supabaseUrl: (env.SB_URL || env.SUPABASE_URL || "").trim().replace(/\/+$/, ""),
    supabaseSecretKey: (env.SB_SECRET_KEY || env.SUPABASE_SERVICE_ROLE_KEY || "").trim(),
    slipokBranch: (env.SLIPOK_BRANCH || env.SLIPOK_BRANCH_ID || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    slipokKey: (env.SLIPOK_KEY || env.SLIPOK_API_KEY || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    promptpayId: (env.PP_ID || env.PROMPTPAY_ID || "").trim(),
    promptpayName: (env.PP_NAME || env.PROMPTPAY_RECEIVER_NAME || "ผู้รับเงิน").trim(),
    promptpayMatch: (env.PP_MATCH || env.PROMPTPAY_MATCH_DIGITS || "").trim(),
    hmacSecret: (env.HMAC_SECRET || env.LICENSE_HMAC_SECRET || "").trim(),
    hwidDays: Math.max(0, Number(env.HWID_DAYS || env.HWID_RESET_COOLDOWN_DAYS || "7")),
  };
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: "user" | "admin";
  is_banned: boolean;
}

export const DEFAULT_SETUP_DOWNLOAD_PATH = "/downloads/RobloxAutoRejoiner_Setup_v1.0.14.exe";

export function normalizeRelease<T extends { version?: string; download_url?: string }>(
  rel: T | null | undefined,
  origin = ""
): T | null {
  if (!rel) return null;
  const raw = (rel.download_url || "").trim();
  const useLocalAsset =
    !raw ||
    raw.includes("YOUR_GITHUB_USER") ||
    raw.includes("YOUR_REPO") ||
    raw.includes("github.com/wachirawit-lab/Roblox-Auto-Rejoiner-SaaS/releases/");
  const cleanOrigin = origin.replace(/\/+$/, "");
  if (!useLocalAsset) {
    if (raw.startsWith("/") && cleanOrigin) {
      return { ...rel, download_url: `${cleanOrigin}${raw}` };
    }
    return rel;
  }
  const ver = (rel.version || "1.0.14").trim().replace(/^v/i, "");
  return {
    ...rel,
    download_url: `${cleanOrigin}/downloads/RobloxAutoRejoiner_Setup_v${ver}.exe`,
  };
}

export function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

export function errorResponse(message: string, status = 400, extra?: Record<string, unknown>): Response {
  return jsonResponse({ ok: false, error: message, ...extra }, status);
}
