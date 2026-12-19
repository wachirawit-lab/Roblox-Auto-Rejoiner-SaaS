import { SupabaseAdmin } from "./supabaseAdmin";
import { errorResponse, type AuthUser, type Env } from "./types";

const FIXED_ADMIN_EMAIL = "wachirawit.kru@gmail.com";

export function isFixedAdminEmail(email: string | null | undefined): boolean {
  return (email || "").trim().toLowerCase() === FIXED_ADMIN_EMAIL;
}

export async function requireAuth(
  request: Request,
  env: Env
): Promise<{ user: AuthUser; db: SupabaseAdmin } | Response> {
  const header = request.headers.get("Authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7).trim() : "";
  if (!token) {
    return errorResponse("กรุณาเข้าสู่ระบบก่อนดำเนินการ", 401);
  }

  const db = new SupabaseAdmin(env);
  const authInfo = await db.getUserByJwt(token);
  if (!authInfo) {
    return errorResponse("เซสชันหมดอายุหรือไม่ถูกต้อง กรุณาเข้าสู่ระบบใหม่", 401);
  }

  const expectedRole: "admin" | "user" = isFixedAdminEmail(authInfo.email) ? "admin" : "user";

  let profiles: AuthUser[] = [];
  try {
    profiles = await db.select<AuthUser>(
      "profiles",
      `id=eq.${encodeURIComponent(authInfo.id)}&select=id,email,display_name,role,is_banned,vip_expires_at`
    );
  } catch {
    // Graceful fallback before 20261219_vip_addon.sql migration is applied
    profiles = await db.select<AuthUser>(
      "profiles",
      `id=eq.${encodeURIComponent(authInfo.id)}&select=id,email,display_name,role,is_banned`
    );
  }

  // Auto-create profile row if trigger hasn't populated it yet
  if (!profiles.length) {
    const baseName = authInfo.email.split("@")[0].trim() || "user";
    try {
      profiles = await db.insert<AuthUser>("profiles", {
        id: authInfo.id,
        email: authInfo.email,
        display_name: baseName,
        role: expectedRole,
      });
    } catch {
      profiles = await db.insert<AuthUser>("profiles", {
        id: authInfo.id,
        email: authInfo.email,
        display_name: `${baseName}_${authInfo.id.slice(0, 6)}`,
        role: expectedRole,
      });
    }
  }

  const profile = profiles[0];
  if (profile.role !== expectedRole) {
    await db.update("profiles", `id=eq.${encodeURIComponent(profile.id)}`, {
      role: expectedRole,
    });
    profile.role = expectedRole;
  }

  if (profile.is_banned) {
    return errorResponse("บัญชีของคุณถูกระงับการใช้งาน กรุณาติดต่อแอดมิน", 403);
  }

  return { user: profile, db };
}

export async function requireAdmin(
  request: Request,
  env: Env
): Promise<{ user: AuthUser; db: SupabaseAdmin } | Response> {
  const res = await requireAuth(request, env);
  if (res instanceof Response) return res;
  if (!isFixedAdminEmail(res.user.email) || res.user.role !== "admin") {
    return errorResponse("เฉพาะผู้ดูแลระบบ (Admin) เท่านั้น", 403);
  }
  return res;
}
