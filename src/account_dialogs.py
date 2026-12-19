"""In-App Member Hub: Email/Google Login, PromptPay QR Top-Up + SlipOK, Trial/HWID, and E2EE Cloud Sync."""

from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Dict, List, Optional

from account_client import AccountAPIError, AccountClient
from cloud_crypto import MIN_PASSPHRASE_LEN
from config import AppConfig
from promptpay_qr import generate_promptpay_payload, render_promptpay_tk_image
from ui_fonts import MONO_FONT, UI_FONT


BG_MAIN = "#111318"
BG_CARD = "#1B1E26"
BG_INPUT = "#252934"
BG_HOVER = "#2F3542"
FG_TEXT = "#F2F4F8"
FG_MUTED = "#9CA3AF"
ACCENT_BLUE = "#3B82F6"
ACCENT_BLUE_HOVER = "#60A5FA"
ACCENT_GREEN = "#27AE60"
ACCENT_GREEN_HOVER = "#2ECC71"
ACCENT_RED = "#C0392B"
ACCENT_RED_HOVER = "#E74C3C"
ACCENT_AMBER = "#F39C12"
ACCENT_TEAL_HOVER = "#14B8A6"
BORDER = "#2C313C"


def _fmt_thai_iso(iso_str: str) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone()
        return f"{dt.day:02d}/{dt.month:02d}/{dt.year + 543} {dt.hour:02d}:{dt.minute:02d}"
    except Exception:
        return iso_str


def _make_btn(
    parent: tk.Widget,
    text: str,
    command: Callable[[], None],
    bg: str = BG_INPUT,
    fg: str = FG_TEXT,
    hover: str = BG_HOVER,
    font: tuple = (UI_FONT, 9, "bold"),
    padx: int = 12,
    pady: int = 5,
) -> tk.Button:
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground="#FFFFFF",
        relief="flat",
        bd=0,
        font=font,
        padx=padx,
        pady=pady,
        cursor="hand2",
    )
    btn.bind("<Enter>", lambda _e: btn.configure(bg=hover) if str(btn.cget("state")) != "disabled" else None)
    btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
    return btn


