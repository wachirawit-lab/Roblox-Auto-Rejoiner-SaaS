import { requireAuth } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface PlanRow {
  id: string;
  name: string;
  duration_days: number;
  price_thb: number;
  is_active: boolean;
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    if (!env.PROMPTPAY_ID) {
      return errorResponse("ระบบยังไม่ได้ตั้งค่า PROMPTPAY_ID บน Cloudflare Environment", 500);
    }

    const body = (await request.json()) as { plan_id?: string };
    const planId = (body.plan_id || "").trim();
    if (!planId) {
      return errorResponse("กรุณาเลือกแพ็กเกจที่ต้องการสั่งซื้อ", 400);
    }

    const plans = await db.select<PlanRow>(
      "plans",
      `id=eq.${encodeURIComponent(planId)}&is_active=eq.true&select=id,name,duration_days,price_thb,is_active`
    );
    if (!plans.length) {
      return errorResponse("ไม่พบแพ็กเกจนี้หรือแพ็กเกจถูกปิดใช้งานแล้ว", 404);
    }

    const plan = plans[0];
    const inserted = await db.insert<{ id: string; amount_thb: number; created_at: string }>(
      "payments",
      {
        user_id: user.id,
        plan_id: plan.id,
        amount_thb: plan.price_thb,
        status: "pending",
      }
    );

    const payment = inserted[0];
    return jsonResponse({
      ok: true,
      payment_id: payment.id,
      amount_thb: plan.price_thb,
      plan_name: plan.name,
      duration_days: plan.duration_days,
      promptpay_id: env.PROMPTPAY_ID,
      receiver_name: env.PROMPTPAY_RECEIVER_NAME || "ผู้รับเงิน",
    });
  } catch (err) {
    return errorResponse(`สร้างรายการชำระเงินไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
