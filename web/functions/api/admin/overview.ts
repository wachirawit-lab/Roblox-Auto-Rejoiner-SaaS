import { requireAdmin } from "../_shared/auth";
import { errorResponse, jsonResponse, type Env } from "../_shared/types";

export const onRequestGet: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAdmin(request, env);
    if (auth instanceof Response) return auth;
    const { db } = auth;

    const [profiles, licenses, payments] = await Promise.all([
      db.select<{ id: string }>("profiles", "select=id"),
      db.select<{ id: string; status: string; expires_at: string; last_seen_at: string | null }>(
        "licenses",
        "select=id,status,expires_at,last_seen_at"
      ),
      db.select<{ id: string; amount_thb: number; status: string; verified_at: string | null }>(
        "payments",
        "select=id,amount_thb,status,verified_at"
      ),
    ]);

    const now = Date.now();
    const oneHourAgo = now - 60 * 60 * 1000;
    const startOfMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1).getTime();

    const activeLicenses = licenses.filter(
      (l) => l.status === "active" && new Date(l.expires_at).getTime() > now
    ).length;
    const onlineLastHour = licenses.filter(
      (l) => l.last_seen_at && new Date(l.last_seen_at).getTime() >= oneHourAgo
    ).length;

    const paidPayments = payments.filter((p) => p.status === "paid");
    const totalRevenue = paidPayments.reduce((sum, p) => sum + Number(p.amount_thb || 0), 0);
    const monthRevenue = paidPayments
      .filter((p) => p.verified_at && new Date(p.verified_at).getTime() >= startOfMonth)
      .reduce((sum, p) => sum + Number(p.amount_thb || 0), 0);

    return jsonResponse({
      ok: true,
      stats: {
        total_users: profiles.length,
        total_licenses: licenses.length,
        active_licenses: activeLicenses,
        online_last_hour: onlineLastHour,
        total_paid_orders: paidPayments.length,
        total_revenue_thb: totalRevenue,
        month_revenue_thb: monthRevenue,
      },
    });
  } catch (err) {
    return errorResponse(`โหลดสถิติหลังบ้านไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
