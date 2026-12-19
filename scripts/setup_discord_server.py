"""
1-Click Enterprise Discord Server + VIP Lounge + Bot Commands Auto-Setup
Pure Python stdlib (no third-party packages required).

Usage:
  python scripts/setup_discord_server.py --token YOUR_BOT_TOKEN --app-id YOUR_APP_ID --guild-id YOUR_GUILD_ID
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

API = "https://discord.com/api/v10"
PERM_VIEW_CHANNEL = 1 << 10       # 1024
PERM_SEND_MESSAGES = 1 << 11      # 2048
PERM_CREATE_PRIVATE_THREADS = 1 << 36
PERM_SEND_IN_THREADS = 1 << 38


def api_req(
    token: str,
    path: str,
    method: str = "GET",
    body: Optional[Any] = None,
) -> Any:
    url = f"{API}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bot {token}",
            "Content-Type": "application/json",
            "User-Agent": "SAAS-DiscordSetup/1.0",
        },
    )
    for _attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15.0) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="ignore")
            if exc.code == 429:
                retry_after = 1.5
                try:
                    retry_after = float(json.loads(raw_err).get("retry_after", 1.5))
                except Exception:
                    pass
                time.sleep(retry_after + 0.2)
                continue
            raise RuntimeError(f"Discord HTTP {exc.code} on {method} {path}: {raw_err}") from exc
    raise RuntimeError(f"Rate limited on {method} {path}")


def ensure_role(token: str, guild_id: str, existing: List[dict], name: str, color: int, hoist: bool) -> str:
    for r in existing:
        if r.get("name") == name:
            print(f"  [Role exists] {name} -> {r['id']}")
            return str(r["id"])
    created = api_req(
        token,
        f"/guilds/{guild_id}/roles",
        "POST",
        {"name": name, "color": color, "hoist": hoist, "mentionable": False},
    )
    print(f"  [Role created] {name} -> {created['id']}")
    return str(created["id"])


def ensure_channel(
    token: str,
    guild_id: str,
    existing: List[dict],
    name: str,
    ch_type: int,
    parent_id: Optional[str] = None,
    overwrites: Optional[List[dict]] = None,
    topic: str = "",
) -> str:
    for ch in existing:
        if ch.get("name") == name and ch.get("type") == ch_type and (parent_id is None or ch.get("parent_id") == parent_id):
            print(f"  [Channel exists] {name} -> {ch['id']}")
            return str(ch["id"])
    payload: Dict[str, Any] = {"name": name, "type": ch_type}
    if parent_id:
        payload["parent_id"] = parent_id
    if overwrites is not None:
        payload["permission_overwrites"] = overwrites
    if topic:
        payload["topic"] = topic
    created = api_req(token, f"/guilds/{guild_id}/channels", "POST", payload)
    existing.append(created)
    print(f"  [Channel created] {name} -> {created['id']}")
    time.sleep(0.25)
    return str(created["id"])


def post_panel(
    token: str,
    channel_id: str,
    embed: dict,
    components: Optional[List[dict]] = None,
    force: bool = False,
) -> None:
    if not force:
        try:
            recent = api_req(token, f"/channels/{channel_id}/messages?limit=15")
            if isinstance(recent, list):
                target_title = str(embed.get("title") or "").strip()
                for m in recent:
                    for em in m.get("embeds") or []:
                        if str(em.get("title") or "").strip() == target_title:
                            print(f"  [Panel exists] {target_title[:42]}")
                            return
        except Exception:
            pass
    body: Dict[str, Any] = {"embeds": [embed]}
    if components:
        body["components"] = components
    api_req(token, f"/channels/{channel_id}/messages", "POST", body)
    print(f"  [Panel posted] {str(embed.get('title') or '')[:42]}")
    time.sleep(0.25)


def register_slash_commands(token: str, app_id: str, guild_id: str) -> None:
    commands = [
        {
            "name": "link",
            "description": "เชื่อมบัญชี SAAS กับ Discord ด้วยรหัส 8 หลักจากหน้าแดชบอร์ด",
            "options": [{"name": "code", "description": "รหัสเชื่อมบัญชี 8 หลัก", "type": 3, "required": True}],
        },
        {"name": "farm", "description": "ดูสถานะฟาร์มและยอดเพชรทั้งหมดของคุณ (เห็นคนเดียว)"},
        {"name": "verify", "description": "ดูคิวหน้าจอที่ติด Human Verification และเปิดกดยืนยัน"},
        {"name": "mykey", "description": "ดู Serial Key, วันหมดอายุ และสถานะ VIP"},
        {"name": "buy", "description": "เลือกซื้อแพ็กเกจ Serial Key ผ่าน PromptPay QR"},
        {"name": "vip", "description": "เปิดหรือต่ออายุ VIP ใช้ได้ทุกฟีเจอร์ (+49฿/เดือน)"},
        {"name": "vip_stats", "description": "ดูสถิติยอดเพชร 30 วันและ Gem/ชม. (เฉพาะ VIP)"},
        {
            "name": "verify_slip",
            "description": "ส่งรูปสลิปโอนเงินเพื่อตรวจ SlipOK อัตโนมัติและรับคีย์/VIP ทันที",
            "options": [
                {"name": "payment_id", "description": "รหัสรายการชำระเงิน (UUID)", "type": 3, "required": True},
                {"name": "slip", "description": "รูปภาพสลิปการโอนเงิน", "type": 11, "required": True},
            ],
        },
    ]
    api_req(token, f"/applications/{app_id}/guilds/{guild_id}/commands", "PUT", commands)
    print(f"  [Slash Commands] Registered {len(commands)} guild commands!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-setup SAAS Enterprise Discord Server + VIP Lounge")
    parser.add_argument("--token", default=os.environ.get("DISCORD_BOT_TOKEN", ""), help="Discord Bot Token")
    parser.add_argument("--app-id", default=os.environ.get("DISCORD_APP_ID", ""), help="Discord Application ID")
    parser.add_argument("--guild-id", default=os.environ.get("DISCORD_GUILD_ID", ""), help="Discord Server (Guild) ID")
    parser.add_argument(
        "--site-url",
        default="https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev",
        help="SAAS Public Website Origin",
    )
    parser.add_argument(
        "--force-panels",
        action="store_true",
        help="Repost panels even if a panel with the same title already exists",
    )
    args = parser.parse_args()

    token = args.token.strip()
    app_id = args.app_id.strip()
    guild_id = args.guild_id.strip()
    site_url = args.site_url.strip().rstrip("/")

    if not token or not app_id or not guild_id:
        raise SystemExit("ERROR: Please pass --token, --app-id, and --guild-id (or set env vars).")

    print("== 1. Creating Auto-Roles ==")
    roles = api_req(token, f"/guilds/{guild_id}/roles")
    role_vip = ensure_role(token, guild_id, roles, "VIP", 0xFBBF24, True)
    role_cust = ensure_role(token, guild_id, roles, "Customer", 0x10B981, True)
    role_member = ensure_role(token, guild_id, roles, "Member", 0x38BDF8, False)

    everyone_id = guild_id
    ro_everyone = [{"id": everyone_id, "type": 0, "deny": str(PERM_SEND_MESSAGES)}]
    vip_only = [
        {"id": everyone_id, "type": 0, "deny": str(PERM_VIEW_CHANNEL)},
        {"id": role_vip, "type": 0, "allow": str(PERM_VIEW_CHANNEL | PERM_SEND_MESSAGES)},
    ]
    vip_ro = [
        {"id": everyone_id, "type": 0, "deny": str(PERM_VIEW_CHANNEL)},
        {"id": role_vip, "type": 0, "allow": str(PERM_VIEW_CHANNEL), "deny": str(PERM_SEND_MESSAGES)},
    ]
    private_thread_host = [
        {
            "id": everyone_id,
            "type": 0,
            "allow": str(PERM_VIEW_CHANNEL),
            "deny": str(PERM_SEND_MESSAGES | PERM_CREATE_PRIVATE_THREADS),
        }
    ]

    print("== 2. Creating Categories & Channels ==")
    channels = api_req(token, f"/guilds/{guild_id}/channels")

    cat_start = ensure_channel(token, guild_id, channels, "📌 START HERE", 4)
    ch_rules = ensure_channel(token, guild_id, channels, "rules-and-verify", 0, cat_start, ro_everyone)
    ch_ann = ensure_channel(token, guild_id, channels, "announcements", 0, cat_start, ro_everyone)
    ch_guides = ensure_channel(token, guild_id, channels, "guides-and-downloads", 0, cat_start, ro_everyone)

    cat_store = ensure_channel(token, guild_id, channels, "💎 STORE & VIP", 4)
    ch_price = ensure_channel(token, guild_id, channels, "pricing-and-vip", 0, cat_store, ro_everyone)
    ch_buy = ensure_channel(token, guild_id, channels, "buy-panel", 0, cat_store, ro_everyone)
    ch_orders = ensure_channel(token, guild_id, channels, "order-logs", 0, cat_store, ro_everyone)

    cat_ctrl = ensure_channel(token, guild_id, channels, "🤖 SAAS CONTROL CENTER", 4)
    ch_link = ensure_channel(token, guild_id, channels, "link-account", 0, cat_ctrl, ro_everyone)
    ch_panel = ensure_channel(token, guild_id, channels, "bot-control-panel", 0, cat_ctrl, ro_everyone)
    ch_alerts = ensure_channel(token, guild_id, channels, "private-alerts", 0, cat_ctrl, private_thread_host)

    cat_vip = ensure_channel(token, guild_id, channels, "👑 VIP LOUNGE", 4, overwrites=vip_only)
    ch_vip_hub = ensure_channel(token, guild_id, channels, "vip-control-hub", 0, cat_vip, vip_ro)
    ensure_channel(token, guild_id, channels, "vip-priority-alerts", 0, cat_vip, vip_ro)
    ch_vip_ticket = ensure_channel(token, guild_id, channels, "vip-priority-ticket", 0, cat_vip, vip_ro)
    ensure_channel(token, guild_id, channels, "vip-lounge", 0, cat_vip, vip_only)

    cat_sup = ensure_channel(token, guild_id, channels, "🎫 SUPPORT & COMMUNITY", 4)
    ch_ticket = ensure_channel(token, guild_id, channels, "open-ticket", 0, cat_sup, ro_everyone)
    ensure_channel(token, guild_id, channels, "general-chat", 0, cat_sup)
    ensure_channel(token, guild_id, channels, "showcase-gems", 0, cat_sup)

    print("== 3. Posting Interactive Panels & Customer Guides ==")
    fp = bool(args.force_panels)
    post_panel(
        token,
        ch_guides,
        {
            "title": "🚀 คู่มือเริ่มต้นใช้งาน SAAS (4 ขั้นตอนสำหรับลูกค้าใหม่)",
            "description": (
                f"**ขั้นตอนที่ 1 — ยืนยันตัวตนใน Discord**\n"
                f"ไปที่ห้อง <#{ch_rules}> แล้วกดปุ่ม **`✅ ยืนยันตัวตนเข้าเซิร์ฟเวอร์`** เพื่อรับยศ `@Member`\n\n"
                f"**ขั้นตอนที่ 2 — สมัครบัญชี SAAS & รับทดลองฟรี 7 วัน**\n"
                f"เข้าเว็บ {site_url}/register สมัครสมาชิกด้วยอีเมล → กด **รับสิทธิ์ทดลองฟรี 7 วัน** (หรือซื้อคีย์ที่ <#{ch_buy}>)\n\n"
                f"**ขั้นตอนที่ 3 — เชื่อมบัญชี SAAS ↔ Discord**\n"
                f"1. เปิดหน้า {site_url}/dashboard → กดปุ่ม **`สร้างรหัสเชื่อม Discord`** (ได้รหัส 8 หลัก)\n"
                f"2. มากดปุ่ม **`🔗 กรอกรหัสเชื่อมบัญชี`** ในห้อง <#{ch_link}> (หรือพิมพ์ `/link code:รหัส`)\n"
                f"3. ระบบจะอัปเดตยศ `@Customer` / `@VIP` และเปิดใช้คำสั่งส่วนตัวให้ทันที\n\n"
                f"**ขั้นตอนที่ 4 — คุมฟาร์ม & รับแจ้งเตือน**\n"
                f"กดปุ่มเช็กจอออนไลน์, ยอดเพชร, คิว Verify และสั่งงาน PC ได้ที่ห้อง <#{ch_panel}> *(ทุกคำสั่งเห็นเฉพาะคุณคนเดียว)*"
            ),
            "color": 0x38BDF8,
        },
        force=fp,
    )
    post_panel(
        token,
        ch_guides,
        {
            "title": "💻 วิธีติดตั้งโปรแกรมบน Windows & ตั้งค่าฟาร์มให้ปลอดภัย",
            "description": (
                f"1. **ดาวน์โหลดตัวติดตั้งล่าสุด** จาก {site_url}/dashboard *(ถ้าขึ้นหน้าต่างฟ้า Windows SmartScreen กด More info → Run anyway)*\n"
                "2. เปิดโปรแกรม → กดปุ่ม **`👤 เข้าสู่ระบบ`** ด้านบนขวา *(แนะนำ Login ด้วยอีเมล/รหัสผ่านในโปรแกรมโดยตรง เพื่อไม่ให้ Session ชนกับเบราว์เซอร์)*\n"
                "3. วาง **License Key** ที่ได้จากหน้าเว็บ/Discord แล้วกด **`ยืนยัน Key`**\n"
                "4. กด **`โหลด/อัปเดต RAM`** → กด **`รีเซ็ต Multi-Roblox`** 1 ครั้งก่อนเปิดหลายจอ\n"
                "5. **เปิดโหมดสำคัญก่อนเริ่มฟาร์ม:**\n"
                "   • ติ๊ก **`📡 ส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard`** (เพื่อดูสถานะในเว็บ & Discord `/farm`)\n"
                "   • ติ๊ก **`📲 ส่งปุ่ม Remote Verify ไป Telegram`** (รับปุ่มกดยืนยันจากมือถือ + Mini App สำหรับ VIP)\n"
                "   • เปิด **`🛡 โหมดเฝ้าระวังหลุดอัตโนมัติ (Watchdog)`** แล้วกดเริ่มทำงาน"
            ),
            "color": 0x10B981,
        },
        force=fp,
    )
    post_panel(
        token,
        ch_guides,
        {
            "title": "🗺 แผนผังห้องใน Discord & สิทธิ์ VIP ใช้ได้ทุกฟีเจอร์",
            "description": (
                f"• <#{ch_rules}> — ยืนยันตัวตนรับยศ `@Member`\n"
                f"• <#{ch_buy}> — ซื้อ Serial Key / เปิด VIP (+49฿/เดือน) / ทดลองฟรี 7 วัน ผ่าน PromptPay + SlipOK\n"
                f"• <#{ch_link}> — เชื่อมบัญชี SAAS ↔ Discord ด้วยรหัส 8 หลัก\n"
                f"• <#{ch_panel}> — เช็กสถานะฟาร์ม, คิว Verify, คีย์ และสั่งงาน PC (`/farm`, `/verify`, `/mykey`)\n"
                f"• <#{ch_alerts}> — แจ้งเตือน Verify / Gem ส่วนตัว (กรณีปิด DM)\n"
                f"• <#{ch_vip_hub}> — **👑 โซน VIP:** สถิติเพชร 30 วัน, Gem/ชม., คิว Verify ด่วน และ Ticket คิวด่วน (<#{ch_vip_ticket}>)\n"
                f"• <#{ch_ticket}> — เปิดห้อง Ticket ส่วนตัวคุยกับทีมงาน 1-ต่อ-1"
            ),
            "color": 0xFBBF24,
        },
        [
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 5, "label": "🌐 คู่มือ & คลิปสอนบนเว็บ", "url": f"{site_url}/guide"},
                    {"type": 2, "style": 5, "label": "🚀 เปิดแดชบอร์ด & ดาวน์โหลด", "url": f"{site_url}/dashboard"},
                    {"type": 2, "style": 1, "custom_id": "link_open_modal", "label": "🔗 กรอกรหัสเชื่อมบัญชี"},
                ],
            }
        ],
        force=fp,
    )
    post_panel(
        token,
        ch_rules,
        {
            "title": "✅ ยินดีต้อนรับสู่ SAAS - Roblox Smart Auto-rejoin",
            "description": "กรุณากดปุ่มด้านล่างเพื่อรับยศ **@Member** และเข้าใช้งานห้องทั้งหมดในเซิร์ฟเวอร์ครับ\n\n• ห้ามสแปมหรือส่งลิงก์หลอกลวง\n• คำสั่งบอทควบคุมฟาร์มทั้งหมดแสดงแบบ **เห็นคนเดียว (Ephemeral)** เพื่อความเป็นส่วนตัว 100%",
            "color": 0x38BDF8,
        },
        [{"type": 1, "components": [{"type": 2, "style": 3, "custom_id": "rule_verify", "label": "✅ ยืนยันตัวตนเข้าเซิร์ฟเวอร์"}]}],
    )

    post_panel(
        token,
        ch_price,
        {
            "title": "💎 แพ็กเกจ SAAS & VIP ใช้ได้ทุกฟีเจอร์",
            "description": (
                "**1. Serial Key ใช้งานโปรแกรม**\n"
                "• ทดลองใช้ฟรี 7 วันเต็ม (1 บัญชี / 1 เครื่อง)\n"
                "• แพ็กเกจ 30 วัน / รายเดือน — คุมหลายจอ + Watchdog + Gem OCR + Remote Verify\n\n"
                "**2. 👑 VIP ใช้ได้ทุกฟีเจอร์ (+49 บาท / เดือน — ต่อแยกจาก Serial Key)**\n"
                "• สแกน Gem OCR ถี่ขึ้นทุก **15 นาที** + กราฟเพชรย้อนหลัง **30 วัน & Gem/ชม.**\n"
                "• Farm Monitor สูงสุด **10 เครื่อง** + รีเฟรชไวทุก 30 วิ\n"
                "• คิวสลับกด Verify หลายจอต่อเนื่อง + Night Mode แยกกลุ่มรายไอดี\n"
                "• เข้าโซนพิเศษ **👑 VIP LOUNGE**, ยศทอง `@VIP` และ Ticket คิวด่วน"
            ),
            "color": 0xFBBF24,
        },
    )

    post_panel(
        token,
        ch_buy,
        {
            "title": "🛒 ร้านค้าอัตโนมัติ 24 ชม. (PromptPay + SlipOK)",
            "description": "กดเลือกสิ่งที่ต้องการด้านล่าง ระบบจะออก QR PromptPay ให้แบบส่วนตัว ตรวจสลิปใน 3 วินาที พร้อมรับยศอัตโนมัติ!",
            "color": 0x10B981,
        },
        [
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 1, "custom_id": "shop_buy_key", "label": "🛒 ซื้อ Serial Key"},
                    {"type": 2, "style": 2, "custom_id": "shop_buy_vip", "label": "👑 เปิด / ต่ออายุ VIP (+49฿)"},
                    {"type": 2, "style": 3, "custom_id": "shop_claim_trial", "label": "🎁 ทดลองฟรี 7 วัน"},
                ],
            }
        ],
    )

    post_panel(
        token,
        ch_link,
        {
            "title": "🔗 เชื่อมบัญชี SAAS ↔ Discord (สำหรับลูกค้าใหม่และลูกค้าเดิม)",
            "description": (
                "**วิธีที่ 1 (สำหรับผู้ที่สมัครด้วยอีเมล/รหัสผ่านบนเว็บ):**\n"
                "กดปุ่ม **`📧 ผูกด้วยอีเมล/รหัสผ่านเว็บ`** แล้วกรอกข้อมูลได้เลย (ไม่ต้องเปิดเว็บ)\n\n"
                "**วิธีที่ 2 (สำหรับผู้ที่ Login ด้วย Google/Gmail หรือมีรหัส 8 หลัก):**\n"
                f"1. เข้าเว็บ {site_url}/dashboard แล้วกด **สร้างรหัสเชื่อม Discord**\n"
                "2. กดปุ่ม **`🔗 กรอกรหัสเชื่อม 8 หลัก`** (หรือพิมพ์ `/link code:รหัส`)"
            ),
            "color": 0x6366F1,
        },
        [
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 3, "custom_id": "link_open_email_modal", "label": "📧 ผูกด้วยอีเมล/รหัสผ่านเว็บ"},
                    {"type": 2, "style": 1, "custom_id": "link_open_modal", "label": "🔗 กรอกรหัสเชื่อม 8 หลัก"},
                    {"type": 2, "style": 5, "label": "🌐 เปิดหน้าแดชบอร์ด", "url": f"{site_url}/dashboard"},
                ],
            }
        ],
        force=fp,
    )

    post_panel(
        token,
        ch_panel,
        {
            "title": "🤖 แผงควบคุมบอท SAAS (เห็นเฉพาะคุณเท่านั้น)",
            "description": "กดปุ่มด้านล่างเพื่อเช็กสถานะฟาร์ม, ยอดเพชร, คิว Verify หรือสั่งงานกลับไปที่เครื่อง PC ของคุณได้ทันที",
            "color": 0x06B6D4,
        },
        [
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 1, "custom_id": "ctrl_farm", "label": "📊 สถานะฟาร์ม"},
                    {"type": 2, "style": 2, "custom_id": "ctrl_verify", "label": "🔓 คิว Verify"},
                    {"type": 2, "style": 2, "custom_id": "ctrl_mykey", "label": "🔑 คีย์ & VIP"},
                ],
            },
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 3, "custom_id": "ctrl_cmd:start_farm", "label": "▶ เริ่มฟาร์ม"},
                    {"type": 2, "style": 4, "custom_id": "ctrl_cmd:stop_farm", "label": "⏸ หยุดฟาร์ม"},
                    {"type": 2, "style": 1, "custom_id": "ctrl_cmd:scan_gems", "label": "💎 สแกน Gem"},
                ],
            },
        ],
    )

    post_panel(
        token,
        ch_vip_hub,
        {
            "title": "👑 VIP CONTROL HUB — แผงควบคุมพิเศษสำหรับ VIP",
            "description": "สิทธิ์พิเศษสำหรับ **VIP ใช้ได้ทุกฟีเจอร์**: ดูสถิติเพชร 30 วัน & Gem/ชม., สั่งสแกน Gem ด่วน และจัดการคิว Verify หลายจอ",
            "color": 0xFBBF24,
        },
        [
            {
                "type": 1,
                "components": [
                    {"type": 2, "style": 1, "custom_id": "vip_gem_stats", "label": "💎 สถิติ Gem 30 วัน & Gem/ชม."},
                    {"type": 2, "style": 2, "custom_id": "ctrl_verify", "label": "⚡ คิว Verify ด่วน"},
                    {"type": 2, "style": 3, "custom_id": "ctrl_cmd:scan_gems", "label": "🔄 สแกน Gem ทุกเครื่อง"},
                ],
            }
        ],
    )

    post_panel(
        token,
        ch_ticket,
        {
            "title": "🎫 เปิด Ticket ติดต่อทีมงาน",
            "description": "พบปัญหาการใช้งาน, สลิปไม่เข้า หรือขอรีเซ็ต HWID กดปุ่มด้านล่างเพื่อเปิดห้องส่วนตัว 1-ต่อ-1 กับแอดมินได้เลยครับ",
            "color": 0x3B82F6,
        },
        [{"type": 1, "components": [{"type": 2, "style": 1, "custom_id": "ticket_open", "label": "🎫 เปิด Ticket"}]}],
    )

    post_panel(
        token,
        ch_vip_ticket,
        {
            "title": "👑 VIP PRIORITY SUPPORT — ช่องด่วนพิเศษ",
            "description": "สมาชิก VIP กดเปิด Ticket ห้องนี้จะติดป้าย `[VIP]` และได้รับการดูแลเป็นลำดับแรกครับ",
            "color": 0xFBBF24,
        },
        [{"type": 1, "components": [{"type": 2, "style": 1, "custom_id": "vip_ticket_open", "label": "👑 เปิด Ticket คิวด่วน (VIP)"}]}],
    )

    print("== 4. Registering Slash Commands ==")
    register_slash_commands(token, app_id, guild_id)

    print("\n" + "=" * 64)
    print("SETUP COMPLETE! Add these Cloudflare Workers Secrets/Vars:")
    print(f"DISCORD_APP_ID={app_id}")
    print(f"DISCORD_GUILD_ID={guild_id}")
    print(f"DISCORD_ROLE_VIP_ID={role_vip}")
    print(f"DISCORD_ROLE_CUSTOMER_ID={role_cust}")
    print(f"DISCORD_ROLE_MEMBER_ID={role_member}")
    print(f"DISCORD_ALERT_CHANNEL_ID={ch_alerts}")
    print(f"DISCORD_SUPPORT_CATEGORY_ID={cat_sup}")
    print(f"DISCORD_ORDER_LOG_CHANNEL_ID={ch_orders}")
    print(f"Interactions Endpoint URL: {site_url}/api/discord/interactions")
    print("=" * 64)


if __name__ == "__main__":
    main()
