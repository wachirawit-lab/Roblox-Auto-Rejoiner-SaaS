import { generateLicenseKey } from "../_shared/crypto";
import { discordApi, syncDiscordRoles, verifyDiscordSignature } from "../_shared/discord";
import { verifyAndSettlePaymentSlip } from "../_shared/slipVerifier";
import { SupabaseAdmin } from "../_shared/supabaseAdmin";
import { getCfg, isUserVip, resolvePublicOrigin, type Env } from "../_shared/types";

const EPHEMERAL_FLAG = 64;

interface DiscordOption {
  name: string;
  type: number;
  value?: string | number | boolean;
}

interface DiscordAttachment {
  id: string;
  url: string;
  filename?: string;
  content_type?: string;
  size?: number;
}

interface DiscordInteraction {
  id: string;
  type: number; // 1=PING, 2=APPLICATION_COMMAND, 3=MESSAGE_COMPONENT, 5=MODAL_SUBMIT
  token: string;
  guild_id?: string;
  channel_id?: string;
  member?: {
    user: { id: string; username: string; global_name?: string };
    roles?: string[];
  };
  user?: { id: string; username: string; global_name?: string };
  data?: {
    name?: string;
    custom_id?: string;
    values?: string[];
    options?: DiscordOption[];
    resolved?: { attachments?: Record<string, DiscordAttachment> };
    components?: Array<{
      type: number;
      components?: Array<{ custom_id: string; value?: string }>;
    }>;
  };
}

interface ProfileRow {
  id: string;
  email: string;
  display_name: string | null;
  role: "user" | "admin";
  is_banned: boolean;
  vip_expires_at: string | null;
  discord_user_id: string | null;
}

interface PlanRow {
  id: string;
  name: string;
  duration_days: number;
  price_thb: number;
  is_active: boolean;
  kind?: string;
}

function ephemeralMsg(content: string, embeds?: unknown[], components?: unknown[]): Response {
  return new Response(
    JSON.stringify({
      type: 4,
      data: {
        flags: EPHEMERAL_FLAG,
        content: content || undefined,
        embeds,
        components,
      },
    }),
    { status: 200, headers: { "Content-Type": "application/json" } }
  );
}

function isAllowedDiscordAttachmentUrl(rawUrl: string): boolean {
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== "https:") return false;
    const h = u.hostname.toLowerCase();
    return h === "cdn.discordapp.com" || h === "media.discordapp.net";
  } catch {
    return false;
  }
}

async function getLinkedProfile(db: SupabaseAdmin, discordUserId: string): Promise<ProfileRow | null> {
  const rows = await db
    .select<ProfileRow>(
      "profiles",
      `discord_user_id=eq.${encodeURIComponent(discordUserId)}&select=id,email,display_name,role,is_banned,vip_expires_at,discord_user_id&limit=1`
    )
    .catch(() => []);
  return rows[0] || null;
}

async function handleLinkCodeConsume(
  env: Env,
  db: SupabaseAdmin,
  discordUser: { id: string; username: string },
  rawCode: string,
  origin: string,
  waitUntil?: (p: Promise<unknown>) => void
): Promise<Response> {
  const code = rawCode.trim().toUpperCase();
  if (!/^[A-Z0-9]{6,12}$/.test(code)) {
    return ephemeralMsg("❌ รูปแบบรหัสเชื่อมบัญชีไม่ถูกต้อง — กดรับรหัส 8 หลักได้ที่หน้าแดชบอร์ดบนเว็บครับ");
  }

  const rows = await db.select<{ code: string; user_id: string; expires_at: string; used_at: string | null }>(
    "discord_link_codes",
    `code=eq.${encodeURIComponent(code)}&select=code,user_id,expires_at,used_at&limit=1`
  );
  const rec = rows[0];
  if (!rec) {
    return ephemeralMsg("❌ ไม่พบรหัสนี้ กรุณากดสร้างรหัสใหม่ที่หน้าแดชบอร์ดบนเว็บครับ");
  }
  if (rec.used_at) {
    return ephemeralMsg("⚠️ รหัสนี้ถูกใช้งานไปแล้ว กรุณากดสร้างรหัสใหม่ครับ");
  }
  if (Date.parse(rec.expires_at) <= Date.now()) {
    return ephemeralMsg("⌛ รหัสนี้หมดอายุแล้ว (มีอายุ 10 นาที) กรุณากดสร้างรหัสใหม่ที่หน้าแดชบอร์ดครับ");
  }

  const [claimed, profRows] = await Promise.all([
    db.update<{ code: string }>(
      "discord_link_codes",
      `code=eq.${encodeURIComponent(code)}&used_at=is.null`,
      { used_at: new Date().toISOString() }
    ),
    db.select<ProfileRow>(
      "profiles",
      `id=eq.${encodeURIComponent(rec.user_id)}&select=id,email,display_name,role,is_banned,vip_expires_at,discord_user_id&limit=1`
    ),
  ]);
  if (!claimed.length) {
    return ephemeralMsg("⚠️ รหัสนี้ถูกใช้งานไปแล้ว");
  }
  const prof = profRows[0];
  return finishDiscordAccountLink(env, db, discordUser, prof, origin, waitUntil);
}

