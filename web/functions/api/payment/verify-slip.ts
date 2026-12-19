import { requireAuth } from "../_shared/auth";
import { verifyAndSettlePaymentSlip } from "../_shared/slipVerifier";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const form = await request.formData();
    const paymentId = String(form.get("payment_id") || "").trim();
    const rawFile = form.get("file") as unknown;

    if (!paymentId || !rawFile || typeof rawFile === "string" || typeof (rawFile as Blob).arrayBuffer !== "function") {
      return errorResponse("กรุณาแนบรูปสลิปการโอนเงินให้ครบถ้วน", 400);
    }

    const res = await verifyAndSettlePaymentSlip({
      env,
      db,
      userId: user.id,
      paymentId,
      slipBlob: rawFile as Blob & { name?: string },
    });

    if (!res.ok) {
      return errorResponse(res.error || "ตรวจสอบสลิปไม่สำเร็จ", res.status || 400);
    }

    return jsonResponse({
      ok: true,
      action_type: res.action_type,
      is_vip: res.is_vip,
      message: res.message,
      vip_expires_at: res.vip_expires_at,
      expires_at: res.expires_at,
      license_key: res.license_key ?? "",
      trans_ref: res.trans_ref,
      amount_thb: res.amount_thb,
    });
  } catch (err) {
    return errorResponse(`ตรวจสอบสลิปไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
