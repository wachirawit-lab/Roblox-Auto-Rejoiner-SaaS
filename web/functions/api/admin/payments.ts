import { requireAdmin } from "../_shared/auth";
import { grantOrExtendLicense } from "../_shared/licenseGrant";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface PaymentRow {
  id: string;
  user_id: string;
  license_id: string | null;
  status: string;
  amount_thb: number;
  plans: { name: string; duration_days: number };
}

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const rows = await db.select(
      "payments",
      "select=id,user_id,license_id,amount_thb,slip_trans_ref,slip_sender_name,status,reject_reason,verified_at,created_at,profiles(email,display_name),plans(name,duration_days),licenses(license_key)&order=created_at.desc&limit=100"
    );
    return jsonResponse({ ok: true, payments: rows });
  } catch (err) {
    return errorResponse(`โหลดรายการชำระเงินไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPatch: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      id?: string;
      action?: "approve" | "reject";
      reason?: string;
    };
    if (!body.id || !body.action) {
      return errorResponse("กรุณาระบุ id และ action", 400);
    }

    const rows = await db.select<PaymentRow>(
      "payments",
      `id=eq.${encodeURIComponent(body.id)}&select=id,user_id,license_id,status,amount_thb,plans(name,duration_days)`
    );
    if (!rows.length) return errorResponse("ไม่พบรายการชำระเงินนี้", 404);
    const payment = rows[0];

    if (body.action === "reject") {
      await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
        status: "rejected",
        reject_reason: (body.reason || "แอดมินปฏิเสธรายการ").trim(),
      });
      return jsonResponse({ ok: true, message: "ปฏิเสธรายการแล้ว" });
    }

    if (payment.status === "paid") {
      return errorResponse("รายการนี้อนุมัติไปแล้ว", 400);
    }

    // Manual approval by Admin: extend selected license or issue a brand-new key
    const { license: grantedLic, action } = await grantOrExtendLicense(
      db,
      payment.user_id,
      payment.plans.duration_days,
      payment.license_id
    );

    await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
      status: "paid",
      license_id: grantedLic.id,
      reject_reason: "",
      verified_at: new Date().toISOString(),
    });

    const msg =
      action === "renew"
        ? `อนุมัติและต่ออายุคีย์ ${grantedLic.license_key} (+${payment.plans.duration_days} วัน) เรียบร้อยแล้ว`
        : `อนุมัติและสร้างคีย์ใหม่ ${grantedLic.license_key} (+${payment.plans.duration_days} วัน) เรียบร้อยแล้ว`;

    return jsonResponse({ ok: true, message: msg });
  } catch (err) {
    return errorResponse(`อัปเดตรายการชำระเงินไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
