import { requireAuth } from "../_shared/auth";
import { sendDiscordUserAlert } from "../_shared/discord";
import { errorResponse, isUserVip, jsonResponse, resolvePublicOrigin, type Env } from "../_shared/types";

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const body = (await request.json().catch(() => ({}))) as {
      category?: string;
      title?: string;
      detail?: string;
      username?: string;
      session_id?: string;
    };

    const category = String(body.category || "action").trim();
    const title = String(body.title || "แจ้งเตือนจาก SAAS").trim().slice(0, 180);
    const detail = String(body.detail || "").trim().slice(0, 900);
    const robloxUser = String(body.username || "").trim().slice(0, 64);
    const sessionId = String(body.session_id || "").trim().slice(0, 64);

    const rows = await db.select<{
      id: string;
      discord_user_id: string | null;
      discord_alert_thread_id: string | null;
    }>(
      "profiles",
      `id=eq.${encodeURIComponent(user.id)}&select=id,discord_user_id,discord_alert_thread_id&limit=1`
    );
    const prof = rows[0];
    if (!prof?.discord_user_id) {
      return jsonResponse({ ok: false, skipped: true, reason: "discord_not_linked" });
    }

    const origin = resolvePublicOrigin(env, request.url) || "https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev";
    const verifyUrl = sessionId
      ? `${origin}/verify?session=${encodeURIComponent(sessionId)}`
      : `${origin}/verify`;

    const colorMap: Record<string, number> = {
      verify: 0xf59e0b,
      error: 0xef4444,
      gem: 0x06b6d4,
      action: 0x3b82f6,
    };

    const components =
      category === "verify"
        ? [
            {
              type: 1,
              components: [
                {
                  type: 2,
                  style: 5,
                  label: robloxUser ? `🔓 กด Verify: ${robloxUser}` : "🔓 เปิดหน้า Verify",
                  url: verifyUrl,
                },
                {
                  type: 2,
                  style: 2,
                  custom_id: "ctrl_farm",
                  label: "📊 ดูสถานะฟาร์ม",
                },
              ],
            },
          ]
        : undefined;

    const vipBadge = isUserVip(user) ? "👑 VIP • " : "";
    const sent = await sendDiscordUserAlert(env, db, prof, {
      embeds: [
        {
          title: `${vipBadge}${robloxUser ? `[${robloxUser}] ` : ""}${title}`,
          description: detail || undefined,
          color: colorMap[category] ?? 0x3b82f6,
          timestamp: new Date().toISOString(),
          footer: { text: "SAAS - Roblox Smart Auto-rejoin & Account System" },
        },
      ],
      components,
    });

    return jsonResponse({
      ok: sent.ok,
      channel_type: sent.channelType,
      detail: sent.detail,
    });
  } catch (err) {
    return errorResponse(`ส่งแจ้งเตือน Discord ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
