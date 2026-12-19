import { requireAuth } from "../_shared/auth";
import { errorResponse, getCfg, jsonResponse, type Env } from "../_shared/types";

interface PlanRow {
  id: string;
  name: string;
  duration_days: number;
  price_thb: number;
  is_active: boolean;
  kind?: string;
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const cfg = getCfg(env);
    if (!cfg.promptpayId) {
      return errorResponse("ระบบยังไม่ได้ตั้งค่า PP_ID (เบอร์พร้อมเพย์) บน Cloudflare Environment", 500);
    }

    const body = (await request.json()) as {
      plan_id?: string;
      mode?: "new" | "renew" | "vip";
      license_id?: string | null;
    };
    const planId = (body.plan_id || "").trim();
    if (!planId) {
      return errorResponse("กรุณาเลือกแพ็กเกจที่ต้องการสั่งซื้อ", 400);
    }

    let plans: PlanRow[] = [];
    try {
      plans = await db.select<PlanRow>(
        "plans",
        `id=eq.${encodeURIComponent(planId)}&is_active=eq.true&select=id,name,duration_days,price_thb,is_active,kind`
      );
    } catch {
      plans = await db.select<PlanRow>(
        "plans",
        `id=eq.${encodeURIComponent(planId)}&is_active=eq.true&select=id,name,duration_days,price_thb,is_active`
      );
    }
    if (!plans.length) {
      return errorResponse("ไม่พบแพ็กเกจนี้หรือแพ็กเกจถูกปิดใช้งานแล้ว", 404);
    }

    const plan = plans[0];
    const isVipAddon = plan.kind === "vip_addon";

    const requestedMode: "new" | "renew" | "vip" = isVipAddon
      ? "vip"
      : body.mode === "renew" || (body.mode !== "new" && Boolean(body.license_id))
        ? "renew"
        : "new";
    const requestedLicenseId = isVipAddon ? "" : (body.license_id || "").trim();

    let targetLicense: { id: string; license_key: string; expires_at: string; status: string } | null = null;
    if (requestedMode === "renew") {
      if (!requestedLicenseId) {
        return errorResponse("กรุณาเลือก License Key ที่ต้องการต่ออายุ", 400);
      }
      const licRows = await db.select<{ id: string; license_key: string; expires_at: string; status: string }>(
        "licenses",
        `id=eq.${encodeURIComponent(requestedLicenseId)}&user_id=eq.${encodeURIComponent(user.id)}&select=id,license_key,expires_at,status&limit=1`
      );
      if (!licRows.length) {
        return errorResponse("ไม่พบ License Key ที่ต้องการต่ออายุ", 404);
      }
      if (licRows[0].status === "suspended") {
        return errorResponse("License Key นี้ถูกระงับการใช้งาน ไม่สามารถต่ออายุได้", 400);
      }
      targetLicense = licRows[0];
    }

    const inserted = await db.insert<{ id: string; amount_thb: number; created_at: string }>(
      "payments",
      {
        user_id: user.id,
        plan_id: plan.id,
        license_id: targetLicense ? targetLicense.id : null,
        amount_thb: plan.price_thb,
        status: "pending",
      }
    );

    const payment = inserted[0];
    return jsonResponse({
      ok: true,
      payment_id: payment.id,
      mode: isVipAddon ? "vip" : targetLicense ? "renew" : "new",
      plan_kind: isVipAddon ? "vip_addon" : "license",
      license_id: targetLicense?.id || null,
      target_license_key: targetLicense?.license_key || null,
      target_expires_at: targetLicense?.expires_at || null,
      amount_thb: plan.price_thb,
      plan_name: plan.name,
      duration_days: plan.duration_days,
      promptpay_id: cfg.promptpayId,
      receiver_name: cfg.promptpayName,
    });
  } catch (err) {
    return errorResponse(`สร้างรายการชำระเงินไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
