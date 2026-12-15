import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

interface CheckBody {
  email?: string;
  username?: string;
}

function escapePostgrestLike(value: string): string {
  return value.replace(/[\\%_]/g, "\\$&");
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const body = (await request.json().catch(() => null)) as CheckBody | null;
    const email = (body?.email || "").trim().toLowerCase();
    const username = (body?.username || "").trim();

    if (!email && !username) {
      return errorResponse("กรุณาระบุชื่อผู้ใช้หรืออีเมลที่ต้องการตรวจสอบ", 400);
    }

    const db = new SupabaseAdmin(env);

    const [emailRows, usernameRows] = await Promise.all([
      email
        ? db.select<{ email: string }>(
            "profiles",
            `email=ilike.${encodeURIComponent(escapePostgrestLike(email))}&select=email&limit=10`
          )
        : Promise.resolve([]),
      username
        ? db.select<{ display_name: string }>(
            "profiles",
            `display_name=ilike.${encodeURIComponent(escapePostgrestLike(username))}&select=display_name&limit=10`
          )
        : Promise.resolve([]),
    ]);

    const emailTaken = email
      ? emailRows.some((r) => (r.email || "").trim().toLowerCase() === email)
      : false;
    const usernameTaken = username
      ? usernameRows.some((r) => (r.display_name || "").trim().toLowerCase() === username.toLowerCase())
      : false;

    let message = "";
    if (emailTaken && usernameTaken) {
      message = "ชื่อผู้ใช้และอีเมลนี้ถูกใช้งานแล้ว กรุณาเปลี่ยนชื่อผู้ใช้และอีเมลใหม่";
    } else if (usernameTaken) {
      message = `ชื่อผู้ใช้ "${username}" มีผู้ใช้งานแล้ว กรุณาใช้ชื่ออื่น`;
    } else if (emailTaken) {
      message = `อีเมล "${email}" ถูกสมัครใช้งานแล้ว กรุณาเข้าสู่ระบบหรือใช้อีเมลอื่น`;
    }

    return jsonResponse({
      ok: true,
      available: !emailTaken && !usernameTaken,
      email_taken: emailTaken,
      username_taken: usernameTaken,
      message,
    });
  } catch (err) {
    return errorResponse(`ตรวจสอบข้อมูลไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