async function finishDiscordAccountLink(
  env: Env,
  db: SupabaseAdmin,
  discordUser: { id: string; username: string },
  prof: ProfileRow | undefined,
  origin: string,
  waitUntil?: (p: Promise<unknown>) => void
): Promise<Response> {
  if (!prof) {
    return ephemeralMsg("❌ ไม่พบข้อมูลบัญชี SAAS นี้");
  }
  if (prof.is_banned) {
    return ephemeralMsg("⛔ บัญชีนี้ถูกระงับการใช้งาน");
  }

  // Clear any old profile that previously held this discord_user_id, then bind new one
  await db
    .update("profiles", `discord_user_id=eq.${encodeURIComponent(discordUser.id)}&id=neq.${encodeURIComponent(prof.id)}`, {
      discord_user_id: null,
      discord_username: null,
      discord_alert_thread_id: null,
    })
    .catch(() => undefined);

  const [, activeLic] = await Promise.all([
    db.update("profiles", `id=eq.${encodeURIComponent(prof.id)}`, {
      discord_user_id: discordUser.id,
      discord_username: discordUser.username.slice(0, 64),
      discord_linked_at: new Date().toISOString(),
    }),
    db
      .select<{ id: string }>(
        "licenses",
        `user_id=eq.${encodeURIComponent(prof.id)}&status=eq.active&expires_at=gt.${encodeURIComponent(new Date().toISOString())}&select=id&limit=1`
      )
      .catch(() => []),
  ]);

  const vipOn = isUserVip(prof);
  const roleJob = syncDiscordRoles(env, discordUser.id, {
    isMember: true,
    isCustomer: activeLic.length > 0,
    isVip: vipOn,
  }).catch(() => undefined);
  if (waitUntil) {
    waitUntil(roleJob);
  } else {
    await roleJob;
  }

  return ephemeralMsg(
    "",
    [
      {
        title: "✅ เชื่อมบัญชี SAAS กับ Discord สำเร็จ!",
        description: `ยินดีต้อนรับ **${prof.display_name || "สมาชิก"}**\nคุณสามารถกดเช็กฟาร์ม, รับแจ้งเตือน Verify ส่วนตัว และซื้อคีย์/VIP ได้จาก Discord ทันที`,
        color: vipOn ? 0xfbbf24 : 0x10b981,
        fields: [
          { name: "สิทธิ์ Serial Key", value: activeLic.length ? "✅ ใช้งานได้" : "ยังไม่มีคีย์", inline: true },
          { name: "สถานะ VIP", value: vipOn ? "👑 VIP ใช้ได้ทุกฟีเจอร์" : "Standard", inline: true },
        ],
      },
    ],
    [
      {
        type: 1,
        components: [
          { type: 2, style: 1, custom_id: "ctrl_farm", label: "📊 ดูสถานะฟาร์ม" },
          { type: 2, style: 5, label: "🌐 เปิดเว็บแดชบอร์ด", url: `${origin}/dashboard` },
        ],
      },
    ]
  );
}

