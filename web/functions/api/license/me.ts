import { requireAuth } from "../_shared/auth";
import { getSyncedLatestRelease } from "../_shared/releaseSync";
import {
  errorResponse,
  getCfg,
  getVipLimits,
  isUserVip,
  jsonResponse,
  normalizeRelease,
  type Env,
} from "../_shared/types";

interface PlanMeRow {
  id: string;
  name: string;
  description: string;
  duration_days: number;
  price_thb: number;
  max_devices: number;
  sort_order: number;
  kind?: string;
}

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const loadPlans = async (): Promise<PlanMeRow[]> => {
      try {
        return await db.select<PlanMeRow>(
          "plans",
          "is_active=eq.true&select=id,name,description,duration_days,price_thb,max_devices,sort_order,kind&order=sort_order.asc"
        );
      } catch {
        const rows = await db.select<PlanMeRow>(
          "plans",
          "is_active=eq.true&select=id,name,description,duration_days,price_thb,max_devices,sort_order&order=sort_order.asc"
        );
        return rows.map((r) => ({ ...r, kind: "license" }));
      }
    };

    const [licenses, payments, allPlans, latestRelease] = await Promise.all([
      db.select(
        "licenses",
        `user_id=eq.${encodeURIComponent(user.id)}&select=id,license_key,hwid,expires_at,status,is_trial,hwid_reset_count,last_hwid_reset_at,last_seen_at,app_version,note,created_at&order=expires_at.desc`
      ),
      db.select(
        "payments",
        `user_id=eq.${encodeURIComponent(user.id)}&select=id,license_id,amount_thb,status,slip_trans_ref,reject_reason,verified_at,created_at,plans(name,duration_days,kind),licenses(license_key)&order=created_at.desc&limit=20`
      ).catch(() =>
        db.select(
          "payments",
          `user_id=eq.${encodeURIComponent(user.id)}&select=id,license_id,amount_thb,status,slip_trans_ref,reject_reason,verified_at,created_at,plans(name,duration_days),licenses(license_key)&order=created_at.desc&limit=20`
        )
      ),
      loadPlans(),
      getSyncedLatestRelease(db, env, request.url),
    ]);

    const licensePlans = allPlans.filter((p) => (p.kind || "license") !== "vip_addon");
    const vipPlans = allPlans.filter((p) => p.kind === "vip_addon");
    const isAdmin = user.role === "admin";
    const isVip = isUserVip(user);

    const origin = new URL(request.url).origin;
    const cfg = getCfg(env);
    return jsonResponse({
      ok: true,
      profile: user,
      is_admin: isAdmin,
      is_vip: isVip,
      vip_expires_at: user.vip_expires_at || null,
      vip_limits: getVipLimits(isVip),
      vip_plan: vipPlans[0] || null,
      vip_plans: vipPlans,
      license: licenses[0] || null,
      licenses,
      trial_eligible: licenses.length === 0,
      payments,
      plans: licensePlans,
      all_plans: allPlans,
      promptpay: {
        promptpay_id: cfg.promptpayId,
        receiver_name: cfg.promptpayName,
      },
      latest_release: normalizeRelease(latestRelease, origin),
      hwid_cooldown_days: cfg.hwidDays,
    });
  } catch (err) {
    return errorResponse(`โหลดข้อมูลสมาชิกไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
