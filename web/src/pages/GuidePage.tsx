import { useEffect, useState } from "react";
import {
  Bell,
  BookOpen,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  Gamepad2,
  HelpCircle,
  KeyRound,
  Layers,
  MonitorSmartphone,
  Play,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Users,
  Video,
} from "lucide-react";
import type { RouteName } from "../components/Navbar";

interface GuidePageProps {
  navigate: (r: RouteName) => void;
  isLoggedIn: boolean;
}

interface VideoEpisode {
  id: string;
  ep: string;
  title: string;
  subtitle: string;
  poster: string;
  video: string;
  bullets: string[];
}

const VIDEO_EPISODES: VideoEpisode[] = [
  {
    id: "setup",
    ep: "ตอนที่ 1",
    title: "ติดตั้งและตั้งค่าเริ่มต้นให้พร้อมฟาร์ม",
    subtitle: "ติดตั้ง RAM ในตัว + รีเซ็ต Multi-Roblox + หน่วง 30 วิ & Preset ปลอดภัย",
    poster: "/guides/guide-01-setup.jpg",
    video: "/guides/guide-01-setup.mp4",
    bullets: [
      "กด 'โหลด/อัปเดต RAM' จากในโปรแกรมได้เลย ไม่ต้องโหลดแยก",
      "กด 'รีเซ็ต Multi-Roblox' 1 ครั้งก่อนเปิดหลายจอ",
      "ค่าเริ่มต้นใหม่: หน่วงระหว่างไอดี 30 วิ + Preset ปลอดภัย",
    ],
  },
  {
    id: "accounts",
    ep: "ตอนที่ 2",
    title: "เปิดกี่ไอดีปลอดภัย vs เสี่ยงโดนแบน",
    subtitle: "เกณฑ์จำนวนไอดีต่อ 1 IP และโหมดเข้มงวดสุด (Stealth สลับทีละตัว)",
    poster: "/guides/guide-02-accounts.jpg",
    video: "/guides/guide-02-accounts.mp4",
    bullets: [
      "1–5 ไอดี: ปลอดภัยมาก • 6–10 ไอดี: ปานกลาง",
      "11+ ไอดี: แนะนำ Preset เข้มงวดสุด + แบ่งกะไม่เกิน 8–10 จอ",
      "Stealth Mode เปลี่ยนกะและพักเบรกทีละตัวสลับกัน ไม่ทำพร้อมกันทีเดียว",
    ],
  },
  {
    id: "watchdog",
    ep: "ตอนที่ 3",
    title: "เฝ้าระวังหลุดอัตโนมัติ (Watchdog) & Anti-AFK",
    subtitle: "ปล่อยฟาร์มข้ามคืน ตรวจจับหลุดแม่นยำ และคงหน้าจอ Security ไว้ให้",
    poster: "/guides/guide-03-watchdog.jpg",
    video: "/guides/guide-03-watchdog.mp4",
    bullets: [
      "ตรวจจับหลุด/Error 267/276/278/529 แยกจากการย้ายแมพ",
      "เปิด Anti-AFK ทุก 10–15 นาที กันหลุด 20 นาที (Error 278)",
      "หน้า Human Verification เปิดค้างรอไว้ตลอด ไม่ปิดและไม่ล็อกอินซ้ำ",
    ],
  },
  {
    id: "telegram",
    ep: "ตอนที่ 4",
    title: "สร้างบอท Telegram & หา Chat / Channel ID",
    subtitle: "สร้างบอทจาก @BotFather และใช้ปุ่มดึง ID อัตโนมัติใน 1 นาที",
    poster: "/guides/guide-04-telegram.jpg",
    video: "/guides/guide-04-telegram.mp4",
    bullets: [
      "ทัก @BotFather → พิมพ์ /newbot → ก๊อปปี้ Bot Token",
      "ทักบอทตัวเอง หรือเพิ่มบอทเป็น Admin ใน Channel แล้วโพสต์ 1 ข้อความ",
      "กดปุ่ม '🔍 ดึง ID' ในโปรแกรมแล้วกด 'ทดสอบส่ง' ได้ทันที",
    ],
  },
  {
    id: "remote",
    ep: "ตอนที่ 5",
    title: "กด Verify จากมือถือทันทีผ่าน Telegram & Remote Verify",
    subtitle: "แตะปุ่มใน Telegram เปิดหน้าจอกดยืนยันบนเว็บมือถือได้เลย (หรือใช้ Chrome Remote Desktop เสริม)",
    poster: "/guides/guide-05-remote-verify.jpg",
    video: "/guides/guide-05-remote-verify.mp4",
    bullets: [
      "เปิด '📲 ส่งปุ่ม Remote Verify ไป Telegram' ในโปรแกรม — มีปุ่มแตะเปิดจอนั้นทันที",
      "จับเวลากดค้างจากนิ้วจริง (0.25–12 วิ) พร้อมคำแนะนำเวลาเมื่อรอบแรกไม่ผ่าน",
      "ล็อกกรอบคลิกเฉพาะหน้าต่างเกม และลบภาพหน้าจอทันทีหลังยืนยันเสร็จหรือปิดหน้า",
    ],
  },
];

