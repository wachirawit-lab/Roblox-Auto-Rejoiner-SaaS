import { requireAuth } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";
import {
  type CloudBackupRow,
  decodeBase64Strict,
  handleCloudTableError,
  MAX_CIPHERTEXT_B64_LEN,
  MAX_SNAPSHOTS_PER_SLOT,
  sha256HexUtf8,
  SLOT_NAME_RE,
} from "./_helper";

interface PushBody {
  slot_name?: string;
  ciphertext_b64?: string;
  nonce_b64?: string;
  kdf_salt_b64?: string;
  kdf_alg?: string;
  kdf_iterations?: number;
  aad_context?: string;
  payload_sha256?: string;
  device_label?: string;
  includes_account_data?: boolean;
  item_summary?: Record<string, unknown>;
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const body = (await request.json().catch(() => ({}))) as PushBody;
    const slotName = (body.slot_name || "default").trim();
    if (!SLOT_NAME_RE.test(slotName)) {
      return errorResponse("ชื่อ Slot ต้องเป็นตัวอักษรภาษาอังกฤษ/ตัวเลข 1-32 ตัว", 400);
    }

    const ciphertextB64 = (body.ciphertext_b64 || "").trim();
    const nonceB64 = (body.nonce_b64 || "").trim();
    const kdfSaltB64 = (body.kdf_salt_b64 || "").trim();
    const kdfAlg = (body.kdf_alg || "PBKDF2-HMAC-SHA256").trim();
    const kdfIterations = Number(body.kdf_iterations || 0);
    const aadContext = (body.aad_context || "").trim();
    const payloadSha256 = (body.payload_sha256 || "").trim().toLowerCase();

    if (!ciphertextB64 || ciphertextB64.length > MAX_CIPHERTEXT_B64_LEN) {
      return errorResponse("ขนาดข้อมูล Cloud Backup ว่างเปล่าหรือเกินกำหนด (สูงสุด 512 KB)", 400);
    }

    const ctBytes = decodeBase64Strict(ciphertextB64);
    const nonceBytes = decodeBase64Strict(nonceB64);
    const saltBytes = decodeBase64Strict(kdfSaltB64);

    if (!ctBytes || ctBytes.length < 32) {
      return errorResponse("รูปแบบ Ciphertext ไม่ถูกต้อง", 400);
    }
    if (!nonceBytes || nonceBytes.length !== 12) {
      return errorResponse("AES-GCM Nonce ต้องมีขนาด 12 bytes เท่านั้น", 400);
    }
    if (!saltBytes || saltBytes.length < 16 || saltBytes.length > 64) {
      return errorResponse("KDF Salt ต้องมีขนาด 16-64 bytes", 400);
    }
    if (kdfAlg !== "PBKDF2-HMAC-SHA256" || !Number.isInteger(kdfIterations) || kdfIterations < 310_000) {
      return errorResponse("มาตรฐานการเข้ารหัสต่ำกว่าเกณฑ์ความปลอดภัย (PBKDF2 >= 310,000 รอบ)", 400);
    }

    // Enforce server-side binding so ciphertext AAD always matches authenticated user.id & slot
    const expectedAad = `rbx-autojoin-e2ee:v2:${user.id}:${slotName}`;
    if (aadContext !== expectedAad) {
      return errorResponse("AAD Binding ไม่ตรงกับบัญชีผู้ใช้งานที่เข้าสู่ระบบ", 403);
    }

    const expectedHash = await sha256HexUtf8(
      `${aadContext}|${kdfSaltB64}|${nonceB64}|${ciphertextB64}`
    );
    if (payloadSha256 !== expectedHash) {
      return errorResponse("Checksum (SHA-256) ไม่ตรงกับข้อมูลที่ส่งมา", 400);
    }

    // Rate-limit: reject excessive pushes (> 10 within last 60s)
    const oneMinAgo = new Date(Date.now() - 60_000).toISOString();
    const recentRows = await db.select<{ id: string }>(
      "cloud_backups",
      `user_id=eq.${encodeURIComponent(user.id)}&created_at=gte.${encodeURIComponent(oneMinAgo)}&select=id&limit=12`
    );
    if (recentRows.length >= 10) {
      return errorResponse("ซิงค์ขึ้น Cloud ถี่เกินไป กรุณารอสักครู่แล้วลองใหม่", 429);
    }

    // Sanitize non-sensitive metadata summary strictly (never store usernames/tokens/IDs)
    const rawSummary = body.item_summary && typeof body.item_summary === "object" ? body.item_summary : {};
    const safeSummary = {
      account_count: Math.max(0, Math.min(1000, Number(rawSummary.account_count || 0) || 0)),
      saved_games_count: Math.max(0, Math.min(500, Number(rawSummary.saved_games_count || 0) || 0)),
      has_ram_settings: Boolean(rawSummary.has_ram_settings),
      has_account_data: Boolean(body.includes_account_data),
      encrypted_bytes: ctBytes.length,
    };

    const deviceLabel = (body.device_label || "Windows PC")
      .replace(/[^\w\-. ()\u0E00-\u0E7F]/g, "")
      .trim()
      .slice(0, 48);

    const existing = await db.select<{ id: string; version: number }>(
      "cloud_backups",
      `user_id=eq.${encodeURIComponent(user.id)}&slot_name=eq.${encodeURIComponent(slotName)}&select=id,version&order=version.desc&limit=20`
    );

    const nextVersion = existing.length ? Number(existing[0].version || 0) + 1 : 1;

    const inserted = await db.insert<CloudBackupRow>("cloud_backups", {
      user_id: user.id,
      slot_name: slotName,
      version: nextVersion,
      ciphertext_b64: ciphertextB64,
      nonce_b64: nonceB64,
      kdf_salt_b64: kdfSaltB64,
      kdf_alg: kdfAlg,
      kdf_iterations: kdfIterations,
      aad_context: expectedAad,
      payload_sha256: expectedHash,
      device_label: deviceLabel || "Windows PC",
      includes_account_data: Boolean(body.includes_account_data),
      item_summary: safeSummary,
    });

    // Keep at most MAX_SNAPSHOTS_PER_SLOT newest snapshots
    if (existing.length >= MAX_SNAPSHOTS_PER_SLOT) {
      const toDelete = existing.slice(MAX_SNAPSHOTS_PER_SLOT - 1);
      for (const oldRow of toDelete) {
        await db.remove(
          "cloud_backups",
          `id=eq.${encodeURIComponent(oldRow.id)}&user_id=eq.${encodeURIComponent(user.id)}`
        );
      }
    }

    const saved = inserted[0];
    return jsonResponse({
      ok: true,
      backup: {
        id: saved.id,
        slot_name: saved.slot_name,
        version: saved.version,
        device_label: saved.device_label,
        includes_account_data: saved.includes_account_data,
        item_summary: saved.item_summary,
        created_at: saved.created_at,
      },
      message: `บันทึกข้อมูลเข้ารหัส E2EE ขึ้น Cloud (เวอร์ชัน v${saved.version}) เรียบร้อยแล้ว`,
    });
  } catch (err) {
    return handleCloudTableError(err, "บันทึก Cloud Backup ไม่สำเร็จ");
  }
};
