import { useEffect, useState } from "react";
import { Activity, Check, Cloud, Copy, CreditCard, Download, Info, KeyRound, Laptop, Link2, PlusCircle, RefreshCw, ShieldCheck, Trash2, Unlink } from "lucide-react";
import { apiFetch } from "../lib/api";
import type { RouteName } from "../components/Navbar";

interface UserLicense {
  id: string;
  license_key: string;
  hwid: string | null;
  expires_at: string;
  status: string;
  is_trial?: boolean;
  last_seen_at: string | null;
  app_version: string | null;
}

interface DashboardData {
  profile: { id: string; email: string; display_name: string; role: string };
  license: UserLicense | null;
  licenses?: UserLicense[];
  payments: Array<{
    id: string;
    license_id?: string | null;
    amount_thb: number;
    status: string;
    slip_trans_ref: string | null;
    reject_reason: string | null;
    created_at: string;
    plans?: { name: string; duration_days: number };
    licenses?: { license_key: string } | null;
  }>;
  latest_release: {
    version: string;
    download_url: string;
    changelog: string;
  } | null;
  hwid_cooldown_days: number;
}

interface CloudBackupItem {
  id: string;
  slot_name: string;
  version: number;
  device_label: string;
  includes_account_data: boolean;
  item_summary?: {
    account_count?: number;
    saved_games_count?: number;
    has_ram_settings?: boolean;
    has_account_data?: boolean;
    encrypted_bytes?: number;
  };
  created_at: string;
}

