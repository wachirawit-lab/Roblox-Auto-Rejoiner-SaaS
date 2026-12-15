import { requireAuth } from "../_shared/auth";
import { generateLicenseKey } from "../_shared/crypto";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    // Layer 1: Limit 1 free trial per user account
    const existing = await db.select<{ id: string }>(
      "licenses",
      `user_id=eq.${encodeURIComponent(user.id)}&select=id&limit=1`
    );
    if (existing.length) {
      return errorResponse("บัญชีนี้ใช้สิทธิ์ทดลองใช้งานฟรี 7 วันไปแล้ว (จำกัด 1 บัญชี / 1 เครื่อง)", 409);
    }

    // Layer 2: Limit 1 free trial claim per IP (Cloudflare real client IP)
    const clientIp = (request.headers.get("CF-Connecting-IP") || "").trim();
    if (clientIp) {
      const ipUsed = await db.select<{ id: string }>(
        "licenses",
        `claim_ip=eq.${encodeURIComponent(clientIp)}&is_trial=eq.true&select=id&limit=1`
      );
      if (ipUsed.length) {
        return errorResponse(
          "อินเทอร์เน็ต/อุปกรณ์นี้เคยรับสิทธิ์ทดลองใช้งานฟรี 7 วันไปแล้ว — กรุณาเลือกแพ็กเกจเพื่อเติมวันใช้งาน",
          409
        );
      }
    }

    const expiresAt = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString();
    const created = await db.insert<{ id: string; license_key: string; expires_at: string }>(
      "licenses",
      {
        user_id: user.id,
        license_key: generateLicenseKey("RAMX"),
        expires_at: expiresAt,
        status: "active",
        is_trial: true,
        claim_ip: clientIp || null,
        note: "Free Trial 7 วัน",
      }
    );

    const lic = created[0];
    return jsonResponse({
      ok: true,
      message: "เปิดสิทธิ์ทดลองใช้งานฟรี 7 วันสำเร็จ! (ล็อก 1 คีย์ / 1 เครื่อง HWID)",
      license_key: lic.license_key,
      expires_at: lic.expires_at,
    });
  } catch (err) {
    return errorResponse(`รับสิทธิ์ทดลองฟรีไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
