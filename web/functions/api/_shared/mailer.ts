import { getCfg, type Env } from "./types";

export interface EmailPayload {
  to: string;
  subject: string;
  html: string;
  text: string;
}

export function hasCustomMailer(env: Env): boolean {
  const cfg = getCfg(env);
  return Boolean(cfg.emailWebhookUrl || cfg.resendApiKey || cfg.brevoApiKey);
}

/**
 * Send email directly from Cloudflare Workers via configured HTTPS email provider:
 * 1) EMAIL_WEBHOOK_URL / GAS_EMAIL_URL (e.g. Google Apps Script Gmail sender)
 * 2) RESEND_API_KEY
 * 3) BREVO_API_KEY
 */
export async function sendSiteEmail(env: Env, payload: EmailPayload): Promise<void> {
  const cfg = getCfg(env);

  if (cfg.emailWebhookUrl) {
    const webhookUrl = cfg.emailWebhookUrl.replace(
      /^(https:\/\/script\.google\.com)\/macros\/u\/\d+\/s\//,
      "$1/macros/s/"
    );
    const isGoogleScript = webhookUrl.includes("script.google.com");
    if (isGoogleScript && !/\/macros\/(?:a\/[^/]+\/)?s\/[^/]+\/exec(\?|$)/.test(webhookUrl)) {
      throw new Error(
        "EMAIL_WEBHOOK_URL ของ Google Apps Script ไม่ถูกต้อง ต้องเป็นลิงก์ Web App ที่ลงท้ายด้วย /exec (ไม่ใช่หน้า /edit หรือ /dev)"
      );
    }

    const res = await fetch(webhookUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        secret: cfg.emailWebhookSecret || undefined,
        to: payload.to,
        subject: payload.subject,
        html: payload.html,
        text: payload.text,
      }),
    });
    const resText = await res.text().catch(() => "");
    if (!res.ok) {
      if (isGoogleScript && res.status === 401) {
        throw new Error(
          "Google Apps Script ปฏิเสธการเข้าถึง (401): กรุณาตั้งค่า Deploy → Manage deployments → Who has access (ผู้ที่มีสิทธิ์เข้าถึง) เป็น 'Anyone (ทุกคน)' และ Execute as เป็น 'Me (ตัวฉัน)'"
        );
      }
      const cleanSnippet = resText.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim().slice(0, 180);
      throw new Error(`ส่งอีเมลผ่าน Webhook ไม่สำเร็จ (${res.status}): ${cleanSnippet}`);
    }
    if (isGoogleScript && resText.trim() === "Unauthorized") {
      throw new Error("EMAIL_WEBHOOK_SECRET ใน Cloudflare ไม่ตรงกับรหัสลับใน Google Apps Script");
    }
    return;
  }

  if (cfg.resendApiKey) {
    const from = cfg.emailFrom || "Roblox Auto Rejoiner <onboarding@resend.dev>";
    const res = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${cfg.resendApiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        from,
        to: [payload.to],
        subject: payload.subject,
        html: payload.html,
        text: payload.text,
      }),
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(`ส่งอีเมลผ่าน Resend ไม่สำเร็จ (${res.status}): ${txt}`);
    }
    return;
  }

  if (cfg.brevoApiKey) {
    const senderEmail = cfg.emailFrom || "noreply@example.com";
    const res = await fetch("https://api.brevo.com/v3/smtp/email", {
      method: "POST",
      headers: {
        "api-key": cfg.brevoApiKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        sender: { name: "Roblox Auto Rejoiner", email: senderEmail },
        to: [{ email: payload.to }],
        subject: payload.subject,
        htmlContent: payload.html,
        textContent: payload.text,
      }),
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error(`ส่งอีเมลผ่าน Brevo ไม่สำเร็จ (${res.status}): ${txt}`);
    }
    return;
  }

  throw new Error("ยังไม่ได้ตั้งค่าผู้ให้บริการส่งอีเมลบน Cloudflare");
}
