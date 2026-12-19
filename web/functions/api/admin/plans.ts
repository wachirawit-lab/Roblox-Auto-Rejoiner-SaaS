import { requireAdmin } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const plans = await db.select("plans", "select=*&order=sort_order.asc,created_at.asc");
    return jsonResponse({ ok: true, plans });
  } catch (err) {
    return errorResponse(`โหลดแพ็กเกจไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      name?: string;
      description?: string;
      duration_days?: number;
      price_thb?: number;
      sort_order?: number;
      kind?: "license" | "vip_addon";
    };

    if (!body.name?.trim() || !body.duration_days || !body.price_thb) {
      return errorResponse("กรุณากรอกชื่อแพ็กเกจ, จำนวนวัน และราคาให้ครบ", 400);
    }

    const inserted = await db.insert("plans", {
      name: body.name.trim(),
      description: (body.description || "").trim(),
      duration_days: Math.max(1, Math.floor(Number(body.duration_days))),
      price_thb: Math.max(1, Math.floor(Number(body.price_thb))),
      sort_order: Math.floor(Number(body.sort_order || 10)),
      kind: body.kind === "vip_addon" ? "vip_addon" : "license",
      is_active: true,
    });
    return jsonResponse({ ok: true, plan: inserted[0] }, 201);
  } catch (err) {
    return errorResponse(`เพิ่มแพ็กเกจไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};

export const onRequestPatch: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const body = (await request.json()) as {
      id?: string;
      name?: string;
      description?: string;
      duration_days?: number;
      price_thb?: number;
      is_active?: boolean;
    };

    if (!body.id) return errorResponse("กรุณาระบุ plan id", 400);

    const patch: Record<string, unknown> = {};
    if (typeof body.name === "string" && body.name.trim()) patch.name = body.name.trim();
    if (typeof body.description === "string") patch.description = body.description.trim();
    if (typeof body.duration_days === "number" && body.duration_days > 0)
      patch.duration_days = Math.floor(body.duration_days);
    if (typeof body.price_thb === "number" && body.price_thb > 0)
      patch.price_thb = Math.floor(body.price_thb);
    if (typeof body.is_active === "boolean") patch.is_active = body.is_active;

    const updated = await db.update("plans", `id=eq.${encodeURIComponent(body.id)}`, patch);
    return jsonResponse({ ok: true, plan: updated[0] });
  } catch (err) {
    return errorResponse(`แก้ไขแพ็กเกจไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
