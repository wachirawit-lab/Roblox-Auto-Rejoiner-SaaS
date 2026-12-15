import {
  Bell,
  BookOpen,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  KeyRound,
  ShieldAlert,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import type { RouteName } from "../components/Navbar";

interface GuidePageProps {
  navigate: (r: RouteName) => void;
  isLoggedIn: boolean;
}

export function GuidePage({ navigate, isLoggedIn }: GuidePageProps) {
  const steps = [
    {
      num: "1",
      icon: <Download className="h-5 w-5 text-emerald-400" />,
      title: "ติดตั้ง Roblox Account Manager (RAM) และ Roblox Auto Rejoiner",
      items: [
        "ดาวน์โหลดและแตกไฟล์ Roblox Account Manager (RAM) ไว้ในโฟลเดอร์ที่ต้องการ เช่น D:\\Roblox.Account.Manager",
        "เข้าสู่ระบบสมาชิก แล้วไปที่หน้า แดชบอร์ด เพื่อดาวน์โหลดตัวติดตั้ง RobloxAutoRejoiner_Setup_v1.0.1.exe",
        "หาก Windows ขึ้นหน้าต่างสีฟ้า \"Windows protected your PC\" ให้กด More info → Run anyway เพื่อติดตั้งตามปกติ",
      ],
      action: (
        <div className="mt-3 flex flex-wrap gap-2">
          <a
            href="https://github.com/ic3w0lf22/roblox-account-manager/releases"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-blue-500/60 hover:text-white"
          >
            <ExternalLink className="h-3.5 w-3.5 text-blue-400" />
            ดาวน์โหลด Roblox Account Manager (GitHub)
          </a>
          <button
            onClick={() => navigate(isLoggedIn ? "dashboard" : "register")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-emerald-500 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5" />
            {isLoggedIn ? "ไปหน้าดาวน์โหลด Setup.exe" : "สมัครรับฟรี 7 วัน & ดาวน์โหลด"}
          </button>
        </div>
      ),
    },
    {
      num: "2",
      icon: <KeyRound className="h-5 w-5 text-cyan-400" />,
      title: "ใส่ License Key และตั้งค่าโฟลเดอร์ RAM",
      items: [
        "คัดลอก License Key จากหน้า แดชบอร์ด (สมัครสมาชิกใหม่กดรับสิทธิ์ทดลองฟรี 7 วันได้ทันที)",
        "เปิดโปรแกรม Roblox Auto Rejoiner → กดปุ่ม Browse... ด้านบน เลือกโฟลเดอร์ที่มีไฟล์ Roblox Account Manager.exe",
        "กดปุ่ม วาง Key (หรือ Ctrl+V / คลิกขวา → วาง) ในช่อง License Key ด้านบน แล้วกด ยืนยัน Key",
        "ระบบจะผูกเครื่องอัตโนมัติ (1 คีย์ = 1 เครื่อง) และแสดงจำนวนวันคงเหลือ + วันเวลาหมดอายุให้เห็นทันที",
      ],
    },
    {
      num: "3",
      icon: <Wrench className="h-5 w-5 text-amber-400" />,
      title: "ตั้งค่า Multi-Roblox ไม่ให้เปิดหลายจอแล้วเด้งออก",
      items: [
        "ก่อนเริ่มเปิดหลายจอ แนะนำให้กดปุ่ม รีเซ็ต Multi-Roblox ด้านบนของโปรแกรม 1 ครั้ง",
        "ระบบจะเคลียร์ Roblox ที่ค้างใน Tray, แก้ไฟล์ RAMSettings.ini (ปิด AutoCloseLastProcess / เปิด EnableMultiRbx) และเปิด RAM ใหม่ให้อัตโนมัติ",
        "ตรวจสอบใน RAM ว่าได้เพิ่มบัญชี Roblox และตั้งค่า Place ID / Server เรียบร้อยแล้ว",
      ],
    },
    {
      num: "4",
      icon: <Cpu className="h-5 w-5 text-purple-400" />,
      title: "โหมด 100 จอ & คำนวณจำนวนหน้าจอสูงสุดตามสเปคเครื่อง",
      items: [
        "กดปุ่ม คำนวณจอสูงสุด (ปุ่มสีม่วงด้านบน) เพื่อให้โปรแกรมวิเคราะห์ RAM, Pagefile, CPU และ VRAM การ์ดจอของเครื่องคุณ",
        "กดปุ่ม Setup Pagefile / เพิ่ม Virtual RAM (16 / 32 / 64 GB) ในหัวข้อ 5 (หรือในหน้าต่างคำนวณจอสูงสุด) เพื่อขยาย Virtual RAM บน SSD — หลังปรับเสร็จแนะนำให้ Restart เครื่อง 1 ครั้ง",
        "เลื่อนแผงขวาไปหัวข้อ 5. ประหยัด RAM & โหมดเปิดหลายจอ แล้วกดปุ่ม โหมด 100 จอ (Lv1 + 15FPS + ปิดเสียง)",
        "ติ๊กถูก ล้าง RAM ส่วนเกินอัตโนมัติทุก 60 วิ และ พับจอ Roblox ลง Taskbar อัตโนมัติ เพื่อลดโหลดการ์ดจอและ VRAM สูงสุด",
        "ตั้งค่า หน่วงระหว่างไอดี 10–15 วินาที เพื่อให้เครื่องเปิดเกมทีละจออย่างเสถียรไม่ค้าง",
      ],
    },
    {
      num: "5",
      icon: <ShieldCheck className="h-5 w-5 text-emerald-400" />,
      title: "เปิดใช้งานเฝ้าระวังหลุดอัตโนมัติ (Auto-Reconnect)",
      items: [
        "ติ๊กเลือก Username ที่ต้องการในฝั่งซ้าย (หรือกด เลือกทั้งหมด)",
        "หากมีหน้าต่าง Roblox เปิดรันอยู่ก่อนแล้ว โปรแกรมจะตรวจจับสถานะ ออนไลน์ (PID ...) ให้อัตโนมัติโดยไม่เปิดซ้ำ",
        "กดปุ่ม เฝ้าระวังหลุดอัตโนมัติ (Auto-Reconnect) — ระบบจะตรวจจับหลุด/แครช/AFK 278/Error 273 แยกจากการ Teleport ย้ายแมพ และ Rejoin ให้เอง",
        "เมื่อไอดีใดขึ้นหน้าต่างยืนยันความเป็นมนุษย์ (Security) โปรแกรมจะหยุดรอพร้อมแจ้งเตือนให้คุณกดยืนยันด้วยตัวเอง จากนั้นจะทำงานต่ออัตโนมัติ",
      ],
    },
    {
      num: "6",
      icon: <Bell className="h-5 w-5 text-sky-400" />,
      title: "ตั้งค่าแจ้งเตือน Telegram ทุก Action ราย ID",
      items: [
        "สร้างบอทผ่าน @BotFather ใน Telegram เพื่อรับ Bot Token และดึงบอทเข้ากลุ่มเพื่อรับ Chat ID",
        "กรอก Bot Token และ Chat ID ในหัวข้อ 6. แจ้งเตือน Telegram (หรือเมนู ตั้งค่า → ตั้งค่า Telegram)",
        "กด ทดสอบส่ง เมื่อได้รับข้อความทดสอบ ระบบจะส่งแจ้งเตือนทุกครั้งที่ไอดีเข้าเกม, หลุด, Auto-Rejoin หรือขึ้น Security",
      ],
    },
  ];

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-10">
      <div className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-7">
        <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/40 bg-sky-500/10 px-3 py-1 text-xs font-semibold text-sky-300">
          <BookOpen className="h-3.5 w-3.5" /> คู่มือการตั้งค่าและเริ่มต้นใช้งาน
        </div>
        <h1 className="mt-3 text-2xl font-extrabold text-white sm:text-3xl">
          วิธีติดตั้งและตั้งค่า Roblox Auto Rejoiner
        </h1>
        <p className="mt-2 text-sm text-slate-400">
          ทำตามขั้นตอนด้านล่างครบ 6 ข้อ ใช้เวลาไม่เกิน 3 นาที พร้อมเปิดฟาร์มหลายจอแบบอัตโนมัติทันที
        </p>
      </div>

      <div className="space-y-4">
        {steps.map((s) => (
          <div
            key={s.num}
            className="rounded-2xl border border-slate-800 bg-[#151922] p-6 transition hover:border-slate-700"
          >
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-800">
                {s.icon}
              </div>
              <h2 className="text-base font-bold text-white">
                <span className="mr-1.5 text-sky-400">ขั้นตอนที่ {s.num}:</span>
                {s.title}
              </h2>
            </div>
            <ul className="mt-4 space-y-2 text-sm text-slate-300">
              {s.items.map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
            {s.action}
          </div>
        ))}
      </div>

      {/* Troubleshooting */}
      <div className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-6">
        <h2 className="flex items-center gap-2 text-base font-bold text-amber-300">
          <ShieldAlert className="h-5 w-5" /> วิธีแก้ปัญหาที่พบบ่อย (FAQ)
        </h2>
        <div className="mt-3 space-y-3 text-sm text-amber-100/90">
          <div>
            <strong className="text-white">• เปิดไอดีใหม่แล้วไอดีเก่าเด้งออก:</strong> กดปุ่ม{" "}
            <strong className="text-white">รีเซ็ต Multi-Roblox</strong> ด้านบนโปรแกรม 1 ครั้งเพื่อให้ RAM ถือ Multi-Roblox Mutex อย่างถูกต้อง
          </div>
          <div>
            <strong className="text-white">• เปิดหลายจอแล้ว RAM เต็มหรือแครช:</strong> เปิด{" "}
            <strong className="text-white">โหมด 100 จอ</strong> + พับจอลง Taskbar + แนะนำขยาย Windows Pagefile บน SSD เป็น 32–64 GB
          </div>
          <div>
            <strong className="text-white">• ย้ายเครื่องใช้งาน License Key:</strong> ไปที่หน้า{" "}
            <strong className="text-white">แดชบอร์ด</strong> แล้วกดปุ่ม <strong className="text-white">รีเซ็ตเครื่อง (HWID)</strong> เพื่อปลดล็อกเครื่องเดิมก่อนนำไปใส่เครื่องใหม่
          </div>
        </div>
      </div>
    </div>
  );
}
