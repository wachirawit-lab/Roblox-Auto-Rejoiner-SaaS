"""Asynchronous Telegram Bot notifier (pure Python stdlib, zero pip dependencies)."""

from __future__ import annotations

import html
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import List, Optional, Tuple


class TelegramNotifier:
    """Sends Telegram messages on a dedicated background worker thread so GUI never blocks."""

    def __init__(
        self,
        enabled: bool = False,
        bot_token: str = "",
        chat_id: str = "",
        mode: str = "all",
        silent_normal: bool = True,
        mini_app_name: str = "",
        on_error: Optional[object] = None,
    ) -> None:
        self._lock = threading.Lock()
        self.enabled = enabled
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.mode = mode if mode in ("all", "error_and_verify", "verify_only") else "all"
        self.silent_normal = bool(silent_normal)
        self.mini_app_name = self._clean_mini_app_name(mini_app_name)
        self._bot_username_cache: dict[str, str] = {}
        self._recent_notify_at: dict[tuple[str, str, str], float] = {}
        self._on_error = on_error

        self._queue: "queue.Queue[Optional[Tuple[str, bool, Optional[dict], Optional[dict]]]]" = queue.Queue(maxsize=200)
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run_loop, daemon=True)
        self._worker.start()

    @staticmethod
    def _clean_mini_app_name(name: str) -> str:
        raw = (name or "").strip()
        if "t.me/" in raw.lower():
            # Handle full link pasted from BotFather like http://t.me/MyBot/saas or https://t.me/MyBot/saas?startapp=...
            raw = raw.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
        clean = raw.strip("/")
        clean = re.sub(r"[^A-Za-z0-9_]", "", clean)
        return clean[:64]

    def configure(
        self,
        enabled: bool,
        bot_token: str,
        chat_id: str,
        mode: str = "all",
        silent_normal: Optional[bool] = None,
        mini_app_name: Optional[str] = None,
    ) -> None:
        with self._lock:
            self.enabled = bool(enabled)
            self.bot_token = bot_token.strip()
            self.chat_id = chat_id.strip()
            self.mode = mode if mode in ("all", "error_and_verify", "verify_only") else "all"
            if silent_normal is not None:
                self.silent_normal = bool(silent_normal)
            if mini_app_name is not None:
                self.mini_app_name = self._clean_mini_app_name(mini_app_name)

    def _get_creds(self) -> Tuple[bool, str, str, str, bool, str]:
        with self._lock:
            return (
                self.enabled,
                self.bot_token,
                self.chat_id,
                self.mode,
                self.silent_normal,
                self.mini_app_name,
            )

    def _get_bot_username(self, bot_token: str) -> str:
        tok = (bot_token or "").strip()
        if not tok:
            return ""
        cached = self._bot_username_cache.get(tok)
        if cached is not None:
            return cached
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/getMe", method="GET")
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                uname = str(((body.get("result") or {}).get("username")) or "").strip().lstrip("@")
                if uname:
                    self._bot_username_cache[tok] = uname
                    return uname
        except Exception:
            pass
        return ""

    @staticmethod
    def _post_message(
        bot_token: str,
        chat_id: str,
        html_text: str,
        timeout: float = 10.0,
        disable_notification: bool = False,
        reply_markup: Optional[dict] = None,
    ) -> Tuple[bool, str]:
        if not bot_token or not chat_id:
            return False, "ยังไม่ได้กรอก Bot Token หรือ Chat ID"
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body_obj: dict = {
            "chat_id": chat_id,
            "text": html_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "disable_notification": bool(disable_notification),
        }
        if reply_markup:
            body_obj["reply_markup"] = reply_markup
        payload = json.dumps(body_obj).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if body.get("ok"):
                    return True, "ส่งข้อความ Telegram สำเร็จ"
                return False, str(body.get("description") or "Telegram API returned ok=false")
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", errors="ignore")
                parsed = json.loads(err_body)
                desc = parsed.get("description", err_body)
            except Exception:
                desc = str(exc)
            return False, f"HTTP {exc.code}: {desc}"
        except Exception as exc:
            return False, str(exc)

    @staticmethod
    def discover_chat_ids(bot_token: str, timeout: float = 10.0) -> Tuple[bool, List[Tuple[str, str]], str]:
        """
        Query Telegram getUpdates to auto-discover recent Private Chat, Group, or Channel IDs
        that interacted with this bot (zero external dependencies).
        Returns (ok, [(chat_id_str, display_label), ...], message).
        """
        tok = (bot_token or "").strip()
        if not tok:
            return False, [], "กรุณากรอก Bot Token จาก @BotFather ก่อนครับ"
        url = f"https://api.telegram.org/bot{tok}/getUpdates?limit=30"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if not body.get("ok"):
                    return False, [], str(body.get("description") or "Telegram API returned ok=false")
                results = body.get("result") or []
                seen = set()
                chats: List[Tuple[str, str]] = []

                def _add_chat(chat_obj: object) -> None:
                    if not isinstance(chat_obj, dict):
                        return
                    cid = chat_obj.get("id")
                    if cid is None:
                        return
                    cid_str = str(cid)
                    if cid_str in seen:
                        return
                    seen.add(cid_str)
                    ctype = str(chat_obj.get("type") or "")
                    title = str(chat_obj.get("title") or "").strip()
                    uname = str(chat_obj.get("username") or "").strip()
                    fname = str(chat_obj.get("first_name") or "").strip()
                    label_name = title or (f"@{uname}" if uname else fname) or "Chat"
                    type_th = {
                        "private": "แชทส่วนตัว",
                        "group": "กลุ่ม",
                        "supergroup": "กลุ่มใหญ่",
                        "channel": "Channel",
                    }.get(ctype, ctype or "Chat")
                    chats.append((cid_str, f"{type_th}: {label_name} ({cid_str})"))

                for upd in reversed(results):
                    if not isinstance(upd, dict):
                        continue
                    for key in ("message", "edited_message", "channel_post", "edited_channel_post", "my_chat_member"):
                        sub = upd.get(key)
                        if isinstance(sub, dict):
                            _add_chat(sub.get("chat"))

                if not chats:
                    return (
                        False,
                        [],
                        "ยังไม่พบข้อความถึงบอท — กรุณากด Start บอทใน Telegram (หรือโพสต์ 1 ข้อความใน Channel ที่เพิ่มบอทเป็น Admin แล้ว) จากนั้นกดปุ่มดึงอีกครั้ง",
                    )
                return True, chats, f"พบ {len(chats)} ห้องแชท/Channel"
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", errors="ignore")
                parsed = json.loads(err_body)
                desc = parsed.get("description", err_body)
            except Exception:
                desc = str(exc)
            return False, [], f"HTTP {exc.code}: {desc}"
        except Exception as exc:
            return False, [], str(exc)

    def send_sync(self, text: str, bot_token: Optional[str] = None, chat_id: Optional[str] = None) -> Tuple[bool, str]:
        """Synchronously send a test message (with sound) and return (ok, detail)."""
        _en, cur_tok, cur_cid, _mode, _sil, _mapp = self._get_creds()
        tok = (bot_token if bot_token is not None else cur_tok).strip()
        cid = (chat_id if chat_id is not None else cur_cid).strip()
        ts = datetime.now().strftime("%H:%M:%S")
        msg = f"<b>[{ts}]</b> {html.escape(text)}"
        return self._post_message(tok, cid, msg, disable_notification=False)

    def notify(
        self,
        icon: str,
        title: str,
        detail: str = "",
        username: str = "",
        category: str = "action",
        button_text: str = "",
        button_url: str = "",
        use_mini_app: bool = False,
    ) -> None:
        """
        Queue a formatted per-account or system notification asynchronously.
        `category`: 'action' | 'error' | 'verify'
        When `silent_normal` is enabled, only 'verify' and 'error' play Telegram notification sound.
        Optional `button_text` + `button_url` attach a Telegram inline keyboard link (or Mini App button for VIP).
        """
        enabled, tok, cid, mode, silent_normal, mini_app_name = self._get_creds()
        if not enabled or not tok or not cid:
            return
        if mode == "verify_only" and category != "verify":
            return
        if mode == "error_and_verify" and category not in ("verify", "error"):
            return

        dedup_key = ((username or "").strip().lower(), (category or "").strip().lower(), (title or "").strip())
        dedup_window = 120.0 if category in ("verify", "error") else 60.0
        now_m = time.monotonic()
        with self._lock:
            last_t = self._recent_notify_at.get(dedup_key, 0.0)
            if last_t > 0.0 and (now_m - last_t) < dedup_window:
                return
            self._recent_notify_at[dedup_key] = now_m
            if len(self._recent_notify_at) > 200:
                cutoff = now_m - 180.0
                self._recent_notify_at = {k: v for k, v in self._recent_notify_at.items() if v >= cutoff}

        disable_notif = bool(silent_normal and category not in ("verify", "error"))

        ts = datetime.now().strftime("%H:%M:%S")
        safe_title = html.escape(title)
        safe_detail = html.escape(detail) if detail else ""

        if username:
            safe_user = html.escape(username)
            line = f"{icon} <b>[{safe_user}]</b> {safe_title}"
        else:
            line = f"{icon} <b>{safe_title}</b>"

        if safe_detail:
            line += f"\n<code>{safe_detail}</code>"

        reply_markup: Optional[dict] = None
        fallback_markup: Optional[dict] = None
        clean_url = (button_url or "").strip()
        if (
            clean_url.startswith(("https://", "http://"))
            and "localhost" not in clean_url.lower()
            and "127.0.0.1" not in clean_url
        ):
            btn_lbl = (button_text or "🔓 เปิดหน้ากด Verify บนมือถือ").strip()
            is_private_chat = bool(cid) and not cid.lstrip().startswith("-")
            mini_btn: Optional[dict] = None
            mini_link_url = ""

            if use_mini_app:
                sep = "&" if "?" in clean_url else "?"
                mini_web_url = f"{clean_url}{sep}tg=1" if "tg=" not in clean_url else clean_url
                if is_private_chat:
                    # Private chat supports web_app inline button natively (zero BotFather setup!)
                    mini_btn = {"text": "⚡ เปิด Verify ใน Telegram (Mini App)", "web_app": {"url": mini_web_url}}
                elif mini_app_name:
                    # Group / Channel requires BotFather /newapp Direct Mini App link: t.me/<bot>/<app>?startapp=s_<sid>
                    bot_uname = self._get_bot_username(tok)
                    if bot_uname:
                        parsed = urllib.parse.urlparse(clean_url)
                        qs = urllib.parse.parse_qs(parsed.query)
                        sid = (qs.get("session") or [""])[0].strip()
                        if sid and re.fullmatch(r"[A-Za-z0-9_-]{1,56}", sid):
                            mini_link_url = f"https://t.me/{bot_uname}/{mini_app_name}?startapp=s_{sid}"
                        else:
                            mini_link_url = f"https://t.me/{bot_uname}/{mini_app_name}?startapp=verify"
                        mini_btn = {"text": "⚡ เปิด Verify ใน Telegram (Mini App)", "url": mini_link_url}

            web_btn = {"text": ("🌐 เปิดบนเว็บเบราว์เซอร์" if mini_btn else btn_lbl), "url": clean_url}
            if mini_btn is not None:
                # VIP / Admin get 2 options in Telegram: (1) Mini App inside Telegram, (2) Direct Web Browser
                reply_markup = {"inline_keyboard": [[mini_btn], [web_btn]]}
                fallback_markup = {"inline_keyboard": [[{"text": btn_lbl, "url": clean_url}]]}
            else:
                reply_markup = {"inline_keyboard": [[web_btn]]}

            safe_web_href = html.escape(clean_url, quote=True)
            if mini_link_url:
                safe_mini_href = html.escape(mini_link_url, quote=True)
                line += (
                    f'\n⚡ <a href="{safe_mini_href}">เปิด Verify ใน Telegram (Mini App)</a>'
                    f'\n🌐 <a href="{safe_web_href}">เปิดบนเว็บเบราว์เซอร์</a>'
                )
            else:
                safe_lbl = html.escape(btn_lbl)
                line += f'\n🔗 <a href="{safe_web_href}">{safe_lbl}</a>'

        line += f"\n<i>เวลา {ts}</i>"

        item = (line, disable_notif, reply_markup, fallback_markup)
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            # Drop oldest message if queue is saturated
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(item)
            except Exception:
                pass

    def notify_gem_report(self, title: str, lines: List[str], footer: str = "") -> None:
        """Queue a 30-minute Gem OCR summary report (silent when `silent_normal` is enabled)."""
        enabled, tok, cid, _mode, silent_normal, _mapp = self._get_creds()
        if not enabled or not tok or not cid:
            return
        ts = datetime.now().strftime("%H:%M:%S")
        body_lines = [f"💎 <b>{html.escape(title)}</b>"]
        for ln in lines[:40]:
            body_lines.append(html.escape(ln))
        if len(lines) > 40:
            body_lines.append(f"...และอีก {len(lines) - 40} ไอดี")
        if footer:
            body_lines.append(f"<code>{html.escape(footer)}</code>")
        body_lines.append(f"<i>เวลา {ts}</i>")
        msg = "\n".join(body_lines)
        item = (msg, bool(silent_normal), None, None)
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(item)
            except Exception:
                pass

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            msg, disable_notif, reply_markup, fallback_markup = item
            try:
                enabled, tok, cid, _mode, _sil, _mapp = self._get_creds()
                if enabled and tok and cid:
                    ok = False
                    detail = ""
                    cur_markup = reply_markup
                    tried_fallback = False
                    # Retry up to 3 times on transient network/read timeouts (common on Thai ISP -> Telegram API)
                    for attempt in range(3):
                        ok, detail = self._post_message(
                            tok,
                            cid,
                            msg,
                            timeout=15.0,
                            disable_notification=disable_notif,
                            reply_markup=cur_markup,
                        )
                        if ok:
                            break
                        # If Telegram rejected inline keyboard (e.g. web_app in group or BUTTON_URL_INVALID),
                        # step down to fallback URL button first, then drop markup completely
                        low_d = (detail or "").lower()
                        if cur_markup is not None and (
                            "button" in low_d or "reply_markup" in low_d or "web_app" in low_d or "http 400" in low_d
                        ):
                            if fallback_markup is not None and not tried_fallback:
                                cur_markup = fallback_markup
                                tried_fallback = True
                            else:
                                cur_markup = None
                            continue
                        # Do not retry permanent 401/403/404 credential/chat errors
                        if any(code in low_d for code in ("http 401", "http 403", "http 404")):
                            break
                        if attempt < 2:
                            time.sleep(1.5 * (attempt + 1))
                    if not ok and callable(self._on_error):
                        try:
                            self._on_error(detail)
                        except Exception:
                            pass
            except Exception as exc:
                if callable(self._on_error):
                    try:
                        self._on_error(str(exc))
                    except Exception:
                        pass
            # Gentle pacing (~3 msg/sec max) to stay well within Telegram group rate limits
            time.sleep(0.35)

    def close(self) -> None:
        self._stop.set()
        try:
            self._queue.put_nowait(None)
        except Exception:
            pass