export function DashboardPage({ navigate }: { navigate: (r: RouteName, search?: string) => void }) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [cloudBackups, setCloudBackups] = useState<CloudBackupItem[]>([]);
  const [cloudReady, setCloudReady] = useState(true);
  const [deletingBackupId, setDeletingBackupId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [resettingId, setResettingId] = useState<string | null>(null);
  const [discordLinked, setDiscordLinked] = useState(false);
  const [discordUsername, setDiscordUsername] = useState<string | null>(null);
  const [discordCode, setDiscordCode] = useState<string>("");
  const [discordBusy, setDiscordBusy] = useState(false);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const res = await apiFetch<DashboardData>("/api/license/me");
      setData(res);
      try {
        const dc = await apiFetch<{ linked: boolean; discord_username: string | null }>("/api/discord/link-code");
        setDiscordLinked(Boolean(dc.linked));
        setDiscordUsername(dc.discord_username || null);
      } catch {
        // Ignore if discord migration hasn't run yet
      }
      try {
        const cb = await apiFetch<{ backups: CloudBackupItem[] }>("/api/cloud-sync/list");
        setCloudBackups(cb.backups || []);
        setCloudReady(true);
      } catch {
        setCloudReady(false);
        setCloudBackups([]);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function handleGenerateDiscordCode() {
    setDiscordBusy(true);
    setError("");
    try {
      const res = await apiFetch<{ code: string }>("/api/discord/link-code", { method: "POST", body: "{}" });
      setDiscordCode(res.code);
      setMsg("สร้างรหัสเชื่อม Discord สำเร็จ (มีอายุ 10 นาที)");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDiscordBusy(false);
    }
  }

  async function handleUnlinkDiscord() {
    if (!confirm("ต้องการยกเลิกการเชื่อมบัญชี Discord ใช่หรือไม่?")) return;
    setDiscordBusy(true);
    try {
      await apiFetch("/api/discord/link-code", { method: "DELETE" });
      setDiscordLinked(false);
      setDiscordUsername(null);
      setDiscordCode("");
      setMsg("ยกเลิกการเชื่อม Discord แล้ว");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDiscordBusy(false);
    }
  }

  async function handleDeleteCloudBackup(id: string) {
    if (!confirm("ต้องการลบ Cloud Backup เวอร์ชันนี้ออกจากเซิร์ฟเวอร์ถาวรใช่หรือไม่?")) return;
    setDeletingBackupId(id);
    try {
      await apiFetch("/api/cloud-sync/delete", {
        method: "POST",
        body: JSON.stringify({ id }),
      });
      setCloudBackups((prev) => prev.filter((b) => b.id !== id));
      setMsg("ลบ Cloud Backup เรียบร้อยแล้ว");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDeletingBackupId(null);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function copyKey(id: string, key: string) {
    await navigator.clipboard.writeText(key);
    setCopiedId(id);
    setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1800);
  }

  async function handleResetHwid(licenseId: string) {
    if (!confirm("ต้องการปลดล็อกเครื่องเดิม (HWID) เพื่อย้ายไปล็อกอินเครื่องใหม่ใช่หรือไม่?")) return;
    setResettingId(licenseId);
    setMsg("");
    setError("");
    try {
      const res = await apiFetch<{ message: string }>("/api/license/reset-hwid", {
        method: "POST",
        body: JSON.stringify({ license_id: licenseId }),
      });
      setMsg(res.message);
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setResettingId(null);
    }
  }

  if (loading) {
    return <div className="mx-auto max-w-5xl px-4 py-12 text-center text-slate-400">กำลังโหลดข้อมูลสมาชิก...</div>;
  }

  const licenses = data?.licenses?.length ? data.licenses : data?.license ? [data.license] : [];

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">สวัสดี, {data?.profile.display_name || data?.profile.email}</h1>
          <p className="text-sm text-slate-400">จัดการ License Key, ดาวน์โหลดโปรแกรม และตรวจสอบวันใช้งาน</p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={() => navigate("monitor")}
            className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-600/20 px-4 py-2.5 text-sm font-bold text-emerald-300 transition hover:bg-emerald-600 hover:text-white cursor-pointer"
          >
            <Activity className="h-4 w-4" /> ดูสถานะฟาร์มสด
          </button>
          <button
            onClick={() => navigate("topup")}
            className="flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-blue-500 cursor-pointer"
          >
            <CreditCard className="h-4 w-4" /> เติมวันใช้งาน (PromptPay)
          </button>
        </div>
      </div>

      {error && <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-sm text-red-300">{error}</div>}
      {msg && <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3.5 text-sm text-emerald-300">{msg}</div>}

      {/* License & Download Grid */}
      <div className="grid gap-5 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-800 bg-[#151922] p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-bold text-white">
              <KeyRound className="h-5 w-5 text-blue-400" /> License Key ของคุณ
              {licenses.length > 0 && (
                <span className="rounded-full bg-slate-800 px-2 py-0.5 text-xs font-semibold text-slate-300">
                  {licenses.length} คีย์
                </span>
              )}
            </h2>
            {licenses.length > 0 ? (
              <button
                onClick={() => navigate("topup", "?mode=new")}
                className="flex items-center gap-1 rounded-lg bg-emerald-600/20 px-2.5 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/40 transition hover:bg-emerald-600 hover:text-white cursor-pointer"
              >
                <PlusCircle className="h-3.5 w-3.5" /> ซื้อ Key ใหม่
              </button>
            ) : (
              <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-bold text-amber-300">
                ยังไม่มี License
              </span>
            )}
          </div>

          {licenses.length > 0 ? (
            <div className="mt-4 space-y-3">
              {licenses.map((lic) => {
                const expiresMs = new Date(lic.expires_at).getTime();
                const isSuspended = lic.status === "suspended";
                const isActive = lic.status === "active" && expiresMs > Date.now();
                const daysLeft = isActive ? Math.max(0, Math.ceil((expiresMs - Date.now()) / (1000 * 60 * 60 * 24))) : 0;
                const isCopied = copiedId === lic.id;

                return (
                  <div key={lic.id} className="space-y-3 rounded-xl border border-slate-800 bg-[#0e1118]/70 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                          isSuspended
                            ? "bg-red-500/15 text-red-400"
                            : isActive
                              ? "bg-emerald-500/15 text-emerald-400"
                              : "bg-amber-500/15 text-amber-300"
                        }`}
                      >
                        {isSuspended ? "ถูกระงับ" : isActive ? `ใช้งานได้ (เหลือ ${daysLeft} วัน)` : "หมดอายุ"}
                      </span>
                      <div className="flex items-center gap-2">
                        {!isSuspended && (
                          <button
                            onClick={() => navigate("topup", `?renew_license_id=${encodeURIComponent(lic.id)}`)}
                            className="rounded-lg bg-blue-600/20 px-2.5 py-1 text-[11px] font-semibold text-blue-300 ring-1 ring-blue-500/40 hover:bg-blue-600 hover:text-white cursor-pointer"
                          >
                            ต่ออายุคีย์นี้
                          </button>
                        )}
                        <button
                          disabled={!lic.hwid || resettingId === lic.id}
                          onClick={() => handleResetHwid(lic.id)}
                          className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:bg-slate-700 disabled:opacity-40 cursor-pointer"
                        >
                          <RefreshCw className="h-3 w-3" /> รีเซ็ตเครื่อง
                        </button>
                      </div>
                    </div>

                    <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-700 bg-[#0e1118] px-3 py-2">
                      <code className="text-xs sm:text-sm font-bold tracking-wider text-cyan-300">{lic.license_key}</code>
                      <button
                        onClick={() => copyKey(lic.id, lic.license_key)}
                        className="flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-semibold text-slate-200 hover:bg-slate-700 cursor-pointer shrink-0"
                      >
                        {isCopied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                        {isCopied ? "คัดลอกแล้ว" : "คัดลอก"}
                      </button>
                    </div>

                    <div className="grid grid-cols-2 gap-2.5 text-xs">
                      <div className="rounded-lg bg-[#0f131b] px-3 py-2">
                        <div className="text-slate-400">วันหมดอายุ</div>
                        <div className="mt-0.5 font-semibold text-white">
                          {new Date(lic.expires_at).toLocaleString("th-TH")}
                        </div>
                      </div>
                      <div className="rounded-lg bg-[#0f131b] px-3 py-2">
                        <div className="text-slate-400">การผูกเครื่อง (HWID)</div>
                        <div className="mt-0.5 font-semibold text-white">
                          {lic.hwid ? `ผูกแล้ว (${lic.hwid.slice(0, 8)}...)` : "ยังไม่ผูกเครื่อง"}
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}

              <div className="flex items-center gap-1.5 pt-1 text-xs text-slate-400">
                <Laptop className="h-3.5 w-3.5" /> รีเซ็ตเครื่องเองได้ทุก {data?.hwid_cooldown_days} วัน / คีย์ (1 คีย์ ใช้ได้ 1 เครื่อง)
              </div>
            </div>
          ) : (
            <div className="mt-5 text-sm text-slate-400">
              คุณยังไม่มี License Key กดปุ่ม <strong className="text-white">เติมวันใช้งาน</strong> เพื่อสั่งซื้อแพ็กเกจและรับ Key ทันที
            </div>
          )}
        </div>

        {/* Download Card */}
        <div className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-[#151922] p-6">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-white">
              <Download className="h-5 w-5 text-emerald-400" /> ดาวน์โหลดโปรแกรม (.exe)
            </h2>
            {data?.latest_release ? (
              <div className="mt-3 space-y-2">
                <div className="inline-block rounded-lg bg-emerald-500/15 px-2.5 py-0.5 text-xs font-bold text-emerald-300">
                  เวอร์ชันล่าสุด v{data.latest_release.version}
                </div>
                <p className="text-sm text-slate-400 whitespace-pre-line">
                  {data.latest_release.changelog || "อัปเดตความเสถียรล่าสุด"}
                </p>
              </div>
            ) : (
              <p className="mt-3 text-sm text-slate-400">ยังไม่มีไฟล์ Release ในระบบ</p>
            )}
          </div>

          <div className="mt-5 space-y-2.5">
            {data?.latest_release?.download_url && (
              <a
                href={data.latest_release.download_url}
                download
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 py-2.5 text-sm font-bold text-white transition hover:bg-emerald-500"
              >
                <Download className="h-4 w-4" /> ดาวน์โหลดตัวติดตั้ง Setup.exe
              </a>
            )}

            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs leading-relaxed text-amber-100/90">
              <div className="flex items-center gap-1.5 font-bold text-amber-300">
                <Info className="h-3.5 w-3.5 shrink-0" />
                คำแนะนำการติดตั้ง (Windows SmartScreen)
              </div>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[11px] text-amber-100/85">
                <li>
                  หากขึ้นหน้าต่างสีฟ้า <strong>Windows protected your PC</strong> ให้กด{" "}
                  <strong className="text-white">More info</strong> →{" "}
                  <strong className="text-white">Run anyway</strong> (เป็นเรื่องปกติของโปรแกรมที่เพิ่งเปิดตัว)
                </li>
                <li>
                  ติดตั้งเสร็จแล้วเปิดโปรแกรม → กด <strong>โหลด/อัปเดต RAM</strong> เพื่อติดตั้ง RAM อัตโนมัติจาก GitHub (หรือกด <strong>Browse...</strong> เลือกโฟลเดอร์ RAM ที่มีอยู่) → วาง{" "}
                  <strong>License Key</strong> ด้านซ้ายแล้วกด <strong>ยืนยัน Key</strong>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>

      {/* Discord Server & Bot Link */}
      <div className="rounded-2xl border border-indigo-500/30 bg-[#151922] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Link2 className="h-5 w-5 text-indigo-400" />
            <h2 className="text-base font-bold text-white">เชื่อมบัญชี Discord (คุมฟาร์ม + รับแจ้งเตือน + ยศ VIP)</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href="https://discord.gg/uqB98J8DM"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#5865F2] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#4752C4]"
            >
              เข้า Discord Server
            </a>
            <button
              onClick={handleGenerateDiscordCode}
              disabled={discordBusy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
            >
              <Link2 className="h-3.5 w-3.5" />
              {discordLinked ? "สร้างรหัสเชื่อมใหม่" : "สร้างรหัสเชื่อม Discord"}
            </button>
            {discordLinked && (
              <button
                onClick={handleUnlinkDiscord}
                disabled={discordBusy}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-semibold text-slate-300 hover:bg-rose-600/80 hover:text-white cursor-pointer"
              >
                <Unlink className="h-3.5 w-3.5" />
                ยกเลิกเชื่อม
              </button>
            )}
          </div>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          {discordLinked
            ? `✅ เชื่อมต่อแล้วกับ Discord: ${discordUsername || "สมาชิก"} — สามารถใช้คำสั่ง /farm, /verify, /mykey, /vip และรับแจ้งเตือนใน Discord ได้ทันที`
            : "กด 'สร้างรหัสเชื่อม Discord' แล้วนำรหัส 8 หลักไปกดปุ่มเชื่อมบัญชีในห้อง #link-account หรือพิมพ์ /link ใน Discord Server"}
        </p>
        {discordCode && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-500/40 bg-[#0e1118] px-4 py-2.5">
            <div>
              <span className="text-xs text-slate-400">รหัสเชื่อมบัญชี (หมดอายุใน 10 นาที): </span>
              <code className="ml-1 text-sm font-extrabold tracking-widest text-indigo-300">{discordCode}</code>
            </div>
            <button
              onClick={() => copyKey("discord-code", discordCode)}
              className="flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-semibold text-slate-200 hover:bg-slate-700 cursor-pointer"
            >
              {copiedId === "discord-code" ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedId === "discord-code" ? "คัดลอกแล้ว" : "คัดลอกรหัส"}
            </button>
          </div>
        )}
      </div>

      {/* Encrypted Cloud Backups (E2EE) */}
      <div className="rounded-2xl border border-slate-800 bg-[#151922] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cloud className="h-5 w-5 text-cyan-400" />
            <h2 className="text-base font-bold text-white">สำรองการตั้งค่าบน Cloud (เข้ารหัส E2EE)</h2>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-bold text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" /> เข้ารหัส AES-256-GCM จากเครื่องคุณเท่านั้น
          </span>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          ข้อมูลตั้งค่า SAAS, RAMSettings.ini และ AccountData จะถูกเข้ารหัสฝั่งโปรแกรมด้วยรหัส Sync Passphrase ของคุณก่อนอัปโหลด — เว็บไซต์และฐานข้อมูลไม่สามารถเปิดอ่านข้อมูลข้างในได้
        </p>

        {!cloudReady ? (
          <p className="mt-3 text-xs text-amber-300">
            รออัปเดตตาราง cloud_backups ในฐานข้อมูล — หลังจากรัน SQL Migration แล้วจะแสดงรายการสำรองข้อมูลที่นี่
          </p>
        ) : !cloudBackups.length ? (
          <p className="mt-3 text-sm text-slate-400">
            ยังไม่มีข้อมูลสำรองบน Cloud — เปิดโปรแกรม SAAS บน PC → กดปุ่ม <strong>☁️ Cloud Sync</strong> เพื่อบันทึกขึ้น Cloud ได้ทันที
          </p>
        ) : (
          <div className="mt-4 space-y-2.5">
            {cloudBackups.map((bk) => (
              <div
                key={bk.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-[#0e1118]/80 px-4 py-3 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-cyan-500/15 px-2 py-0.5 font-bold text-cyan-300">
                      v{bk.version}
                    </span>
                    <span className="font-semibold text-white">{bk.device_label || "Windows PC"}</span>
                    <span className="text-slate-400">• {new Date(bk.created_at).toLocaleString("th-TH")}</span>
                    {bk.includes_account_data && (
                      <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                        รวม AccountData.json (E2EE)
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    ไอดี: {bk.item_summary?.account_count ?? 0} | เกมที่บันทึก: {bk.item_summary?.saved_games_count ?? 0} |{" "}
                    RAMSettings: {bk.item_summary?.has_ram_settings ? "มี" : "ไม่มี"} | ขนาดเข้ารหัส:{" "}
                    {Math.max(1, Math.round((bk.item_summary?.encrypted_bytes || 0) / 1024))} KB
                  </div>
                </div>
                <button
                  disabled={deletingBackupId === bk.id}
                  onClick={() => handleDeleteCloudBackup(bk.id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-500/30 bg-red-500/10 px-2.5 py-1 text-[11px] font-semibold text-red-300 hover:bg-red-600 hover:text-white disabled:opacity-50 cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" /> ลบ
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Payment History */}
      <div className="rounded-2xl border border-slate-800 bg-[#151922] p-6">
        <h2 className="text-base font-bold text-white">ประวัติการเติมวันใช้งาน</h2>
        {!data?.payments.length ? (
          <p className="mt-3 text-sm text-slate-400">ยังไม่มีประวัติการชำระเงิน</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 text-xs text-slate-400">
                <tr>
                  <th className="py-2 pr-4">วันที่</th>
                  <th className="py-2 pr-4">แพ็กเกจ</th>
                  <th className="py-2 pr-4">ยอดเงิน</th>
                  <th className="py-2 pr-4">อ้างอิงสลิป</th>
                  <th className="py-2">สถานะ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-300">
                {data.payments.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-4 text-xs">{new Date(p.created_at).toLocaleString("th-TH")}</td>
                    <td className="py-2.5 pr-4">
                      <div>{p.plans?.name || "-"}</div>
                      <div className="text-[11px] text-slate-400">
                        {p.license_id
                          ? `คีย์: ${p.licenses?.license_key || p.license_id}`
                          : "ซื้อคีย์ใหม่"}
                      </div>
                    </td>
                    <td className="py-2.5 pr-4 font-semibold">{p.amount_thb} ฿</td>
                    <td className="py-2.5 pr-4 font-mono text-xs text-slate-400">{p.slip_trans_ref || "-"}</td>
                    <td className="py-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                            p.status === "paid"
                              ? "bg-emerald-500/15 text-emerald-400"
                              : p.status === "rejected"
                                ? "bg-red-500/15 text-red-400"
                                : "bg-slate-700 text-slate-300"
                          }`}
                        >
                          {p.status === "paid" ? "สำเร็จ" : p.status === "rejected" ? "ไม่ผ่าน" : "รอตรวจสลิป"}
                        </span>
                        {p.status !== "paid" && (
                          <a
                            href={`/topup?payment_id=${encodeURIComponent(p.id)}`}
                            onClick={(e) => {
                              e.preventDefault();
                              navigate("topup", `?payment_id=${encodeURIComponent(p.id)}`);
                            }}
                            className="inline-flex items-center rounded-lg bg-blue-600/20 px-2.5 py-0.5 text-xs font-semibold text-blue-300 ring-1 ring-blue-500/40 transition hover:bg-blue-600 hover:text-white"
                          >
                            ส่งสลิปใหม่ →
                          </a>
                        )}
                      </div>
                      {p.status !== "paid" && p.reject_reason && (
                        <div className="mt-1 text-[11px] text-red-400/90">{p.reject_reason}</div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
