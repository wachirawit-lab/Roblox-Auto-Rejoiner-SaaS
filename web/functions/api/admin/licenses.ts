import { requireAdmin } from "../_shared/auth";
import { generateLicenseKey } from "../_shared/crypto";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const rows = await db.select(
      "licenses",
      "select=id,user_id,license_key,hwid,expires_at,status,hwid_reset_count,last_seen_at,app_version,note,created_at,profiles(email,display_name)&order=created_at.desc&limit=200"
    );
    return jsonResponse({ ok: true, licenses: rows });
  } catch (err) {
    return errorResponse(`โหลดรายการ License ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      email?: string;
      duration_days?: number;
      note?: string;
    };

    const days = Math.max(1, Math.min(3650, Number(body.duration_days || 30)));
    const note = (body.note || "").trim().slice(0, 200);
    let userId: string | null = null;

    if (body.email && body.email.trim()) {
      const users = await db.select<{ id: string }>(
        "profiles",
        `email=eq.${encodeURIComponent(body.email.trim().toLowerCase())}&select=id`
      );
      if (!users.length) {
        return errorResponse(`ไม่พบสมาชิกอีเมล ${body.email.trim()} ในระบบ`, 404);
      }
      userId = users[0].id;
    }

    const expiresAt = new Date(Date.now() + days * 24 * 60 * 60 * 1000).toISOString();
    const inserted = await db.insert("licenses", {
      user_id: userId,
      license_key: generateLicenseKey("RAMX"),
      expires_at: expiresAt,
      status: "active",
      note,
    });

    return jsonResponse({ ok: true, license: inserted[0] }, 201);
  } catch (err) {
    return errorResponse(`สร้าง License Key ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPatch: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      id?: string;
      action?: "extend" | "reset_hwid" | "suspend" | "activate";
      add_days?: number;
    };

    if (!body.id || !body.action) {
      return errorResponse("กรุณาระบุ id และ action", 400);
    }

    const existing = await db.select<{ id: string; expires_at: string; hwid_reset_count: number }>(
      "licenses",
      `id=eq.${encodeURIComponent(body.id)}&select=id,expires_at,hwid_reset_count`
    );
    if (!existing.length) {
      return errorResponse("ไม่พบ License นี้", 404);
    }

    const lic = existing[0];
    let patch: Record<string, unknown> = {};

    if (body.action === "extend") {
      const days = Number(body.add_days || 0);
      if (!days) return errorResponse("กรุณาระบุจำนวนวัน (add_days)", 400);
      const base = Math.max(Date.now(), new Date(lic.expires_at).getTime());
      patch = {
        expires_at: new Date(base + days * 24 * 60 * 60 * 1000).toISOString(),
        status: "active",
      };
    } else if (body.action === "reset_hwid") {
      patch = {
        hwid: null,
        hwid_reset_count: (lic.hwid_reset_count || 0) + 1,
        last_hwid_reset_at: new Date().toISOString(),
      };
    } else if (body.action === "suspend") {
      patch = { status: "suspended" };
    } else if (body.action === "activate") {
      patch = { status: "active" };
    } else {
      return errorResponse("ไม่รองรับ action นี้", 400);
    }

    const updated = await db.update("licenses", `id=eq.${encodeURIComponent(lic.id)}`, patch);
    return jsonResponse({ ok: true, license: updated[0] });
  } catch (err) {
    return errorResponse(`อัปเดต License ไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
