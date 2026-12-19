import { useEffect, useState } from "react";
import QRCode from "qrcode";
import { AlertCircle, CheckCircle2, Crown, Gift, KeyRound, PlusCircle, QrCode, RefreshCw, Upload } from "lucide-react";
import { apiFetch } from "../lib/api";
import { generatePromptPayPayload } from "../lib/promptpay";
import type { RouteName } from "../components/Navbar";

interface Plan {
  id: string;
  name: string;
  description: string;
  duration_days: number;
  price_thb: number;
  kind?: string;
}

interface UserLicense {
  id: string;
  license_key: string;
  hwid: string | null;
  expires_at: string;
  status: string;
  is_trial?: boolean;
}

interface PendingOrder {
  payment_id: string;
  mode?: "new" | "renew" | "vip";
  plan_kind?: "license" | "vip_addon";
  license_id?: string | null;
  target_license_key?: string | null;
  amount_thb: number;
  plan_name: string;
  duration_days: number;
  promptpay_id: string;
  receiver_name: string;
}

interface PaymentHistoryItem {
  id: string;
  license_id?: string | null;
  amount_thb: number;
  status: string;
  reject_reason: string | null;
  created_at: string;
  plans?: { name: string; duration_days: number; kind?: string };
  licenses?: { license_key: string } | null;
}

