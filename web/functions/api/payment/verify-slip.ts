import { requireAuth } from "../_shared/auth";
import { grantOrExtendLicense } from "../_shared/licenseGrant";
import { errorResponse, getCfg, jsonResponse, type Env } from "../_shared/types";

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
    transDate?: string;
    transTime?: string;
    sender?: { displayName?: string; name?: string };
    receiver?: {
      displayName?: string;
      name?: string;
      account?: { value?: string };
      proxy?: { value?: string };
    };
  };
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

export const onRequestPost: PagesFunction<Env> = async ({ request, env }) => {
  try {
    const auth = await requireAuth(request, env);
    if (auth instanceof Response) return auth;
    const { user, db } = auth;

    const cfg = getCfg(env);
    if (!cfg.slipokBranch || !cfg.slipokKey) {
      return errorResponse(
        "ระบบยังไม่ได้ตั้งค่า SLIPOK_BRANCH หรือ SLIPOK_KEY บน Cloudflare",
        500
      );
    }

    const form = await request.formData();
    const paymentId = String(form.get("payment_id") || "").trim();
    const rawFile = form.get("file") as unknown;

    if (!paymentId || !rawFile || typeof rawFile === "string" || typeof (rawFile as Blob).arrayBuffer !== "function") {
      return errorResponse("กรุณาแนบรูปสลิปการโอนเงินให้ครบถ้วน", 400);
    }
    const slipFile = rawFile as Blob & { name?: string };

    if (slipFile.size > 8 * 1024 * 1024) {
      return errorResponse("ขนาดไฟล์สลิปต้องไม่เกิน 8 MB", 400);
    }

    // 1. Load user's pending payment
    let payments: PaymentWithPlan[] = [];
    try {
      payments = await db.select<PaymentWithPlan>(
        "payments",
        `id=eq.${encodeURIComponent(paymentId)}&user_id=eq.${encodeURIComponent(user.id)}&select=id,user_id,plan_id,license_id,amount_thb,status,plans(name,duration_days,price_thb,kind)`
      );
    } catch {
      payments = await db.select<PaymentWithPlan>(
        "payments",
        `id=eq.${encodeURIComponent(paymentId)}&user_id=eq.${encodeURIComponent(user.id)}&select=id,user_id,plan_id,license_id,amount_thb,status,plans(name,duration_days,price_thb)`
      );
    }
    if (!payments.length) {
      return errorResponse("ไม่พบรายการชำระเงินนี้", 404);
    }

    const payment = payments[0];
    if (payment.status === "paid") {
      return errorResponse("รายการนี้ชำระเงินสำเร็จไปแล้ว", 400);
    }

    // 2. Call SlipOK official verification API
    const slipForm = new FormData();
    slipForm.append("files", slipFile, slipFile.name || "slip.jpg");
    slipForm.append("log", "true");
    slipForm.append("amount", String(payment.amount_thb));

    const slipRes = await fetch(
      `https://api.slipok.com/api/line/apikey/${encodeURIComponent(cfg.slipokBranch)}`,
      {
        method: "POST",
        headers: {
          "x-authorization": cfg.slipokKey,
        },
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
      return errorResponse(reason, 400);
    }

    const sData = slipJson.data;
    const transRef = (sData.transRef || "").trim();
    const paidAmount = Number(sData.amount || 0);
    const senderName = sData.sender?.displayName || sData.sender?.name || "";

    if (!transRef) {
      return errorResponse("ไม่พบรหัสอ้างอิงธุรกรรม (transRef) ในสลิป", 400);
    }

    // 3. Verify amount >= expected plan price
    if (paidAmount < payment.amount_thb) {
      const reason = `ยอดโอนในสลิป (${paidAmount} บาท) น้อยกว่ายอดที่ต้องชำระ (${payment.amount_thb} บาท)`;
      await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
        status: "rejected",
        reject_reason: reason,
        raw_verify_response: slipJson,
      });
      return errorResponse(reason, 400);
    }

    // 4. Verify receiver matches configured PromptPay / bank account digits
    const matchDigits = cfg.promptpayMatch || cfg.promptpayId.slice(-4);
    if (matchDigits && !receiverMatches(sData, matchDigits)) {
      const reason = "บัญชีผู้รับเงินในสลิปไม่ตรงกับบัญชีของร้าน";
      await db.update("payments", `id=eq.${encodeURIComponent(payment.id)}`, {
        status: "rejected",
        reject_reason: reason,
        raw_verify_response: slipJson,
      });
      return errorResponse(reason, 400);
    }

    // 5. Anti-replay: check duplicate slip_trans_ref in Supabase
    const existingSlip = await db.select<{ id: string }>(
      "payments",
      `slip_trans_ref=eq.${encodeURIComponent(transRef)}&select=id`
    );
    if (existingSlip.length) {
      return errorResponse("สลิปนี้ถูกใช้งานไปแล้ว ไม่สามารถใช้ซ้ำได้", 409);
    }

    // 6. Atomically claim payment + UNIQUE slip_trans_ref FIRST to prevent double-grant race conditions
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
        return errorResponse("สลิปนี้ถูกใช้งานไปแล้ว ไม่สามารถใช้ซ้ำได้", 409);
      }
      throw claimErr;
    }
    if (!claimedRows.length) {
      return errorResponse("รายการนี้ชำระเงินสำเร็จไปแล้ว", 409);
    }

    // 7. VIP Add-on (independent of Serial Key!) OR License Key grant/extend
    if (payment.plans.kind === "vip_addon") {
      let nextVipIso = "";
      try {
        const curRows = await db.select<{ vip_expires_at: string | null }>(
          "profiles",
          `id=eq.${encodeURIComponent(user.id)}&select=vip_expires_at&limit=1`
        );
        const curMs = curRows[0]?.vip_expires_at ? Date.parse(curRows[0].vip_expires_at) : 0;
        const baseMs = Math.max(Date.now(), Number.isFinite(curMs) ? curMs : 0);
        nextVipIso = new Date(baseMs + payment.plans.duration_days * 24 * 60 * 60 * 1000).toISOString();
        await db.update("profiles", `id=eq.${encodeURIComponent(user.id)}`, {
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

      return jsonResponse({
        ok: true,
        action_type: "vip_addon",
        is_vip: true,
        message: `เปิด/ต่ออายุ VIP Add-on สำเร็จ +${payment.plans.duration_days} วัน!`,
        vip_expires_at: nextVipIso,
        expires_at: nextVipIso,
        license_key: "",
        trans_ref: transRef,
        amount_thb: paidAmount,
      });
    }

    // Standard Serial Key: Create new License Key OR extend the selected existing License Key
    let activeLicense: { id: string; license_key: string; expires_at: string };
    let action: "new" | "renew";
    try {
      const granted = await grantOrExtendLicense(
        db,
        user.id,
        payment.plans.duration_days,
        payment.license_id
      );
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

    const msg =
      action === "renew"
        ? `ต่ออายุ License เดิมสำเร็จ +${payment.plans.duration_days} วัน!`
        : `ซื้อ License Key ใหม่สำเร็จ +${payment.plans.duration_days} วัน!`;

    return jsonResponse({
      ok: true,
      action_type: action,
      message: msg,
      license_key: activeLicense.license_key,
      expires_at: activeLicense.expires_at,
      trans_ref: transRef,
      amount_thb: paidAmount,
    });
  } catch (err) {
    return errorResponse(`ตรวจสอบสลิปไม่สำเร็จ: ${(err as Error).message}`, 500);
  }
};
