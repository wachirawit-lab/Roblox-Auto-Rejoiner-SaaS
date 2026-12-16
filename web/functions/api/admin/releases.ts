import { requireAdmin } from "../_shared/auth";
import { syncBundledReleaseToSupabase } from "../_shared/releaseSync";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    await syncBundledReleaseToSupabase(db, env, request.url);
    const releases = await db.select("app_releases", "select=*&order=published_at.desc&limit=30");
    return jsonResponse({ ok: true, releases });
  } catch (err) {
    return errorResponse(`โหลดรายการเวอร์ชันไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      version?: string;
      download_url?: string;
      sha256?: string;
      changelog?: string;
      is_mandatory?: boolean;
    };

    if (!body.version?.trim() || !body.download_url?.trim()) {
      return errorResponse("กรุณากรอกเลขเวอร์ชันและลิงก์ดาวน์โหลดจาก GitHub Releases", 400);
    }

    const inserted = await db.insert("app_releases", {
      version: body.version.trim().replace(/^v/i, ""),
      download_url: body.download_url.trim(),
      sha256: (body.sha256 || "").trim().toLowerCase(),
      changelog: (body.changelog || "").trim(),
      is_mandatory: Boolean(body.is_mandatory),
    });

    return jsonResponse({ ok: true, release: inserted[0] }, 201);
  } catch (err) {
    return errorResponse(`เผยแพร่เวอร์ชันใหม่ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