async function handleLinkWithWebCredentials(
  env: Env,
  db: SupabaseAdmin,
  discordUser: { id: string; username: string },
  emailRaw: string,
  passwordRaw: string,
  origin: string,
  waitUntil?: (p: Promise<unknown>) => void
): Promise<Response> {
  const email = emailRaw.trim().toLowerCase();
  const password = passwordRaw;
  if (!email || !email.includes("@") || password.length < 6) {
    return ephemeralMsg("❌ กรุณากรอกอีเมลและรหัสผ่านให้ถูกต้องครับ");
  }
  const cfg = getCfg(env);
  const authKey = cfg.publicAnonKey || cfg.supabaseSecretKey;
  if (!cfg.supabaseUrl || !authKey) {
    return ephemeralMsg("❌ ระบบยังไม่ได้ตั้งค่า Supabase Auth");
  }

  const res = await fetch(`${cfg.supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: { apikey: authKey, "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    return ephemeralMsg("❌ อีเมลหรือรหัสผ่านไม่ถูกต้อง (หากสมัครด้วย Google/Gmail ให้ใช้รหัส 8 หลักจากหน้าแดชบอร์ดแทนครับ)");
  }
  const data = (await res.json().catch(() => ({}))) as { user?: { id?: string } };
  const uid = data.user?.id;
  if (!uid) {
    return ephemeralMsg("❌ ตรวจสอบบัญชีไม่สำเร็จ");
  }
  const profRows = await db.select<ProfileRow>(
    "profiles",
    `id=eq.${encodeURIComponent(uid)}&select=id,email,display_name,role,is_banned,vip_expires_at,discord_user_id&limit=1`
  );
  return finishDiscordAccountLink(env, db, discordUser, profRows[0], origin, waitUntil);
}

async function renderFarmStatus(db: SupabaseAdmin, profile: ProfileRow, origin: string): Promise<Response> {
  const nodes = await db
    .select<{
      device_id: string;
      device_label: string;
      online_count: number;
      verify_count: number;
      disconnected_count: number;
      total_gems: number | null;
      last_seen_at: string;
    }>(
      "farm_nodes",
      `user_id=eq.${encodeURIComponent(profile.id)}&select=device_id,device_label,online_count,verify_count,disconnected_count,total_gems,last_seen_at&order=last_seen_at.desc&limit=10`
    )
    .catch(() => []);

  if (!nodes.length) {
    return ephemeralMsg(
      "📡 ยังไม่พบเครื่องฟาร์มออนไลน์ในระบบ\nกรุณาเปิดโปรแกรม **SAAS** บน PC แล้วติ๊ก **`📡 ส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard`** ครับ"
    );
  }

  let totalOnline = 0;
  let totalVerify = 0;
  let totalDisc = 0;
  let totalGems = 0;

  const lines = nodes.map((n) => {
    const isFresh = Date.now() - Date.parse(n.last_seen_at) < 5 * 60_000;
    totalOnline += n.online_count || 0;
    totalVerify += n.verify_count || 0;
    totalDisc += n.disconnected_count || 0;
    totalGems += Number(n.total_gems || 0);
    const gemTxt = n.total_gems ? ` · 💎 ${Number(n.total_gems).toLocaleString("th-TH")}` : "";
    return `${isFresh ? "🟢" : "⚪"} **${n.device_label || n.device_id}** — ออนไลน์ \`${n.online_count}\` | Verify \`${n.verify_count}\` | หลุด \`${n.disconnected_count}\`${gemTxt}`;
  });

  const vipOn = isUserVip(profile);
  return ephemeralMsg(
    "",
    [
      {
        title: `${vipOn ? "👑 " : ""}📊 สถานะฟาร์มของคุณ (${profile.display_name || "สมาชิก"})`,
        description: lines.join("\n"),
        color: totalVerify > 0 ? 0xf59e0b : 0x10b981,
        fields: [
          { name: "🟢 ออนไลน์รวม", value: `${totalOnline} จอ`, inline: true },
          { name: "🔐 ติด Verify", value: `${totalVerify} จอ`, inline: true },
          { name: "💎 ยอดเพชรรวม", value: totalGems.toLocaleString("th-TH"), inline: true },
        ],
        timestamp: new Date().toISOString(),
      },
    ],
    [
      {
        type: 1,
        components: [
          { type: 2, style: 3, custom_id: "ctrl_cmd:start_farm", label: "▶ เริ่มฟาร์ม" },
          { type: 2, style: 4, custom_id: "ctrl_cmd:stop_farm", label: "⏸ หยุดฟาร์ม" },
          { type: 2, style: 1, custom_id: "ctrl_cmd:scan_gems", label: "💎 สแกน Gem" },
          { type: 2, style: 5, label: "🔓 เปิด Verify", url: `${origin}/verify` },
        ],
      },
    ]
  );
}

async function renderVerifyQueue(db: SupabaseAdmin, profile: ProfileRow, origin: string): Promise<Response> {
  const nowIso = new Date().toISOString();
  const rows = await db
    .select<{ id: string; device_label: string; username: string; expires_at: string }>(
      "verify_sessions",
      `user_id=eq.${encodeURIComponent(profile.id)}&status=eq.pending&expires_at=gt.${encodeURIComponent(nowIso)}&select=id,device_label,username,expires_at&order=updated_at.desc&limit=5`
    )
    .catch(() => []);

  if (!rows.length) {
    return ephemeralMsg("✅ ไม่มีจอที่ติด Human Verification ค้างอยู่ตอนนี้ครับ");
  }

  const btns = rows.slice(0, 4).map((r) => ({
    type: 2,
    style: 5,
    label: `🔓 ${r.username.slice(0, 20)}`,
    url: `${origin}/verify?session=${encodeURIComponent(r.id)}`,
  }));

  return ephemeralMsg(
    "",
    [
      {
        title: `🔐 พบ ${rows.length} จอที่รอ Verify`,
        description: rows.map((r) => `• **${r.username}** (${r.device_label})`).join("\n"),
        color: 0xf59e0b,
      },
    ],
    [{ type: 1, components: btns }]
  );
}