class AccountHubDialog:
    """Unified tabbed desktop dialog for Authentication, PromptPay Top-Up, and E2EE Cloud Sync."""

    def __init__(
        self,
        root: tk.Tk,
        account_client: AccountClient,
        current_hwid: str,
        get_config: Callable[[], AppConfig],
        apply_license_key: Callable[[str], None],
        apply_restored_config: Callable[[AppConfig, List[str]], None],
        on_auth_changed: Callable[[], None],
        log_fn: Callable[[str, str], None],
        initial_tab: str = "account",
        passphrase_cache: Optional[List[str]] = None,
    ) -> None:
        self.root = root
        self.client = account_client
        self.current_hwid = current_hwid
        self.get_config = get_config
        self.apply_license_key = apply_license_key
        self.apply_restored_config = apply_restored_config
        self.on_auth_changed = on_auth_changed
        self.log = log_fn
        self.active_tab = initial_tab if initial_tab in ("account", "topup", "cloud") else "account"
        # Session-only in-memory passphrase convenience cache (never written to disk)
        self._passphrase_cache = passphrase_cache if passphrase_cache is not None else [""]

        self._me_data: Optional[Dict[str, Any]] = None
        self._load_error: str = ""
        self._cloud_backups: List[Dict[str, Any]] = []
        self._cloud_migration_needed = False
        self._google_cancel_evt: Optional[threading.Event] = None
        self._qr_photo = None
        self._current_order: Optional[Dict[str, Any]] = None
        self._slip_result: Optional[Dict[str, Any]] = None
        self._busy = False

        self.dlg = tk.Toplevel(root)
        self.dlg.title("ศูนย์สมาชิก, เติมวัน PromptPay & Cloud Sync (E2EE)")
        self.dlg.configure(bg=BG_MAIN)
        self.dlg.transient(root)
        self.dlg.grab_set()
        self.dlg.protocol("WM_DELETE_WINDOW", self._close)

        sw = max(640, self.dlg.winfo_screenwidth())
        sh = max(480, self.dlg.winfo_screenheight())
        w = min(920, sw - 40)
        h = min(700, sh - 70)
        rx = root.winfo_rootx() + max(0, (root.winfo_width() - w) // 2)
        ry = root.winfo_rooty() + max(0, (root.winfo_height() - h) // 2)
        self.dlg.geometry(f"{w}x{h}+{max(16, min(rx, sw - w - 16))}+{max(16, min(ry, sh - h - 40))}")
        self.dlg.minsize(min(720, sw - 40), min(500, sh - 70))

        self._build_shell()
        self._render_view()
        if self.client.is_logged_in:
            self._load_me_async()

    def _close(self) -> None:
        if self._google_cancel_evt is not None:
            self._google_cancel_evt.set()
        try:
            self.dlg.destroy()
        except Exception:
            pass

    def focus_tab(self, tab: str) -> None:
        if tab in ("account", "topup", "cloud"):
            self.active_tab = tab
            self._render_view()

    def _build_shell(self) -> None:
        hdr = tk.Frame(self.dlg, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        hdr.pack(fill="x", padx=12, pady=(12, 8))

        top_line = tk.Frame(hdr, bg=BG_CARD)
        top_line.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(
            top_line,
            text="🛡 ศูนย์สมาชิก, เติมวัน PromptPay & Cloud Sync (เข้ารหัส E2EE)",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(side="left")

        self.lbl_auth_badge = tk.Label(
            top_line,
            text="",
            font=(UI_FONT, 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_auth_badge.pack(side="right")

        nav = tk.Frame(hdr, bg=BG_CARD)
        nav.pack(fill="x", padx=14, pady=(0, 10))

        self.tab_buttons: Dict[str, tk.Button] = {}
        for tab_id, label in (
            ("account", "👤 บัญชี & License"),
            ("topup", "💳 เติมวัน / ซื้อคีย์ (PromptPay)"),
            ("cloud", "☁️ Cloud Sync (E2EE)"),
        ):
            btn = _make_btn(
                nav,
                label,
                lambda t=tab_id: self._switch_tab(t),
                bg=BG_INPUT,
                hover=ACCENT_BLUE,
                font=(UI_FONT, 9, "bold"),
                padx=14,
                pady=6,
            )
            btn.pack(side="left", padx=(0, 8))
            self.tab_buttons[tab_id] = btn

        self.btn_refresh_me = _make_btn(
            nav,
            "🔄 รีเฟรชข้อมูล",
            lambda: self._load_me_async(),
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=5,
        )
        self.btn_refresh_me.pack(side="right")

        self.btn_open_website = _make_btn(
            nav,
            "🌐 เข้าเว็บไซต์",
            self._open_portal,
            bg="#155E63",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=5,
        )
        self.btn_open_website.pack(side="right", padx=(0, 8))

        self.btn_logout = _make_btn(
            nav,
            "ออกจากระบบ",
            self._handle_logout,
            bg="#4A2323",
            hover=ACCENT_RED,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=5,
        )
        self.btn_logout.pack(side="right", padx=(0, 8))

        self.lbl_banner = tk.Label(
            self.dlg,
            text="",
            font=(UI_FONT, 9, "bold"),
            fg=FG_TEXT,
            bg=BG_MAIN,
            anchor="w",
            justify="left",
            wraplength=860,
        )
        self.lbl_banner.pack(fill="x", padx=14, pady=(0, 4))

        wrap = tk.Frame(self.dlg, bg=BG_MAIN)
        wrap.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.canvas = tk.Canvas(wrap, bg=BG_MAIN, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg=BG_MAIN)
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        win_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win_id, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        def _on_wheel(e: tk.Event) -> None:
            if self.canvas.winfo_exists():
                self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", _on_wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _set_banner(self, text: str, color: str = FG_MUTED) -> None:
        if not self.dlg.winfo_exists():
            return
        self.lbl_banner.configure(text=text, fg=color)

    def _switch_tab(self, tab_id: str) -> None:
        self.active_tab = tab_id
        self._render_view()

    def _open_portal(self) -> None:
        base = (self.client.api_base_url or "").strip().rstrip("/")
        if base:
            path = "/dashboard" if self.client.is_logged_in else "/"
            webbrowser.open(f"{base}{path}")

    def _update_header_state(self) -> None:
        if not self.dlg.winfo_exists():
            return
        logged_in = self.client.is_logged_in
        if logged_in:
            uname = (self.client.display_name or "").strip() or "สมาชิก"
            short_u = f"{uname[:18]}..." if len(uname) > 20 else uname
            self.lbl_auth_badge.configure(text=f"● เข้าสู่ระบบแล้ว: {short_u}", fg=ACCENT_GREEN_HOVER)
            self.btn_logout.pack(side="right", padx=(0, 8))
            self.btn_refresh_me.pack(side="right")
        else:
            self.lbl_auth_badge.configure(text="● ยังไม่ได้เข้าสู่ระบบ", fg=ACCENT_AMBER)
            self.btn_logout.pack_forget()
            self.btn_refresh_me.pack_forget()

        for tid, btn in self.tab_buttons.items():
            if tid == self.active_tab:
                btn.configure(bg=ACCENT_BLUE)
            else:
                btn.configure(bg=BG_INPUT)

    def _clear_body(self) -> None:
        for ch in self.body.winfo_children():
            ch.destroy()
        self.canvas.yview_moveto(0.0)

    def _render_view(self) -> None:
        if not self.dlg.winfo_exists():
            return
        self._update_header_state()
        self._clear_body()

        if not self.client.is_logged_in:
            self._render_auth_view()
            return

        if self._me_data is None:
            if self._load_error:
                err_box = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
                err_box.pack(fill="x", padx=80, pady=36)
                tk.Label(
                    err_box,
                    text=f"❌ {self._load_error}",
                    font=(UI_FONT, 10, "bold"),
                    fg=ACCENT_RED_HOVER,
                    bg=BG_CARD,
                    wraplength=680,
                    justify="center",
                ).pack(padx=16, pady=(18, 10))
                _make_btn(
                    err_box,
                    "🔄 ลองโหลดใหม่อีกครั้ง",
                    lambda: (self._load_me_async(), self._render_view()),
                    bg=ACCENT_BLUE,
                    hover=ACCENT_BLUE_HOVER,
                    font=(UI_FONT, 9, "bold"),
                    padx=16,
                    pady=6,
                ).pack(pady=(0, 16))
            else:
                tk.Label(
                    self.body,
                    text="⏳ กำลังโหลดข้อมูลบัญชีและแพ็กเกจจากเซิร์ฟเวอร์...",
                    font=(UI_FONT, 10, "bold"),
                    fg=ACCENT_BLUE_HOVER,
                    bg=BG_MAIN,
                ).pack(pady=40)
            return

        if self.active_tab == "account":
            self._render_account_tab()
        elif self.active_tab == "topup":
            self._render_topup_tab()
        else:
            self._render_cloud_tab()

    # ── Auth View (Login / Register / Forgot Password / Google OAuth) ─────────

    def _render_auth_view(self) -> None:
        card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", padx=80, pady=18)

        tk.Label(
            card,
            text="เข้าสู่ระบบสมาชิก SAAS - Roblox Smart Auto-rejoin & Account System",
            font=(UI_FONT, 12, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=20, pady=(16, 4))
        tk.Label(
            card,
            text="เข้าสู่ระบบครั้งเดียวเพื่อจัดการ License, รับทดลองฟรี 7 วัน, เติมเงิน PromptPay และใช้ Cloud Sync เข้ารหัส E2EE",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=640,
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 12))

        mode_var = tk.StringVar(value="login")
        mode_row = tk.Frame(card, bg=BG_CARD)
        mode_row.pack(fill="x", padx=20, pady=(0, 12))

        var_user = tk.StringVar()
        var_email = tk.StringVar()
        var_pw = tk.StringVar()
        var_pw2 = tk.StringVar()

        form = tk.Frame(card, bg=BG_CARD)
        form.pack(fill="x", padx=20, pady=(0, 10))

        def _rebuild_form() -> None:
            for ch in form.winfo_children():
                ch.destroy()
            m = mode_var.get()

            if m == "register":
                tk.Label(form, text="ชื่อผู้ใช้ (Username):", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w")
                tk.Entry(form, textvariable=var_user, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=(UI_FONT, 10)).pack(fill="x", pady=(3, 8), ipady=5)

            tk.Label(form, text="อีเมล (Email):", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w")
            tk.Entry(form, textvariable=var_email, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=(UI_FONT, 10)).pack(fill="x", pady=(3, 8), ipady=5)

            if m in ("login", "register"):
                tk.Label(form, text="รหัสผ่าน (อย่างน้อย 6 ตัวอักษร):", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w")
                tk.Entry(form, textvariable=var_pw, show="*", bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=(UI_FONT, 10)).pack(fill="x", pady=(3, 8), ipady=5)

            if m == "register":
                tk.Label(form, text="ยืนยันรหัสผ่าน:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w")
                tk.Entry(form, textvariable=var_pw2, show="*", bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=(UI_FONT, 10)).pack(fill="x", pady=(3, 8), ipady=5)

            btn_text = (
                "เข้าสู่ระบบ"
                if m == "login"
                else ("สมัครสมาชิกและเข้าสู่ระบบทันที" if m == "register" else "ส่งลิงก์ตั้งรหัสผ่านใหม่")
            )
            _make_btn(
                form,
                btn_text,
                _submit_auth,
                bg=ACCENT_BLUE,
                hover=ACCENT_BLUE_HOVER,
                font=(UI_FONT, 10, "bold"),
                pady=8,
            ).pack(fill="x", pady=(6, 6))

            if m in ("login", "register"):
                tk.Label(form, text="── หรือ ──", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(pady=4)
                _make_btn(
                    form,
                    "🌐 เข้าสู่ระบบด้วย Gmail (Google)",
                    _start_google_login,
                    bg="#FFFFFF",
                    fg="#111827",
                    hover="#E5E7EB",
                    font=(UI_FONT, 9, "bold"),
                    pady=8,
                ).pack(fill="x", pady=(2, 6))

            tk.Label(
                form,
                text="🔐 Session Token ถูกจัดเก็บแบบเข้ารหัสด้วย Windows DPAPI ผูกเฉพาะผู้ใช้ Windows บนเครื่องนี้",
                font=(UI_FONT, 8),
                fg=ACCENT_GREEN_HOVER,
                bg=BG_CARD,
            ).pack(anchor="w", pady=(6, 8))

        def _submit_auth() -> None:
            m = mode_var.get()
            user_val = var_user.get().strip()
            email_val = var_email.get().strip()
            pw_val = var_pw.get()
            if m == "register" and pw_val != var_pw2.get():
                self._set_banner("❌ รหัสผ่านทั้งสองช่องไม่ตรงกัน", ACCENT_RED_HOVER)
                return

            self._set_banner("⏳ กำลังดำเนินการ...", ACCENT_BLUE_HOVER)

            def _w() -> None:
                try:
                    if m == "login":
                        self.client.login_with_email(email_val, pw_val)
                    elif m == "register":
                        self.client.register_account(user_val, email_val, pw_val)
                    else:
                        msg = self.client.send_forgot_password(email_val)
                        self.root.after(0, lambda: self._set_banner(f"✅ {msg}", ACCENT_GREEN_HOVER))
                        return
                    self.root.after(0, _on_login_ok)
                except AccountAPIError as exc:
                    self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        def _start_google_login() -> None:
            if self._google_cancel_evt is not None:
                self._google_cancel_evt.set()
            evt = threading.Event()
            self._google_cancel_evt = evt
            self._set_banner(
                "🌐 เปิดเบราว์เซอร์เพื่อเข้าสู่ระบบด้วย Google แล้ว — กรุณากดยืนยันในเบราว์เซอร์และรอสักครู่...",
                ACCENT_BLUE_HOVER,
            )

            def _w() -> None:
                try:
                    self.client.login_with_google(cancel_event=evt, timeout_sec=120.0)
                    self.root.after(0, _on_login_ok)
                except AccountAPIError as exc:
                    self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        def _bring_app_to_front() -> None:
            """Return focus from browser back to desktop app after web/Google OAuth login."""
            try:
                self.root.deiconify()
                self.root.lift()
                self.win.deiconify()
                self.win.lift()
                self.win.focus_force()
                # Brief topmost pulse reliably pops the app above the browser on Windows
                self.win.attributes("-topmost", True)
                self.root.after(250, lambda: self.win.attributes("-topmost", False) if self.win.winfo_exists() else None)
            except Exception:
                pass
            try:
                import ctypes
                hwnd = int(self.win.winfo_id())
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                parent = user32.GetParent(hwnd) or hwnd
                user32.ShowWindow(parent, 9)  # SW_RESTORE
                user32.SetForegroundWindow(parent)
            except Exception:
                pass

        def _on_login_ok() -> None:
            _bring_app_to_front()
            uname = (self.client.display_name or "").strip() or "สมาชิก"
            self._set_banner(f"✅ เข้าสู่ระบบสำเร็จ ({uname})", ACCENT_GREEN_HOVER)
            self.log(f"👤 เข้าสู่ระบบสมาชิกสำเร็จ: {uname}", "success")
            self.on_auth_changed()
            self._load_me_async(auto_apply_first_key=True)

        mode_btns: Dict[str, tk.Button] = {}

        def _set_mode(target: str) -> None:
            mode_var.set(target)
            for k, b in mode_btns.items():
                b.configure(bg=ACCENT_BLUE if k == target else BG_INPUT)
            _rebuild_form()

        for mid, lbl in (("login", "เข้าสู่ระบบ"), ("register", "สมัครสมาชิก (ฟรี)"), ("forgot", "ลืมรหัสผ่าน")):
            b = _make_btn(
                mode_row,
                lbl,
                lambda k=mid: _set_mode(k),
                bg=ACCENT_BLUE if mid == "login" else BG_INPUT,
                hover=ACCENT_BLUE_HOVER,
                font=(UI_FONT, 8, "bold"),
                padx=12,
                pady=5,
            )
            b.pack(side="left", padx=(0, 6))
            mode_btns[mid] = b

        _rebuild_form()

    # ── Data Fetching ─────────────────────────────────────────────────────────

    def _load_me_async(self, auto_apply_first_key: bool = False, preserve_banner: bool = False) -> None:
        if not self.client.is_logged_in:
            self._load_error = ""
            self._render_view()
            return
        self._load_error = ""
        if not preserve_banner:
            self._set_banner("⏳ กำลังซิงค์ข้อมูลบัญชีและ Cloud Backup...", ACCENT_BLUE_HOVER)

        def _w() -> None:
            try:
                me = self.client.get_me()
                backups: List[Dict[str, Any]] = []
                migration_needed = False
                try:
                    backups = self.client.list_cloud_backups()
                except Exception as c_exc:
                    if "cloud_backups" in str(c_exc):
                        migration_needed = True

                def _done() -> None:
                    self._me_data = me
                    self._load_error = ""
                    self._cloud_backups = backups
                    self._cloud_migration_needed = migration_needed
                    if not preserve_banner:
                        self._set_banner("", FG_MUTED)
                    if auto_apply_first_key:
                        lics = me.get("licenses") or ([] if not me.get("license") else [me["license"]])
                        cur_key = (self.get_config().license_key or "").strip()
                        if lics and not cur_key:
                            first_key = str(lics[0].get("license_key") or "").strip()
                            if first_key:
                                self.apply_license_key(first_key)
                                self.log(f"🔑 ดึง License Key ({first_key}) มาใส่ในโปรแกรมอัตโนมัติแล้ว", "info")
                    self._render_view()

                self.root.after(0, _done)
            except Exception as exc:
                err_msg = str(exc) or exc.__class__.__name__

                def _err(e: str = err_msg) -> None:
                    self._load_error = e
                    if not preserve_banner:
                        self._set_banner(f"❌ {e}", ACCENT_RED_HOVER)
                    self.on_auth_changed()
                    self._render_view()

                self.root.after(0, _err)

        threading.Thread(target=_w, daemon=True).start()

    def _handle_logout(self) -> None:
        self.client.logout()
        self._me_data = None
        self._cloud_backups = []
        self._current_order = None
        self._slip_result = None
        self._passphrase_cache[0] = ""
        self.on_auth_changed()
        self._set_banner("ออกจากระบบและล้าง Token ใน Windows DPAPI Vault เรียบร้อยแล้ว", ACCENT_AMBER)
        self._render_view()

    # ── Tab 1: Account, Trial & License Manager ───────────────────────────────

    def _render_account_tab(self) -> None:
        me = self._me_data or {}
        profile = me.get("profile") or {}
        licenses: List[Dict[str, Any]] = me.get("licenses") or ([] if not me.get("license") else [me["license"]])
        trial_eligible = bool(me.get("trial_eligible"))
        cooldown_days = int(me.get("hwid_cooldown_days") or 7)
        payments: List[Dict[str, Any]] = me.get("payments") or []

        # Profile & Free Trial card
        prof_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        prof_card.pack(fill="x", padx=6, pady=(4, 10))
        disp_name = str(profile.get("display_name") or self.client.display_name or "สมาชิก").strip()
        role_lbl = str(profile.get("role") or "user")
        tk.Label(
            prof_card,
            text=f"👤 {disp_name}   ({role_lbl})",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=14, pady=(10, 4))
        tk.Label(
            prof_card,
            text=f"รหัสเครื่องนี้ (HWID): {self.current_hwid}",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", padx=14, pady=(0, 10))

        if trial_eligible:
            tr_row = tk.Frame(prof_card, bg="#172A24", highlightbackground=ACCENT_GREEN, highlightthickness=1)
            tr_row.pack(fill="x", padx=14, pady=(0, 12))
            tk.Label(
                tr_row,
                text="🎁 สมาชิกใหม่สามารถกดรับ License ทดลองใช้งานฟรี 7 วัน ได้ทันที (1 เครื่อง / 1 สิทธิ์)",
                font=(UI_FONT, 9, "bold"),
                fg="#A7F3D0",
                bg="#172A24",
            ).pack(side="left", padx=12, pady=8)
            _make_btn(
                tr_row,
                "กดรับฟรี 7 วันเลย",
                self._claim_trial_now,
                bg=ACCENT_GREEN,
                hover=ACCENT_GREEN_HOVER,
                font=(UI_FONT, 9, "bold"),
                padx=12,
                pady=5,
            ).pack(side="right", padx=10, pady=6)

        # License keys section
        lic_hdr = tk.Frame(self.body, bg=BG_MAIN)
        lic_hdr.pack(fill="x", padx=6, pady=(2, 6))
        tk.Label(
            lic_hdr,
            text=f"🔑 License Key ของคุณ ({len(licenses)} คีย์)  •  รีเซ็ตย้ายเครื่องได้ทุก {cooldown_days} วัน/คีย์",
            font=(UI_FONT, 10, "bold"),
            fg="#38BDF8",
            bg=BG_MAIN,
        ).pack(side="left")
        _make_btn(
            lic_hdr,
            "+ ซื้อคีย์เพิ่ม / เติมวัน",
            lambda: self._switch_tab("topup"),
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right")

        cur_key = (self.get_config().license_key or "").strip().upper()
        if not licenses:
            empty = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
            empty.pack(fill="x", padx=6, pady=4)
            tk.Label(
                empty,
                text="ยังไม่มี License Key ในบัญชีนี้ — กด 'รับฟรี 7 วัน' ด้านบน หรือไปที่แท็บ 'เติมวัน / ซื้อคีย์ (PromptPay)' ได้เลยครับ",
                font=(UI_FONT, 9),
                fg=FG_MUTED,
                bg=BG_CARD,
            ).pack(padx=14, pady=18)
        else:
            for lic in licenses:
                key_str = str(lic.get("license_key") or "")
                lic_id = str(lic.get("id") or "")
                hwid = str(lic.get("hwid") or "")
                status = str(lic.get("status") or "active")
                exp_iso = str(lic.get("expires_at") or "")
                is_current = bool(cur_key and cur_key == key_str.upper())

                card = tk.Frame(
                    self.body,
                    bg=BG_CARD,
                    highlightbackground=ACCENT_GREEN_HOVER if is_current else BORDER,
                    highlightthickness=1,
                )
                card.pack(fill="x", padx=6, pady=4)

                top = tk.Frame(card, bg=BG_CARD)
                top.pack(fill="x", padx=12, pady=(8, 4))
                tk.Label(
                    top,
                    text=f"{key_str}" + ("   [กำลังใช้งานในโปรแกรม]" if is_current else ""),
                    font=(MONO_FONT, 10, "bold"),
                    fg="#7DD3FC",
                    bg=BG_CARD,
                ).pack(side="left")

                hwid_txt = (
                    "เครื่องนี้"
                    if hwid == self.current_hwid
                    else (f"ผูกเครื่องอื่น ({hwid[:8]}...)" if hwid else "ยังไม่ผูกเครื่อง")
                )
                tk.Label(
                    card,
                    text=f"สถานะ: {status.upper()}   |   หมดอายุ: {_fmt_thai_iso(exp_iso)}   |   HWID: {hwid_txt}",
                    font=(UI_FONT, 8),
                    fg=FG_MUTED,
                    bg=BG_CARD,
                ).pack(anchor="w", padx=12, pady=(0, 8))

                btns = tk.Frame(card, bg=BG_CARD)
                btns.pack(fill="x", padx=12, pady=(0, 10))
                _make_btn(
                    btns,
                    "✓ ใช้คีย์นี้ในโปรแกรม",
                    lambda k=key_str: self._use_key_in_app(k),
                    bg=ACCENT_GREEN,
                    hover=ACCENT_GREEN_HOVER,
                    font=(UI_FONT, 8, "bold"),
                    padx=10,
                    pady=4,
                ).pack(side="left", padx=(0, 6))
                _make_btn(
                    btns,
                    "ต่ออายุคีย์นี้",
                    lambda lid=lic_id: self._jump_renew(lid),
                    bg="#1D4E6B",
                    hover=ACCENT_BLUE,
                    font=(UI_FONT, 8, "bold"),
                    padx=10,
                    pady=4,
                ).pack(side="left", padx=(0, 6))
                if hwid:
                    _make_btn(
                        btns,
                        "รีเซ็ต HWID (ย้ายเครื่อง)",
                        lambda lid=lic_id, k=key_str: self._reset_hwid_now(lid, k),
                        bg="#4A3B18",
                        hover=ACCENT_AMBER,
                        font=(UI_FONT, 8, "bold"),
                        padx=10,
                        pady=4,
                    ).pack(side="left")

        # Recent Payments
        if payments:
            tk.Label(
                self.body,
                text="🧾 ประวัติการชำระเงินล่าสุด",
                font=(UI_FONT, 10, "bold"),
                fg=FG_TEXT,
                bg=BG_MAIN,
            ).pack(anchor="w", padx=6, pady=(12, 4))
            for pay in payments[:6]:
                p_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
                p_card.pack(fill="x", padx=6, pady=3)
                p_status = str(pay.get("status") or "pending")
                p_color = (
                    ACCENT_GREEN_HOVER if p_status == "paid" else (ACCENT_RED_HOVER if p_status == "rejected" else ACCENT_AMBER)
                )
                plan_name = (pay.get("plans") or {}).get("name") or "-"
                tk.Label(
                    p_card,
                    text=f"{_fmt_thai_iso(str(pay.get('created_at') or ''))}  |  {plan_name}  |  {pay.get('amount_thb')} บาท  |  สถานะ: {p_status.upper()}",
                    font=(UI_FONT, 8, "bold"),
                    fg=p_color,
                    bg=BG_CARD,
                ).pack(side="left", padx=12, pady=7)
                if p_status != "paid":
                    _make_btn(
                        p_card,
                        "ส่งสลิปใหม่ →",
                        lambda item=pay: self._reopen_payment_order(item),
                        bg=ACCENT_BLUE,
                        hover=ACCENT_BLUE_HOVER,
                        font=(UI_FONT, 8, "bold"),
                        padx=9,
                        pady=3,
                    ).pack(side="right", padx=10, pady=4)

    def _claim_trial_now(self) -> None:
        self._set_banner("⏳ กำลังออก License ทดลองฟรี 7 วัน...", ACCENT_BLUE_HOVER)

        def _w() -> None:
            try:
                res = self.client.claim_trial()
                new_key = str((res.get("license") or {}).get("license_key") or "")

                def _ok() -> None:
                    self._set_banner(f"🎉 รับทดลองใช้ฟรี 7 วันสำเร็จ! Key: {new_key}", ACCENT_GREEN_HOVER)
                    if new_key:
                        self.apply_license_key(new_key)
                    self._load_me_async()

                self.root.after(0, _ok)
            except AccountAPIError as exc:
                self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

        threading.Thread(target=_w, daemon=True).start()

    def _use_key_in_app(self, key: str) -> None:
        self.apply_license_key(key)
        self._set_banner(f"✅ นำ License Key {key} ใส่ในโปรแกรมและตรวจสอบแล้ว", ACCENT_GREEN_HOVER)
        self._render_view()

    def _reset_hwid_now(self, lic_id: str, key_str: str) -> None:
        if not messagebox.askyesno(
            "ยืนยันรีเซ็ต HWID",
            f"ต้องการปลดล็อกเครื่องเดิมสำหรับ {key_str} เพื่อผูกเข้ากับเครื่องนี้ใช่หรือไม่?",
            parent=self.dlg,
        ):
            return
        self._set_banner("⏳ กำลังรีเซ็ตการผูกเครื่อง (HWID)...", ACCENT_BLUE_HOVER)

        def _w() -> None:
            try:
                res = self.client.reset_hwid(lic_id)

                def _ok() -> None:
                    self._set_banner(f"✅ {res.get('message', 'รีเซ็ต HWID สำเร็จ')}", ACCENT_GREEN_HOVER)
                    self.apply_license_key(key_str)
                    self._load_me_async()

                self.root.after(0, _ok)
            except AccountAPIError as exc:
                self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

        threading.Thread(target=_w, daemon=True).start()

    def _jump_renew(self, license_id: str) -> None:
        self._renew_target_license_id = license_id
        self._switch_tab("topup")

    def _reopen_payment_order(self, payment_row: Dict[str, Any]) -> None:
        pp = (self._me_data or {}).get("promptpay") or {}
        pp_id = str(pp.get("promptpay_id") or "")
        pp_name = str(pp.get("receiver_name") or "ผู้รับเงิน")
        plan_obj = payment_row.get("plans") or {}
        self._current_order = {
            "payment_id": payment_row.get("id"),
            "mode": "renew" if payment_row.get("license_id") else "new",
            "license_id": payment_row.get("license_id"),
            "target_license_key": (payment_row.get("licenses") or {}).get("license_key"),
            "amount_thb": payment_row.get("amount_thb"),
            "plan_name": plan_obj.get("name") or "แพ็กเกจ",
            "duration_days": plan_obj.get("duration_days") or 30,
            "promptpay_id": pp_id,
            "receiver_name": pp_name,
        }
        self._switch_tab("topup")

    # ── Tab 2: In-App PromptPay Top-Up & Slip Verification ─────────────────────

    def _render_topup_tab(self) -> None:
        me = self._me_data or {}
        plans: List[Dict[str, Any]] = me.get("plans") or []
        licenses: List[Dict[str, Any]] = me.get("licenses") or ([] if not me.get("license") else [me["license"]])

        # Mode selection (Renew vs New Key)
        mode_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        mode_card.pack(fill="x", padx=6, pady=(4, 10))
        tk.Label(
            mode_card,
            text="1. เลือกประเภทการซื้อ / ต่ออายุ",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=12, pady=(10, 6))

        default_lic_id = getattr(self, "_renew_target_license_id", "")
        if not default_lic_id and licenses:
            default_lic_id = str(licenses[0].get("id") or "")
        var_mode = tk.StringVar(value="renew" if (licenses and getattr(self, "_renew_target_license_id", "")) else ("renew" if licenses else "new"))

        opt_row = tk.Frame(mode_card, bg=BG_CARD)
        opt_row.pack(fill="x", padx=12, pady=(0, 8))
        if licenses:
            tk.Radiobutton(
                opt_row,
                text="ต่ออายุ License Key เดิม",
                variable=var_mode,
                value="renew",
                bg=BG_CARD,
                fg=FG_TEXT,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=FG_TEXT,
                font=(UI_FONT, 9, "bold"),
            ).pack(side="left", padx=(0, 14))
        tk.Radiobutton(
            opt_row,
            text="ซื้อ License Key ใหม่ (เพิ่มเครื่องใหม่)",
            variable=var_mode,
            value="new",
            bg=BG_CARD,
            fg=FG_TEXT,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=(UI_FONT, 9, "bold"),
        ).pack(side="left")

        lic_choices = [
            f"{lic.get('license_key')} (หมดอายุ {_fmt_thai_iso(str(lic.get('expires_at') or ''))})"
            for lic in licenses
        ]
        lic_id_by_label = {
            f"{lic.get('license_key')} (หมดอายุ {_fmt_thai_iso(str(lic.get('expires_at') or ''))})": str(lic.get("id") or "")
            for lic in licenses
        }
        var_lic_label = tk.StringVar(value=lic_choices[0] if lic_choices else "")
        for lbl_k, lid_v in lic_id_by_label.items():
            if lid_v == default_lic_id:
                var_lic_label.set(lbl_k)
                break

        if licenses:
            lic_pick = ttk.Combobox(
                mode_card,
                textvariable=var_lic_label,
                values=lic_choices,
                state="readonly",
                width=58,
            )
            lic_pick.pack(anchor="w", padx=14, pady=(0, 10))

        # Plans grid
        plans_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        plans_card.pack(fill="x", padx=6, pady=(0, 10))
        tk.Label(
            plans_card,
            text="2. เลือกแพ็กเกจและกด 'สร้าง QR PromptPay'",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=12, pady=(10, 8))

        def _create_order(plan: Dict[str, Any]) -> None:
            m = var_mode.get()
            target_lid = lic_id_by_label.get(var_lic_label.get(), "") if m == "renew" else None
            self._slip_result = None
            self._set_banner(f"⏳ กำลังสร้างคำสั่งซื้อ {plan.get('name')} ({plan.get('price_thb')} บาท)...", ACCENT_BLUE_HOVER)

            def _w() -> None:
                try:
                    order = self.client.create_payment(str(plan.get("id")), mode=m, license_id=target_lid)
                    self._current_order = order
                    self.root.after(0, lambda: (self._set_banner("✅ สร้าง QR PromptPay แล้ว — สแกนจ่ายแล้วแนบสลิปด้านล่าง", ACCENT_GREEN_HOVER), self._render_view()))
                except Exception as exc:
                    err_txt = str(exc) or exc.__class__.__name__
                    self.root.after(0, lambda e=err_txt: self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        if not plans:
            tk.Label(plans_card, text="ยังไม่มีแพ็กเกจเปิดขายในระบบ", fg=FG_MUTED, bg=BG_CARD).pack(padx=12, pady=12)
        else:
            row_p = tk.Frame(plans_card, bg=BG_CARD)
            row_p.pack(fill="x", padx=12, pady=(0, 12))
            for idx, plan in enumerate(plans):
                col = tk.Frame(row_p, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
                col.pack(side="left", fill="both", expand=True, padx=(0 if idx == 0 else 6, 0))
                tk.Label(col, text=str(plan.get("name") or ""), font=(UI_FONT, 10, "bold"), fg=FG_TEXT, bg=BG_INPUT).pack(anchor="w", padx=10, pady=(8, 2))
                tk.Label(col, text=f"{plan.get('price_thb')} ฿ / {plan.get('duration_days')} วัน", font=(UI_FONT, 11, "bold"), fg="#38BDF8", bg=BG_INPUT).pack(anchor="w", padx=10, pady=(0, 4))
                tk.Label(col, text=str(plan.get("description") or ""), font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_INPUT, wraplength=210, justify="left").pack(anchor="w", padx=10, pady=(0, 8))
                _make_btn(
                    col,
                    "เลือกแพ็กเกจนี้ (สร้าง QR)",
                    lambda p=plan: _create_order(p),
                    bg=ACCENT_BLUE,
                    hover=ACCENT_BLUE_HOVER,
                    font=(UI_FONT, 8, "bold"),
                    pady=5,
                ).pack(fill="x", padx=10, pady=(0, 10))

        # Active PromptPay QR & Slip Upload section (or latest verification result card)
        if self._slip_result and not self._current_order:
            sr = self._slip_result
            is_ok = bool(sr.get("ok"))
            border_c = ACCENT_GREEN if is_ok else ACCENT_RED
            bg_c = "#12261D" if is_ok else "#2B1517"
            title_c = ACCENT_GREEN_HOVER if is_ok else "#FCA5A5"
            res_card = tk.Frame(self.body, bg=bg_c, highlightbackground=border_c, highlightthickness=2)
            res_card.pack(fill="x", padx=6, pady=(0, 10))
            tk.Label(
                res_card,
                text="✅ ตรวจสอบสลิปสำเร็จ!" if is_ok else "❌ ตรวจสอบสลิปไม่สำเร็จ (สลิปถูกปฏิเสธ / ไม่ถูกต้อง)",
                font=(UI_FONT, 11, "bold"),
                fg=title_c,
                bg=bg_c,
            ).pack(anchor="w", padx=14, pady=(12, 4))
            tk.Label(
                res_card,
                text=str(sr.get("detail") or ""),
                font=(UI_FONT, 9, "bold" if is_ok else "normal"),
                fg=FG_TEXT,
                bg=bg_c,
                wraplength=820,
                justify="left",
            ).pack(anchor="w", padx=14, pady=(0, 6))
            if sr.get("license_key"):
                tk.Label(
                    res_card,
                    text=f"License Key: {sr.get('license_key')}  |  ยอดโอน: {sr.get('amount_thb', '-')} บาท",
                    font=(MONO_FONT, 9, "bold"),
                    fg="#7DD3FC",
                    bg=bg_c,
                ).pack(anchor="w", padx=14, pady=(0, 8))
            btn_row_sr = tk.Frame(res_card, bg=bg_c)
            btn_row_sr.pack(fill="x", padx=14, pady=(0, 12))
            if is_ok:
                _make_btn(
                    btn_row_sr,
                    "👤 ไปที่หน้าบัญชี & License",
                    lambda: self._switch_tab("account"),
                    bg=ACCENT_GREEN,
                    hover=ACCENT_GREEN_HOVER,
                    font=(UI_FONT, 9, "bold"),
                    padx=12,
                    pady=5,
                ).pack(side="left", padx=(0, 8))
            _make_btn(
                btn_row_sr,
                "ปิดข้อความนี้",
                lambda: (setattr(self, "_slip_result", None), self._render_view()),
                bg=BG_INPUT,
                hover=BG_HOVER,
                font=(UI_FONT, 8, "bold"),
                padx=10,
                pady=5,
            ).pack(side="left")

        if self._current_order:
            ord_d = self._current_order
            qr_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=ACCENT_BLUE, highlightthickness=1)
            qr_card.pack(fill="x", padx=6, pady=(0, 10))
            tk.Label(
                qr_card,
                text="3. สแกนจ่าย PromptPay แล้วแนบรูปสลิป (ตรวจสลิปอัตโนมัติใน 3 วิ)",
                font=(UI_FONT, 10, "bold"),
                fg="#7DD3FC",
                bg=BG_CARD,
            ).pack(anchor="w", padx=12, pady=(10, 8))

            content = tk.Frame(qr_card, bg=BG_CARD)
            content.pack(fill="x", padx=12, pady=(0, 12))

            pp_id = str(ord_d.get("promptpay_id") or "")
            amt = float(ord_d.get("amount_thb") or 0)
            if pp_id and amt > 0:
                payload = generate_promptpay_payload(pp_id, amt)
                self._qr_photo = render_promptpay_tk_image(payload, size_px=200)
                qr_lbl = tk.Label(content, image=self._qr_photo, bg="#FFFFFF", bd=6)
                qr_lbl.pack(side="left", padx=(0, 16))

            info_col = tk.Frame(content, bg=BG_CARD)
            info_col.pack(side="left", fill="both", expand=True)
            mode_txt = (
                f"ต่ออายุ Key: {ord_d.get('target_license_key') or '-'}"
                if ord_d.get("mode") == "renew"
                else "ซื้อ License Key ใหม่"
            )
            tk.Label(info_col, text=f"รายการ: {ord_d.get('plan_name')} ({ord_d.get('duration_days')} วัน)", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w", pady=2)
            tk.Label(info_col, text=f"ประเภท: {mode_txt}", font=(UI_FONT, 9), fg=FG_MUTED, bg=BG_CARD).pack(anchor="w", pady=2)
            tk.Label(info_col, text=f"ยอดโอนตรงเป๊ะ: {amt:.2f} บาท", font=(UI_FONT, 11, "bold"), fg=ACCENT_GREEN_HOVER, bg=BG_CARD).pack(anchor="w", pady=2)
            tk.Label(info_col, text=f"ผู้รับ: {ord_d.get('receiver_name') or '-'} ({pp_id})", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w", pady=2)

            lbl_slip_busy = tk.Label(
                info_col,
                text="",
                font=(UI_FONT, 8, "bold"),
                fg=ACCENT_AMBER,
                bg=BG_CARD,
            )
            lbl_slip_busy.pack(anchor="w", pady=(4, 0))

            upload_btn_holder: List[tk.Button] = []

            def _upload_slip() -> None:
                path = filedialog.askopenfilename(
                    parent=self.dlg,
                    title="เลือกรูปสลิปการโอนเงิน (JPG / PNG / WEBP)",
                    filetypes=[("Image Files", "*.png;*.jpg;*.jpeg;*.webp;*.bmp"), ("All Files", "*.*")],
                )
                if not path:
                    return
                if upload_btn_holder and upload_btn_holder[0].winfo_exists():
                    upload_btn_holder[0].configure(state="disabled", text="⏳ กำลังตรวจสอบสลิป...")
                if lbl_slip_busy.winfo_exists():
                    lbl_slip_busy.configure(text="⏳ กำลังส่งสลิปตรวจสอบ กรุณารอสักครู่...")
                self._set_banner("⏳ กำลังส่งสลิปให้ SlipOK ตรวจสอบและเติมวันใช้งาน...", ACCENT_BLUE_HOVER)
                payment_id = str(ord_d.get("payment_id") or "")
                plan_name = str(ord_d.get("plan_name") or "")

                def _w() -> None:
                    try:
                        res = self.client.verify_slip(payment_id, path)
                        new_key = str(
                            res.get("license_key") or (res.get("license") or {}).get("license_key") or ""
                        ).strip()

                        def _done() -> None:
                            self._current_order = None
                            msg = str(res.get("message") or "ตรวจสอบสลิปสำเร็จและเติมวันใช้งานเรียบร้อยแล้ว!")
                            self._slip_result = {
                                "ok": True,
                                "detail": msg,
                                "plan_name": plan_name,
                                "amount_thb": res.get("amount_thb", f"{amt:.2f}"),
                                "license_key": new_key,
                                "trans_ref": str(res.get("trans_ref") or ""),
                            }
                            self._set_banner(f"✅ ตรวจสอบสลิปสำเร็จ: {msg}", ACCENT_GREEN_HOVER)
                            self.log(f"💳 ตรวจสอบสลิปสำเร็จ ({plan_name}): {msg}", "success")
                            if new_key:
                                self.apply_license_key(new_key)
                            self._render_view()
                            messagebox.showinfo(
                                "ตรวจสอบสลิปสำเร็จ",
                                f"✅ {msg}" + (f"\nLicense Key: {new_key}" if new_key else ""),
                                parent=self.dlg,
                            )
                            self._load_me_async(preserve_banner=True)

                        self.root.after(0, _done)
                    except Exception as exc:
                        err_txt = str(exc) or "ตรวจสอบสลิปไม่สำเร็จ"

                        def _fail(e: str = err_txt) -> None:
                            # Clear QR code so user immediately sees rejection status instead of stale QR
                            self._current_order = None
                            self._slip_result = {
                                "ok": False,
                                "detail": f"รายการ: {plan_name} ({amt:.2f} บาท)\nเหตุผล: {e}",
                            }
                            self._set_banner(f"❌ ตรวจสอบสลิปไม่สำเร็จ: {e}", ACCENT_RED_HOVER)
                            self.log(f"❌ ตรวจสอบสลิปไม่สำเร็จ ({plan_name}): {e}", "error")
                            self._render_view()
                            messagebox.showerror(
                                "ตรวจสอบสลิปไม่สำเร็จ",
                                f"❌ สลิปไม่ผ่านการตรวจสอบ\n\n{e}\n\n(กรุณาเลือกแพ็กเกจเพื่อสร้าง QR และแนบสลิปใหม่อีกครั้ง)",
                                parent=self.dlg,
                            )
                            self._load_me_async(preserve_banner=True)

                        self.root.after(0, _fail)

                threading.Thread(target=_w, daemon=True).start()

            btn_up = _make_btn(
                info_col,
                "📎 แนบรูปสลิปโอนเงิน & ตรวจสอบอัตโนมัติ",
                _upload_slip,
                bg=ACCENT_GREEN,
                hover=ACCENT_GREEN_HOVER,
                font=(UI_FONT, 10, "bold"),
                padx=14,
                pady=8,
            )
            btn_up.pack(anchor="w", pady=(10, 4))
            upload_btn_holder.append(btn_up)

    # ── Tab 3: End-to-End Encrypted Cloud Sync ────────────────────────────────

    def _render_cloud_tab(self) -> None:
        sec_box = tk.Frame(self.body, bg="#13252C", highlightbackground="#0EA5E9", highlightthickness=1)
        sec_box.pack(fill="x", padx=6, pady=(4, 10))
        tk.Label(
            sec_box,
            text="🔐 เข้ารหัสข้อมูล End-to-End Encryption (กัน Hack & กันคนนอกอ่าน 100%)",
            font=(UI_FONT, 10, "bold"),
            fg="#7DD3FC",
            bg="#13252C",
        ).pack(anchor="w", padx=12, pady=(8, 3))
        tk.Label(
            sec_box,
            text=(
                "• ข้อมูลทั้งหมดถูกเข้ารหัสจากเครื่องของคุณด้วย AES-256-GCM + PBKDF2-HMAC-SHA256 (600,000 รอบ) + ผูก AAD เฉพาะบัญชีของคุณ\n"
                "• รหัส Sync Passphrase ไม่เคยถูกส่งขึ้นเซิร์ฟเวอร์ — แม้แต่ฐานข้อมูลรั่วหรือแอดมินก็ไม่สามารถเปิดอ่านข้อมูลข้างในได้\n"
                "• ค่า License Key, HWID และโฟลเดอร์เครื่องเก่า จะไม่ถูกนำไปทับข้ามเครื่องให้ผิดพลาด"
            ),
            font=(UI_FONT, 8),
            fg="#E0F2FE",
            bg="#13252C",
            justify="left",
            wraplength=830,
        ).pack(anchor="w", padx=12, pady=(0, 8))

        if self._cloud_migration_needed:
            mig_box = tk.Frame(self.body, bg="#2C2212", highlightbackground=ACCENT_AMBER, highlightthickness=1)
            mig_box.pack(fill="x", padx=6, pady=(0, 10))
            tk.Label(
                mig_box,
                text="⚠ ฐานข้อมูล Supabase ยังไม่มีตาราง cloud_backups — กรุณารันไฟล์ supabase/migrations/20261217_cloud_backups.sql ใน Supabase SQL Editor 1 ครั้งก่อนใช้งาน Cloud Sync",
                font=(UI_FONT, 8, "bold"),
                fg="#FDE68A",
                bg="#2C2212",
                wraplength=830,
                justify="left",
            ).pack(anchor="w", padx=12, pady=8)

        # Passphrase bar
        pw_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        pw_card.pack(fill="x", padx=6, pady=(0, 10))
        tk.Label(
            pw_card,
            text=f"รหัสลับถอดรหัสของฉัน (Sync Passphrase อย่างน้อย {MIN_PASSPHRASE_LEN} ตัวอักษร — เก็บชั่วคราวใน RAM เท่านั้น):",
            font=(UI_FONT, 9, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=12, pady=(10, 4))

        pw_row = tk.Frame(pw_card, bg=BG_CARD)
        pw_row.pack(fill="x", padx=12, pady=(0, 10))
        var_pw = tk.StringVar(value=self._passphrase_cache[0])
        ent_pw = tk.Entry(
            pw_row,
            textvariable=var_pw,
            show="*",
            bg=BG_INPUT,
            fg="#7DD3FC",
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 10, "bold"),
            width=34,
        )
        ent_pw.pack(side="left", ipady=4)

        var_show = tk.BooleanVar(value=False)
        tk.Checkbutton(
            pw_row,
            text="แสดงรหัส",
            variable=var_show,
            command=lambda: ent_pw.configure(show="" if var_show.get() else "*"),
            bg=BG_CARD,
            fg=FG_MUTED,
            activebackground=BG_CARD,
            selectcolor=BG_INPUT,
        ).pack(side="left", padx=(8, 0))

        # Upload section
        up_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        up_card.pack(fill="x", padx=6, pady=(0, 10))
        tk.Label(
            up_card,
            text="⬆ อัปโหลดการตั้งค่าปัจจุบันขึ้น Cloud (เก็บประวัติย้อนหลังให้ 3 เวอร์ชัน)",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=12, pady=(10, 4))

        var_inc_acc = tk.BooleanVar(value=True)
        tk.Checkbutton(
            up_card,
            text="รวมไฟล์ข้อมูลบัญชี RAM (AccountData.json / AccountControlData.json) — เข้ารหัส E2EE ซ้ำก่อนอัปโหลด",
            variable=var_inc_acc,
            bg=BG_CARD,
            fg="#FDE68A",
            activebackground=BG_CARD,
            activeforeground="#FDE68A",
            selectcolor=BG_INPUT,
            font=(UI_FONT, 8, "bold"),
        ).pack(anchor="w", padx=12, pady=(2, 2))
        tk.Label(
            up_card,
            text="หมายเหตุ: AccountData.json ปกติถูก Windows DPAPI ล็อกกับผู้ใช้ Windows เครื่องเดิม (หากย้ายข้ามเครื่องและ RAM อ่านไม่ติด ให้เปิด Master Password ใน RAM หรือ Add Account ใหม่บนเครื่องใหม่ — ตั้งค่าเกม/RAMSettings.ini/VIP Link ย้ายข้ามเครื่องได้ 100%)",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=820,
            justify="left",
        ).pack(anchor="w", padx=32, pady=(0, 8))

        def _push_now() -> None:
            pw = var_pw.get()
            self._passphrase_cache[0] = pw
            cfg = self.get_config()
            inc_acc = bool(var_inc_acc.get())
            self._set_banner("⏳ กำลังเข้ารหัส AES-256-GCM และอัปโหลดขึ้น Cloud...", ACCENT_BLUE_HOVER)

            def _w() -> None:
                try:
                    res = self.client.push_encrypted_backup(cfg, passphrase=pw, include_account_data=inc_acc)
                    self.root.after(
                        0,
                        lambda: (
                            self._set_banner(f"✅ {res.get('message', 'อัปโหลด Cloud Backup สำเร็จ')}", ACCENT_GREEN_HOVER),
                            self.log(f"☁️ {res.get('message', 'อัปโหลด Cloud Backup สำเร็จ')}", "success"),
                            self._load_me_async(),
                        ),
                    )
                except AccountAPIError as exc:
                    self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        _make_btn(
            up_card,
            "☁️ เข้ารหัสและอัปโหลดขึ้น Cloud ตอนนี้",
            _push_now,
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            font=(UI_FONT, 9, "bold"),
            padx=14,
            pady=6,
        ).pack(anchor="w", padx=12, pady=(0, 12))

        # Restore section
        dn_card = tk.Frame(self.body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        dn_card.pack(fill="x", padx=6, pady=(0, 10))
        tk.Label(
            dn_card,
            text=f"⬇ ประวัติ Cloud Backup ที่บันทึกไว้ ({len(self._cloud_backups)} รายการ)",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", padx=12, pady=(10, 4))

        opt_dn = tk.Frame(dn_card, bg=BG_CARD)
        opt_dn.pack(fill="x", padx=12, pady=(0, 8))
        var_rest_ram = tk.BooleanVar(value=True)
        var_rest_acc = tk.BooleanVar(value=False)
        tk.Checkbutton(
            opt_dn,
            text="กู้คืนไฟล์ RAMSettings.ini / RAMTheme.ini / RecentGames.json",
            variable=var_rest_ram,
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground=BG_CARD,
            selectcolor=BG_INPUT,
            font=(UI_FONT, 8),
        ).pack(anchor="w")
        tk.Checkbutton(
            opt_dn,
            text="กู้คืน AccountData.json ทับเครื่องนี้ด้วย (ระบบจะสำรองไฟล์เดิมเป็น .pre_cloud_backup ไว้ก่อน)",
            variable=var_rest_acc,
            bg=BG_CARD,
            fg="#FDE68A",
            activebackground=BG_CARD,
            selectcolor=BG_INPUT,
            font=(UI_FONT, 8),
        ).pack(anchor="w")

        def _restore_snapshot(bk: Dict[str, Any]) -> None:
            pw = var_pw.get()
            self._passphrase_cache[0] = pw
            if not pw:
                self._set_banner("❌ กรุณากรอก Cloud Sync Passphrase เพื่อถอดรหัสก่อนกู้คืน", ACCENT_RED_HOVER)
                return
            bk_id = str(bk.get("id") or "")
            cur_cfg_snapshot = self.get_config()
            do_rest_ram = bool(var_rest_ram.get())
            do_rest_acc = bool(var_rest_acc.get())
            self._set_banner("⏳ กำลังดาวน์โหลด ตรวจสอบ AAD + SHA-256 และถอดรหัส AES-256-GCM...", ACCENT_BLUE_HOVER)

            def _w() -> None:
                try:
                    _env, bundle = self.client.pull_and_decrypt_backup(bk_id, passphrase=pw)
                    restored_cfg, notes = self.client.apply_restored_bundle(
                        bundle,
                        current_cfg=cur_cfg_snapshot,
                        restore_ram_settings=do_rest_ram,
                        restore_account_data=do_rest_acc,
                    )

                    def _ok() -> None:
                        self.apply_restored_config(restored_cfg, notes)
                        summary_txt = "\n• ".join(notes)
                        self._set_banner(f"✅ กู้คืน Cloud Backup v{bk.get('version')} สำเร็จ!", ACCENT_GREEN_HOVER)
                        messagebox.showinfo("กู้คืนจาก Cloud สำเร็จ", f"• {summary_txt}", parent=self.dlg)

                    self.root.after(0, _ok)
                except AccountAPIError as exc:
                    self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        def _delete_snapshot(bk_id: str) -> None:
            if not messagebox.askyesno("ยืนยันการลบ", "ต้องการลบ Cloud Backup เวอร์ชันนี้ออกจาก Cloud ถาวรหรือไม่?", parent=self.dlg):
                return

            def _w() -> None:
                try:
                    self.client.delete_cloud_backup(bk_id)
                    self.root.after(0, self._load_me_async)
                except AccountAPIError as exc:
                    self.root.after(0, lambda e=str(exc): self._set_banner(f"❌ {e}", ACCENT_RED_HOVER))

            threading.Thread(target=_w, daemon=True).start()

        if not self._cloud_backups:
            tk.Label(
                dn_card,
                text="ยังไม่มี Cloud Backup ในบัญชีนี้ — กด 'เข้ารหัสและอัปโหลดขึ้น Cloud ตอนนี้' ด้านบนเพื่อสร้างจุดสำรองแรก",
                font=(UI_FONT, 8),
                fg=FG_MUTED,
                bg=BG_CARD,
            ).pack(anchor="w", padx=12, pady=(4, 12))
        else:
            for bk in self._cloud_backups:
                row = tk.Frame(dn_card, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
                row.pack(fill="x", padx=12, pady=(0, 8))
                sm = bk.get("item_summary") if isinstance(bk.get("item_summary"), dict) else {}
                kb = max(1, round(int(sm.get("encrypted_bytes") or 0) / 1024))
                left = tk.Frame(row, bg=BG_INPUT)
                left.pack(side="left", fill="x", expand=True, padx=10, pady=6)
                tk.Label(
                    left,
                    text=f"v{bk.get('version')}  •  {bk.get('device_label') or 'Windows PC'}  •  {_fmt_thai_iso(str(bk.get('created_at') or ''))}",
                    font=(UI_FONT, 9, "bold"),
                    fg="#7DD3FC",
                    bg=BG_INPUT,
                ).pack(anchor="w")
                tk.Label(
                    left,
                    text=(
                        f"ไอดี: {sm.get('account_count', 0)} | เกม: {sm.get('saved_games_count', 0)} | "
                        f"RAMSettings: {'มี' if sm.get('has_ram_settings') else 'ไม่มี'} | "
                        f"AccountData: {'มี (E2EE)' if bk.get('includes_account_data') else 'ไม่รวม'} | {kb} KB"
                    ),
                    font=(UI_FONT, 8),
                    fg=FG_MUTED,
                    bg=BG_INPUT,
                ).pack(anchor="w")
                _make_btn(
                    row,
                    "🗑 ลบ",
                    lambda bid=str(bk.get("id")): _delete_snapshot(bid),
                    bg="#4A2323",
                    hover=ACCENT_RED,
                    font=(UI_FONT, 8, "bold"),
                    padx=8,
                    pady=4,
                ).pack(side="right", padx=(4, 10))
                _make_btn(
                    row,
                    "⬇ กู้คืนลงเครื่องนี้",
                    lambda item=bk: _restore_snapshot(item),
                    bg=ACCENT_GREEN,
                    hover=ACCENT_GREEN_HOVER,
                    font=(UI_FONT, 8, "bold"),
                    padx=10,
                    pady=4,
                ).pack(side="right", padx=4)
