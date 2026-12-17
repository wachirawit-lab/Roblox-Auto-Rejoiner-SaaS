import { requireAuth } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";
import { handleCloudTableError, UUID_RE } from "./_helper";

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const body = (await request.json().catch(() => ({}))) as { id?: string };
    const id = (body.id || "").trim();
    if (!id || !UUID_RE.test(id)) {
      return errorResponse("กรุณาระบุ Backup ID ให้ถูกต้อง", 400);
    }

    await db.remove(
      "cloud_backups",
      `id=eq.${encodeURIComponent(id)}&user_id=eq.${encodeURIComponent(user.id)}`
    );

    return jsonResponse({
      ok: true,
      message: "ลบข้อมูล Cloud Backup รายการนี้เรียบร้อยแล้ว",
    });
  } catch (err) {
    return handleCloudTableError(err, "ลบ Cloud Backup ไม่สำเร็จ");
  }
};
