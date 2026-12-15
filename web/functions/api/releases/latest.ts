import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ env }) => {
  try {
    const db = new SupabaseAdmin(env);
    const releases = await db.select(
      "app_releases",
      "select=version,download_url,sha256,changelog,is_mandatory,published_at&order=published_at.desc&limit=1"
    );
    return jsonResponse({ ok: true, release: releases[0] || null });
  } catch (err) {
    return errorResponse(`โหลดข้อมูลเวอร์ชันล่าสุดไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
