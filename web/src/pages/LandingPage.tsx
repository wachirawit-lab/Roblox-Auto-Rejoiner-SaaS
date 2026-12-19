import { useEffect, useRef, useState } from "react";
import {
  Bell,
  BookOpen,
  CheckCircle2,
  Cloud,
  Cpu,
  Crown,
  Download,
  EyeOff,
  Gamepad2,
  Gift,
  KeyRound,
  Layers,
  Lock,
  Monitor,
  Play,
  ServerOff,
  ShieldCheck,
  Sparkles,
  VolumeX,
  Zap,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { supabase } from "../lib/supabase";
import type { RouteName } from "../components/Navbar";

interface Plan {
  id: string;
  name: string;
  description: string;
  duration_days: number;
  price_thb: number;
  kind?: string;
}

interface LandingProps {
  navigate: (r: RouteName) => void;
  isLoggedIn: boolean;
}

export function LandingPage({ navigate, isLoggedIn }: LandingProps) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [trialEligible, setTrialEligible] = useState<boolean | null>(null);
  const [claimingTrial, setClaimingTrial] = useState(false);
  const [trialError, setTrialError] = useState("");
  const [trialMsg, setTrialMsg] = useState("");
  const [promoPlaying, setPromoPlaying] = useState(false);
  const promoVideoRef = useRef<HTMLVideoElement | null>(null);

  function handlePlayPromo() {
    const vid = promoVideoRef.current;
    if (!vid) return;
    vid.play().catch(() => {});
    setPromoPlaying(true);
  }

  useEffect(() => {
    supabase
      .from("plans")
      .select("id,name,description,duration_days,price_thb,kind")
      .eq("is_active", true)
      .order("sort_order", { ascending: true })
      .then(({ data, error }) => {
        if (data && !error) {
          setPlans((data as Plan[]).filter((p) => (p.kind || "license") !== "vip_addon"));
          return;
        }
        supabase
          .from("plans")
          .select("id,name,description,duration_days,price_thb")
          .eq("is_active", true)
          .order("sort_order", { ascending: true })
          .then(({ data: fallback }) => {
            if (fallback) setPlans(fallback as Plan[]);
          });
      });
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
      title: "โหมด 100 จอ, ล้าง RAM อัจฉริยะ & สุ่มคลิกหลบปุ่ม",
      desc: "ประหยัด RAM สูงสุด (~217 MB/จอ, 5 FPS) ล้าง RAM เฉพาะเมื่อเกิน 75% กันเครื่องหน่วง พร้อมสุ่มคลิกจุดว่างปลอดภัยไม่โดนปุ่ม/HUD",
    },
    {
      icon: <Bell className="h-5 w-5 text-sky-400" />,
      title: "แจ้งเตือน Telegram + กด Verify บนมือถือได้เลย & โหมดตอนนอน",
      desc: "ข้อความทั่วไปส่งเงียบ เสียงดังเฉพาะ Verify/Error แตะปุ่มใน Telegram เปิดกดยืนยันผ่านมือถือได้ทันที พร้อม Night Mode พักจอที่ติดตอนนอน",
    },
    {
      icon: <Zap className="h-5 w-5 text-amber-400" />,
      title: "อ่านยอดเพชร (Gem OCR) + เติมวัน PromptPay + VIP 49฿",
      desc: "อ่านเพชรฟ้าอัตโนมัติพร้อมขยายจอเฉพาะตอนสแกน, Login Gmail, ตรวจสลิป SlipOK 3 วินาที และเปิด VIP ใช้ได้ทุกฟีเจอร์เพิ่มได้เพียง 49 บาท/เดือน",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl px-4 py-12">
      {/* Hero */}
      <section className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-8 text-center sm:p-14">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3.5 py-1 text-xs font-semibold text-emerald-300">
          🎁 สมัครสมาชิกวันนี้ ทดลองใช้ SAAS ฟรี 7 วันทันที! • Windows 10 / 11
        </span>
        <div className="mt-4 inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-4 py-1 text-xs font-bold tracking-wide text-cyan-200">
          <span>SAAS</span>
          <span className="text-slate-500">•</span>
          <span className="font-medium text-slate-300">Roblox Smart Auto-rejoin &amp; Account System</span>
        </div>
        <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-white sm:text-5xl">
          SAAS โปรแกรมบอทฟาร์ม Roblox หลายจออัตโนมัติ
          <span className="block bg-gradient-to-r from-blue-400 to-cyan-300 bg-clip-text text-transparent">
            คุมครบทุกอย่างในโปรแกรมเดียว รองรับ 100 จอ
          </span>
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-slate-400 sm:text-base">
          <strong className="text-slate-200">SAAS - Roblox Smart Auto-rejoin &amp; Account System</strong> ผสาน Roblox Account Manager ไว้ในตัวเดียว: โหลด/อัปเดต RAM จาก GitHub, ค้นหาเกม Top 20, ตัวหลัก Join + ตัวอื่น Follow,
          โหมด 100 จอ + Setup Pagefile, ปิดเสียงทุกจอ, ปกป้องจอ Human Verification และแจ้งเตือน Telegram ครบจบในหน้าต่างเดียว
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
          <a
            href="https://discord.gg/uqB98J8DM"
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-2 rounded-xl bg-[#5865F2] px-6 py-3 text-sm font-bold text-white shadow-lg shadow-[#5865F2]/25 transition hover:bg-[#4752C4]"
          >
            <svg className="h-4 w-4 fill-current" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z" />
            </svg>
            เข้า Discord ร้านค้า &amp; ซัพพอร์ต
          </a>
        </div>
      </section>

      {/* Live Product Showcase / Promo Video */}
      <section className="mt-10">
        <div className="overflow-hidden rounded-2xl border border-slate-800 bg-gradient-to-b from-[#171d29] to-[#11151f] p-4 shadow-2xl shadow-blue-950/30 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/15 px-3 py-0.5 text-[11px] font-bold text-cyan-300 ring-1 ring-cyan-500/30">
                🎬 วิดีโอแนะนำ SAAS • ตัวอย่างการใช้งานจริง &amp; การตั้งค่ากันแบน
              </span>
              <h2 className="mt-2 text-lg font-bold text-white sm:text-xl">
                ชมตัวอย่างการใช้งาน SAAS เปิดหลายจอ ตั้งค่ากันแบน &amp; เฝ้าระวังหลุด 24 ชม.
              </h2>
              <p className="mt-1 text-xs text-slate-400 sm:text-sm">
                ครบในคลิปเดียว: วิธีติดตั้งและโหลด RAM, ตัวหลัก Join + ตัวรอง Follow, โหมดสลับกะลดความเสี่ยง, ปกป้องจอ Human Verification และแจ้งเตือน Telegram กดยืนยันจากมือถือได้ทันที
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold">
              <span className="rounded-lg bg-emerald-500/15 px-2.5 py-1 text-emerald-300">● รองรับสูงสุด 100 จอ</span>
              <span className="rounded-lg bg-cyan-500/15 px-2.5 py-1 text-cyan-300">☁️ Cloud Sync E2EE</span>
              <button
                onClick={() => navigate("guide")}
                className="inline-flex items-center gap-1 rounded-lg border border-blue-500/40 bg-blue-500/15 px-2.5 py-1 text-blue-200 transition hover:bg-blue-500/25 cursor-pointer"
              >
                <BookOpen className="h-3.5 w-3.5" /> คู่มือวิดีโอ 5 ตอน
              </button>
            </div>
          </div>
          <div className="relative overflow-hidden rounded-xl border border-slate-700/80 bg-[#0b0e14] aspect-video">
            <video
              ref={promoVideoRef}
              src="/videos/saas-promo.mp4"
              poster="/videos/saas-promo.jpg"
              controls
              playsInline
              preload="metadata"
              onPlay={() => setPromoPlaying(true)}
              onPause={() => setPromoPlaying(false)}
              onEnded={() => setPromoPlaying(false)}
              className="h-full w-full object-cover"
            />
            {!promoPlaying && (
              <button
                type="button"
                onClick={handlePlayPromo}
                aria-label="เล่นวิดีโอแนะนำ SAAS และตัวอย่างการตั้งค่า"
                className="group absolute inset-0 flex flex-col items-center justify-center bg-slate-950/35 transition hover:bg-slate-950/20 cursor-pointer"
              >
                <span className="flex h-20 w-20 items-center justify-center rounded-full border-2 border-cyan-300/80 bg-cyan-500/90 text-slate-950 shadow-2xl shadow-cyan-500/40 transition group-hover:scale-110 group-hover:bg-cyan-400">
                  <Play className="ml-1 h-9 w-9 fill-current" />
                </span>
                <span className="mt-4 rounded-full border border-slate-700/80 bg-slate-950/85 px-4 py-1.5 text-xs font-bold text-white shadow-lg backdrop-blur sm:text-sm">
                  กดเล่นวิดีโอแนะนำ SAAS &amp; ตัวอย่างการตั้งค่า (มีเสียงพากย์ไทย)
                </span>
              </button>
            )}
          </div>
          <div className="mt-4 grid gap-2.5 text-xs sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800/90 bg-slate-900/60 px-3.5 py-2.5">
              <p className="font-bold text-blue-300">🎮 คุมครบจบในแอป SAAS</p>
              <p className="mt-0.5 text-slate-400">โหลด/อัปเดต RAM + แก้การตั้งค่าจากหน้าจอเดียว</p>
            </div>
            <div className="rounded-xl border border-slate-800/90 bg-slate-900/60 px-3.5 py-2.5">
              <p className="font-bold text-emerald-300">⚡ รีดสเปคเปิด 15–100 จอ</p>
              <p className="mt-0.5 text-slate-400">ล็อก 15 FPS + ปิดเสียงทุกจอ + เพิ่ม Pagefile 64GB</p>
            </div>
            <div className="rounded-xl border border-slate-800/90 bg-slate-900/60 px-3.5 py-2.5">
              <p className="font-bold text-amber-300">🤖 เฝ้าระวังหลุด 24 ชม.</p>
              <p className="mt-0.5 text-slate-400">ไม่ปิดจอ Verify ทิ้ง + แจ้งเตือน Telegram ทันที</p>
            </div>
            <div className="rounded-xl border border-slate-800/90 bg-slate-900/60 px-3.5 py-2.5">
              <p className="font-bold text-cyan-300">🔐 เข้ารหัส 100%</p>
              <p className="mt-0.5 text-slate-400">เข้ารหัสจากเครื่องคุณ แม้แต่ Admin ก็ดูไม่ได้</p>
            </div>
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

      {/* Complete Function Breakdown */}
      <section className="mt-14">
        <div className="text-center">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-1 text-xs font-semibold text-indigo-300">
            <Sparkles className="h-3.5 w-3.5" /> ฟีเจอร์ระดับมืออาชีพสำหรับสายฟาร์ม &amp; ร้านรับฟาร์ม
          </span>
          <h2 className="mt-3 text-2xl font-extrabold text-white sm:text-3xl">
            ฟังก์ชันจัดเต็มทุกมิติ — ซื้อตัวเดียวจบ ไม่ต้องต่อหลายโปรแกรม
          </h2>
          <p className="mx-auto mt-2 max-w-2xl text-sm text-slate-400">
            ทุกฟังก์ชันออกแบบจากปัญหาจริงของคนเปิด Roblox หลายสิบจอ เพื่อให้เปิดทิ้งไว้ข้ามวันข้ามคืนได้อย่างเสถียรที่สุด
          </p>
        </div>

        <div className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-blue-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-500/15 text-blue-400">
              <Layers className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">Managed RAM Engine ในตัว</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• ติดตั้งและอัปเดต RAM จาก GitHub ในคลิกเดียว (ตั้งค่า Repo เองได้)</li>
              <li>• แก้ไข <code className="text-slate-300">RAMSettings.ini</code> ได้โดยตรงจากหน้าแอป</li>
              <li>• <strong className="text-slate-200">ซ่อนหน้าต่าง RAM แบบโปร่งใส</strong> ทำงานเบื้องหลัง ไม่บังจอ</li>
              <li>• เพิ่ม/ลบไอดี, เปิด Browser และ Reset Multi-Roblox ในปุ่มเดียว</li>
            </ul>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-emerald-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
              <VolumeX className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">รีดสเปค 15–100 จอลื่นไม่เด้ง</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• โหมด Preset ลดกราฟิกต่ำสุด + จำกัด 15 FPS ลดกิน CPU/GPU</li>
              <li>• <strong className="text-slate-200">ปิดเสียงดนตรีและเอฟเฟกต์ทุกหน้าต่าง</strong> ผ่าน Volume Mixer</li>
              <li>• วิเคราะห์สเปคเครื่องคำนวณ <strong className="text-slate-200">จำนวนจอสูงสุดที่รันไหว</strong></li>
              <li>• ปุ่มตั้งค่า SSD Pagefile (16 / 32 / 64 GB) + Auto-Trim RAM</li>
            </ul>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-purple-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-purple-500/15 text-purple-400">
              <Gamepad2 className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">Top 20 เกมฮิต + โหมด Follow</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• โหลดรายชื่อ <strong className="text-slate-200">Top 20 เกมยอดนิยม</strong> พร้อมค้นหาและเพิ่มเกมเอง</li>
              <li>• โหมด <strong className="text-slate-200">ตัวหลัก Join Server + ตัวอื่น Follow ตาม</strong> อัตโนมัติ</li>
              <li>• รองรับ Private Server Link / Job ID และจำค่าเข้า RAM ถาวร</li>
              <li>• จัดเรียงหน้าต่างหรือย่อหน้าต่างทั้งหมดอัตโนมัติไม่เกะกะ</li>
            </ul>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-amber-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber-500/15 text-amber-400">
              <Monitor className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">เฝ้าระวังหลุด &amp; ข้ามไอดีแบน</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• ตรวจหลุดแม่นยำ แยก Teleport ออกจากหลุดจริง ไม่ปิดจอมั่ว</li>
              <li>• ผูก <strong className="text-slate-200">UserID–PID รายไอดี</strong> ป้องกันจอซ้ำ Error 276</li>
              <li>• ตรวจจับและ <strong className="text-slate-200">ข้ามไอดีที่โดนแบนอัตโนมัติ</strong> รอบนั้นไม่ค้างลูป</li>
              <li>• ถ้าต้อง Login ใหม่ จะขึ้นถามเพียงครั้งเดียวแล้วจำสถานะทันที</li>
            </ul>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-rose-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-rose-500/15 text-rose-400">
              <Bell className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">จับ Security + Telegram 3 โหมด</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• พบ Human Verification จะหยุดรอ, ดึงจอขึ้นหน้าสุด + เสียงเตือน</li>
              <li>• แจ้งเตือน Telegram เลือกได้ 3 โหมด: ทุก Action / Error / Security</li>
              <li>• ตั้งเวลา Wait PID Timeout เองได้ แก้จอค้างและกู้คืนอัตโนมัติ</li>
              <li>• อัปเดตโปรแกรมเวอร์ชันใหม่แบบ 1 คลิก ติดตั้งและเปิดต่อให้อัตโนมัติ</li>
            </ul>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-[#141821] p-5 transition hover:border-cyan-500/40">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-400">
              <Cloud className="h-5 w-5" />
            </div>
            <h3 className="mt-3.5 text-base font-bold text-white">ระบบบัญชี, เติมเงิน &amp; Cloud Sync</h3>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-slate-400">
              <li>• Login ผ่าน Email หรือ Gmail ได้จากในตัวโปรแกรมทันที</li>
              <li>• สร้าง QR PromptPay + ตรวจสลิป SlipOK อนุมัติวันใน 3 วินาที</li>
              <li>• Backup &amp; Restore ค่า RAM + SAAS ข้ามเครื่องผ่าน Cloud Sync</li>
              <li>• รองรับหลาย License Key และ Reset HWID ออนไลน์ได้เอง</li>
            </ul>
          </div>
        </div>
      </section>

      {/* End-to-End Encryption 100% Security Section */}
      <section className="mt-14 overflow-hidden rounded-3xl border border-emerald-500/30 bg-gradient-to-br from-[#0f1f1c] via-[#121923] to-[#11151f] p-6 shadow-2xl shadow-emerald-950/20 sm:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-1 text-xs font-bold text-emerald-300">
              <ShieldCheck className="h-4 w-4" />
              END-TO-END ENCRYPTION GUARANTEE • เข้ารหัสปลอดภัย 100%
            </div>
            <h2 className="mt-3 text-2xl font-extrabold leading-tight text-white sm:text-3xl">
              ข้อมูลของคุณถูกเข้ารหัสความปลอดภัยสูง{" "}
              <span className="text-emerald-400">แม้แต่ Admin เองก็ไม่สามารถเข้าถึงข้อมูลได้</span>
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-300">
              เราออกแบบระบบ Cloud Sync และการจัดเก็บข้อมูลทั้งหมดโดยยึดหลัก{" "}
              <strong className="text-white">การเข้ารหัสข้อมูลแบบ End-to-End Encryption (E2EE)</strong>{" "}
              ข้อมูลบัญชี การตั้งค่า RAM และรหัสลับของคุณจะถูกเข้ารหัสบนเครื่องของคุณเอง 100% ก่อนส่งออกจากเครื่อง
              เซิร์ฟเวอร์เก็บเพียงข้อมูลที่ถูกเข้ารหัสแล้ว (Ciphertext) ที่ไม่มีใครเปิดอ่านได้
            </p>
          </div>
          <div className="shrink-0 rounded-2xl border border-emerald-500/30 bg-emerald-950/40 px-5 py-4 text-center lg:w-64">
            <Lock className="mx-auto h-8 w-8 text-emerald-400" />
            <p className="mt-2 text-sm font-extrabold text-white">AES-256-GCM + DPAPI</p>
            <p className="mt-1 text-xs text-emerald-300/90">
              PBKDF2-HMAC-SHA256 • 600,000 รอบ
            </p>
            <p className="mt-2 border-t border-emerald-500/20 pt-2 text-[11px] text-slate-300">
              ไม่มี Admin Master Key • ไม่มี Backdoor
            </p>
          </div>
        </div>

        <div className="mt-7 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-emerald-500/20 bg-[#0d141b]/90 p-4">
            <div className="flex items-center gap-2 text-sm font-bold text-emerald-300">
              <KeyRound className="h-4 w-4 shrink-0" /> เข้ารหัสก่อนส่งทุกครั้ง
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              ข้อมูลทุกชุดถูกเข้ารหัสบนเครื่องด้วย <strong className="text-slate-200">AES-256-GCM</strong>{" "}
              และอนุพันธ์คีย์ด้วย <strong className="text-slate-200">PBKDF2 600,000 รอบ</strong>{" "}
              พร้อม Salt สุ่มเฉพาะไฟล์
            </p>
          </div>

          <div className="rounded-2xl border border-emerald-500/20 bg-[#0d141b]/90 p-4">
            <div className="flex items-center gap-2 text-sm font-bold text-emerald-300">
              <EyeOff className="h-4 w-4 shrink-0" /> Passphrase ไม่ออกจากเครื่อง
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              <strong className="text-slate-200">Sync Passphrase</strong> ไม่เคยถูกส่งขึ้น Server หรือบันทึกใน Database
              ดังนั้นแม้แต่ Admin หรือคนที่มีสิทธิ์เข้าถึงฐานข้อมูลก็เปิดดูไม่ได้
            </p>
          </div>

          <div className="rounded-2xl border border-emerald-500/20 bg-[#0d141b]/90 p-4">
            <div className="flex items-center gap-2 text-sm font-bold text-emerald-300">
              <ShieldCheck className="h-4 w-4 shrink-0" /> ผูก User-Bound AAD + SHA-256
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              ผูกข้อมูลเข้ารหัสเข้ากับ User ID ของคุณ (AAD) ป้องกันการสวมรอยหรือปลอมแปลงแพ็กเกจ พร้อมตรวจ{" "}
              <strong className="text-slate-200">SHA-256 Integrity</strong> ก่อนกู้คืนเสมอ
            </p>
          </div>

          <div className="rounded-2xl border border-emerald-500/20 bg-[#0d141b]/90 p-4">
            <div className="flex items-center gap-2 text-sm font-bold text-emerald-300">
              <ServerOff className="h-4 w-4 shrink-0" /> Windows DPAPI + Supabase RLS
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">
              Session ในเครื่องล็อกด้วย <strong className="text-slate-200">Windows DPAPI</strong> เฉพาะบัญชี Windows ของคุณ
              และฐานข้อมูลกั้นสิทธิ์ด้วย <strong className="text-slate-200">Row Level Security (RLS)</strong> + Rate Limit
            </p>
          </div>
        </div>

        <div className="mt-5 flex flex-col gap-3 rounded-xl border border-emerald-500/20 bg-slate-950/60 px-4 py-3 text-xs text-slate-300 sm:flex-row sm:items-center sm:justify-between">
          <p className="leading-relaxed">
            <strong className="text-emerald-300">หมายเหตุความโปร่งใส 100%:</strong> เพราะระบบไม่เก็บรหัสลับของคุณไว้ที่เซิร์ฟเวอร์{" "}
            <strong className="text-white">Admin จึงไม่สามารถเปิดดูหรือกู้คืน Sync Passphrase ให้คุณได้</strong>{" "}
            กรุณาจดจำ Passphrase ของคุณไว้ให้ดี เพื่อความปลอดภัยสูงสุดของไอดีของคุณเอง
          </p>
          <button
            onClick={() => navigate(isLoggedIn ? "dashboard" : "register")}
            className="shrink-0 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-emerald-500"
          >
            {isLoggedIn ? "ไปที่ Dashboard ของฉัน" : "สมัครใช้งานอย่างมั่นใจ ฟรี 7 วัน"}
          </button>
        </div>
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
                { id: "1", name: "แพ็กเกจ 30 วัน", description: "1 คีย์ ใช้ได้ 1 เครื่อง • ครบทุกฟีเจอร์ + อัปเดตฟรี", duration_days: 30, price_thb: 29 },
                { id: "2", name: "แพ็กเกจ 90 วัน", description: "1 คีย์ ใช้ได้ 1 เครื่อง • สุดคุ้ม ประหยัดกว่าเดิม", duration_days: 90, price_thb: 60 },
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

        {/* Human-friendly VIP Add-on callout */}
        <div className="mt-6 rounded-2xl border border-amber-500/40 bg-gradient-to-r from-amber-950/40 via-[#151922] to-[#151922] p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1.5">
              <div className="inline-flex items-center gap-2 text-base font-extrabold text-amber-300">
                <Crown className="h-5 w-5" />
                VIP ใช้ได้ทุกฟีเจอร์ — เพิ่มเพียง 49 บาท / เดือน
              </div>
              <p className="text-xs leading-relaxed text-slate-300 sm:text-sm">
                ต่อแยกจากการซื้อ Serial Key ใช้ได้ทุกเครื่องในบัญชีเดียว: สลับกดยืนยัน Verify หลายจอต่อเนื่องบนมือถือ,
                ดูสถานะฟาร์มพร้อมกันได้ถึง 10 เครื่องอัปเดตไวทุก 30 วินาที, กราฟยอดเพชรย้อนหลัง 30 วัน, อ่านเพชรทุก 15 นาที
                และตั้งเวลาพักตอนนอนแยกตามกลุ่มไอดี
              </p>
            </div>
            <button
              onClick={() => navigate(isLoggedIn ? "topup" : "register")}
              className="shrink-0 rounded-xl bg-amber-500 px-5 py-2.5 text-sm font-extrabold text-slate-950 transition hover:bg-amber-400 cursor-pointer"
            >
              เปิด VIP 49 บาท/เดือน
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