const RISK_TIERS = [
  {
    range: "1 – 5 ไอดี",
    badge: "🟢 ปลอดภัยมาก",
    badgeClass: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
    preset: "🛡 ปลอดภัย (ค่าเริ่มต้น)",
    delay: "30 วินาที (±20%)",
    tips: "เปิดพร้อมกันได้เลย แนะนำเปิด Anti-AFK ทุก 10–15 นาที เพื่อลดการ Rejoin บ่อย",
  },
  {
    range: "6 – 10 ไอดี",
    badge: "🟡 ปานกลาง",
    badgeClass: "border-yellow-500/40 bg-yellow-500/15 text-yellow-300",
    preset: "🛡 ปลอดภัย",
    delay: "30 – 40 วินาที (±20%)",
    tips: "เปิดล้าง RAM อัตโนมัติ + ย่อจอ 480x360 + ปรับกราฟิกในเกม Lv1 (แนะนำ RAM เครื่อง ≥ 16 GB)",
  },
  {
    range: "11 – 15 ไอดี",
    badge: "🟠 ความเสี่ยงเริ่มสูง",
    badgeClass: "border-orange-500/40 bg-orange-500/15 text-orange-300",
    preset: "🥷 เข้มงวดสุด (Stealth)",
    delay: "35 – 45 วินาที (±30%)",
    tips: "เปิดสลับกะ (ออนไลน์พร้อมกัน ≤ 10 จอ) + พักเบรก ระบบจะปิด–เปิดสลับทีละตัวอัตโนมัติ",
  },
  {
    range: "16+ ไอดีขึ้นไป",
    badge: "🔴 เสี่ยงโดนแบนสูง (1 IP)",
    badgeClass: "border-rose-500/40 bg-rose-500/15 text-rose-300",
    preset: "🥷 เข้มงวดสุด + แบ่งกะ/แยกเน็ต",
    delay: "40 – 60 วินาที (±30%)",
    tips: "ห้ามเปิดพร้อมกันทั้งหมดบนเน็ตเส้นเดียว ต้องแบ่งกะไม่เกิน 8–10 จอ/กะ หรือกระจายเครื่อง/แยกอินเทอร์เน็ต",
  },
];

