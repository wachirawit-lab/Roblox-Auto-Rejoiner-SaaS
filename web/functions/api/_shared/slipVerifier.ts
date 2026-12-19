import { postOrderLogToDiscord, syncDiscordRoles } from "./discord";
import { grantOrExtendLicense } from "./licenseGrant";
import type { SupabaseAdmin } from "./supabaseAdmin";
import { getCfg, type Env } from "./types";

interface PaymentWithPlan {
  id: string;
  user_id: string;
  plan_id: string;
  license_id: string | null;
  amount_thb: number;
  status: string;
  plans: {
    name: string;
    duration_days: number;
    price_thb: number;
    kind?: string;
  };
}

interface SlipOkResponse {
  success?: boolean;
  code?: number;
  message?: string;
  data?: {
    success?: boolean;
    transRef?: string;
    amount?: number;
    sender?: { displayName?: string; name?: string };
    receiver?: {
      displayName?: string;
      name?: string;
      account?: { value?: string };
      proxy?: { value?: string };
    };
  };
}

export interface SlipVerifyResult {
  ok: boolean;
  status: number;
  error?: string;
  action_type?: "vip_addon" | "new" | "renew";
  is_vip?: boolean;
  message?: string;
  vip_expires_at?: string;
  expires_at?: string;
  license_key?: string;
  trans_ref?: string;
  amount_thb?: number;
  plan_name?: string;
}

function receiverMatches(slipData: NonNullable<SlipOkResponse["data"]>, matchConfig: string): boolean {
  const tokens = matchConfig
    .split(",")
    .map((s) => s.replace(/\D/g, ""))
    .filter((s) => s.length >= 4);
  if (!tokens.length) return true;

  const rawValues = [
    slipData.receiver?.account?.value || "",
    slipData.receiver?.proxy?.value || "",
  ]
    .map((v) => v.replace(/\D/g, ""))
    .filter(Boolean);

  return rawValues.some((digits) => tokens.some((needle) => digits.includes(needle)));
}

