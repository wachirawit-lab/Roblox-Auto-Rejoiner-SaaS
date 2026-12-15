import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, normalizeRelease, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const db = new SupabaseAdmin(env);
    const releases = await db.select<{ version?: string; download_url?: string }>(
      "app_releases",
      "select=version,download_url,sha256,changelog,is_mandatory,published_at&order=published_at.desc&limit=1"
    );
    const origin = new URL(request.url).origin;
    return jsonResponse({ ok: true, release: normalizeRelease(releases[0], origin) });
  } catch (err) {
    return errorResponse(`โหลดข้อมูลเวอร์ชันล่าสุดไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
