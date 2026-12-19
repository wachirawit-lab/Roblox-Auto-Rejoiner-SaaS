import { hmacSha256Hex } from "../_shared/crypto";
import { getSyncedLatestRelease } from "../_shared/releaseSync";
import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, getCfg, jsonResponse, normalizeRelease, type Env } from "../_shared/types";

interface LicenseRow {
  id: string;
  user_id: string | null;
  license_key: string;
  hwid: string | null;
  expires_at: string;
  status: string;
  is_trial: boolean;
  last_seen_at: string | null;
  app_version: string | null;
}

const LAST_SEEN_UPDATE_INTERVAL_MS = 6 * 60 * 60 * 1000;

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const body = (await request.json()) as {
      license_key?: string;
      hwid?: string;
      app_version?: string;
    };

    const licenseKey = (body.license_key || "").trim().toUpperCase();
    const hwid = (body.hwid || "").trim();
    const appVersion = (body.app_version || "").trim().slice(0, 32);

    if (!licenseKey || !hwid) {
      return errorResponse("กรุณาระบุ License Key และ HWID ให้ครบถ้วน", 400);
    }

    const db = new SupabaseAdmin(env);
    const rows = await db.select<LicenseRow>(
      "licenses",
      `license_key=eq.${encodeURIComponent(licenseKey)}&select=id,user_id,license_key,hwid,expires_at,status,is_trial,last_seen_at,app_version`
    );

    if (!rows.length) {
      return errorResponse("ไม่พบ License Key นี้ในระบบ", 404);
    }

    const lic = rows[0];
    if (lic.status === "suspended") {
      return errorResponse("License Key นี้ถูกระงับการใช้งาน กรุณาติดต่อแอดมิน", 403);
    }

    const now = Date.now();
    const expiresMs = new Date(lic.expires_at).getTime();
    if (Number.isNaN(expiresMs) || expiresMs <= now) {
      return errorResponse("License Key นี้หมดอายุแล้ว กรุณาเติมวันใช้งานบนหน้าเว็บไซต์", 403, {
        expired: true,
        expires_at: lic.expires_at,
      });
    }

    // Bind HWID on first activation; enforce single-machine lock afterward
    let boundHwid = lic.hwid;
    if (!boundHwid) {
      boundHwid = hwid;
    } else if (boundHwid !== hwid) {
      return errorResponse(
        "License Key นี้ถูกผูกไว้กับเครื่องอื่นแล้ว — หากต้องการย้ายเครื่อง กรุณากด 'รีเซ็ตเครื่อง (HWID)' บนหน้าเว็บ",
        403,
        { hwid_mismatch: true }
      );
    }

    // Strict Anti-Trial-Abuse Lock: 1 Physical PC (HWID) can ONLY EVER use 1 Free Trial
    if (lic.is_trial) {
      const usedTrial = await db.select<{ hwid: string; license_key: string }>(
        "used_trial_hwids",
        `hwid=eq.${encodeURIComponent(boundHwid)}&select=hwid,license_key&limit=1`
      );
      if (usedTrial.length && usedTrial[0].license_key !== lic.license_key) {
        return errorResponse(
          "เครื่องนี้ (HWID) เคยใช้สิทธิ์ทดลองใช้งานฟรี 7 วันไปแล้ว — ไม่สามารถสมัครไอดีใหม่เพื่อทดลองฟรีซ้ำบนเครื่องเดิมได้ กรุณาเติมแพ็กเกจบนหน้าเว็บ",
          403,
          { trial_already_used: true }
        );
      }
      if (!usedTrial.length) {
        await db.insert("used_trial_hwids", {
          hwid: boundHwid,
          user_id: lic.user_id,
          license_key: lic.license_key,
        });
      }
    }

    const nextVersion = appVersion || null;
    const lastSeenMs = lic.last_seen_at ? new Date(lic.last_seen_at).getTime() : 0;
    const shouldUpdateLicense =
      !lic.hwid ||
      lic.app_version !== nextVersion ||
      Number.isNaN(lastSeenMs) ||
      now - lastSeenMs >= LAST_SEEN_UPDATE_INTERVAL_MS;

    if (shouldUpdateLicense) {
      await db.update("licenses", `id=eq.${encodeURIComponent(lic.id)}`, {
        hwid: boundHwid,
        last_seen_at: new Date().toISOString(),
        app_version: nextVersion,
      });
    }

    const latestRelease = await getSyncedLatestRelease(db, env, request.url);

    const serverTime = Math.floor(now / 1000);
    const sigPayload = `${lic.license_key}|${boundHwid}|${lic.expires_at}|${serverTime}`;
    const hmacSecret = getCfg(env).hmacSecret;
    const signature = hmacSecret ? await hmacSha256Hex(hmacSecret, sigPayload) : "";

    const origin = new URL(request.url).origin;
    return jsonResponse({
      ok: true,
      license_key: lic.license_key,
      expires_at: lic.expires_at,
      days_left: Math.max(0, Math.ceil((expiresMs - now) / (1000 * 60 * 60 * 24))),
      server_time: serverTime,
      signature,
      latest_release: normalizeRelease(latestRelease, origin),
    });
  } catch (err) {
    return errorResponse(`เกิดข้อผิดพลาดในการตรวจสอบ License: ${(err as Error).message}`, 500);
  }
};
