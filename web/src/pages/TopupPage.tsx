import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { AlertCircle, CheckCircle2, Gift, QrCode, RefreshCw, Upload } from "lucide-react";
import { apiFetch } from "../lib/api";
import { generatePromptPayPayload } from "../lib/promptpay";
import type { RouteName } from "../components/Navbar";

interface Plan {
  id: string;
  name: string;
  description: string;
  duration_days: number;
  price_thb: number;
}

interface PendingOrder {
  payment_id: string;
  amount_thb: number;
  plan_name: string;
  duration_days: number;
  promptpay_id: string;
  receiver_name: string;
}

interface PaymentHistoryItem {
  id: string;
  amount_thb: number;
  status: string;
  reject_reason: string | null;
  created_at: string;
  plans?: { name: string; duration_days: number };
}

export function TopupPage({ navigate }: { navigate: (r: RouteName, search?: string) => void }) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [unpaidOrders, setUnpaidOrders] = useState<PaymentHistoryItem[]>([]);
  const [promptpayCfg, setPromptpayCfg] = useState<{ promptpay_id: string; receiver_name: string }>({
    promptpay_id: "",
    receiver_name: "",
  });
  const [trialEligible, setTrialEligible] = useState(false);
  const [claimingTrial, setClaimingTrial] = useState(false);
  const [order, setOrder] = useState<PendingOrder | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [slipFile, setSlipFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState<{ message: string; license_key: string; expires_at: string } | null>(null);

  async function openOrderForResubmit(
    p: PaymentHistoryItem,
    pp: { promptpay_id: string; receiver_name: string }
  ) {
    const nextOrder: PendingOrder = {
      payment_id: p.id,
      amount_thb: p.amount_thb,
      plan_name: p.plans?.name || `แพ็กเกจ ${p.amount_thb} บาท`,
      duration_days: p.plans?.duration_days || 0,
      promptpay_id: pp.promptpay_id,
      receiver_name: pp.receiver_name,
    };
    setOrder(nextOrder);
    setSuccess(null);
    setSlipFile(null);
    setError(p.reject_reason ? `ตรวจสลิปครั้งก่อนไม่สำเร็จ: ${p.reject_reason} — กรุณาส่งสลิปใหม่` : "");
    if (pp.promptpay_id) {
      const payload = generatePromptPayPayload(pp.promptpay_id, p.amount_thb);
      const url = await QRCode.toDataURL(payload, { width: 260, margin: 2 });
      setQrDataUrl(url);
    }
    window.history.replaceState({}, "", `/topup?payment_id=${encodeURIComponent(p.id)}`);
  }

  async function loadInitial(keepCurrentOrder = false) {
    try {
      const res = await apiFetch<{
        plans: Plan[];
        trial_eligible: boolean;
        payments?: PaymentHistoryItem[];
        promptpay?: { promptpay_id: string; receiver_name: string };
      }>("/api/license/me");
      setPlans(res.plans || []);
      setTrialEligible(Boolean(res.trial_eligible));
      const pp = res.promptpay || { promptpay_id: "", receiver_name: "" };
      setPromptpayCfg(pp);
      const unpaid = (res.payments || []).filter((p) => p.status !== "paid");
      setUnpaidOrders(unpaid);

      if (!keepCurrentOrder) {
        const targetPaymentId = new URLSearchParams(window.location.search).get("payment_id");
        if (targetPaymentId) {
          const matched = unpaid.find((p) => p.id === targetPaymentId);
          if (matched) {
            await openOrderForResubmit(matched, pp);
          }
        }
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    loadInitial(false);
  }, []);

  async function handleClaimTrial() {
    setClaimingTrial(true);
    setError("");
    setSuccess(null);
    setOrder(null);
    try {
      const res = await apiFetch<{ message: string; license_key: string; expires_at: string }>(
        "/api/license/claim-trial",
        { method: "POST" }
      );
      setTrialEligible(false);
      setSuccess(res);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setClaimingTrial(false);
    }
  }

  async function selectPlan(planId: string) {
    setLoading(true);
    setError("");
    setSuccess(null);
    setSlipFile(null);
    try {
      const created = await apiFetch<PendingOrder>("/api/payment/create", {
        method: "POST",
        body: JSON.stringify({ plan_id: planId }),
      });
      setOrder(created);
      const payload = generatePromptPayPayload(created.promptpay_id, created.amount_thb);
      const url = await QRCode.toDataURL(payload, { width: 260, margin: 2 });
      setQrDataUrl(url);
      window.history.replaceState({}, "", `/topup?payment_id=${encodeURIComponent(created.payment_id)}`);
      await loadInitial(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifySlip(e: React.FormEvent) {
    e.preventDefault();
    if (!order || !slipFile) return;
    setVerifying(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("payment_id", order.payment_id);
      fd.append("file", slipFile);
      const res = await apiFetch<{ message: string; license_key: string; expires_at: string }>(
        "/api/payment/verify-slip",
        { method: "POST", body: fd }
      );
      setSuccess(res);
      setTrialEligible(false);
      setOrder(null);
      window.history.replaceState({}, "", "/topup");
      await loadInitial(true);
    } catch (err) {
      setError((err as Error).message);
      setSlipFile(null);
      await loadInitial(true);
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-8">
      <div>
        <h1 className="text-2xl font-bold text-white">เลือกแพ็กเกจ & เติมวันใช้งาน</h1>
        <p className="text-sm text-slate-400">
          ทดลองใช้งานฟรี 7 วัน (1 บัญชี / 1 ครั้ง) หรือเลือกแพ็กเกจจ่ายผ่าน PromptPay ตรวจสลิปอัตโนมัติ (1 คีย์ / 1 เครื่องเท่านั้น)
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-sm text-red-300">
          <div>{error}</div>
          {order && (
            <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-red-200/90">
              <span>สามารถเลือกรูปสลิปแล้วกดส่งใหม่ หรือเข้าผ่านลิงก์เดิมเพื่อส่งสลิปใหม่ได้:</span>
              <a
                href={`/topup?payment_id=${encodeURIComponent(order.payment_id)}`}
                onClick={(e) => {
                  e.preventDefault();
                  setSlipFile(null);
                  setError("");
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-red-500/20 px-2.5 py-1 font-semibold text-white ring-1 ring-red-400/40 hover:bg-red-500/35"
              >
                <RefreshCw className="h-3.5 w-3.5" /> ส่งสลิปใหม่สำหรับรายการนี้
              </a>
            </div>
          )}
        </div>
      )}

      {/* Pending / Failed Orders Quick Resume Box */}
      {unpaidOrders.length > 0 && !success && (
        <div className="rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4">
          <div className="flex items-center gap-2 text-sm font-bold text-amber-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            รายการที่รอตรวจสลิป / ตรวจสอบไม่สำเร็จ ({unpaidOrders.length} รายการ) — คลิกลิงก์เพื่อส่งสลิปใหม่ได้ทันที
          </div>
          <div className="mt-2.5 space-y-2">
            {unpaidOrders.slice(0, 5).map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/20 bg-[#0e1118]/90 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <span className="font-semibold text-white">{item.plans?.name || `แพ็กเกจ ${item.amount_thb} บาท`}</span>{" "}
                  <span className="text-emerald-300 font-bold">({item.amount_thb} ฿)</span>
                  <span className="ml-2 text-slate-400">
                    {new Date(item.created_at).toLocaleString("th-TH")}
                  </span>
                  {item.reject_reason && (
                    <div className="mt-0.5 text-[11px] text-red-400">สาเหตุ: {item.reject_reason}</div>
                  )}
                </div>
                <a
                  href={`/topup?payment_id=${encodeURIComponent(item.id)}`}
                  onClick={(e) => {
                    e.preventDefault();
                    openOrderForResubmit(item, promptpayCfg);
                  }}
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-blue-500"
                >
                  ส่งสลิปใหม่ →
                </a>
              </div>
            ))}
          </div>
        </div>
      )}

      {success && (
        <div className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-6">
          <div className="flex items-center gap-2 text-lg font-bold text-emerald-300">
            <CheckCircle2 className="h-6 w-6" /> {success.message}
          </div>
          <div className="mt-3 text-sm text-slate-200">
            License Key:{" "}
            <code className="rounded bg-slate-900 px-2 py-1 font-bold text-cyan-300">
              {success.license_key}
            </code>
          </div>
          <div className="mt-1 text-xs text-slate-400">
            วันหมดอายุ: {new Date(success.expires_at).toLocaleString("th-TH")}
          </div>
          <button
            onClick={() => navigate("dashboard")}
            className="mt-4 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
          >
            ไปที่แดชบอร์ดเพื่อคัดลอก Key & ดาวน์โหลด
          </button>
        </div>
      )}

      {/* Step 1: 4 Cards (Free 7-Day Trial + 3 Paid Plans) */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {/* Free 7-Day Trial Card */}
        <button
          disabled={!trialEligible || claimingTrial}
          onClick={handleClaimTrial}
          className={`flex flex-col justify-between rounded-2xl border p-5 text-left transition ${
            trialEligible
              ? "border-emerald-500/60 bg-gradient-to-b from-emerald-950/35 to-[#151922] hover:border-emerald-400 cursor-pointer"
              : "border-slate-800 bg-[#151922]/60 opacity-60 cursor-not-allowed"
          }`}
        >
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 text-sm font-bold text-emerald-300">
                <Gift className="h-4 w-4" /> ทดลองใช้งานฟรี 7 วัน
              </span>
            </div>
            <div className="mt-2 text-2xl font-extrabold text-emerald-400">
              ฟรี <span className="text-xs font-normal text-slate-400">/ 7 วัน</span>
            </div>
            <p className="mt-1.5 text-xs text-slate-400">
              1 คีย์ ใช้ได้ 1 เครื่อง • ไม่ต้องโอนเงิน (จำกัด 1 บัญชี / 1 ครั้ง)
            </p>
          </div>
          <div className="mt-4">
            <span
              className={`inline-block w-full rounded-lg py-1.5 text-center text-xs font-bold ${
                trialEligible
                  ? "bg-emerald-600 text-white"
                  : "bg-slate-800 text-slate-400"
              }`}
            >
              {claimingTrial
                ? "กำลังสร้างคีย์..."
                : trialEligible
                  ? "กดรับสิทธิ์ฟรี 7 วัน"
                  : "ใช้สิทธิ์ทดลองฟรีแล้ว"}
            </span>
          </div>
        </button>

        {/* Paid Plans */}
        {plans.map((p) => (
          <button
            key={p.id}
            disabled={loading}
            onClick={() => selectPlan(p.id)}
            className={`flex flex-col justify-between rounded-2xl border p-5 text-left transition cursor-pointer ${
              order?.plan_name === p.name
                ? "border-blue-500 bg-blue-950/30"
                : "border-slate-800 bg-[#151922] hover:border-slate-700"
            }`}
          >
            <div>
              <div className="text-sm font-bold text-white">{p.name}</div>
              <div className="mt-2 text-2xl font-extrabold text-cyan-300">
                {p.price_thb}{" "}
                <span className="text-xs font-normal text-slate-400">บาท / {p.duration_days} วัน</span>
              </div>
              <p className="mt-1.5 text-xs text-slate-400">{p.description}</p>
            </div>
            <div className="mt-4">
              <span className="inline-block w-full rounded-lg bg-slate-800 py-1.5 text-center text-xs font-semibold text-slate-200">
                เลือกแพ็กเกจนี้
              </span>
            </div>
          </button>
        ))}
      </div>

      {/* Step 2: PromptPay QR & Slip Upload */}
      {order && (
        <div className="grid gap-6 rounded-2xl border border-slate-800 bg-[#151922] p-6 md:grid-cols-2">
          <div className="flex flex-col items-center justify-center rounded-xl bg-[#0e1118] p-5 text-center">
            <div className="flex items-center gap-1.5 text-sm font-bold text-white">
              <QrCode className="h-4 w-4 text-blue-400" /> สแกนจ่าย PromptPay
            </div>
            {qrDataUrl && (
              <img
                src={qrDataUrl}
                alt="PromptPay QR"
                className="mt-4 rounded-xl border-4 border-white shadow-lg"
              />
            )}
            <div className="mt-4 text-xl font-extrabold text-emerald-400">{order.amount_thb}.00 บาท</div>
            <div className="mt-1 text-xs text-slate-400">
              ผู้รับ: {order.receiver_name} ({order.promptpay_id})
            </div>
            <div className="mt-1 text-[11px] text-amber-300">
              *กรุณาโอนตามยอดเงินเป๊ะๆ เพื่อการตรวจสอบอัตโนมัติ
            </div>
          </div>

          <form onSubmit={handleVerifySlip} className="flex flex-col justify-between space-y-4">
            <div>
              <h3 className="text-base font-bold text-white">อัปโหลดสลิปเพื่อรับวันใช้งานทันที</h3>
              <p className="mt-1 text-xs text-slate-400">
                แพ็กเกจ: <strong className="text-slate-200">{order.plan_name}</strong> (+{order.duration_days} วัน)
              </p>

              <label className="mt-4 flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 bg-[#0e1118] p-6 text-center transition hover:border-blue-500">
                <Upload className="h-7 w-7 text-blue-400" />
                <span className="mt-2 text-sm font-medium text-slate-200">
                  {slipFile ? slipFile.name : "คลิกเลือกรูปสลิปจากเครื่อง (JPG / PNG)"}
                </span>
                <span className="mt-1 text-xs text-slate-500">รองรับสลิปที่มี QR Code จากทุกธนาคารในไทย</span>
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onClick={(e) => {
                    e.currentTarget.value = "";
                  }}
                  onChange={(e) => setSlipFile(e.target.files?.[0] || null)}
                />
              </label>
            </div>

            <button
              type="submit"
              disabled={!slipFile || verifying}
              className="w-full rounded-xl bg-emerald-600 py-3 text-sm font-bold text-white transition hover:bg-emerald-500 disabled:opacity-40 cursor-pointer"
            >
              {verifying ? "กำลังตรวจสอบสลิปผ่าน SlipOK..." : "ยืนยันและตรวจสลิปอัตโนมัติ"}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