async function renderMyKey(db: SupabaseAdmin, profile: ProfileRow, origin: string): Promise<Response> {
  const lics = await db
    .select<{ license_key: string; status: string; expires_at: string; hwid: string | null }>(
      "licenses",
      `user_id=eq.${encodeURIComponent(profile.id)}&select=license_key,status,expires_at,hwid&order=created_at.desc&limit=5`
    )
    .catch(() => []);

  const vipOn = isUserVip(profile);
  const vipTxt = vipOn
    ? profile.role === "admin"
      ? "👑 Admin / VIP ใช้ได้ทุกฟีเจอร์ (ถาวร)"
      : `👑 VIP ใช้ได้ทุกฟีเจอร์ (หมดอายุ ${new Date(profile.vip_expires_at!).toLocaleDateString("th-TH")})`
    : "Standard (อัปเกรด VIP เพียง +49฿/เดือน)";

  const licLines = lics.length
    ? lics.map((l) => {
        const exp = new Date(l.expires_at).toLocaleDateString("th-TH");
        return `• \`${l.license_key}\` — **${l.status}** (หมดอายุ ${exp})`;
      })
    : ["ยังไม่มี Serial Key (กดรับฟรี 7 วัน หรือซื้อแพ็กเกจได้เลย)"];

  return ephemeralMsg(
    "",
    [
      {
        title: `🔑 ข้อมูลบัญชี: ${profile.display_name || "สมาชิก"}`,
        color: vipOn ? 0xfbbf24 : 0x3b82f6,
        fields: [
          { name: "👑 สถานะ VIP", value: vipTxt, inline: false },
          { name: "🎫 Serial Keys", value: licLines.join("\n"), inline: false },
        ],
      },
    ],
    [
      {
        type: 1,
        components: [
          { type: 2, style: 5, label: "💳 เติมวัน / เปิด VIP", url: `${origin}/topup` },
        ],
      },
    ]
  );
}

async function renderShopPlans(
  db: SupabaseAdmin,
  kindFilter: "license" | "vip_addon"
): Promise<Response> {
  let plans: PlanRow[] = [];
  try {
    plans = await db.select<PlanRow>(
      "plans",
      "is_active=eq.true&select=id,name,duration_days,price_thb,is_active,kind&order=price_thb.asc"
    );
  } catch {
    plans = await db.select<PlanRow>(
      "plans",
      "is_active=eq.true&select=id,name,duration_days,price_thb,is_active&order=price_thb.asc"
    );
  }

  const filtered = plans.filter((p) =>
    kindFilter === "vip_addon" ? p.kind === "vip_addon" : p.kind !== "vip_addon"
  );
  if (!filtered.length) {
    return ephemeralMsg("⚠️ ยังไม่มีแพ็กเกจในหมวดนี้ กรุณาติดต่อ Admin ครับ");
  }

  const options = filtered.slice(0, 25).map((p) => ({
    label: `${p.name} (${p.price_thb} บาท)`.slice(0, 100),
    description: `ใช้งานได้ ${p.duration_days} วัน`,
    value: p.id,
  }));

  return ephemeralMsg(
    "",
    [
      {
        title:
          kindFilter === "vip_addon"
            ? "👑 เปิด / ต่ออายุ VIP ใช้ได้ทุกฟีเจอร์"
            : "🛒 เลือกแพ็กเกจ Serial Key ที่ต้องการ",
        description:
          kindFilter === "vip_addon"
            ? "VIP นับวันแยกจาก Serial Key หลัก (+49฿/เดือน) ใช้ได้ครบทั้ง Gem OCR 15 นาที, กราฟ 30 วัน, Monitor 10 เครื่อง, Night Mode แยกไอดี และห้อง VIP Lounge"
            : "เลือกแพ็กเกจด้านล่างเพื่อสร้างรายการชำระเงิน PromptPay QR แล้วอัปโหลดสลิปผ่านคำสั่ง `/verify_slip` ได้ทันที",
        color: kindFilter === "vip_addon" ? 0xfbbf24 : 0x3b82f6,
      },
    ],
    [
      {
        type: 1,
        components: [
          {
            type: 3,
            custom_id: "shop_plan_select",
            placeholder: "เลือกแพ็กเกจที่ต้องการสั่งซื้อ...",
            options,
          },
        ],
      },
    ]
  );
}

