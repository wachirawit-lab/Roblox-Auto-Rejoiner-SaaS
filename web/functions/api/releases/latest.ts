import { getSyncedLatestRelease } from "../_shared/releaseSync";
import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, normalizeRelease, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const db = new SupabaseAdmin(env);
    const latest = await getSyncedLatestRelease(db, env, request.url);
    const origin = new URL(request.url).origin;
    return jsonResponse({ ok: true, release: normalizeRelease(latest, origin) });
  } catch (err) {
    return errorResponse(`โหลดข้อมูลเวอร์ชันล่าสุดไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
