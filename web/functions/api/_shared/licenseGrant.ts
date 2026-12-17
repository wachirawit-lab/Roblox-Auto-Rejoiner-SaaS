import { generateLicenseKey } from "./crypto";
import type { SupabaseAdmin } from "./supabaseAdmin";

export interface GrantedLicenseRow {
  id: string;
  license_key: string;
  expires_at: string;
  status: string;
}

/**
 * Extend a specific existing license (when targetLicenseId is provided and owned by userId)
 * or issue a brand-new License Key when creating a new license order.
 */
export async function grantOrExtendLicense(
  db: SupabaseAdmin,
  userId: string,
  durationDays: number,
  targetLicenseId?: string | null
): Promise<{ license: GrantedLicenseRow; action: "new" | "renew" }> {
  const addMs = durationDays * 24 * 60 * 60 * 1000;
  const targetId = (targetLicenseId || "").trim();

  if (targetId) {
    const targetRows = await db.select<GrantedLicenseRow>(
      "licenses",
      `id=eq.${encodeURIComponent(targetId)}&user_id=eq.${encodeURIComponent(userId)}&select=id,license_key,expires_at,status&limit=1`
    );
    if (targetRows.length) {
      const lic = targetRows[0];
      const baseTime = Math.max(Date.now(), new Date(lic.expires_at).getTime());
      const newExpiry = new Date(baseTime + addMs).toISOString();
      const updated = await db.update<GrantedLicenseRow>(
        "licenses",
        `id=eq.${encodeURIComponent(lic.id)}`,
        {
          expires_at: newExpiry,
          status: "active",
          is_trial: false,
        }
      );
      return { license: updated[0], action: "renew" };
    }
  }

  const newExpiry = new Date(Date.now() + addMs).toISOString();
  const created = await db.insert<GrantedLicenseRow>("licenses", {
    user_id: userId,
    license_key: generateLicenseKey("RAMX"),
    expires_at: newExpiry,
    status: "active",
    is_trial: false,
  });
  return { license: created[0], action: "new" };
}
