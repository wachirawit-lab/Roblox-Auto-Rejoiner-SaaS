import { useEffect, useState } from "react";
import {
  Bell,
  BookOpen,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  Gamepad2,
  KeyRound,
  Layers,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import type { RouteName } from "../components/Navbar";

interface GuidePageProps {
  navigate: (r: RouteName) => void;
  isLoggedIn: boolean;
}

export function GuidePage({ navigate, isLoggedIn }: GuidePageProps) {
  const [latestVer, setLatestVer] = useState<string>("");
  const [downloadUrl, setDownloadUrl] = useState<string>("");

  useEffect(() => {
    fetch("/api/releases/latest")
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { release?: { version?: string; download_url?: string } } | null) => {
        if (d?.release?.version) setLatestVer(d.release.version);
        if (d?.release?.download_url) setDownloadUrl(d.release.download_url);
      })
      .catch(() => {});
  }, []);

  const verTag = latestVer ? `v${latestVer}` : "เวอร์ชันล่าสุด";

  const steps = [
    {
      num: "1",
      icon: <Download className="h-5 w-5 text-emerald-400" />,
      title: `ติดตั้ง Roblox Auto Rejoiner (${verTag}) และ RAM ในตัวเดียว`,
      items: [
        `ดาวน์โหลดและติดตั้งตัวติดตั้ง RobloxAutoRejoiner_Setup_${verTag}.exe จากหน้าแดชบอร์ด (หน้าต่างโปรแกรมเปิดเต็มจออัตโนมัติ)`,
        "หาก Windows ขึ้นหน้าต่างสีฟ้า \"Windows protected your PC\" ให้กด More info → Run anyway",
        "สำหรับ Roblox Account Manager (RAM): ไม่ต้องไปหาโหลดแยกเองได้ — เปิด Auto Rejoiner แล้วกดปุ่ม 'โหลด/อัปเดต RAM' เพื่อดาวน์โหลดจาก GitHub (ic3w0lf22/roblox-account-manager หรือเปลี่ยน Repo เองได้) ให้อัตโนมัติ พร้อมปกป้อง AccountData.json / RAMSettings.ini เดิมไม่ให้สูญหาย",
      ],
      action: (
        <div className="mt-3 flex flex-wrap gap-2">
          {downloadUrl && isLoggedIn && (
            <a
              href={downloadUrl}
              download
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-emerald-500"
            >
              <Download className="h-3.5 w-3.5" />
              ดาวน์โหลด Setup {verTag}
            </a>
          )}
          <button
            onClick={() => navigate(isLoggedIn ? "dashboard" : "register")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-bold text-white transition hover:bg-blue-500 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5" />
            {isLoggedIn ? "ไปหน้าแดชบอร์ด & คัดลอก Key" : "สมัครรับฟรี 7 วัน (รองรับ Gmail)"}
          </button>
          <a
            href="https://github.com/ic3w0lf22/roblox-account-manager/releases"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-blue-500/60 hover:text-white"
          >
            <ExternalLink className="h-3.5 w-3.5 text-blue-400" />
            GitHub Roblox Account Manager
          </a>
        </div>
      ),
    },
    {
      num: "2",
      icon: <KeyRound className="h-5 w-5 text-cyan-400" />,
      title: "เข้าสู่ระบบ (อีเมล / Gmail) & ยืนยัน License Key",
      items: [
        "เข้าสู่ระบบบนเว็บไซต์ได้ทั้งอีเมลทั่วไป (มีระบบลืมรหัสผ่านส่งลิงก์ตรงจากเว็บไซต์) หรือกด 'เข้าสู่ระบบด้วย Gmail (Google)'",
        "กดรับสิทธิ์ทดลองฟรี 7 วัน หรือเติมแพ็กเกจ PromptPay อัตโนมัติ (สามารถเลือกได้ว่าจะ 'ต่ออายุ Key เดิม' หรือ 'ซื้อ License Key ใหม่' สำหรับเพิ่มเครื่อง)",
        "คัดลอก License Key จากแดชบอร์ด → กดปุ่ม 'วาง Key' (รองรับ Ctrl+V / คลิกขวาแม้เปิดคีย์บอร์ดไทย) → กด 'ยืนยัน Key'",
        "สามารถกดปุ่ม 'อัปเดต' ในโปรแกรมเพื่อเช็กและติดตั้ง Auto Rejoiner เวอร์ชันใหม่ได้อัตโนมัติใน 1 คลิก",
      ],
    },
    {
      num: "3",
      icon: <Layers className="h-5 w-5 text-blue-400" />,
      title: "ตั้งค่า Managed RAM Engine & Multi-Roblox ใน Auto Rejoiner",
      items: [
        "กดปุ่ม '⚙ ตั้งค่า RAM' ด้านบนเพื่อปรับตั้งค่าใน RAMSettings.ini ได้โดยตรง (เปิด Multi Roblox, ปิด Auto Close Last Process, รีเฟรช Cookie, Unlock FPS, Delay, และ RAM Local WebServer API)",
        "ติ๊ก 'ซ่อนหน้าต่าง RAM' (หรือกดปุ่ม '👁 ซ่อน RAM / แสดง RAM') เพื่อให้ Auto Rejoiner คุม RAM อยู่เบื้องหลังได้โดยไม่รกหน้าจอ",
        "ก่อนเปิดหลายจอครั้งแรก แนะนำกด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้งเพื่อให้ RAM ถือ Multi-Roblox Mutex อย่างถูกต้อง",
        "จัดการไอดีจากในโปรแกรมเดียวได้ทันทีด้วยปุ่ม '+ เพิ่มไอดี', ปุ่ม '🌐' (เปิด Browser ของไอดี), หรือคลิกขวาที่ชื่อไอดี (Rejoin / เปิด Browser / Login ใหม่ / ลบไอดี)",
      ],
    },
    {
      num: "4",
      icon: <Gamepad2 className="h-5 w-5 text-teal-400" />,
      title: "เลือกเกม (Search / Top 20 / เพิ่มเอง), Private Server & โหมด Follow",
      items: [
        "ช่อง 'เลือก/ค้นหาเกม': กด ▼ เพื่อเลือกจาก Top 20 เกมที่มีคนเล่นมากที่สุดบน Roblox (โหลดอัปเดตสดอัตโนมัติ / กด '🔥 Top 20'), พิมพ์ชื่อเกมเพื่อค้นหาออนไลน์, หรือวางลิงก์ roblox.com/games/...",
        "กดปุ่ม '+ เพิ่มเกม' เพื่อเพิ่มรายชื่อเกม & Place ID ของคุณเองเก็บไว้ใน List (ระบบจำเกมที่เลือกไว้ให้ทุกครั้งที่เปิดโปรแกรม)",
        "วาง Private Server Link (https://www.roblox.com/share?code=...) ในช่อง Job ID / VIP Link แล้วกด 'ใส่ลง RAM' เพื่อบันทึกลง RAMSettings.ini ถาวร",
        "เลือกโหมด 'ตัวหลัก Join Server + ตัวอื่น Follow' โดยเลือกบัญชีตัวหลัก แล้วไอดีที่เหลือจะ Follow ตามเข้าเซิร์ฟเดียวกันอัตโนมัติ",
      ],
    },
    {
      num: "5",
      icon: <Cpu className="h-5 w-5 text-purple-400" />,
      title: "โหมด 100 จอ, คำนวณจอสูงสุด, Setup Pagefile & ปิดเสียงทุกจอ",
      items: [
        "กดปุ่ม 'คำนวณจอสูงสุด' เพื่อวิเคราะห์สเปคเครื่อง (RAM, Pagefile, CPU, GPU VRAM) ว่าเครื่องนี้เปิดได้กี่จอ",
        "กดปุ่ม 'Setup Pagefile / เพิ่ม Virtual RAM (16 / 32 / 64 GB)' เพื่อขยาย Virtual RAM บน SSD — หลังปรับเสร็จแนะนำให้ Restart เครื่อง 1 ครั้ง",
        "กดปุ่ม 'โหมด 100 จอ (Lv1 + 15FPS + ปิดเสียง)' และติ๊ก 'ปิดเสียงทุกหน้าต่าง Roblox อัตโนมัติ' (ปิดทั้งเสียงเพลงและเอฟเฟกต์ทุกจอผ่าน Windows Volume Mixer)",
        "เปิด 'ล้าง RAM ส่วนเกินอัตโนมัติทุก 60 วิ' และ 'พับจอ Roblox ลง Taskbar อัตโนมัติ' เพื่อลดโหลดการ์ดจอสูงสุด",
      ],
    },
    {
      num: "6",
      icon: <ShieldCheck className="h-5 w-5 text-emerald-400" />,
      title: "เฝ้าระวังหลุด (Auto-Reconnect), Security & หลุดล็อกอินอัตโนมัติ",
      items: [
        "หากมีหน้าต่าง Roblox เปิดอยู่ก่อนแล้ว ระบบจะจับคู่ PID + UserID ให้อัตโนมัติโดยไม่เปิดซ้ำ",
        "กด 'เฝ้าระวังหลุดอัตโนมัติ (Auto-Reconnect)' — ตรวจจับหลุด/แครช/Error 267/273/276/278/529 แยกจาก Teleport ย้ายแมพ (ตั้งเวลา 'รอ PID / เข้าเกมสูงสุด' ได้เอง ค่าเริ่มต้น 60 วิ)",
        "เมื่อไอดีขึ้นหน้า Security ยืนยันความเป็นมนุษย์ ระบบจะหยุดรอไม่ให้จอถัดไปเปิดชน พร้อมดึงหน้าต่างขึ้นมากดยืนยันและแจ้งเตือนทันที",
        "หากขึ้นแจ้งเตือน 'Invalid Authentication Ticket / Roblox signed you out' ระบบจะปิดกล่องเตือน RAM ให้อัตโนมัติ, ดึง RAM + กด Add Account เปิดหน้า Login ใหม่, และแสดงปุ่มกด Rejoin ต่อทันทีหลัง Login เสร็จ",
      ],
    },
    {
      num: "7",
      icon: <Bell className="h-5 w-5 text-sky-400" />,
      title: "แจ้งเตือน Telegram (เลือกได้ 3 ระดับ)",
      items: [
        "สร้างบอทผ่าน @BotFather ใน Telegram เพื่อรับ Bot Token และนำบอทเข้ากลุ่มเพื่อรับ Chat ID",
        "กรอก Bot Token & Chat ID ในหัวข้อ 6 (หรือเมนู ตั้งค่า → ตั้งค่า Telegram)",
        "เลือกโหมดแจ้งเตือนได้ 3 แบบ: (1) แจ้งเตือนทุก Action, (2) แจ้งเตือน Error และ Human Verification, หรือ (3) แจ้งเตือนเฉพาะ Human Verification",
      ],
    },
  ];

  return (
    <div className="mx-auto max-w-4xl space-y-6 px-4 py-10">
      <div className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-7">
        <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/40 bg-sky-500/10 px-3 py-1 text-xs font-semibold text-sky-300">
          <BookOpen className="h-3.5 w-3.5" /> คู่มือการตั้งค่าและใช้งาน ({verTag})
        </div>
        <h1 className="mt-3 text-2xl font-extrabold text-white sm:text-3xl">
          วิธีติดตั้งและตั้งค่า Roblox Auto Rejoiner
        </h1>
        <p className="mt-2 text-sm text-slate-400">
          อัปเดตล่าสุดตรงกับเวอร์ชัน {verTag} — ควบคุมทั้ง Auto Rejoiner และ Roblox Account Manager ครบจบในโปรแกรมเดียว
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
            <strong className="text-white">รีเซ็ต Multi-Roblox</strong> ด้านบนโปรแกรม 1 ครั้ง หรือตรวจใน{" "}
            <strong className="text-white">⚙ ตั้งค่า RAM</strong> ให้เปิด Multi Roblox และปิด Auto Close Last Process
          </div>
          <div>
            <strong className="text-white">• ขึ้น Invalid Authentication Ticket:</strong> โปรแกรมจะปิดแจ้งเตือน RAM, ดึง RAM และเปิดหน้า Add Account ให้อัตโนมัติ เพียง Login บัญชีนั้นใหม่แล้วกด{" "}
            <strong className="text-white">Login เสร็จแล้ว → Rejoin</strong> ได้เลย
          </div>
          <div>
            <strong className="text-white">• เปิดหลายจอแล้ว RAM เต็มหรือแครช:</strong> เปิด{" "}
            <strong className="text-white">โหมด 100 จอ</strong> + พับจอลง Taskbar + ขยาย Windows Pagefile บน SSD เป็น 32–64 GB
          </div>
          <div>
            <strong className="text-white">• ย้ายเครื่อง / ซื้อ Key เพิ่มหลายเครื่อง:</strong> ไปที่หน้า{" "}
            <strong className="text-white">แดชบอร์ด</strong> เพื่อกด <strong className="text-white">รีเซ็ตเครื่อง (HWID)</strong> หรือกด{" "}
            <strong className="text-white">+ ซื้อ Key ใหม่</strong> ได้ทันที
          </div>
        </div>
      </div>
    </div>
  );
}
