import { isFixedAdminEmail } from "../_shared/auth";
import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface RegisterBody {
  username?: string;
  email?: string;
  password?: string;
}

function escapePostgrestLike(value: string): string {
  return value.replace(/[\\%_]/g, "\\$&");
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const body = (await request.json().catch(() => null)) as RegisterBody | null;
    const username = (body?.username || "").trim();
    const email = (body?.email || "").trim().toLowerCase();
    const password = String(body?.password || "");

    if (username.length < 2 || username.length > 32) {
      return errorResponse("ชื่อผู้ใช้ (Username) ต้องมีความยาว 2–32 ตัวอักษร", 400);
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      return errorResponse("รูปแบบอีเมลไม่ถูกต้อง", 400);
    }
    if (password.length < 6) {
      return errorResponse("รหัสผ่านต้องมีอย่างน้อย 6 ตัวอักษร", 400);
    }

    const db = new SupabaseAdmin(env);

    // 1. Strict duplicate check (case-insensitive) for BOTH username and email
    const [emailRows, usernameRows] = await Promise.all([
      db.select<{ email: string }>(
        "profiles",
        `email=ilike.${encodeURIComponent(escapePostgrestLike(email))}&select=email&limit=10`
      ),
      db.select<{ display_name: string }>(
        "profiles",
        `display_name=ilike.${encodeURIComponent(escapePostgrestLike(username))}&select=display_name&limit=10`
      ),
    ]);

    const emailTaken = emailRows.some((r) => (r.email || "").trim().toLowerCase() === email);
    const usernameTaken = usernameRows.some(
      (r) => (r.display_name || "").trim().toLowerCase() === username.toLowerCase()
    );

    if (emailTaken && usernameTaken) {
      return errorResponse("ชื่อผู้ใช้และอีเมลนี้ถูกใช้งานแล้ว กรุณาเปลี่ยนชื่อผู้ใช้และอีเมลใหม่", 409);
    }
    if (usernameTaken) {
      return errorResponse(`ชื่อผู้ใช้ "${username}" มีผู้ใช้งานแล้ว กรุณาใช้ชื่ออื่น`, 409);
    }
    if (emailTaken) {
      return errorResponse(`อีเมล "${email}" ถูกสมัครใช้งานแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น`, 409);
    }

    // 2. Create user via Supabase Admin Auth API with email_confirm: true (no email verification needed!)
    let created: { id: string; email: string };
    try {
      created = await db.createConfirmedUser(email, password, username);
    } catch (err) {
      const msg = (err as Error).message || "";
      const lower = msg.toLowerCase();
      if (lower.includes("already") || lower.includes("registered") || lower.includes("exists")) {
        return errorResponse(`อีเมล "${email}" ถูกสมัครใช้งานแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น`, 409);
      }
      if (lower.includes("database error saving new user")) {
        return errorResponse("ชื่อผู้ใช้หรืออีเมลนี้ถูกใช้งานแล้ว กรุณาใช้ชื่อหรืออีเมลอื่น", 409);
      }
      return errorResponse(`สมัครสมาชิกไม่สำเร็จ: ${msg}`, 400);
    }

    // 3. Ensure profile exists and role is synced cleanly
    const expectedRole = isFixedAdminEmail(email) ? "admin" : "user";
    const existing = await db.select<{ id: string }>(
      "profiles",
      `id=eq.${encodeURIComponent(created.id)}&select=id&limit=1`
    );
    if (!existing.length) {
      await db.insert("profiles", {
        id: created.id,
        email,
        display_name: username,
        role: expectedRole,
      });
    } else {
      await db.update("profiles", `id=eq.${encodeURIComponent(created.id)}`, {
        display_name: username,
        role: expectedRole,
      });
    }

    return jsonResponse({
      ok: true,
      user: { id: created.id, email, display_name: username, role: expectedRole },
    });
  } catch (err) {
    return errorResponse(`เกิดข้อผิดพลาดระหว่างสมัครสมาชิก: ${(err as Error).message}`, 500);
  }
};
