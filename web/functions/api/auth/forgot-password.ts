import { hasCustomMailer, sendSiteEmail } from "../_shared/mailer";
import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, resolvePublicOrigin, type Env } from "../_shared/types";

interface ForgotBody {
  email?: string;
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const body = (await request.json().catch(() => null)) as ForgotBody | null;
    const email = (body?.email || "").trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      return errorResponse("กรุณากรอกรูปแบบอีเมลให้ถูกต้อง", 400);
    }

    const siteOrigin = resolvePublicOrigin(env, request.url);
    if (!siteOrigin) {
      return errorResponse(
        "ห้ามใช้ localhost หรือ 127.0.0.1 ในลิงก์ยืนยัน กรุณาเปิดผ่าน URL เว็บไซต์จริงหรือตั้งค่า SITE_URL ใน Cloudflare",
        400
      );
    }

    const db = new SupabaseAdmin(env);
    const profiles = await db.select<{ id: string; email: string }>(
      "profiles",
      `email=eq.${encodeURIComponent(email)}&select=id,email&limit=1`
    );
    if (!profiles.length) {
      return errorResponse("ไม่พบบัญชีที่ใช้อีเมลนี้ กรุณาตรวจสอบอีเมลหรือสมัครสมาชิกใหม่", 404);
    }

    if (!hasCustomMailer(env)) {
      return jsonResponse({
        ok: true,
        mode: "supabase_recover",
        site_origin: siteOrigin,
      });
    }

    const redirectTo = `${siteOrigin}/reset-password`;
    const { hashedToken } = await db.generateRecoveryLink(email, redirectTo);
    const verifyUrl = `${siteOrigin}/reset-password?token_hash=${encodeURIComponent(hashedToken)}&type=recovery`;

    const html = `
      <div style="font-family: 'Segoe UI', Tahoma, sans-serif; max-width: 520px; margin: 0 auto; background: #0f1117; color: #e2e8f0; padding: 28px; border-radius: 14px; border: 1px solid #1e293b;">
        <h2 style="margin: 0 0 12px; color: #38bdf8;">ตั้งรหัสผ่านใหม่ — Roblox Auto Rejoiner</h2>
        <p style="margin: 0 0 16px; font-size: 14px; line-height: 1.6;">
          เราได้รับคำขอตั้งรหัสผ่านใหม่สำหรับบัญชี <strong>${email}</strong> กรุณาคลิกปุ่มด้านล่างเพื่อไปยังหน้าเว็บไซต์และตั้งรหัสผ่านใหม่:
        </p>
        <p style="margin: 22px 0; text-align: center;">
          <a href="${verifyUrl}" style="display: inline-block; background: #2563eb; color: #ffffff; text-decoration: none; font-weight: bold; padding: 12px 24px; border-radius: 10px; font-size: 14px;">
            ตั้งรหัสผ่านใหม่บนเว็บไซต์
          </a>
        </p>
        <p style="margin: 0 0 8px; font-size: 12px; color: #94a3b8;">
          หากปุ่มด้านบนกดไม่ได้ สามารถคัดลอกลิงก์เว็บไซต์นี้ไปเปิดในเบราว์เซอร์ได้โดยตรง:
        </p>
        <p style="margin: 0 0 16px; font-size: 12px; word-break: break-all; color: #60a5fa;">
          ${verifyUrl}
        </p>
        <p style="margin: 0; font-size: 11px; color: #64748b;">
          หากคุณไม่ได้เป็นผู้ขอรีเซ็ตรหัสผ่าน สามารถเพิกเฉยต่ออีเมลนี้ได้ทันที
        </p>
      </div>
    `;

    const text = [
      "ตั้งรหัสผ่านใหม่ — Roblox Auto Rejoiner",
      "",
      `บัญชี: ${email}`,
      `คลิกลิงก์บนเว็บไซต์เพื่อตั้งรหัสผ่านใหม่:`,
      verifyUrl,
      "",
      "หากคุณไม่ได้เป็นผู้ขอรีเซ็ตรหัสผ่าน สามารถเพิกเฉยต่ออีเมลนี้ได้",
    ].join("\n");

    await sendSiteEmail(env, {
      to: email,
      subject: "ลิงก์ตั้งรหัสผ่านใหม่ — Roblox Auto Rejoiner",
      html,
      text,
    });

    return jsonResponse({
      ok: true,
      mode: "website_email",
      site_origin: siteOrigin,
      message: `ส่งอีเมลจากเว็บไซต์พร้อมลิงก์ตั้งรหัสผ่านใหม่ไปที่ ${email} แล้ว`,
    });
  } catch (err) {
    return errorResponse(`ส่งอีเมลตั้งรหัสผ่านใหม่ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
