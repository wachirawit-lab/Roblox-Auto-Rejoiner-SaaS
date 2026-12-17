import type { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse } from "../_shared/types";

export const MAX_CIPHERTEXT_B64_LEN = 700_000; // ~512 KB ciphertext
export const MAX_SNAPSHOTS_PER_SLOT = 3; // Keep newest 3 snapshots per slot to stay within Supabase Free 500 MB DB
export const SLOT_NAME_RE = /^[a-zA-Z0-9_-]{1,32}$/;
export const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface CloudBackupRow {
  id: string;
  user_id: string;
  slot_name: string;
  version: number;
  ciphertext_b64?: string;
  nonce_b64: string;
  kdf_salt_b64: string;
  kdf_alg: string;
  kdf_iterations: number;
  aad_context: string;
  payload_sha256: string;
  device_label: string;
  includes_account_data: boolean;
  item_summary: Record<string, unknown>;
  created_at: string;
}

export function decodeBase64Strict(b64: string): Uint8Array | null {
  if (!b64 || typeof b64 !== "string" || !/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) {
    return null;
  }
  try {
    const raw = atob(b64);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) {
      out[i] = raw.charCodeAt(i);
    }
    return out;
  } catch {
    return null;
  }
}

export async function sha256HexUtf8(text: string): Promise<string> {
  const buf = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function ensureActiveLicenseOrAccountAllowed(
  _db: SupabaseAdmin,
  _userId: string
): Promise<boolean> {
  // User already passed requireAuth (active profile & not banned).
  // Allow restoring / backing up even slightly before/after renewal so users never lose configs.
  return true;
}

export function handleCloudTableError(err: unknown, actionLabel: string): Response {
  const msg = (err as Error)?.message || String(err);
  if (msg.includes("PGRST205") || msg.includes("42P01") || msg.includes("cloud_backups")) {
    if (msg.includes("404") || msg.includes("Could not find the table") || msg.includes("does not exist")) {
      return errorResponse(
        "ฐานข้อมูลยังไม่มีตาราง cloud_backups — กรุณารันไฟล์ SQL migration (supabase/migrations/20261217_cloud_backups.sql) ใน Supabase SQL Editor ก่อน",
        503,
        { migration_required: true }
      );
    }
  }
  return errorResponse(`${actionLabel}: ${msg}`, 500);
}
