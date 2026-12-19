import type { SupabaseAdmin } from "./supabaseAdmin";
import type { Env } from "./types";

const DISCORD_API_BASE = "https://discord.com/api/v10";

function hexToBytes(hex: string): Uint8Array | null {
  const clean = (hex || "").trim();
  if (!clean || clean.length % 2 !== 0 || !/^[0-9a-fA-F]+$/.test(clean)) {
    return null;
  }
  const out = new Uint8Array(clean.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(clean.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

/**
 * Verify Discord Interactions Ed25519 signature + timestamp freshness (replay protection).
 */
export async function verifyDiscordSignature(
  rawBody: string,
  signatureHex: string,
  timestamp: string,
  publicKeyHex: string
): Promise<boolean> {
  const sig = hexToBytes(signatureHex);
  const pub = hexToBytes(publicKeyHex);
  if (!sig || !pub || sig.length !== 64 || pub.length !== 32 || !timestamp) {
    return false;
  }
  const tsNum = Number(timestamp);
  if (!Number.isFinite(tsNum) || Math.abs(Date.now() / 1000 - tsNum) > 300) {
    return false;
  }
  try {
    const key = await crypto.subtle.importKey(
      "raw",
      pub.buffer as ArrayBuffer,
      { name: "Ed25519" },
      false,
      ["verify"]
    );
    const msg = new TextEncoder().encode(timestamp + rawBody);
    return await crypto.subtle.verify("Ed25519", key, sig.buffer as ArrayBuffer, msg);
  } catch {
    return false;
  }
}

export async function discordApi<T = unknown>(
  env: Env,
  path: string,
  method = "GET",
  body?: unknown
): Promise<{ ok: boolean; status: number; data: T | null; code?: number; message?: string }> {
  const token = (env.DISCORD_BOT_TOKEN || "").trim();
  if (!token) {
    return { ok: false, status: 500, data: null, message: "Missing DISCORD_BOT_TOKEN" };
  }
  const res = await fetch(`${DISCORD_API_BASE}${path}`, {
    method,
    headers: {
      Authorization: `Bot ${token}`,
      "Content-Type": "application/json",
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) {
    return { ok: true, status: 204, data: null };
  }
  const parsed = (await res.json().catch(() => null)) as
    | (T & { code?: number; message?: string })
    | null;
  if (!res.ok) {
    return {
      ok: false,
      status: res.status,
      data: parsed,
      code: parsed?.code,
      message: parsed?.message || `Discord HTTP ${res.status}`,
    };
  }
  return { ok: true, status: res.status, data: parsed };
}

/**
 * Synchronize @Member / @Customer / @VIP roles on the configured Discord Guild.
 */
export async function syncDiscordRoles(
  env: Env,
  discordUserId: string,
  flags: { isMember?: boolean; isCustomer?: boolean; isVip?: boolean }
): Promise<void> {
  const guildId = (env.DISCORD_GUILD_ID || "").trim();
  const uid = (discordUserId || "").trim();
  if (!guildId || !uid || !(env.DISCORD_BOT_TOKEN || "").trim()) return;

  const ops: Promise<unknown>[] = [];
  const memberRole = (env.DISCORD_ROLE_MEMBER_ID || "").trim();
  const custRole = (env.DISCORD_ROLE_CUSTOMER_ID || "").trim();
  const vipRole = (env.DISCORD_ROLE_VIP_ID || "").trim();

  if (memberRole && flags.isMember !== undefined && flags.isMember) {
    ops.push(discordApi(env, `/guilds/${guildId}/members/${uid}/roles/${memberRole}`, "PUT"));
  }
  if (custRole && flags.isCustomer !== undefined) {
    ops.push(
      discordApi(
        env,
        `/guilds/${guildId}/members/${uid}/roles/${custRole}`,
        flags.isCustomer ? "PUT" : "DELETE"
      )
    );
  }
  if (vipRole && flags.isVip !== undefined) {
    ops.push(
      discordApi(
        env,
        `/guilds/${guildId}/members/${uid}/roles/${vipRole}`,
        flags.isVip ? "PUT" : "DELETE"
      )
    );
  }
  await Promise.allSettled(ops);
}

/**
 * Send a private alert (Verify / Gem / Error) to the user's Discord DM,
 * falling back to a private thread in DISCORD_ALERT_CHANNEL_ID if DMs are disabled.
 */
export async function sendDiscordUserAlert(
  env: Env,
  db: SupabaseAdmin,
  profile: { id: string; discord_user_id?: string | null; discord_alert_thread_id?: string | null },
  payload: { content?: string; embeds?: unknown[]; components?: unknown[] }
): Promise<{ ok: boolean; channelType: "dm" | "thread" | "none"; detail?: string }> {
  const dUid = (profile.discord_user_id || "").trim();
  if (!dUid) {
    return { ok: false, channelType: "none", detail: "not_linked" };
  }

  // 1) Try Direct Message first
  const dmCh = await discordApi<{ id: string }>(env, "/users/@me/channels", "POST", {
    recipient_id: dUid,
  });
  if (dmCh.ok && dmCh.data?.id) {
    const sent = await discordApi(env, `/channels/${dmCh.data.id}/messages`, "POST", payload);
    if (sent.ok) {
      return { ok: true, channelType: "dm" };
    }
  }

  // 2) Fallback to Private Thread in DISCORD_ALERT_CHANNEL_ID
  const alertChId = (env.DISCORD_ALERT_CHANNEL_ID || "").trim();
  if (!alertChId) {
    return { ok: false, channelType: "none", detail: "dm_closed_no_alert_channel" };
  }

  let threadId = (profile.discord_alert_thread_id || "").trim();
  if (threadId) {
    const sent = await discordApi(env, `/channels/${threadId}/messages`, "POST", payload);
    if (sent.ok) {
      return { ok: true, channelType: "thread" };
    }
  }

  const created = await discordApi<{ id: string }>(
    env,
    `/channels/${alertChId}/threads`,
    "POST",
    {
      name: `alerts-${profile.id.slice(0, 8)}`,
      type: 12, // GUILD_PRIVATE_THREAD
      invitable: false,
      auto_archive_duration: 10080,
    }
  );
  if (!created.ok || !created.data?.id) {
    return { ok: false, channelType: "none", detail: created.message || "thread_create_failed" };
  }
  threadId = created.data.id;
  await discordApi(env, `/channels/${threadId}/thread-members/${dUid}`, "PUT");
  await db
    .update("profiles", `id=eq.${encodeURIComponent(profile.id)}`, {
      discord_alert_thread_id: threadId,
    })
    .catch(() => undefined);

  const sentThread = await discordApi(env, `/channels/${threadId}/messages`, "POST", {
    ...payload,
    content: payload.content ? `<@${dUid}> ${payload.content}` : `<@${dUid}>`,
  });
  return sentThread.ok
    ? { ok: true, channelType: "thread" }
    : { ok: false, channelType: "none", detail: sentThread.message };
}

/**
 * Post anonymized purchase confirmation (Username + Plan only, never email) to #order-logs.
 */
export async function postOrderLogToDiscord(
  env: Env,
  displayName: string,
  planName: string,
  amountThb: number,
  isVip = false
): Promise<void> {
  const chId = (env.DISCORD_ORDER_LOG_CHANNEL_ID || "").trim();
  if (!chId || !(env.DISCORD_BOT_TOKEN || "").trim()) return;
  const safeUser = (displayName || "สมาชิก").trim().slice(0, 32);
  await discordApi(env, `/channels/${chId}/messages`, "POST", {
    embeds: [
      {
        title: isVip ? "👑 เปิดใช้งาน VIP สำเร็จ" : "🛒 สั่งซื้อแพ็กเกจสำเร็จ",
        color: isVip ? 0xfbbf24 : 0x10b981,
        fields: [
          { name: "สมาชิก", value: safeUser, inline: true },
          { name: "แพ็กเกจ", value: planName, inline: true },
          { name: "ยอดชำระ", value: `${amountThb.toLocaleString("th-TH")} บาท`, inline: true },
        ],
        timestamp: new Date().toISOString(),
      },
    ],
  }).catch(() => undefined);
}