async function handleCreatePaymentFromDiscord(
  env: Env,
  db: SupabaseAdmin,
  profile: ProfileRow,
  planId: string,
  origin: string
): Promise<Response> {
  const cfg = getCfg(env);
  if (!cfg.promptpayId) {
    return ephemeralMsg("❌ ระบบยังไม่ได้ตั้งค่าเบอร์ PromptPay กรุณาติดต่อ Admin ครับ");
  }
  const plans = await db
    .select<PlanRow>("plans", `id=eq.${encodeURIComponent(planId)}&is_active=eq.true&select=id,name,duration_days,price_thb,kind&limit=1`)
    .catch(() => []);
  const plan = plans[0];
  if (!plan) {
    return ephemeralMsg("❌ ไม่พบแพ็กเกจที่เลือก");
  }

  const inserted = await db.insert<{ id: string; amount_thb: number }>("payments", {
    user_id: profile.id,
    plan_id: plan.id,
    license_id: null,
    amount_thb: plan.price_thb,
    status: "pending",
  });
  const payId = inserted[0]?.id || "";
  const qrImgUrl = `https://promptpay.io/${encodeURIComponent(cfg.promptpayId)}/${plan.price_thb}.png`;

  return ephemeralMsg(
    "",
    [
      {
        title: `💳 ชำระเงิน: ${plan.name}`,
        description:
          `ยอดโอน: **${plan.price_thb} บาท** (${plan.duration_days} วัน)\n` +
          `รหัสรายการ: \`${payId}\`\n\n` +
          `**วิธีชำระเงิน:**\n` +
          `1. สแกน QR PromptPay ด้านล่างด้วยแอปธนาคาร\n` +
          `2. พิมพ์คำสั่ง \`/verify_slip\` พร้อมแนบรูปสลิป และใส่ \`payment_id: ${payId}\`\n` +
          `*(หรือกดปุ่มด้านล่างเพื่อแนบสลิปบนหน้าเว็บได้เช่นกัน)*`,
        color: 0x06b6d4,
        image: { url: qrImgUrl },
      },
    ],
    [
      {
        type: 1,
        components: [{ type: 2, style: 5, label: "🌐 ไปหน้าเติมวันบนเว็บ", url: `${origin}/topup` }],
      },
    ]
  );
}

async function handleVipGemStats(db: SupabaseAdmin, profile: ProfileRow): Promise<Response> {
  if (!isUserVip(profile)) {
    return ephemeralMsg(
      "👑 ฟีเจอร์นี้เฉพาะ **VIP ใช้ได้ทุกฟีเจอร์ (+49฿/เดือน)** เท่านั้นครับ — กดปุ่มซื้อ VIP ในห้อง `#buy-panel` เพื่อเปิดใช้งานได้เลย"
    );
  }
  const sinceIso = new Date(Date.now() - 30 * 24 * 3600_000).toISOString();
  const rows = await db
    .select<{ device_label: string; total_gems: number; recorded_at: string }>(
      "gem_history",
      `user_id=eq.${encodeURIComponent(profile.id)}&recorded_at=gte.${encodeURIComponent(sinceIso)}&select=device_label,total_gems,recorded_at&order=recorded_at.desc&limit=40`
    )
    .catch(() => []);

  if (!rows.length) {
    return ephemeralMsg("💎 ยังไม่มีข้อมูลประวัติ Gem ย้อนหลัง (เปิด **`💎 อ่าน Gem OCR`** ในโปรแกรมแล้วรอสแกน 1 รอบครับ)");
  }

  const latest = rows[0];
  const oldest = rows[rows.length - 1];
  const diffGems = Math.max(0, Number(latest.total_gems || 0) - Number(oldest.total_gems || 0));
  const hours = Math.max(0.25, (Date.parse(latest.recorded_at) - Date.parse(oldest.recorded_at)) / 3600_000);
  const gemPerHr = Math.round(diffGems / hours);

  return ephemeralMsg("", [
    {
      title: "👑 สถิติเพชรฟ้า 30 วันล่าสุด (VIP)",
      color: 0xfbbf24,
      fields: [
        { name: "💎 ยอดล่าสุด", value: `${Number(latest.total_gems).toLocaleString("th-TH")} Gem`, inline: true },
        { name: "⚡ เฉลี่ย", value: `~${gemPerHr.toLocaleString("th-TH")} Gem/ชม.`, inline: true },
        { name: "🖥 เครื่องล่าสุด", value: latest.device_label || "-", inline: true },
      ],
      timestamp: latest.recorded_at,
    },
  ]);
}

