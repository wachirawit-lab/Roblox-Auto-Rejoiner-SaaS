import { requireAdmin } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      email?: string;
      add_days?: number;
    };
    const email = (body.email || "").trim().toLowerCase();
    if (!email) {
      return errorResponse("กรุณาระบุอีเมลสมาชิก", 400);
    }
    const addDays = Number(body.add_days ?? 30);
    if (!Number.isFinite(addDays) || addDays < 0 || addDays > 3650) {
      return errorResponse("จำนวนวัน VIP ต้องอยู่ระหว่าง 0 ถึง 3650 (0 = ล้าง VIP)", 400);
    }

    const users = await db.select<{ id: string; email: string; vip_expires_at?: string | null }>(
      "profiles",
      `email=eq.${encodeURIComponent(email)}&select=id,email,vip_expires_at&limit=1`
    );
    if (!users.length) {
      return errorResponse(`ไม่พบสมาชิกอีเมล ${email}`, 404);
    }

    const target = users[0];
    let nextVipIso: string | null = null;
    if (addDays > 0) {
      const curMs = target.vip_expires_at ? Date.parse(target.vip_expires_at) : 0;
      const baseMs = Math.max(Date.now(), Number.isFinite(curMs) ? curMs : 0);
      nextVipIso = new Date(baseMs + Math.floor(addDays) * 24 * 60 * 60 * 1000).toISOString();
    }

    const updated = await db.update("profiles", `id=eq.${encodeURIComponent(target.id)}`, {
      vip_expires_at: nextVipIso,
    });
    return jsonResponse({
      ok: true,
      email: target.email,
      vip_expires_at: nextVipIso,
      profile: updated[0] || null,
      message:
        addDays === 0
          ? `ยกเลิก VIP ของ ${target.email} แล้ว`
          : `เพิ่ม VIP ให้ ${target.email} +${Math.floor(addDays)} วันแล้ว`,
    });
  } catch (err) {
    return errorResponse(`อัปเดต VIP ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
