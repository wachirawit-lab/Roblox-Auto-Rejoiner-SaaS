import { useEffect, useState } from "react";
import { Bell, CheckCircle2, Cpu, Download, Gamepad2, Gift, Layers, ShieldCheck, Zap } from "lucide-react";
import { apiFetch } from "../lib/api";
import { supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface Plan {
  id: string;
  name: string;
  description: string;
  duration_days: number;
  price_thb: number;
}

interface LandingProps {
  navigate: (r: RouteName) => void;
  isLoggedIn: boolean;
}

export function LandingPage({ navigate, isLoggedIn }: LandingProps) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [latestVer, setLatestVer] = useState<string>("");
  const [trialEligible, setTrialEligible] = useState<boolean | null>(null);
  const [claimingTrial, setClaimingTrial] = useState(false);
  const [trialError, setTrialError] = useState("");
  const [trialMsg, setTrialMsg] = useState("");

  useEffect(() => {
    supabase
      .from("plans")
      .select("id,name,description,duration_days,price_thb")
      .eq("is_active", true)
      .order("sort_order", { ascending: true })
      .then(({ data }) => {
        if (data) setPlans(data as Plan[]);
      });
    fetch("/api/releases/latest")
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { release?: { version?: string } } | null) => {
        if (d?.release?.version) setLatestVer(d.release.version);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!isLoggedIn) {
      setTrialEligible(null);
      setTrialError("");
      setTrialMsg("");
      return;
    }
    apiFetch<{ trial_eligible?: boolean }>("/api/license/me")
      .then((res) => setTrialEligible(Boolean(res.trial_eligible)))
      .catch(() => setTrialEligible(null));
  }, [isLoggedIn]);

  async function handleClaimTrial() {
    if (!isLoggedIn) {
      navigate("register");
      return;
    }
    if (trialEligible === false) {
      navigate("dashboard");
      return;
    }
    setClaimingTrial(true);
    setTrialError("");
    setTrialMsg("");
    try {
      const res = await apiFetch<{ message: string }>("/api/license/claim-trial", {
        method: "POST",
      });
      setTrialEligible(false);
      setTrialMsg(res.message || "เปิดสิทธิ์ทดลองใช้งานฟรี 7 วันสำเร็จ!");
      setTimeout(() => navigate("dashboard"), 900);
    } catch (err) {
      setTrialError((err as Error).message || "ไม่สามารถรับสิทธิ์ทดลองฟรีได้");
    } finally {
      setClaimingTrial(false);
    }
  }

  const features = [
    {
      icon: <Layers className="h-5 w-5 text-blue-400" />,
      title: "Managed RAM Engine (คุมครบจบในตัวเดียว)",
      desc: "ติดตั้ง/อัปเดต RAM จาก GitHub อัตโนมัติ, ปรับตั้งค่า RAMSettings.ini, ซ่อนหน้าต่าง RAM เบื้องหลัง, เพิ่ม/ลบ/เปิด Browser ไอดีได้ในโปรแกรมเดียว",
    },
    {
      icon: <Gamepad2 className="h-5 w-5 text-cyan-300" />,
      title: "ค้นหาเกม / Top 20 / VIP Link + โหมด Follow",
      desc: "ดึง Top 20 เกมฮิตอัปเดตสด, พิมพ์ค้นหาเกมหรือเพิ่ม List เกมเอง, จำ Place ID & VIP Link อัตโนมัติ พร้อมโหมดตัวหลัก Join แล้วตัวอื่น Follow ตาม",
    },
    {
      icon: <ShieldCheck className="h-5 w-5 text-emerald-400" />,
      title: "Watchdog กันหลุด & แก้ Auth Ticket / Security",
      desc: "ผูก PID + UserID รายไอดี ตรวจจับหลุด/Error 273/276/529 แยกจาก Teleport, ดึงจอติด Security ให้กดยืนยัน และช่วย Re-login ทันทีเมื่อ Cookie หลุด",
    },
    {
      icon: <Cpu className="h-5 w-5 text-purple-400" />,
      title: "โหมด 100 จอ, คำนวณจอสูงสุด & Setup Pagefile",
      desc: "กราฟิกต่ำสุด 15 FPS + ปิดเสียง Roblox ทุกจอผ่าน Volume Mixer + ล้าง RAM อัตโนมัติ + จัดเรียงหน้าต่าง + ขยาย Pagefile 16/32/64 GB",
    },
    {
      icon: <Bell className="h-5 w-5 text-sky-400" />,
      title: "แจ้งเตือน Telegram 3 ระดับ + Auto-Update 1 คลิก",
      desc: "เลือกแจ้งเตือนได้ 3 แบบ (ทุก Action / Error & Security / เฉพาะ Security) และกดอัปเดตเวอร์ชันใหม่ได้ในตัวโปรแกรม",
    },
    {
      icon: <Zap className="h-5 w-5 text-amber-400" />,
      title: "Login Gmail, PromptPay อัตโนมัติ & หลายคีย์ได้",
      desc: "เข้าสู่ระบบด้วย Gmail หรืออีเมล, ตรวจสลิป SlipOK ภายใน 3 วินาที, และเลือกได้ว่าจะซื้อ Key ใหม่หรือต่ออายุ Key เดิมที่มีอยู่",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl px-4 py-12">
      {/* Hero */}
      <section className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-8 text-center sm:p-14">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-1 text-xs font-semibold text-emerald-300">
          🎁 สมัครสมาชิกวันนี้ ทดลองใช้งานฟรี 7 วันทันที! • Windows 10 / 11
          {latestVer ? ` • เวอร์ชันล่าสุด v${latestVer}` : ""}
        </span>
        <h1 className="mt-5 text-3xl font-extrabold tracking-tight text-white sm:text-5xl">
          ระบบฟาร์ม Roblox หลายจออัตโนมัติ
          <span className="block bg-gradient-to-r from-blue-400 to-cyan-300 bg-clip-text text-transparent">
            คุมครบทุกอย่างในโปรแกรมเดียว รองรับ 100 จอ
          </span>
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-slate-400 sm:text-base">
          ผสาน Roblox Account Manager ไว้ในตัวเดียว: โหลด/อัปเดต RAM จาก GitHub, ค้นหาเกม Top 20, ตัวหลัก Join + ตัวอื่น Follow,
          โหมด 100 จอ + Setup Pagefile, ปิดเสียงทุกจอ, ตรวจจับหลุด/Security และแจ้งเตือน Telegram ครบจบในหน้าต่างเดียว
        </p>

        {trialError && (
          <div className="mx-auto mt-5 max-w-xl rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-sm text-red-300">
            {trialError}
          </div>
        )}
        {trialMsg && (
          <div className="mx-auto mt-5 max-w-xl rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-sm text-emerald-300">
            {trialMsg}
          </div>
        )}

        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          {isLoggedIn ? (
            <>
              <button
                onClick={handleClaimTrial}
                disabled={claimingTrial}
                className={`flex items-center gap-2 rounded-xl px-6 py-3 text-sm font-bold transition cursor-pointer disabled:opacity-50 ${
                  trialEligible === false
                    ? "border border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
                    : "bg-emerald-600 text-white shadow-lg shadow-emerald-600/25 hover:bg-emerald-500"
                }`}
              >
                <Gift className="h-4 w-4" />
                {claimingTrial
                  ? "กำลังเปิดสิทธิ์ทดลองฟรี..."
                  : trialEligible === false
                    ? "รับสิทธิ์ทดลอง 7 วันแล้ว (ดูคีย์)"
                    : "กดรับทดลองฟรี 7 วันทันที"}
              </button>
              <button
                onClick={() => navigate("topup")}
                className="rounded-xl bg-blue-600 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition hover:bg-blue-500 cursor-pointer"
              >
                เติมวันใช้งานทันที
              </button>
              <button
                onClick={() => navigate("dashboard")}
                className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/70 px-6 py-3 text-sm font-semibold text-slate-200 transition hover:bg-slate-800 cursor-pointer"
              >
                <Download className="h-4 w-4" />
                ไปที่แดชบอร์ด & ดาวน์โหลด
              </button>
            </>
          ) : (
            <>
              <button
                onClick={() => navigate("register")}
                className="rounded-xl bg-blue-600 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition hover:bg-blue-500 cursor-pointer"
              >
                สมัครรับสิทธิ์ทดลองฟรี 7 วัน
              </button>
              <button
                onClick={() => navigate("login")}
                className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/70 px-6 py-3 text-sm font-semibold text-slate-200 transition hover:bg-slate-800 cursor-pointer"
              >
                <Download className="h-4 w-4" />
                เข้าสู่ระบบสมาชิก
              </button>
            </>
          )}
        </div>
      </section>

      {/* Live Product Showcase / Advertisement */}
      <section className="mt-10">
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-b from-[#171d29] to-[#11151f] p-4 shadow-2xl shadow-blue-950/30 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/15 px-3 py-0.5 text-[11px] font-bold text-blue-300 ring-1 ring-blue-500/30">
                📸 ภาพใช้งานจริง • ฟาร์มพร้อมกันได้จริง 15–100 จอ
              </span>
              <h2 className="mt-2 text-lg font-bold text-white sm:text-xl">
                เปิดหลายจอ จัดเรียงอัตโนมัติ เฝ้าระวังหลุด &amp; เลือก Top 20 เกมฮิตในหน้าต่างเดียว
              </h2>
            </div>
            <div className="flex flex-wrap gap-2 text-[11px] font-semibold">
              <span className="rounded-lg bg-emerald-500/15 px-2.5 py-1 text-emerald-300">● ซ่อน RAM เบื้องหลังได้</span>
              <span className="rounded-lg bg-cyan-500/15 px-2.5 py-1 text-cyan-300">☁️ Cloud Sync E2EE</span>
              <span className="rounded-lg bg-amber-500/15 px-2.5 py-1 text-amber-300">🛡 กันหลุด + Security</span>
            </div>
          </div>
          <div className="overflow-hidden rounded-xl border border-slate-700/80 bg-[#0b0e14]">
            <img
              src="/images/showcase-multi.jpg"
              alt="ตัวอย่างการใช้งานจริง Roblox Auto Rejoiner เปิดหลายจอ จัดเรียงหน้าต่างอัตโนมัติ และควบคุม RAM ในโปรแกรมเดียว"
              className="w-full object-cover"
              loading="eager"
            />
          </div>
        </div>
      </section>

      {/* Features */}
      <section className="mt-12 grid gap-5 sm:grid-cols-2">
        {features.map((f) => (
          <div
            key={f.title}
            className="rounded-2xl border border-slate-800 bg-[#151922] p-6 transition hover:border-slate-700"
          >
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-800/80">
              {f.icon}
            </div>
            <h3 className="mt-4 text-base font-bold text-white">{f.title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{f.desc}</p>
          </div>
        ))}
      </section>

      {/* Pricing */}
      <section className="mt-14">
        <div className="text-center">
          <h2 className="text-2xl font-bold text-white">แพ็กเกจสมาชิก</h2>
          <p className="mt-1 text-sm text-slate-400">
            ทดลองใช้งานฟรี 7 วันทันทีเมื่อสมัคร • เติมวันเพิ่มผ่าน PromptPay อัตโนมัติ 24 ชม. (1 คีย์ / 1 เครื่องเท่านั้น)
          </p>
        </div>

        <div className="mt-7 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {/* Free 7-Day Trial Card */}
          <div className="flex flex-col justify-between rounded-2xl border border-emerald-500/50 bg-gradient-to-b from-emerald-950/30 to-[#151922] p-6">
            <div>
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold text-emerald-300">ทดลองใช้งานฟรี</h3>
                <span className="rounded-full bg-emerald-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
                  ฟรี
                </span>
              </div>
              <div className="mt-4 flex items-baseline gap-1">
                <span className="text-3xl font-extrabold text-emerald-400">0</span>
                <span className="text-sm text-slate-400">บาท / 7 วัน</span>
              </div>
              <p className="mt-2 text-sm text-slate-400">ลองใช้งานครบทุกฟีเจอร์ได้ฟรีทันที 7 วันเต็ม</p>
              <ul className="mt-4 space-y-2 text-xs text-slate-300">
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" /> 1 คีย์ ใช้ได้ 1 เครื่องเท่านั้น (ล็อก HWID)
                </li>
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" /> จำกัด 1 บัญชี / 1 สิทธิ์
                </li>
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" /> ไม่ต้องโอนเงินก่อน
                </li>
              </ul>
            </div>
            <button
              onClick={handleClaimTrial}
              disabled={claimingTrial}
              className={`mt-6 w-full rounded-xl py-2.5 text-sm font-bold transition cursor-pointer disabled:opacity-50 ${
                isLoggedIn && trialEligible === false
                  ? "border border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
                  : "bg-emerald-600 text-white hover:bg-emerald-500"
              }`}
            >
              {claimingTrial
                ? "กำลังเปิดสิทธิ์..."
                : isLoggedIn
                  ? trialEligible === false
                    ? "รับสิทธิ์แล้ว — ดูคีย์ในแดชบอร์ด"
                    : "กดรับสิทธิ์ทดลองฟรี 7 วันทันที"
                  : "สมัครรับสิทธิ์ทดลองฟรี 7 วัน"}
            </button>
          </div>

          {(plans.length
            ? plans
            : [
                { id: "1", name: "แพ็กเกจ 30 วัน", description: "1 คีย์ ใช้ได้ 1 เครื่อง • ครบทุกฟีเจอร์ + อัปเดตฟรี", duration_days: 30, price_thb: 49 },
                { id: "2", name: "แพ็กเกจ 90 วัน", description: "1 คีย์ ใช้ได้ 1 เครื่อง • สุดคุ้ม ประหยัดกว่าเดิม", duration_days: 90, price_thb: 99 },
                { id: "3", name: "แพ็กเกจ 365 วัน (รายปี)", description: "1 คีย์ ใช้ได้ 1 เครื่อง • สายฟาร์มยาว 1 ปีเต็ม คุ้มที่สุด", duration_days: 365, price_thb: 149 },
              ]
          ).map((plan, idx) => (
            <div
              key={plan.id}
              className={`flex flex-col justify-between rounded-2xl border p-6 ${
                idx === 2
                  ? "border-blue-500/60 bg-gradient-to-b from-blue-950/30 to-[#151922] shadow-xl shadow-blue-900/15"
                  : "border-slate-800 bg-[#151922]"
              }`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-bold text-white">{plan.name}</h3>
                  {idx === 2 && (
                    <span className="rounded-full bg-blue-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
                      คุ้มที่สุด
                    </span>
                  )}
                </div>
                <div className="mt-4 flex items-baseline gap-1">
                  <span className="text-3xl font-extrabold text-white">{plan.price_thb}</span>
                  <span className="text-sm text-slate-400">บาท / {plan.duration_days} วัน</span>
                </div>
                <p className="mt-2 text-sm text-slate-400">{plan.description}</p>
                <ul className="mt-4 space-y-2 text-xs text-slate-300">
                  <li className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> 1 คีย์ ใช้ได้ 1 เครื่องเท่านั้น (ล็อก HWID)
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> ไม่จำกัดจำนวนจอ Roblox ในเครื่องเดียว
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> Auto-Update เวอร์ชันใหม่อัตโนมัติ
                  </li>
                </ul>
              </div>
              <button
                onClick={() => navigate(isLoggedIn ? "topup" : "register")}
                className={`mt-6 w-full rounded-xl py-2.5 text-sm font-bold transition cursor-pointer ${
                  idx === 2
                    ? "bg-blue-600 text-white hover:bg-blue-500"
                    : "bg-slate-800 text-slate-200 hover:bg-slate-700"
                }`}
              >
                เลือกแพ็กเกจนี้
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
