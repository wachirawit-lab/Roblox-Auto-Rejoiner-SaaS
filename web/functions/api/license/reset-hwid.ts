import { requireAuth } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface LicenseRow {
  id: string;
  hwid: string | null;
  hwid_reset_count: number;
  last_hwid_reset_at: string | null;
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const rows = await db.select<LicenseRow>(
      "licenses",
      `user_id=eq.${encodeURIComponent(user.id)}&select=id,hwid,hwid_reset_count,last_hwid_reset_at&order=expires_at.desc&limit=1`
    );

    if (!rows.length) {
      return errorResponse("คุณยังไม่มี License Key ในระบบ", 404);
    }

    const lic = rows[0];
    if (!lic.hwid) {
      return errorResponse("License Key ของคุณยังไม่ได้ผูกกับเครื่องใดๆ", 400);
    }

    const cooldownDays = Math.max(0, Number(env.HWID_RESET_COOLDOWN_DAYS || "7"));
    if (lic.last_hwid_reset_at && cooldownDays > 0) {
      const elapsedMs = Date.now() - new Date(lic.last_hwid_reset_at).getTime();
      const cooldownMs = cooldownDays * 24 * 60 * 60 * 1000;
      if (elapsedMs < cooldownMs) {
        const remHours = Math.ceil((cooldownMs - elapsedMs) / (1000 * 60 * 60));
        return errorResponse(
          `สามารถรีเซ็ตเครื่องเองได้ทุกๆ ${cooldownDays} วัน (เหลืออีกประมาณ ${remHours} ชั่วโมง หรือติดต่อแอดมิน)`,
          429
        );
      }
    }

    await db.update("licenses", `id=eq.${encodeURIComponent(lic.id)}`, {
      hwid: null,
      hwid_reset_count: (lic.hwid_reset_count || 0) + 1,
      last_hwid_reset_at: new Date().toISOString(),
    });

    return jsonResponse({
      ok: true,
      message: "รีเซ็ตการผูกเครื่อง (HWID) เรียบร้อยแล้ว สามารถล็อกอินบนเครื่องใหม่ได้ทันที",
    });
  } catch (err) {
    return errorResponse(`รีเซ็ต HWID ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
