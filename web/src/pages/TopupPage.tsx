import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { CheckCircle2, QrCode, Upload } from "lucide-react";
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

export function TopupPage({ navigate }: { navigate: (r: RouteName) => void }) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [order, setOrder] = useState<PendingOrder | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState("");
  const [slipFile, setSlipFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState<{ message: string; license_key: string; expires_at: string } | null>(null);

  useEffect(() => {
    apiFetch<{ plans: Plan[] }>("/api/license/me")
      .then((res) => setPlans(res.plans || []))
      .catch((e) => setError((e as Error).message));
  }, []);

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
      setOrder(null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-8">
      <div>
        <h1 className="text-2xl font-bold text-white">เติมวันใช้งาน (PromptPay อัตโนมัติ)</h1>
        <p className="text-sm text-slate-400">
          เลือกแพ็กเกจ → สแกนจ่าย QR PromptPay → อัปโหลดสลิป (ตรวจสอบอัตโนมัติผ่าน SlipOK)
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-sm text-red-300">
          {error}
        </div>
      )}

      {success && (
        <div className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-6">
          <div className="flex items-center gap-2 text-lg font-bold text-emerald-300">
            <CheckCircle2 className="h-6 w-6" /> {success.message}
          </div>
          <div className="mt-3 text-sm text-slate-200">
            License Key: <code className="rounded bg-slate-900 px-2 py-1 font-bold text-cyan-300">{success.license_key}</code>
          </div>
          <div className="mt-1 text-xs text-slate-400">
            วันหมดอายุใหม่: {new Date(success.expires_at).toLocaleString("th-TH")}
          </div>
          <button
            onClick={() => navigate("dashboard")}
            className="mt-4 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
          >
            ไปที่แดชบอร์ดเพื่อคัดลอก Key & ดาวน์โหลด
          </button>
        </div>
      )}

      {/* Step 1: Plan Selector */}
      <div className="grid gap-4 md:grid-cols-3">
        {plans.map((p) => (
          <button
            key={p.id}
            disabled={loading}
            onClick={() => selectPlan(p.id)}
            className={`rounded-2xl border p-5 text-left transition cursor-pointer ${
              order?.plan_name === p.name
                ? "border-blue-500 bg-blue-950/30"
                : "border-slate-800 bg-[#151922] hover:border-slate-700"
            }`}
          >
            <div className="text-sm font-bold text-white">{p.name}</div>
            <div className="mt-2 text-2xl font-extrabold text-cyan-300">
              {p.price_thb} <span className="text-xs font-normal text-slate-400">บาท / {p.duration_days} วัน</span>
            </div>
            <p className="mt-1.5 text-xs text-slate-400">{p.description}</p>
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
