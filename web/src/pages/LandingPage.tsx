import { useEffect, useState } from "react";
import { Bell, CheckCircle2, Cpu, Download, ShieldCheck, Zap } from "lucide-react";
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

  useEffect(() => {
    supabase
      .from("plans")
      .select("id,name,description,duration_days,price_thb")
      .eq("is_active", true)
      .order("sort_order", { ascending: true })
      .then(({ data }) => {
        if (data) setPlans(data as Plan[]);
      });
  }, []);

  const features = [
    {
      icon: <ShieldCheck className="h-5 w-5 text-emerald-400" />,
      title: "เฝ้าระวังหลุด & กันเปิดซ้ำ Error 273",
      desc: "ผูก PID + UserID รายไอดี ตรวจจับหลุด/แครช/AFK 278 อัตโนมัติ แยกการ Teleport ย้ายแมพออกจากหลุดจริง",
    },
    {
      icon: <Cpu className="h-5 w-5 text-cyan-400" />,
      title: "รีด RAM & GPU เปิดได้ 10–16 จอ",
      desc: "โหมดกราฟิกต่ำสุด 15 FPS + ปิดเสียง + ล้าง RAM อัตโนมัติทุก 60 วิ + พับจอและจัดเรียงแถวละ 5–10 จอ",
    },
    {
      icon: <Bell className="h-5 w-5 text-sky-400" />,
      title: "แจ้งเตือน Telegram ทุก Action ราย ID",
      desc: "รู้ทันทีจากมือถือเมื่อไอดีหลุด, Auto-Rejoin สำเร็จ, หรือขึ้นหน้ายืนยัน Security",
    },
    {
      icon: <Zap className="h-5 w-5 text-amber-400" />,
      title: "เติมวัน PromptPay อัตโนมัติ 24 ชม.",
      desc: "สแกนจ่ายพร้อมเพย์ อัปโหลดสลิป ตรวจสอบผ่าน SlipOK และรับ License Key ใช้งานได้ทันทีภายใน 3 วินาที",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl px-4 py-12">
      {/* Hero */}
      <section className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-8 text-center sm:p-14">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-500/30 bg-blue-500/10 px-3.5 py-1 text-xs font-semibold text-blue-300">
          Auto-Updater ผ่าน GitHub Releases • รองรับ Windows 10 / 11
        </span>
        <h1 className="mt-5 text-3xl font-extrabold tracking-tight text-white sm:text-5xl">
          ระบบฟาร์ม Roblox หลายจออัตโนมัติ
          <span className="block bg-gradient-to-r from-blue-400 to-cyan-300 bg-clip-text text-transparent">
            เสถียร ประหยัด RAM ไม่กลัวหลุด
          </span>
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-slate-400 sm:text-base">
          ทำงานร่วมกับ Roblox Account Manager โดยตรง ปิดจอเก่าก่อน Rejoin, ตรวจจับหลุด/แครชแบบ Teleport-Safe,
          ล้าง RAM อัตโนมัติ, จัดเรียงหน้าต่าง และส่งแจ้งเตือน Telegram ครบทุกไอดี
        </p>

        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => navigate(isLoggedIn ? "topup" : "register")}
            className="rounded-xl bg-blue-600 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition hover:bg-blue-500 cursor-pointer"
          >
            {isLoggedIn ? "เติมวันใช้งานทันที" : "สมัครสมาชิก & เริ่มใช้งาน"}
          </button>
          <button
            onClick={() => navigate(isLoggedIn ? "dashboard" : "login")}
            className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/70 px-6 py-3 text-sm font-semibold text-slate-200 transition hover:bg-slate-800 cursor-pointer"
          >
            <Download className="h-4 w-4" />
            {isLoggedIn ? "ไปที่แดชบอร์ด & ดาวน์โหลด" : "เข้าสู่ระบบสมาชิก"}
          </button>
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
            ชำระเงินผ่าน PromptPay พร้อมตรวจสลิปอัตโนมัติ เปิดใช้งานทันทีตลอด 24 ชม.
          </p>
        </div>

        <div className="mt-7 grid gap-5 md:grid-cols-3">
          {(plans.length
            ? plans
            : [
                { id: "1", name: "แพ็กเกจทดลอง 7 วัน", description: "ทดลองเปิดหลายจอครบทุกฟีเจอร์", duration_days: 7, price_thb: 49 },
                { id: "2", name: "แพ็กเกจรายเดือน (30 วัน)", description: "คุ้มสุดยอดนิยม อัปเดตฟรีตลอดเดือน", duration_days: 30, price_thb: 149 },
                { id: "3", name: "แพ็กเกจ 3 เดือน (90 วัน)", description: "ประหยัดกว่าเดิมสำหรับสายฟาร์มยาว", duration_days: 90, price_thb: 399 },
              ]
          ).map((plan, idx) => (
            <div
              key={plan.id}
              className={`flex flex-col justify-between rounded-2xl border p-6 ${
                idx === 1
                  ? "border-blue-500/60 bg-gradient-to-b from-blue-950/30 to-[#151922] shadow-xl shadow-blue-900/15"
                  : "border-slate-800 bg-[#151922]"
              }`}
            >
              <div>
                <div className="flex items-center justify-between">
                  <h3 className="text-base font-bold text-white">{plan.name}</h3>
                  {idx === 1 && (
                    <span className="rounded-full bg-blue-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
                      ยอดนิยม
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
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> ไม่จำกัดจำนวนจอ Roblox
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> Auto-Update เวอร์ชันใหม่อัตโนมัติ
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" /> รีเซ็ตเครื่อง (HWID) ได้เองบนหน้าเว็บ
                  </li>
                </ul>
              </div>
              <button
                onClick={() => navigate(isLoggedIn ? "topup" : "register")}
                className={`mt-6 w-full rounded-xl py-2.5 text-sm font-bold transition cursor-pointer ${
                  idx === 1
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
