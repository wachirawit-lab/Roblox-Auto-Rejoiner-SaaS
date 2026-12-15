import { requireAdmin } from "../_shared/auth";
import { generateLicenseKey } from "../_shared/crypto";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface PaymentRow {
  id: string;
  user_id: string;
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
      "select=id,user_id,amount_thb,slip_trans_ref,slip_sender_name,status,reject_reason,verified_at,created_at,profiles(email,display_name),plans(name,duration_days)&order=created_at.desc&limit=100"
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
      `id=eq.${encodeURIComponent(body.id)}&select=id,user_id,status,amount_thb,plans(name,duration_days)`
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

    // Manual approval by Admin: create or extend license
    const addMs = payment.plans.duration_days * 24 * 60 * 60 * 1000;
    const existingLic = await db.select<{ id: string; expires_at: string }>(
      "licenses",
      `user_id=eq.${encodeURIComponent(payment.user_id)}&select=id,expires_at&order=expires_at.desc&limit=1`
    );

    let licenseId: string;
    if (existingLic.length) {
      const base = Math.max(Date.now(), new Date(existingLic[0].expires_at).getTime());
      await db.update("licenses", `id=eq.${encodeURIComponent(existingLic[0].id)}`, {
        expires_at: new Date(base + addMs).toISOString(),
        status: "active",
        is_trial: false,
      });
      licenseId = existingLic[0].id;
    } else {
      const created = await db.insert<{ id: string }>("licenses", {
        user_id: payment.user_id,
        license_key: generateLicenseKey("RAMX"),
        expires_at: new Date(Date.now() + addMs).toISOString(),
        status: "active",
        is_trial: false,
      });
      licenseId = created[0].id;
    }

    await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
      status: "paid",
      license_id: licenseId,
      reject_reason: "",
      verified_at: new Date().toISOString(),
    });

    return jsonResponse({ ok: true, message: `อนุมัติและเพิ่ม +${payment.plans.duration_days} วันเรียบร้อยแล้ว` });
  } catch (err) {
    return errorResponse(`อัปเดตรายการชำระเงินไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