export async function verifyAndSettlePaymentSlip(opts: {
  env: Env;
  db: SupabaseAdmin;
  userId: string;
  paymentId: string;
  slipBlob: Blob & { name?: string };
  slipFileName?: string;
}): Promise<SlipVerifyResult> {
  const { env, db, userId, paymentId, slipBlob } = opts;
  const cfg = getCfg(env);
  if (!cfg.slipokBranch || !cfg.slipokKey) {
    return {
      ok: false,
      status: 500,
      error: "ระบบยังไม่ได้ตั้งค่า SLIPOK_BRANCH หรือ SLIPOK_KEY บน Cloudflare",
    };
  }
  if (slipBlob.size > 8 * 1024 * 1024) {
    return { ok: false, status: 400, error: "ขนาดไฟล์สลิปต้องไม่เกิน 8 MB" };
  }

  let payments: PaymentWithPlan[] = [];
  try {
    payments = await db.select<PaymentWithPlan>(
      "payments",
      `id=eq.${encodeURIComponent(paymentId)}&user_id=eq.${encodeURIComponent(userId)}&select=id,user_id,plan_id,license_id,amount_thb,status,plans(name,duration_days,price_thb,kind)`
    );
  } catch {
    payments = await db.select<PaymentWithPlan>(
      "payments",
      `id=eq.${encodeURIComponent(paymentId)}&user_id=eq.${encodeURIComponent(userId)}&select=id,user_id,plan_id,license_id,amount_thb,status,plans(name,duration_days,price_thb)`
    );
  }
  if (!payments.length) {
    return { ok: false, status: 404, error: "ไม่พบรายการชำระเงินนี้" };
  }

  const payment = payments[0];
  if (payment.status === "paid") {
    return { ok: false, status: 400, error: "รายการนี้ชำระเงินสำเร็จไปแล้ว" };
  }

  const slipForm = new FormData();
  slipForm.append("files", slipBlob, opts.slipFileName || slipBlob.name || "slip.jpg");
  slipForm.append("log", "true");
  slipForm.append("amount", String(payment.amount_thb));

  const slipRes = await fetch(
    `https://api.slipok.com/api/line/apikey/${encodeURIComponent(cfg.slipokBranch)}`,
    {
      method: "POST",
      headers: { "x-authorization": cfg.slipokKey },
      body: slipForm,
    }
  );

  const slipJson = (await slipRes.json()) as SlipOkResponse;
  if (!slipRes.ok || !slipJson.success || !slipJson.data) {
    const reason = slipJson.message || `SlipOK ตรวจสอบสลิปไม่ผ่าน (HTTP ${slipRes.status})`;
    await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
      reject_reason: reason,
      raw_verify_response: slipJson,
    });
    return { ok: false, status: 400, error: reason };
  }

  const sData = slipJson.data;
  const transRef = (sData.transRef || "").trim();
  const paidAmount = Number(sData.amount || 0);
  const senderName = sData.sender?.displayName || sData.sender?.name || "";

  if (!transRef) {
    return { ok: false, status: 400, error: "ไม่พบรหัสอ้างอิงธุรกรรม (transRef) ในสลิป" };
  }
  if (paidAmount < payment.amount_thb) {
    const reason = `ยอดโอนในสลิป (${paidAmount} บาท) น้อยกว่ายอดที่ต้องชำระ (${payment.amount_thb} บาท)`;
    await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
      status: "rejected",
      reject_reason: reason,
      raw_verify_response: slipJson,
    });
    return { ok: false, status: 400, error: reason };
  }

  const matchDigits = cfg.promptpayMatch || cfg.promptpayId.slice(-4);
  if (matchDigits && !receiverMatches(sData, matchDigits)) {
    const reason = "บัญชีผู้รับเงินในสลิปไม่ตรงกับบัญชีของร้าน";
    await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
      status: "rejected",
      reject_reason: reason,
      raw_verify_response: slipJson,
    });
    return { ok: false, status: 400, error: reason };
  }

  const existingSlip = await db.select<{ id: string }>(
    "payments",
    `slip_trans_ref=eq.${encodeURIComponent(transRef)}&select=id`
  );
  if (existingSlip.length) {
    return { ok: false, status: 409, error: "สลิปนี้ถูกใช้งานไปแล้ว ไม่สามารถใช้ซ้ำได้" };
  }

  let claimedRows: { id: string }[] = [];
  try {
    claimedRows = await db.update<{ id: string }>(
      "payments",
      `id=eq.${encodeURIComponent(payment.id)}&status=neq.paid`,
      {
        status: "paid",
        slip_trans_ref: transRef,
        slip_sender_name: senderName,
        reject_reason: "",
        raw_verify_response: slipJson,
        verified_at: new Date().toISOString(),
      }
    );
  } catch (claimErr) {
    const em = String((claimErr as Error).message || "");
    if (em.includes("23505") || em.toLowerCase().includes("duplicate") || em.toLowerCase().includes("unique")) {
      return { ok: false, status: 409, error: "สลิปนี้ถูกใช้งานไปแล้ว ไม่สามารถใช้ซ้ำได้" };
    }
    throw claimErr;
  }
  if (!claimedRows.length) {
    return { ok: false, status: 409, error: "รายการนี้ชำระเงินสำเร็จไปแล้ว" };
  }

  // Fetch profile once for Discord role sync + public order log (display_name only)
  const profRows = await db
    .select<{ display_name?: string | null; discord_user_id?: string | null; vip_expires_at?: string | null }>(
      "profiles",
      `id=eq.${encodeURIComponent(userId)}&select=display_name,discord_user_id,vip_expires_at&limit=1`
    )
    .catch(() => []);
  const prof = profRows[0] || {};

  if (payment.plans.kind === "vip_addon") {
    let nextVipIso = "";
    try {
      const curMs = prof.vip_expires_at ? Date.parse(prof.vip_expires_at) : 0;
      const baseMs = Math.max(Date.now(), Number.isFinite(curMs) ? curMs : 0);
      nextVipIso = new Date(baseMs + payment.plans.duration_days * 24 * 60 * 60 * 1000).toISOString();
      await db.update("profiles", `id=eq.${encodeURIComponent(userId)}`, {
        vip_expires_at: nextVipIso,
      });
    } catch (vipErr) {
      await db
        .update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
          status: "pending",
          slip_trans_ref: null,
        })
        .catch(() => undefined);
      throw vipErr;
    }

    if (prof.discord_user_id) {
      await syncDiscordRoles(env, prof.discord_user_id, { isVip: true, isMember: true }).catch(() => undefined);
    }
    await postOrderLogToDiscord(env, prof.display_name || "สมาชิก", payment.plans.name, paidAmount, true).catch(
      () => undefined
    );

    return {
      ok: true,
      status: 200,
      action_type: "vip_addon",
      is_vip: true,
      message: `เปิด/ต่ออายุ VIP ใช้ได้ทุกฟีเจอร์ สำเร็จ +${payment.plans.duration_days} วัน!`,
      vip_expires_at: nextVipIso,
      expires_at: nextVipIso,
      license_key: "",
      trans_ref: transRef,
      amount_thb: paidAmount,
      plan_name: payment.plans.name,
    };
  }

  let activeLicense: { id: string; license_key: string; expires_at: string };
  let action: "new" | "renew";
  try {
    const granted = await grantOrExtendLicense(db, userId, payment.plans.duration_days, payment.license_id);
    activeLicense = granted.license;
    action = granted.action;
  } catch (grantErr) {
    await db
      .update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
        status: "pending",
        slip_trans_ref: null,
      })
      .catch(() => undefined);
    throw grantErr;
  }

  await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
    license_id: activeLicense.id,
  });

  if (prof.discord_user_id) {
    await syncDiscordRoles(env, prof.discord_user_id, { isCustomer: true, isMember: true }).catch(() => undefined);
  }
  await postOrderLogToDiscord(env, prof.display_name || "สมาชิก", payment.plans.name, paidAmount, false).catch(
    () => undefined
  );

  const msg =
    action === "renew"
      ? `ต่ออายุ License เดิมสำเร็จ +${payment.plans.duration_days} วัน!`
      : `ซื้อ License Key ใหม่สำเร็จ +${payment.plans.duration_days} วัน!`;

  return {
    ok: true,
    status: 200,
    action_type: action,
    message: msg,
    license_key: activeLicense.license_key,
    expires_at: activeLicense.expires_at,
    trans_ref: transRef,
    amount_thb: paidAmount,
    plan_name: payment.plans.name,
  };
}