export function TopupPage({ navigate }: { navigate: (r: RouteName, search?: string) => void }) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [vipPlans, setVipPlans] = useState<Plan[]>([]);
  const [isVip, setIsVip] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [vipExpiresAt, setVipExpiresAt] = useState<string | null>(null);
  const [licenses, setLicenses] = useState<UserLicense[]>([]);
  const [purchaseMode, setPurchaseMode] = useState<"renew" | "new">("new");
  const [selectedLicenseId, setSelectedLicenseId] = useState<string>("");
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
  const [success, setSuccess] = useState<{
    message: string;
    license_key: string;
    expires_at: string;
    action_type?: string;
  } | null>(null);

  async function openOrderForResubmit(
    p: PaymentHistoryItem,
    pp: { promptpay_id: string; receiver_name: string }
  ) {
    const isVipOrder = p.plans?.kind === "vip_addon";
    const isRenew = !isVipOrder && Boolean(p.license_id);
    const nextOrder: PendingOrder = {
      payment_id: p.id,
      mode: isVipOrder ? "vip" : isRenew ? "renew" : "new",
      plan_kind: isVipOrder ? "vip_addon" : "license",
      license_id: isRenew ? p.license_id || null : null,
      target_license_key: isRenew ? p.licenses?.license_key || null : null,
      amount_thb: p.amount_thb,
      plan_name: p.plans?.name || `แพ็กเกจ ${p.amount_thb} บาท`,
      duration_days: p.plans?.duration_days || 0,
      promptpay_id: pp.promptpay_id,
      receiver_name: pp.receiver_name,
    };
    setOrder(nextOrder);
    if (isRenew && p.license_id) {
      setPurchaseMode("renew");
      setSelectedLicenseId(p.license_id);
    } else {
      setPurchaseMode("new");
    }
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
        vip_plans?: Plan[];
        is_vip?: boolean;
        is_admin?: boolean;
        vip_expires_at?: string | null;
        license?: UserLicense | null;
        licenses?: UserLicense[];
        trial_eligible: boolean;
        payments?: PaymentHistoryItem[];
        promptpay?: { promptpay_id: string; receiver_name: string };
      }>("/api/license/me");
      setPlans(res.plans || []);
      setVipPlans(res.vip_plans || []);
      setIsVip(Boolean(res.is_vip));
      setIsAdmin(Boolean(res.is_admin));
      setVipExpiresAt(res.vip_expires_at || null);
      const userLicenses = res.licenses?.length ? res.licenses : res.license ? [res.license] : [];
      setLicenses(userLicenses);
      setTrialEligible(Boolean(res.trial_eligible));
      const pp = res.promptpay || { promptpay_id: "", receiver_name: "" };
      setPromptpayCfg(pp);
      const unpaid = (res.payments || []).filter((p) => p.status !== "paid");
      setUnpaidOrders(unpaid);

      const renewable = userLicenses.filter((l) => l.status !== "suspended");

      if (!keepCurrentOrder) {
        const params = new URLSearchParams(window.location.search);
        const targetPaymentId = params.get("payment_id");
        const renewLicenseId = params.get("renew_license_id");
        const urlMode = params.get("mode");

        if (renewLicenseId) {
          const matchedLic = renewable.find((l) => l.id === renewLicenseId);
          if (matchedLic) {
            setPurchaseMode("renew");
            setSelectedLicenseId(matchedLic.id);
          } else if (renewable.length > 0) {
            setPurchaseMode("renew");
            setSelectedLicenseId(renewable[0].id);
          } else {
            setPurchaseMode("new");
            setSelectedLicenseId("");
          }
        } else if (urlMode === "new" || renewable.length === 0) {
          setPurchaseMode("new");
          setSelectedLicenseId(renewable[0]?.id || "");
        } else {
          setPurchaseMode("renew");
          setSelectedLicenseId(renewable[0].id);
        }

        if (targetPaymentId) {
          const matched = unpaid.find((p) => p.id === targetPaymentId);
          if (matched) {
            await openOrderForResubmit(matched, pp);
          }
        }
      } else {
        setSelectedLicenseId((prev) => {
          if (prev && renewable.some((l) => l.id === prev)) return prev;
          return renewable[0]?.id || "";
        });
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

  function handleSwitchMode(nextMode: "renew" | "new") {
    setPurchaseMode(nextMode);
    if (nextMode === "renew" && !selectedLicenseId) {
      const firstValid = licenses.find((l) => l.status !== "suspended");
      if (firstValid) setSelectedLicenseId(firstValid.id);
    }
    if (order) {
      setOrder(null);
      setQrDataUrl("");
      setSlipFile(null);
      setError("");
      window.history.replaceState({}, "", "/topup");
    }
  }

  function handleSelectLicense(licenseId: string) {
    setPurchaseMode("renew");
    setSelectedLicenseId(licenseId);
    if (order) {
      setOrder(null);
      setQrDataUrl("");
      setSlipFile(null);
      setError("");
      window.history.replaceState({}, "", "/topup");
    }
  }

  async function selectPlan(planId: string, forceVip = false) {
    if (!forceVip && purchaseMode === "renew" && !selectedLicenseId) {
      setError("กรุณาเลือก License Key ที่ต้องการต่ออายุก่อนเลือกแพ็กเกจ");
      return;
    }
    setLoading(true);
    setError("");
    setSuccess(null);
    setSlipFile(null);
    try {
      const created = await apiFetch<PendingOrder>("/api/payment/create", {
        method: "POST",
        body: JSON.stringify({
          plan_id: planId,
          mode: forceVip ? "vip" : purchaseMode,
          license_id: forceVip ? null : purchaseMode === "renew" ? selectedLicenseId : null,
        }),
      });
      setOrder(created);
      const payload = generatePromptPayPayload(created.promptpay_id, created.amount_thb);
      const url = await QRCode.toDataURL(payload, { width: 260, margin: 2 });
      setQrDataUrl(url);
      window.history.replaceState({}, "", `/topup?payment_id=${encodeURIComponent(created.payment_id)}`);
      await loadInitial(true);
      setTimeout(() => {
        document.getElementById("topup-order-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 120);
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
      const res = await apiFetch<{
        message: string;
        license_key: string;
        expires_at: string;
        action_type?: string;
      }>(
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
                  <span
                    className={`ml-2 rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                      item.plans?.kind === "vip_addon"
                        ? "bg-amber-500/20 text-amber-300"
                        : item.license_id
                          ? "bg-blue-500/20 text-blue-300"
                          : "bg-emerald-500/20 text-emerald-300"
                    }`}
                  >
                    {item.plans?.kind === "vip_addon"
                      ? "VIP Add-on"
                      : item.license_id
                        ? `ต่ออายุ: ${item.licenses?.license_key || "คีย์เดิม"}`
                        : "ซื้อ License ใหม่"}
                  </span>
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
            {success.action_type === "vip_addon" ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/20 px-3 py-1 font-bold text-amber-300 ring-1 ring-amber-400/40">
                <Crown className="h-4 w-4" /> VIP ใช้ได้ทุกฟีเจอร์ เปิดใช้งานเรียบร้อยแล้ว!
              </span>
            ) : (
              <>
                License Key:{" "}
                <code className="rounded bg-slate-900 px-2 py-1 font-bold text-cyan-300">
                  {success.license_key}
                </code>
              </>
            )}
          </div>
          <div className="mt-1 text-xs text-slate-400">
            วันหมดอายุ: {new Date(success.expires_at).toLocaleString("th-TH")}
          </div>
          <button
            onClick={() => navigate(success.action_type === "vip_addon" ? "monitor" : "dashboard")}
            className="mt-4 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
          >
            {success.action_type === "vip_addon"
              ? "ไปที่ Farm Monitor เพื่อใช้ฟีเจอร์ VIP"
              : "ไปที่แดชบอร์ดเพื่อคัดลอก Key & ดาวน์โหลด"}
          </button>
        </div>
      )}

      {/* Purchase Target Selector (shown when user already has >= 1 license) */}
      {licenses.length > 0 && (
        <div className="rounded-2xl border border-slate-800 bg-[#151922] p-5 space-y-4">
          <div>
            <h2 className="text-sm font-bold text-white">1. เลือกรูปแบบการสั่งซื้อ</h2>
            <p className="text-xs text-slate-400">
              คุณมี License อยู่แล้ว {licenses.length} คีย์ — เลือกได้ว่าต้องการต่ออายุคีย์เดิมที่มีอยู่ หรือซื้อ Key ใหม่สำหรับอีกเครื่อง
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <button
              type="button"
              disabled={!licenses.some((l) => l.status !== "suspended")}
              onClick={() => handleSwitchMode("renew")}
              className={`rounded-xl border p-4 text-left transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                purchaseMode === "renew"
                  ? "border-blue-500 bg-blue-950/35 ring-1 ring-blue-500/40"
                  : "border-slate-800 bg-[#0e1118] hover:border-slate-700"
              }`}
            >
              <div className="flex items-center gap-2 text-sm font-bold text-white">
                <KeyRound className="h-4 w-4 text-blue-400" />
                ต่ออายุ License เดิมที่มีอยู่
              </div>
              <p className="mt-1 text-xs text-slate-400">
                บวกวันใช้งานเพิ่มเข้าใน Key เดิม (ใช้ Key เดิมต่อในโปรแกรมได้เลย)
              </p>
            </button>

            <button
              type="button"
              onClick={() => handleSwitchMode("new")}
              className={`rounded-xl border p-4 text-left transition cursor-pointer ${
                purchaseMode === "new"
                  ? "border-emerald-500 bg-emerald-950/35 ring-1 ring-emerald-500/40"
                  : "border-slate-800 bg-[#0e1118] hover:border-slate-700"
              }`}
            >
              <div className="flex items-center gap-2 text-sm font-bold text-white">
                <PlusCircle className="h-4 w-4 text-emerald-400" />
                ซื้อ License Key ใหม่
              </div>
              <p className="mt-1 text-xs text-slate-400">
                สร้าง Key ชุดใหม่แยกต่างหาก (1 คีย์ / 1 เครื่อง เหมาะสำหรับเพิ่มเครื่องใหม่)
              </p>
            </button>
          </div>

          {purchaseMode === "renew" && (
            <div className="space-y-2 pt-1">
              <div className="text-xs font-semibold text-slate-300">
                เลือก License Key ที่ต้องการต่ออายุ:
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {licenses.map((lic) => {
                  const expMs = new Date(lic.expires_at).getTime();
                  const isSuspended = lic.status === "suspended";
                  const isActive = lic.status === "active" && expMs > Date.now();
                  const daysLeft = isActive ? Math.max(0, Math.ceil((expMs - Date.now()) / (1000 * 60 * 60 * 24))) : 0;
                  const isSelected = selectedLicenseId === lic.id;

                  return (
                    <button
                      key={lic.id}
                      type="button"
                      disabled={isSuspended}
                      onClick={() => handleSelectLicense(lic.id)}
                      className={`flex flex-col gap-1 rounded-xl border p-3 text-left transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                        isSelected
                          ? "border-cyan-400 bg-cyan-950/30 ring-1 ring-cyan-400/40"
                          : "border-slate-800 bg-[#0e1118] hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <code className="text-xs font-bold tracking-wider text-cyan-300">
                          {lic.license_key}
                        </code>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            isSuspended
                              ? "bg-red-500/20 text-red-300"
                              : isActive
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-amber-500/15 text-amber-300"
                          }`}
                        >
                          {isSuspended ? "ถูกระงับ" : isActive ? `เหลือ ${daysLeft} วัน` : "หมดอายุแล้ว"}
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                        <span>
                          {lic.hwid ? `เครื่อง: ${lic.hwid.slice(0, 8)}...` : "ยังไม่ผูกเครื่อง"}
                        </span>
                        <span>หมดอายุ: {new Date(lic.expires_at).toLocaleDateString("th-TH")}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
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

      {/* Separate VIP Add-on Section (independent of Serial Key) */}
      <div className="rounded-2xl border border-amber-500/40 bg-gradient-to-br from-amber-950/35 via-[#151922] to-[#151922] p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-base font-extrabold text-amber-300">
                <Crown className="h-5 w-5" />
                VIP ใช้ได้ทุกฟีเจอร์ — แค่ +49 บาท / เดือน
              </span>
              {isVip || isAdmin ? (
                <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-bold text-emerald-300 ring-1 ring-emerald-400/40">
                  {!isAdmin && vipExpiresAt
                    ? `VIP ใช้ได้ทุกฟีเจอร์ • ถึง ${new Date(vipExpiresAt).toLocaleDateString("th-TH")}`
                    : "VIP ใช้ได้ทุกฟีเจอร์"}
                </span>
              ) : (
                <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-200 ring-1 ring-amber-400/30">
                  สมัคร/ต่อแยกจาก Serial Key ได้เลย
                </span>
              )}
            </div>
            <p className="text-xs leading-relaxed text-slate-300">
              คุ้มมากสำหรับคนเปิดหลายจอหรือหลายเครื่อง — จ่ายเพิ่มเดือนละ 49 บาทครั้งเดียว ใช้สิทธิ์{" "}
              <strong className="text-amber-200">VIP ใช้ได้ทุกฟีเจอร์</strong> ได้ครบทุกเครื่องในบัญชีนี้:
            </p>
            <div className="grid gap-1.5 text-xs text-slate-200 sm:grid-cols-2">
              <span>• กดยืนยัน Verify หลายจอต่อเนื่องจากมือถือ มีปุ่มสลับไปจอถัดไปทันที</span>
              <span>• ภาพหน้าจอ Verify อัปเดตไวขึ้น และเปิดรอให้กดได้นานถึง 20 นาที</span>
              <span>• ดูหน้าจอฟาร์มพร้อมกันได้สูงสุด 10 เครื่อง อัปเดตสถานะไวทุก 30 วินาที</span>
              <span>• ดูกราฟยอดเพชร (Gem) ย้อนหลัง 30 วัน พร้อมคำนวณเพชรที่ได้ต่อชั่วโมง</span>
              <span>• อ่านยอดเพชร (Gem OCR) อัตโนมัติได้ถี่สุดทุก 15 นาที</span>
              <span>• ตั้งเวลาพักตอนนอน (Night Mode) แยกตามกลุ่มไอดีได้อิสระ</span>
            </div>
          </div>

          <div className="flex flex-col gap-2 min-w-[210px]">
            {vipPlans.length > 0 ? (
              vipPlans.map((vp) => (
                <button
                  key={vp.id}
                  disabled={loading}
                  onClick={() => selectPlan(vp.id, true)}
                  className="rounded-xl bg-amber-500 px-4 py-2.5 text-sm font-extrabold text-slate-950 transition hover:bg-amber-400 disabled:opacity-50 cursor-pointer"
                >
                  {isVip && !isAdmin ? "ต่ออายุ VIP เพิ่ม" : "เปิด VIP ใช้ได้ทุกฟีเจอร์"} ({vp.price_thb} ฿ / {vp.duration_days} วัน)
                </button>
              ))
            ) : (
              <div className="rounded-xl border border-amber-500/30 bg-black/30 px-3 py-2 text-[11px] text-amber-200/90">
                ระบบกำลังเตรียมแพ็กเกจ VIP Add-on 49฿ กรุณาลองรีเฟรชอีกครั้งในภายหลัง
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Step 2: PromptPay QR & Slip Upload */}
      {order && (
        <div id="topup-order-panel" className="grid gap-6 rounded-2xl border border-slate-800 bg-[#151922] p-6 md:grid-cols-2">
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
              <div className="mt-2">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold ${
                      order.mode === "vip" || order.plan_kind === "vip_addon"
                        ? "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30"
                        : order.license_id
                          ? "bg-blue-500/15 text-blue-300 ring-1 ring-blue-500/30"
                          : "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                    }`}
                  >
                    {order.mode === "vip" || order.plan_kind === "vip_addon" ? (
                      <>
                        <Crown className="h-3.5 w-3.5" />
                        ต่ออายุ VIP Add-on แยกจาก Serial Key (+{order.duration_days} วัน)
                      </>
                    ) : order.license_id ? (
                      <>
                        <KeyRound className="h-3.5 w-3.5" />
                        ต่ออายุคีย์เดิม: {order.target_license_key || licenses.find((l) => l.id === order.license_id)?.license_key || order.license_id}
                      </>
                    ) : (
                      <>
                        <PlusCircle className="h-3.5 w-3.5" />
                        ซื้อ License Key ใหม่ (สร้างคีย์ชุดใหม่)
                      </>
                    )}
                  </span>
              </div>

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
