export interface Env {
  SUPABASE_URL: string;
  SUPABASE_SERVICE_ROLE_KEY: string;
  SLIPOK_BRANCH_ID?: string;
  SLIPOK_API_KEY?: string;
  PROMPTPAY_ID?: string;
  PROMPTPAY_RECEIVER_NAME?: string;
  PROMPTPAY_MATCH_DIGITS?: string;
  LICENSE_HMAC_SECRET?: string;
  HWID_RESET_COOLDOWN_DAYS?: string;
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: "user" | "admin";
  is_banned: boolean;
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
