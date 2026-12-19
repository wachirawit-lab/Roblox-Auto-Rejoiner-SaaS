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

  SITE_URL?: string;
  PUBLIC_SITE_URL?: string;
  APP_URL?: string;
  VITE_SITE_URL?: string;

  RESEND_API_KEY?: string;
  BREVO_API_KEY?: string;
  EMAIL_FROM?: string;
  EMAIL_WEBHOOK_URL?: string;
  GAS_EMAIL_URL?: string;
  EMAIL_WEBHOOK_SECRET?: string;

  DISCORD_PUBLIC_KEY?: string;
  DISCORD_BOT_TOKEN?: string;
  DISCORD_APP_ID?: string;
  DISCORD_GUILD_ID?: string;
  DISCORD_ROLE_MEMBER_ID?: string;
  DISCORD_ROLE_CUSTOMER_ID?: string;
  DISCORD_ROLE_VIP_ID?: string;
  DISCORD_ALERT_CHANNEL_ID?: string;
  DISCORD_SUPPORT_CATEGORY_ID?: string;
  DISCORD_ORDER_LOG_CHANNEL_ID?: string;

  ASSETS?: { fetch: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response> };
}

export function isLocalHostName(hostname: string): boolean {
  const h = (hostname || "").trim().toLowerCase().replace(/^\[|\]$/g, "");
  return (
    !h ||
    h === "localhost" ||
    h === "0.0.0.0" ||
    h === "::1" ||
    h.startsWith("127.") ||
    h.endsWith(".localhost")
  );
}

/**
 * Resolve public website origin strictly without localhost / 127.0.0.1.
 */
export function resolvePublicOrigin(env: Env, requestUrl?: string): string | null {
  const configured = (env.SITE_URL || env.PUBLIC_SITE_URL || env.APP_URL || env.VITE_SITE_URL || "").trim();
  if (configured) {
    try {
      const u = new URL(configured);
      if ((u.protocol === "https:" || u.protocol === "http:") && !isLocalHostName(u.hostname)) {
        return u.origin;
      }
    } catch {
      // Ignore invalid configured URL
    }
  }
  if (requestUrl) {
    try {
      const u = new URL(requestUrl);
      if ((u.protocol === "https:" || u.protocol === "http:") && !isLocalHostName(u.hostname)) {
        return u.origin;
      }
    } catch {
      // Ignore invalid request URL
    }
  }
  return null;
}

export function getCfg(env: Env) {
  return {
    supabaseUrl: (env.SB_URL || env.SUPABASE_URL || "").trim().replace(/\/+$/, ""),
    supabaseSecretKey: (env.SB_SECRET_KEY || env.SUPABASE_SERVICE_ROLE_KEY || "").trim(),
    publicAnonKey: (env.VITE_SB_KEY || env.VITE_SUPABASE_ANON_KEY || "").trim(),
    publicSupabaseUrl: (env.VITE_SB_URL || env.VITE_SUPABASE_URL || env.SB_URL || env.SUPABASE_URL || "")
      .trim()
      .replace(/\/+$/, ""),
    slipokBranch: (env.SLIPOK_BRANCH || env.SLIPOK_BRANCH_ID || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    slipokKey: (env.SLIPOK_KEY || env.SLIPOK_API_KEY || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    promptpayId: (env.PP_ID || env.PROMPTPAY_ID || "").trim(),
    promptpayName: (env.PP_NAME || env.PROMPTPAY_RECEIVER_NAME || "ผู้รับเงิน").trim(),
    promptpayMatch: (env.PP_MATCH || env.PROMPTPAY_MATCH_DIGITS || "").trim(),
    hmacSecret: (env.HMAC_SECRET || env.LICENSE_HMAC_SECRET || "").trim(),
    hwidDays: Math.max(0, Number(env.HWID_DAYS || env.HWID_RESET_COOLDOWN_DAYS || "7")),
    resendApiKey: (env.RESEND_API_KEY || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    brevoApiKey: (env.BREVO_API_KEY || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    emailFrom: (env.EMAIL_FROM || "").trim().replace(/^["']+|["']+$/g, "").trim(),
    emailWebhookUrl: (env.EMAIL_WEBHOOK_URL || env.GAS_EMAIL_URL || "")
      .trim()
      .replace(/^["']+|["']+$/g, "")
      .trim(),
    emailWebhookSecret: (env.EMAIL_WEBHOOK_SECRET || "").trim().replace(/^["']+|["']+$/g, "").trim(),
  };
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: "user" | "admin";
  is_banned: boolean;
  vip_expires_at?: string | null;
}

export function isUserVip(user: Pick<AuthUser, "role" | "vip_expires_at"> | null | undefined): boolean {
  if (!user) return false;
  if (user.role === "admin") return true;
  if (!user.vip_expires_at) return false;
  const exp = Date.parse(user.vip_expires_at);
  return Number.isFinite(exp) && exp > Date.now();
}

export function getVipLimits(isVip: boolean) {
  return {
    max_nodes: isVip ? 10 : 2,
    monitor_poll_sec: isVip ? 30 : 120,
    verify_ttl_sec: isVip ? 1200 : 600,
    verify_poll_ms: isVip ? 900 : 1800,
    gem_min_interval_min: isVip ? 15 : 30,
    gem_history_days: isVip ? 30 : 0,
  };
}

export const DEFAULT_SETUP_DOWNLOAD_PATH = "/downloads/RobloxAutoRejoiner_Setup_v1.4.5.exe";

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