async function handleOpenTicket(
  env: Env,
  discordUser: { id: string; username: string },
  isVipTicket: boolean
): Promise<Response> {
  const guildId = (env.DISCORD_GUILD_ID || "").trim();
  const catId = (env.DISCORD_SUPPORT_CATEGORY_ID || "").trim();
  if (!guildId || !catId) {
    return ephemeralMsg("⚠️ ระบบ Ticket ยังไม่ได้ตั้งค่า `DISCORD_SUPPORT_CATEGORY_ID` บน Cloudflare");
  }

  const safeName = discordUser.username.toLowerCase().replace(/[^a-z0-9-]/g, "").slice(0, 14) || "user";
  const chName = isVipTicket ? `vip-ticket-${safeName}` : `ticket-${safeName}`;

  const overwrites: Array<{ id: string; type: number; allow?: string; deny?: string }> = [
    { id: guildId, type: 0, deny: "1024" }, // Deny VIEW_CHANNEL for @everyone
    { id: discordUser.id, type: 1, allow: "3072" }, // Allow VIEW_CHANNEL + SEND_MESSAGES for user
  ];

  const created = await discordApi<{ id: string }>(env, `/guilds/${guildId}/channels`, "POST", {
    name: chName,
    type: 0,
    parent_id: catId,
    permission_overwrites: overwrites,
    topic: `Support Ticket for <@${discordUser.id}>${isVipTicket ? " [VIP PRIORITY]" : ""}`,
  });

  if (!created.ok || !created.data?.id) {
    return ephemeralMsg(`❌ เปิดห้อง Ticket ไม่สำเร็จ: ${created.message || "unknown"}`);
  }

  const chId = created.data.id;
  await discordApi(env, `/channels/${chId}/messages`, "POST", {
    content: `<@${discordUser.id}>`,
    embeds: [
      {
        title: isVipTicket ? "👑 VIP Priority Support Ticket" : "🎫 Support Ticket",
        description:
          "แจ้งปัญหาการใช้งาน / สลิป / รีเซ็ต HWID ได้เลยครับ ทีมงานจะเข้ามาดูแลโดยเร็วที่สุด",
        color: isVipTicket ? 0xfbbf24 : 0x3b82f6,
      },
    ],
    components: [
      {
        type: 1,
        components: [{ type: 2, style: 4, custom_id: "ticket_close", label: "🔒 ปิด Ticket นี้" }],
      },
    ],
  });

  return ephemeralMsg(`✅ เปิดห้อง Ticket เรียบร้อยแล้ว: <#${chId}>`);
}

