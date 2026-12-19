import { requireAuth } from "../_shared/auth";
import { syncDiscordRoles } from "../_shared/discord";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

const CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

function randomLinkCode(len = 8): string {
  const bytes = new Uint8Array(len);
  crypto.getRandomValues(bytes);
  let out = "";
  for (let i = 0; i < len; i++) {
    out += CODE_ALPHABET[bytes[i] % CODE_ALPHABET.length];
  }
  return out;
}

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  const auth = await requireAuth(request, env);
  if (auth instanceof Response) return auth;
  const { user, db } = auth;

  const rows = await db
    .select<{
      discord_user_id: string | null;
      discord_username: string | null;
      discord_linked_at: string | null;
    }>(
      "profiles",
      `id=eq.${encodeURIComponent(user.id)}&select=discord_user_id,discord_username,discord_linked_at&limit=1`
    )
    .catch(() => []);

  const prof = rows[0];
  return jsonResponse({
    ok: true,
    linked: Boolean(prof?.discord_user_id),
    discord_user_id: prof?.discord_user_id || null,
    discord_username: prof?.discord_username || null,
    discord_linked_at: prof?.discord_linked_at || null,
  });
};

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const code = randomLinkCode(8);
    const expiresAt = new Date(Date.now() + 10 * 60_000).toISOString();

    await db.insert("discord_link_codes", {
      code,
      user_id: user.id,
      expires_at: expiresAt,
    });

    return jsonResponse({
      ok: true,
      code,
      expires_at: expiresAt,
    });
  } catch (err) {
    return errorResponse(`สร้างรหัสเชื่อม Discord ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestDelete: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const rows = await db
      .select<{ discord_user_id: string | null }>(
        "profiles",
        `id=eq.${encodeURIComponent(user.id)}&select=discord_user_id&limit=1`
      )
      .catch(() => []);
    const oldDiscordId = rows[0]?.discord_user_id;

    await db.update("profiles", `id=eq.${encodeURIComponent(user.id)}`, {
      discord_user_id: null,
      discord_username: null,
      discord_alert_thread_id: null,
      discord_linked_at: null,
    });

    if (oldDiscordId) {
      await syncDiscordRoles(env, oldDiscordId, { isCustomer: false, isVip: false }).catch(
        () => undefined
      );
    }

    return jsonResponse({ ok: true, linked: false });
  } catch (err) {
    return errorResponse(`ยกเลิกการเชื่อม Discord ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