const QUICK_HOVER_TIPS = [
  {
    label: "หน่วงระหว่างไอดี 30 วิ",
    bullets: [
      "ค่าเริ่มต้นแนะนำเพื่อป้องกัน HTTP 403 บน Private Server",
      "ระบบสุ่มบวก/ลบเวลาอัตโนมัติในโหมดปลอดภัย",
      "ไม่ควรตั้งต่ำกว่า 15 วิ หากเปิดหลายจอบน IP เดียว",
    ],
  },
  {
    label: "Preset ปลอดภัย (ค่าเริ่มต้น)",
    bullets: [
      "สุ่มเวลา ±20%, คูลดาวน์รายไอดี 45 วิ, Burst 3 ครั้ง/15 นาที",
      "มี Global Panic Brake หยุดอัตโนมัติหากเจอแบนหรือ 529 รัว",
      "สุ่มลำดับการเปิดไอดีทุกรอบ + เมาส์โค้ง Bezier",
    ],
  },
  {
    label: "โหมดเข้มงวดสุด (สลับทีละตัว)",
    bullets: [
      "ตอนเปลี่ยนกะจะปิดกะเก่า 1 ตัว → พักสุ่ม → เปิดกะใหม่ 1 ตัวสลับกัน",
      "ตอนพักเบรกจะทยอย Log Off ทีละตัวแบบสุ่มเวลา ไม่ปิดพร้อมกัน",
      "เหมาะสำหรับเปิด 11+ ไอดี หรือปล่อยฟาร์มยาว 24 ชม.",
    ],
  },
  {
    label: "Human Verification เปิดค้างไว้",
    bullets: [
      "เมื่อขึ้นหน้ายืนยันความเป็นมนุษย์ โปรแกรมจะไม่ปิดและไม่ล็อกอินซ้ำ",
      "ส่งแจ้งเตือนเข้า Telegram ทันทีเพื่อให้กดยืนยันผ่านมือถือได้",
      "กด 'ทำต่อเลย' เพื่อข้ามไปดูแลไอดีอื่นโดยยังคงหน้าจอนั้นเปิดไว้",
    ],
  },
  {
    label: "ดูแลระยะยาว & ลื่นไม่หน่วง",
    bullets: [
      "ล้าง RAM อัตโนมัติเฉพาะเมื่อ RAM เครื่อง ≥ 75% (ไม่ทำให้ SSD กระตุก)",
      "สุ่มคลิกจุดว่างปลอดภัย หลบปุ่ม/HUD อัตโนมัติ และปิด Popup [X] แบบเปิด/ปิดได้",
      "สแกน Log แบบ incremental ประหยัด CPU/Disk กว่าเดิมมาก + ลบ Log เก่าเกิน 36 ชม.",
    ],
  },
  {
    label: "โหมดตอนนอน & อ่านเพชร Gem OCR",
    bullets: [
      "Night Mode (เช่น 23:00–07:00): พักเฉพาะไอดีที่ติด Verify + ลดความถี่ Rejoin + ปิดเสียงคอม",
      "Blue Gem OCR: อ่านยอดเพชรฟ้าอัตโนมัติ (ขยายจอชั่วคราวเฉพาะตอนสแกนแล้วคืนขนาดเดิม)",
      "VIP ใช้ได้ทุกฟีเจอร์ (+49฿/เดือน): อ่านเพชรทุก 15 นาที, กราฟ 30 วัน, ตั้งเวลาพักรายไอดี",
    ],
  },
];

