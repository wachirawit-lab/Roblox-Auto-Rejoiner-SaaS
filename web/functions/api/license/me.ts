import { requireAuth } from "../_shared/auth";
import { errorResponse, getCfg, jsonResponse, normalizeRelease, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const [licenses, payments, plans, releases] = await Promise.all([
      db.select(
        "licenses",
        `user_id=eq.${encodeURIComponent(user.id)}&select=id,license_key,hwid,expires_at,status,hwid_reset_count,last_hwid_reset_at,last_seen_at,app_version&order=expires_at.desc&limit=1`
      ),
      db.select(
        "payments",
        `user_id=eq.${encodeURIComponent(user.id)}&select=id,amount_thb,status,slip_trans_ref,reject_reason,verified_at,created_at,plans(name,duration_days)&order=created_at.desc&limit=20`
      ),
      db.select(
        "plans",
        "is_active=eq.true&select=id,name,description,duration_days,price_thb,max_devices,sort_order&order=sort_order.asc"
      ),
      db.select(
        "app_releases",
        "select=version,download_url,sha256,changelog,is_mandatory,published_at&order=published_at.desc&limit=1"
      ),
    ]);

    const origin = new URL(request.url).origin;
    return jsonResponse({
      ok: true,
      profile: user,
      license: licenses[0] || null,
      trial_eligible: licenses.length === 0,
      payments,
      plans,
      latest_release: normalizeRelease(
        releases[0] as { version?: string; download_url?: string } | undefined,
        origin
      ),
      hwid_cooldown_days: getCfg(env).hwidDays,
    });
  } catch (err) {
    return errorResponse(`โหลดข้อมูลสมาชิกไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
