import { requireAuth } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";
import {
  type CloudBackupRow,
  handleCloudTableError,
  SLOT_NAME_RE,
  UUID_RE,
} from "./_helper";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const url = new URL(request.url);
    const id = (url.searchParams.get("id") || "").trim();
    const slot = (url.searchParams.get("slot") || "default").trim();
    const includePayload = url.searchParams.get("include_payload") === "1";

    if (!SLOT_NAME_RE.test(slot)) {
      return errorResponse("ชื่อ Slot ไม่ถูกต้อง", 400);
    }

    if (includePayload) {
      if (!id || !UUID_RE.test(id)) {
        return errorResponse("กรุณาระบุ Backup ID ให้ถูกต้อง", 400);
      }
      const rows = await db.select<CloudBackupRow>(
        "cloud_backups",
        `id=eq.${encodeURIComponent(id)}&user_id=eq.${encodeURIComponent(user.id)}&select=id,slot_name,version,ciphertext_b64,nonce_b64,kdf_salt_b64,kdf_alg,kdf_iterations,aad_context,payload_sha256,device_label,includes_account_data,item_summary,created_at&limit=1`
      );
      if (!rows.length) {
        return errorResponse("ไม่พบไฟล์สำรอง Cloud ของบัญชีนี้", 404);
      }
      return jsonResponse({ ok: true, backup: rows[0] });
    }

    const list = await db.select<CloudBackupRow>(
      "cloud_backups",
      `user_id=eq.${encodeURIComponent(user.id)}&slot_name=eq.${encodeURIComponent(slot)}&select=id,slot_name,version,kdf_alg,kdf_iterations,payload_sha256,device_label,includes_account_data,item_summary,created_at&order=version.desc&limit=10`
    );

    return jsonResponse({
      ok: true,
      slot_name: slot,
      backups: list,
    });
  } catch (err) {
    return handleCloudTableError(err, "โหลดรายการ Cloud Backup ไม่สำเร็จ");
  }
};