export function GuidePage({ navigate, isLoggedIn }: GuidePageProps) {
  const [latestVer, setLatestVer] = useState<string>("");
  const [downloadUrl, setDownloadUrl] = useState<string>("");
  const [activeEp, setActiveEp] = useState<VideoEpisode>(VIDEO_EPISODES[0]);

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
      title: `ติดตั้งโปรแกรม SAAS (${verTag}) และ RAM ในตัวเดียว`,
      items: [
        `ดาวน์โหลดและติดตั้งตัวติดตั้ง RobloxAutoRejoiner_Setup_${verTag}.exe จากหน้าแดชบอร์ด`,
        'หาก Windows ขึ้นหน้าต่างสีฟ้า "Windows protected your PC" ให้กด More info → Run anyway',
        "กดปุ่ม 'โหลด/อัปเดต RAM' ในตัวโปรแกรมเพื่อดาวน์โหลด Roblox Account Manager อัตโนมัติ พร้อมสำรอง AccountData.json / RAMSettings.ini เดิมไม่ให้สูญหาย",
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
        </div>
      ),
    },
    {
      num: "2",
      icon: <KeyRound className="h-5 w-5 text-cyan-400" />,
      title: "เข้าสู่ระบบ, เติมวัน PromptPay & Cloud Sync แบบเข้ารหัส",
      items: [
        "กดปุ่ม '👤 เข้าสู่ระบบ' ในโปรแกรม (รองรับอีเมล/รหัสผ่าน, สมัครสมาชิกฟรี และเข้าสู่ระบบด้วย Gmail)",
        "กดปุ่ม '💳 เติมวัน / ซื้อคีย์' เพื่อรับฟรี 7 วัน, รีเซ็ต HWID ย้ายเครื่อง หรือสแกนจ่าย PromptPay + แนบสลิปตรวจอัตโนมัติในโปรแกรมทันที",
        "กดปุ่ม '☁️ Cloud Sync' เพื่อสำรองตั้งค่า SAAS + RAMSettings.ini (+ AccountData.json แบบ Opt-in) โดยเข้ารหัส AES-256-GCM จากเครื่องคุณก่อนส่งขึ้น Cloud",
      ],
    },
    {
      num: "3",
      icon: <Layers className="h-5 w-5 text-blue-400" />,
      title: "ตั้งค่า Managed RAM Engine & Multi-Roblox",
      items: [
        "กดปุ่ม '⚙ ตั้งค่า RAM' เพื่อเปิด Multi Roblox, ปิด Auto Close Last Process, รีเฟรช Cookie, Unlock FPS และตั้งค่า RAM Local WebServer API",
        "ก่อนเปิดหลายจอครั้งแรก แนะนำกด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้งเพื่อให้ RAM ถือล็อก Multi-Roblox อย่างถูกต้อง",
        "เลือกปิดจอเก่าแบบ 'ปิดเฉพาะจอของไอดีนั้น' (ค่าเริ่มต้น) และคงค่าหน่วงระหว่างไอดีที่ 30 วินาที + Preset '🛡 ปลอดภัย'",
      ],
    },
    {
      num: "4",
      icon: <Gamepad2 className="h-5 w-5 text-teal-400" />,
      title: "เลือกเกม (Search / Top 20 / เพิ่มเอง), Private Server & โหมด Follow",
      items: [
        "ช่อง 'เลือก/ค้นหาเกม': เลือกจาก Top 20 เกมยอดฮิต, พิมพ์ชื่อเกมเพื่อค้นหาออนไลน์ หรือวางลิงก์ roblox.com/games/...",
        "วาง Private Server Link (https://www.roblox.com/share?code=...) ในช่อง Job ID / VIP Link แล้วกด 'ใส่ลง RAM'",
        "เลือกโหมด 'ตัวหลัก Join Server + ตัวอื่น Follow' โดยเลือกบัญชีตัวหลัก แล้วไอดีรองทั้งหมดจะ Follow ตามเข้าเซิร์ฟเดียวกันอัตโนมัติ",
      ],
    },
    {
      num: "5",
      icon: <Cpu className="h-5 w-5 text-purple-400" />,
      title: "โหมด 100 จอ, ประหยัด RAM (~217 MB/จอ) & สุ่มคลิกหลบปุ่ม",
      items: [
        "กดปุ่ม 'คำนวณจอสูงสุด' เพื่อวิเคราะห์ RAM, Pagefile, CPU และ GPU VRAM ว่าเครื่องนี้เปิดได้กี่จอ",
        "กดปุ่ม 'โหมด 100 จอ (Lv1 + 5FPS + 240x180 + ปิดเสียง)' และเปิดล้าง RAM อัตโนมัติ (ระบบจะล้างเฉพาะเมื่อ RAM เครื่องเกิน 75% เพื่อไม่ให้เครื่องหน่วง)",
        "หากเปิด 'สุ่มคลิกจุดว่างปลอดภัย' ระบบจะเลือกคลิกเฉพาะพื้นที่ว่างของฉากและหลบแถบปุ่ม/HUD ทั้ง 4 ด้านให้อัตโนมัติ",
      ],
    },
    {
      num: "6",
      icon: <ShieldCheck className="h-5 w-5 text-emerald-400" />,
      title: "Watchdog, อ่านเพชร Gem OCR, Night Mode & Remote Verify บนมือถือ",
      items: [
        "เปิด '💎 อ่าน Gem OCR' เพื่ออ่านยอดเพชรฟ้าอัตโนมัติส่งขึ้นหน้า Farm Monitor และ Telegram (ฟาร์มจอเล็ก 240×180 ได้ตามเดิม ระบบจะขยายชั่วคราวเฉพาะตอนสแกนแล้วคืนขนาดเดิม)",
        "เปิด '🌙 โหมดตอนนอน (Night Mode)' เพื่อพักเฉพาะไอดีที่ติด Verify, ลดความถี่ Rejoin และปิดเสียงเตือนบนคอมในช่วงนอน (สมาชิก VIP ใช้ได้ทุกฟีเจอร์ สามารถตั้งกลุ่มพักรายไอดีได้)",
        "เปิด '📲 ส่งปุ่ม Remote Verify ไป Telegram' — เมื่อติด Verify ให้แตะปุ่มใน Telegram เพื่อเปิดหน้าจอกดยืนยันบนมือถือทันที (จับเวลากดค้างจากนิ้วจริง 0.25–12 วิ และลบภาพอัตโนมัติหลังปิด)",
        "ข้อความ Telegram ทั่วไปและสรุป Gem จะส่งแบบเงียบ (มีเสียงเตือนเฉพาะตอนติด Verify / Error + เสียงติ๊งเตือนบนคอม)",
      ],
    },
    {
      num: "7",
      icon: <Sparkles className="h-5 w-5 text-amber-400" />,
      title: "VIP ใช้ได้ทุกฟีเจอร์ (+49 บาท / เดือน — ต่อแยกจาก Serial Key)",
      items: [
        "เปิดเพิ่มได้ทุกเมื่อที่หน้า 'เติมวันใช้งาน' โดยไม่เกี่ยวกับวันใช้งานของ Serial Key หลัก (ใช้สิทธิ์ VIP ได้ครบทุกเครื่องในบัญชีเดียว)",
        "สลับกดยืนยัน Verify หลายจอต่อเนื่องบนมือถือด้วยปุ่ม 'จอถัดไป', ภาพอัปเดตไวขึ้น และเปิดรอได้นาน 20 นาที",
        "ดูหน้า Farm Monitor พร้อมกันได้สูงสุด 10 เครื่อง อัปเดตไวทุก 30 วินาที พร้อมกราฟประวัติยอดเพชร 30 วัน, อ่านเพชรทุก 15 นาที และตั้งเวลาพักตอนนอนแยกกลุ่มรายไอดี",
      ],
    },
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-4 py-10">
      {/* Hero Banner */}
      <div className="rounded-3xl border border-slate-800 bg-gradient-to-br from-[#161b26] via-[#131722] to-[#0f131c] p-7">
        <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/40 bg-sky-500/10 px-3 py-1 text-xs font-semibold text-sky-300">
          <BookOpen className="h-3.5 w-3.5" /> คู่มือการตั้งค่าแบบละเอียด + คลิปสอนการ์ตูน Roblox ({verTag})
        </div>
        <h1 className="mt-3 text-2xl font-extrabold text-white sm:text-3xl">
          วิธีติดตั้ง ตั้งค่าให้ปลอดภัย และกด Verify จากนอกบ้าน
        </h1>
        <p className="mt-2 text-sm text-slate-400">
          รวมครบทั้งคลิปสอนพากย์ไทย ตารางจำนวนไอดีที่ปลอดภัย วิธีตั้งค่า Telegram, Remote Verify กดจากมือถือ, อ่านเพชร Gem OCR, Night Mode และ VIP ใช้ได้ทุกฟีเจอร์
        </p>

        {/* Interactive Hover Bullet Chips */}
        <div className="mt-5">
          <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-sky-300">
            <HelpCircle className="h-3.5 w-3.5" /> เอาเมาส์ไปชี้ที่หัวข้อด้านล่างเพื่อดูสรุปคำแนะนำแบบสั้น (Bullet Tips)
          </p>
          <div className="flex flex-wrap gap-2">
            {QUICK_HOVER_TIPS.map((tip) => (
              <div key={tip.label} className="group relative">
                <span className="inline-flex cursor-help items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900/90 px-3 py-1.5 text-xs font-medium text-slate-200 transition group-hover:border-sky-400 group-hover:text-sky-300">
                  <Sparkles className="h-3 w-3 text-sky-400" />
                  {tip.label}
                </span>
                <div className="pointer-events-none invisible absolute left-0 top-full z-30 mt-2 w-72 rounded-xl border border-sky-500/50 bg-[#0b1220] p-3.5 opacity-0 shadow-2xl transition-all duration-150 group-hover:visible group-hover:opacity-100">
                  <div className="text-xs font-bold text-sky-300">{tip.label}</div>
                  <ul className="mt-2 space-y-1.5 text-xs text-slate-200">
                    {tip.bullets.map((b) => (
                      <li key={b} className="flex items-start gap-1.5">
                        <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
                        <span>{b}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Video Tutorial Hub (Nano Banana Roblox Cartoon + Thai Voiceover) */}
      <section className="rounded-3xl border border-sky-500/30 bg-[#121826] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-0.5 text-xs font-semibold text-cyan-300">
              <Video className="h-3.5 w-3.5" /> คลิปการ์ตูน Roblox สอนการตั้งค่าทีละหัวข้อ (เสียงพากย์ไทย)
            </div>
            <h2 className="mt-2 text-lg font-extrabold text-white sm:text-xl">
              ดูจบเข้าใจทันทีใน 5 ตอนสั้นๆ
            </h2>
          </div>
          <span className="text-xs text-slate-400">คลิกเลือกตอนด้านล่างเพื่อรับชมพร้อมเสียงอธิบาย</span>
        </div>

        <div className="mt-5 grid gap-5 lg:grid-cols-12">
          {/* Active Video Player */}
          <div className="lg:col-span-7">
            <div className="overflow-hidden rounded-2xl border border-slate-700/80 bg-black shadow-xl">
              <video
                key={activeEp.video}
                controls
                playsInline
                preload="metadata"
                poster={activeEp.poster}
                className="aspect-video w-full bg-black object-cover"
              >
                <source src={activeEp.video} type="video/mp4" />
                เบราว์เซอร์ของคุณไม่รองรับการเล่นวิดีโอ HTML5
              </video>
            </div>
            <div className="mt-3 rounded-2xl border border-slate-800 bg-[#0e1420] p-4">
              <div className="flex items-center gap-2">
                <span className="rounded-md bg-sky-500/20 px-2 py-0.5 text-xs font-bold text-sky-300">
                  {activeEp.ep}
                </span>
                <h3 className="text-sm font-bold text-white sm:text-base">{activeEp.title}</h3>
              </div>
              <p className="mt-1 text-xs text-slate-400">{activeEp.subtitle}</p>
              <ul className="mt-3 space-y-1.5 text-xs text-slate-200">
                {activeEp.bullets.map((b) => (
                  <li key={b} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                    <span>{b}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Episode Playlist */}
          <div className="space-y-2.5 lg:col-span-5">
            {VIDEO_EPISODES.map((ep) => {
              const isSelected = ep.id === activeEp.id;
              return (
                <button
                  key={ep.id}
                  type="button"
                  onClick={() => setActiveEp(ep)}
                  className={`flex w-full cursor-pointer items-center gap-3 rounded-xl border p-2.5 text-left transition ${
                    isSelected
                      ? "border-sky-400 bg-sky-500/15 shadow-lg shadow-sky-900/20"
                      : "border-slate-800 bg-[#0f1522] hover:border-slate-700 hover:bg-[#141c2c]"
                  }`}
                >
                  <div className="relative h-16 w-28 shrink-0 overflow-hidden rounded-lg border border-slate-700">
                    <img
                      src={ep.poster}
                      alt={ep.title}
                      className="h-full w-full object-cover"
                      loading="lazy"
                    />
                    <div className="absolute inset-0 flex items-center justify-center bg-black/35">
                      <span
                        className={`flex h-7 w-7 items-center justify-center rounded-full ${
                          isSelected ? "bg-sky-400 text-slate-950" : "bg-black/70 text-white"
                        }`}
                      >
                        <Play className="ml-0.5 h-3.5 w-3.5 fill-current" />
                      </span>
                    </div>
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-[11px] font-bold text-sky-400">{ep.ep}</div>
                    <div className="line-clamp-2 text-xs font-bold text-white">{ep.title}</div>
                    <div className="mt-0.5 line-clamp-1 text-[11px] text-slate-400">{ep.subtitle}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* Safe vs Risky Account Count Matrix */}
      <section className="rounded-3xl border border-slate-800 bg-[#151922] p-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400">
            <Users className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-extrabold text-white sm:text-lg">
              เปิดใช้งานกี่ไอดีปลอดภัย vs กี่ไอดีเสี่ยงโดนแบน? (ต่อ 1 IP / อินเทอร์เน็ต)
            </h2>
            <p className="text-xs text-slate-400">
              ในโปรแกรมมีแถบประเมินความเสี่ยงอัตโนมัติใต้รายชื่อไอดี และตั้งค่าเริ่มต้นเป็น หน่วง 30 วิ + Preset ปลอดภัย ให้แล้ว
            </p>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-left text-xs sm:text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2.5 pr-3 font-semibold">จำนวนไอดี</th>
                <th className="py-2.5 px-3 font-semibold">ระดับความเสี่ยง</th>
                <th className="py-2.5 px-3 font-semibold">Preset แนะนำ</th>
                <th className="py-2.5 px-3 font-semibold">หน่วงระหว่างไอดี</th>
                <th className="py-2.5 pl-3 font-semibold">วิธีตั้งค่าให้ปล่อยยาวได้ปลอดภัย</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80 text-slate-200">
              {RISK_TIERS.map((row) => (
                <tr key={row.range} className="hover:bg-slate-800/30">
                  <td className="py-3 pr-3 font-bold text-white whitespace-nowrap">{row.range}</td>
                  <td className="py-3 px-3 whitespace-nowrap">
                    <span className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-bold ${row.badgeClass}`}>
                      {row.badge}
                    </span>
                  </td>
                  <td className="py-3 px-3 font-semibold text-sky-300 whitespace-nowrap">{row.preset}</td>
                  <td className="py-3 px-3 whitespace-nowrap">{row.delay}</td>
                  <td className="py-3 pl-3 text-slate-300">{row.tips}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Telegram Bot + Chrome Remote Desktop (2-column detailed cards) */}
      <div className="grid gap-5 lg:grid-cols-2">
        {/* Telegram Step-by-Step */}
        <section className="rounded-3xl border border-sky-500/30 bg-[#131a26] p-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-sky-500/20 text-sky-400">
              <Bell className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-white">
                วิธีสร้างบอท Telegram &amp; หา Chat / Channel ID
              </h2>
              <p className="text-xs text-slate-400">ตั้งค่าครั้งเดียว ใช้เวลาไม่ถึง 2 นาที</p>
            </div>
          </div>

          <ol className="mt-4 space-y-3 text-xs text-slate-200 sm:text-sm">
            <li className="rounded-xl border border-slate-800 bg-[#0e141f] p-3">
              <div className="font-bold text-sky-300">1. สร้างบอทและรับ Bot Token</div>
              <p className="mt-1 text-slate-300">
                เปิด Telegram ค้นหา <code className="rounded bg-slate-800 px-1.5 py-0.5 text-cyan-300">@BotFather</code> (ที่มีติ๊กถูกสีฟ้า) → กด Start → พิมพ์{" "}
                <code className="rounded bg-slate-800 px-1.5 py-0.5 text-cyan-300">/newbot</code> → ตั้งชื่อบอทและ username (ลงท้ายด้วย{" "}
                <code className="rounded bg-slate-800 px-1 py-0.5 text-cyan-300">bot</code> เช่น{" "}
                <code className="rounded bg-slate-800 px-1 py-0.5 text-cyan-300">myfarm_bot</code>) → ก๊อปปี้ <strong>HTTP API Token</strong> มาวางในช่อง Bot Token ของโปรแกรม
              </p>
            </li>
            <li className="rounded-xl border border-slate-800 bg-[#0e141f] p-3">
              <div className="font-bold text-emerald-300">2. หา Chat ID (แชทส่วนตัว — ง่ายที่สุด)</div>
              <p className="mt-1 text-slate-300">
                กดเปิดแชทบอทที่คุณเพิ่งสร้าง → กด <strong>Start</strong> แล้วส่งข้อความทักบอท 1 ครั้ง → กลับมาในโปรแกรมแล้วกดปุ่ม{" "}
                <strong className="text-emerald-300">🔍 ดึง ID</strong> ระบบจะดึง Chat ID มาใส่ให้อัตโนมัติ!
              </p>
            </li>
            <li className="rounded-xl border border-slate-800 bg-[#0e141f] p-3">
              <div className="font-bold text-amber-300">3. หา Channel ID (กรณีอยากส่งเข้า Channel / กลุ่ม)</div>
              <p className="mt-1 text-slate-300">
                สร้าง Channel ใหม่ → เข้า <strong>Administrators</strong> เพิ่มบอทของคุณเป็น Admin → โพสต์ข้อความ 1 อันใน Channel → กดปุ่ม{" "}
                <strong className="text-emerald-300">🔍 ดึง ID</strong> ในโปรแกรม จะได้เลขขึ้นต้นด้วย{" "}
                <code className="rounded bg-slate-800 px-1.5 py-0.5 text-amber-300">-100xxxxxxxxxx</code> (หรือฟอร์เวิร์ดข้อความไปหา{" "}
                <code className="rounded bg-slate-800 px-1 py-0.5 text-cyan-300">@userinfobot</code> ก็ได้เช่นกัน)
              </p>
            </li>
            <li className="rounded-xl border border-slate-800 bg-[#0e141f] p-3">
              <div className="font-bold text-white">4. ทดสอบส่งข้อความ &amp; เลือกระดับแจ้งเตือน</div>
              <p className="mt-1 text-slate-300">
                กดปุ่ม <strong>ทดสอบส่ง</strong> หากข้อความเด้งเข้ามือถือแสดงว่าสำเร็จ (แนะนำโหมด{" "}
                <strong>2. แจ้งเตือน Error และ Human Verification</strong> เพื่อไม่ให้เด้งถี่เกินไป)
              </p>
            </li>
          </ol>
        </section>

        {/* Chrome Remote Desktop Card */}
        <section className="rounded-3xl border border-emerald-500/30 bg-[#121e20] p-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/20 text-emerald-400">
              <MonitorSmartphone className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-extrabold text-white">
                กด Verify จากนอกบ้านด้วย Chrome Remote Desktop
              </h2>
              <p className="text-xs text-emerald-200/75">
                คู่หู Telegram — อยู่นอกบ้านก็เข้ามากด Human Verification บนคอมได้ใน 10 วินาที
              </p>
            </div>
          </div>

          <div className="mt-4 space-y-3 text-xs text-slate-200 sm:text-sm">
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3">
              <div className="font-bold text-amber-300">✨ ใหม่! กด Verify ตรงจากมือถือได้เลย ไม่ต้องสลับแอป</div>
              <p className="mt-1 text-slate-200">
                เปิดติ๊ก <strong>📲 ส่งปุ่ม Remote Verify ไป Telegram</strong> ในโปรแกรม เมื่อติด Verify แตะปุ่มใน Telegram จะเปิดหน้า{" "}
                <strong>/verify</strong> แสดงเฉพาะหน้าต่างไอดีนั้นเต็มจอมือถือ จับเวลากดค้างจากนิ้วจริงและลบภาพทันทีหลังปิด — ส่วน{" "}
                <strong>Chrome Remote Desktop</strong> ด้านล่างยังคงใช้เป็นทางเลือกสำรองได้เช่นเดิมครับ
              </p>
            </div>

            <div className="rounded-xl border border-emerald-500/20 bg-[#0d1618] p-3">
              <div className="font-bold text-emerald-300">ทำไมต้องติดตั้งคู่กัน?</div>
              <p className="mt-1 text-slate-300">
                เวลา Roblox เด้งหน้า <strong>Human Verification</strong> โปรแกรมจะ<strong>เปิดหน้าต่างนั้นค้างรอไว้ให้ตลอด</strong> (ไม่ปิดจอและไม่ล็อกอินซ้ำ) พร้อมส่งแจ้งเตือน Telegram เข้ามือถือคุณทันที ทำให้คุณรีโมตจากมือถือเข้ามากดค้างยืนยันได้เลย ไม่ต้องนั่งเฝ้าหน้าคอม!
              </p>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0d1618] p-3">
              <div className="font-bold text-white">ขั้นตอนติดตั้ง (ฟรี 100% จาก Google)</div>
              <ul className="mt-2 space-y-1.5 text-slate-300">
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>
                    <strong>บนคอมที่เปิดบอท:</strong> เปิด{" "}
                    <code className="rounded bg-slate-800 px-1 py-0.5 text-cyan-300">remotedesktop.google.com/access</code> → ล็อกอิน Google → กดดาวน์โหลดติดตั้ง → ตั้งชื่อเครื่องและรหัส PIN 6 หลัก
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>
                    <strong>บนมือถือ (iOS / Android):</strong> โหลดแอป <strong>Chrome Remote Desktop</strong> แล้วล็อกอินบัญชี Google เดียวกัน
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>
                    <strong>ตอนใช้งานจริง:</strong> Telegram เด้งเตือน Security → เปิดแอป Chrome Remote Desktop → ใส่ PIN → จิ้มกดปุ่มยืนยันค้างไว้บนจอคอม → พอยืนยันผ่านบอทเฝ้าระวังฟาร์มต่ออัตโนมัติ!
                  </span>
                </li>
              </ul>
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <a
                href="https://remotedesktop.google.com/access"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-emerald-500"
              >
                <Download className="h-3.5 w-3.5" />
                ติดตั้งบนคอม (PC)
                <ExternalLink className="h-3 w-3" />
              </a>
              <a
                href="https://play.google.com/store/apps/details?id=com.google.chromeremotedesktop"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/90 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:border-emerald-400 hover:text-emerald-300"
              >
                Android (Play Store)
                <ExternalLink className="h-3 w-3" />
              </a>
              <a
                href="https://apps.apple.com/app/chrome-remote-desktop/id944025852"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/90 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:border-emerald-400 hover:text-emerald-300"
              >
                iOS (App Store)
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        </section>
      </div>

      {/* Full Setup Steps */}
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
            <strong className="text-white">• ขึ้น Human Verification พร้อมกันหลายจอ:</strong> ตั้งหน่วงเวลาระหว่างไอดีเป็น{" "}
            <strong className="text-white">30 วินาทีขึ้นไป</strong> + ใช้โหมดปิดจอเก่าแบบ{" "}
            <strong className="text-white">ปิดเฉพาะจอของไอดีนั้น</strong> และหากเปิดเกิน 10 ไอดีให้ใช้ Preset{" "}
            <strong className="text-white">🥷 เข้มงวดสุด (Stealth)</strong> เพื่อสลับกะทีละตัว
          </div>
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
            <strong className="text-white">โหมด 100 จอ</strong> + ปรับกราฟิกในเกมระดับ 1 + ขยาย Windows Pagefile บน SSD เป็น 32–64 GB
          </div>
        </div>
      </div>
    </div>
  );
}