export const onRequestPost: PagesFunction<Env> = async ({ request, env, waitUntil }) => {
  const pubKey = (env.DISCORD_PUBLIC_KEY || "").trim();
  if (!pubKey) {
    return new Response("Missing DISCORD_PUBLIC_KEY", { status: 500 });
  }

  const sig = request.headers.get("X-Signature-Ed25519") || "";
  const ts = request.headers.get("X-Signature-Timestamp") || "";
  const rawBody = await request.text();

  const valid = await verifyDiscordSignature(rawBody, sig, ts, pubKey);
  if (!valid) {
    return new Response("Invalid request signature", { status: 401 });
  }

  let body: DiscordInteraction;
  try {
    body = JSON.parse(rawBody) as DiscordInteraction;
  } catch {
    return new Response("Bad JSON", { status: 400 });
  }

  // Discord PING verification
  if (body.type === 1) {
    return new Response(JSON.stringify({ type: 1 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }

  const dUser = body.member?.user || body.user;
  if (!dUser?.id) {
    return ephemeralMsg("❌ ไม่พบข้อมูลผู้ใช้ Discord");
  }

  const db = new SupabaseAdmin(env);
  const origin = resolvePublicOrigin(env, request.url) || "https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev";

  // Modal Submit: Link Account (Code or Email+Password)
  if (body.type === 5 && body.data?.custom_id === "link_modal_submit") {
    const codeVal =
      body.data.components?.[0]?.components?.find((c) => c.custom_id === "link_code_input")?.value || "";
    return handleLinkCodeConsume(env, db, dUser, codeVal, origin, waitUntil);
  }
  if (body.type === 5 && body.data?.custom_id === "link_email_modal_submit") {
    const emailVal =
      body.data.components?.[0]?.components?.find((c) => c.custom_id === "link_email_input")?.value || "";
    const passVal =
      body.data.components?.[1]?.components?.find((c) => c.custom_id === "link_pass_input")?.value || "";
    return handleLinkWithWebCredentials(env, db, dUser, emailVal, passVal, origin, waitUntil);
  }

  // Component Interactions (Buttons & Select Menus)
  if (body.type === 3) {
    const cid = body.data?.custom_id || "";

    if (cid === "rule_verify") {
      waitUntil(syncDiscordRoles(env, dUser.id, { isMember: true }).catch(() => undefined));
      return ephemeralMsg("✅ ยืนยันตัวตนเรียบร้อย! คุณได้รับยศ **@Member** แล้วครับ");
    }

    if (cid === "link_open_modal") {
      return new Response(
        JSON.stringify({
          type: 9, // MODAL
          data: {
            custom_id: "link_modal_submit",
            title: "เชื่อมบัญชี SAAS ↔ Discord",
            components: [
              {
                type: 1,
                components: [
                  {
                    type: 4,
                    custom_id: "link_code_input",
                    style: 1,
                    label: "รหัสเชื่อมบัญชี 8 หลัก (จากหน้าแดชบอร์ด)",
                    placeholder: "เช่น ABCD2345",
                    min_length: 6,
                    max_length: 12,
                    required: true,
                  },
                ],
              },
            ],
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }

    if (cid === "link_open_email_modal") {
      return new Response(
        JSON.stringify({
          type: 9, // MODAL
          data: {
            custom_id: "link_email_modal_submit",
            title: "ผูกบัญชีเว็บที่มีอยู่ ↔ Discord",
            components: [
              {
                type: 1,
                components: [
                  {
                    type: 4,
                    custom_id: "link_email_input",
                    style: 1,
                    label: "อีเมลที่สมัครไว้บนเว็บ SAAS",
                    placeholder: "example@gmail.com",
                    min_length: 5,
                    max_length: 120,
                    required: true,
                  },
                ],
              },
              {
                type: 1,
                components: [
                  {
                    type: 4,
                    custom_id: "link_pass_input",
                    style: 1,
                    label: "รหัสผ่านบัญชีเว็บ (หากใช้ Gmail ให้ใช้รหัส 8 หลักแทน)",
                    placeholder: "รหัสผ่านอย่างน้อย 6 ตัวอักษร",
                    min_length: 6,
                    max_length: 100,
                    required: true,
                  },
                ],
              },
            ],
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }

    if (cid === "ticket_close") {
      if (body.channel_id) {
        await discordApi(env, `/channels/${body.channel_id}`, "DELETE");
      }
      return ephemeralMsg("🔒 กำลังปิด Ticket...");
    }

    if (cid === "ticket_open") {
      return handleOpenTicket(env, dUser, false);
    }

    if (cid === "vip_ticket_open") {
      const prof = await getLinkedProfile(db, dUser.id);
      if (!prof || !isUserVip(prof)) {
        return ephemeralMsg("👑 ปุ่ม Ticket คิวด่วนสำหรับสมาชิก **VIP ใช้ได้ทุกฟีเจอร์** เท่านั้นครับ");
      }
      return handleOpenTicket(env, dUser, true);
    }

    const prof = await getLinkedProfile(db, dUser.id);
    if (!prof) {
      return ephemeralMsg(
        `🔗 กรุณาเชื่อมบัญชี SAAS กับ Discord ก่อนใช้งานครับ\nไปที่ ${origin}/dashboard → กดสร้างรหัสเชื่อม Discord แล้วพิมพ์ \`/link\` หรือกดปุ่ม **เชื่อมบัญชี SAAS**`
      );
    }
    if (prof.is_banned) {
      return ephemeralMsg("⛔ บัญชีนี้ถูกระงับการใช้งาน");
    }

    if (cid === "shop_buy_key") return renderShopPlans(db, "license");
    if (cid === "shop_buy_vip") return renderShopPlans(db, "vip_addon");
    if (cid === "shop_plan_select") {
      const planId = body.data?.values?.[0] || "";
      return handleCreatePaymentFromDiscord(env, db, prof, planId, origin);
    }
    if (cid === "shop_claim_trial") {
      const exist = await db.select<{ id: string }>(
        "licenses",
        `user_id=eq.${encodeURIComponent(prof.id)}&select=id&limit=1`
      );
      if (exist.length) {
        return ephemeralMsg("⚠️ บัญชีนี้ใช้สิทธิ์ทดลองฟรี 7 วันไปแล้วครับ");
      }
      const exp = new Date(Date.now() + 7 * 24 * 3600_000).toISOString();
      const created = await db.insert<{ license_key: string }>("licenses", {
        user_id: prof.id,
        license_key: generateLicenseKey("RAMX"),
        expires_at: exp,
        status: "active",
        is_trial: true,
        note: "Free Trial 7 วัน (Discord)",
      });
      await syncDiscordRoles(env, dUser.id, { isMember: true, isCustomer: true });
      return ephemeralMsg(
        `🎁 เปิดสิทธิ์ทดลองฟรี 7 วันสำเร็จ!\nSerial Key: \`${created[0]?.license_key || ""}\``
      );
    }

    if (cid === "ctrl_farm") return renderFarmStatus(db, prof, origin);
    if (cid === "ctrl_verify") return renderVerifyQueue(db, prof, origin);
    if (cid === "ctrl_mykey") return renderMyKey(db, prof, origin);
    if (cid === "vip_gem_stats") return handleVipGemStats(db, prof);

    if (cid.startsWith("ctrl_cmd:")) {
      const cmdName = cid.split(":")[1] as "start_farm" | "stop_farm" | "scan_gems";
      if (!["start_farm", "stop_farm", "scan_gems"].includes(cmdName)) {
        return ephemeralMsg("❌ คำสั่งไม่ถูกต้อง");
      }
      const nodes = await db
        .select<{ device_id: string; device_label: string }>(
          "farm_nodes",
          `user_id=eq.${encodeURIComponent(prof.id)}&select=device_id,device_label&limit=10`
        )
        .catch(() => []);
      if (!nodes.length) {
        return ephemeralMsg("⚠️ ไม่พบเครื่องฟาร์มที่เชื่อมไว้");
      }
      await Promise.all(
        nodes.map((n) =>
          db.insert("device_commands", {
            user_id: prof.id,
            device_id: n.device_id,
            command: cmdName,
            source: "discord",
          })
        )
      );
      return ephemeralMsg(
        `✅ ส่งคำสั่ง \`${cmdName}\` ไปยัง ${nodes.length} เครื่องแล้ว (โปรแกรมบน PC จะรับคำสั่งภายในไม่กี่วินาที)`
      );
    }
  }

  // Slash Commands (type=2)
  if (body.type === 2) {
    const cmd = body.data?.name || "";
    const opts = body.data?.options || [];
    const getOpt = (name: string) => opts.find((o) => o.name === name)?.value;

    if (cmd === "link") {
      const code = String(getOpt("code") || "");
      return handleLinkCodeConsume(env, db, dUser, code, origin, waitUntil);
    }

    const prof = await getLinkedProfile(db, dUser.id);
    if (!prof) {
      return ephemeralMsg(
        `🔗 กรุณาเชื่อมบัญชี SAAS ก่อนใช้งาน: ไปที่ ${origin}/dashboard → กดรับรหัสเชื่อม Discord แล้วพิมพ์ \`/link code:รหัส8หลัก\``
      );
    }
    if (prof.is_banned) {
      return ephemeralMsg("⛔ บัญชีนี้ถูกระงับการใช้งาน");
    }

    if (cmd === "farm") return renderFarmStatus(db, prof, origin);
    if (cmd === "verify") return renderVerifyQueue(db, prof, origin);
    if (cmd === "mykey") return renderMyKey(db, prof, origin);
    if (cmd === "buy") return renderShopPlans(db, "license");
    if (cmd === "vip") return renderShopPlans(db, "vip_addon");
    if (cmd === "vip_stats") return handleVipGemStats(db, prof);

    if (cmd === "verify_slip") {
      const paymentId = String(getOpt("payment_id") || "").trim();
      const attId = String(getOpt("slip") || "").trim();
      const att = body.data?.resolved?.attachments?.[attId];
      if (!paymentId || !att?.url) {
        return ephemeralMsg("❌ กรุณาระบุ `payment_id` และแนบรูปสลิปให้ครบถ้วนครับ");
      }
      if (!isAllowedDiscordAttachmentUrl(att.url)) {
        return ephemeralMsg("❌ ลิงก์ไฟล์แนบไม่ถูกต้อง");
      }
      if (att.size && att.size > 8 * 1024 * 1024) {
        return ephemeralMsg("❌ ขนาดรูปสลิปต้องไม่เกิน 8 MB");
      }
      const imgRes = await fetch(att.url);
      if (!imgRes.ok) {
        return ephemeralMsg("❌ ดาวน์โหลดรูปสลิปจาก Discord ไม่สำเร็จ");
      }
      const blob = await imgRes.blob();
      const res = await verifyAndSettlePaymentSlip({
        env,
        db,
        userId: prof.id,
        paymentId,
        slipBlob: blob,
        slipFileName: att.filename || "slip.jpg",
      });
      if (!res.ok) {
        return ephemeralMsg(`❌ ${res.error || "ตรวจสลิปไม่ผ่าน"}`);
      }
      const keyLine = res.license_key ? `\n🔑 Key: \`${res.license_key}\`` : "";
      return ephemeralMsg(`✅ ${res.message}${keyLine}\nยศใน Discord ถูกอัปเดตให้เรียบร้อยแล้วครับ!`);
    }
  }

  return ephemeralMsg("⚠️ ไม่รองรับคำสั่งนี้");
};
