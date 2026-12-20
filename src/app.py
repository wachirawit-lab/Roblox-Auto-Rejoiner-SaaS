"""Roblox Auto Rejoiner GUI for Roblox Account Manager."""

from __future__ import annotations

import hashlib
import os
import platform
import random
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Dict, List, Optional, Set, Tuple

from account_client import AccountClient
from account_dialogs import AccountHubDialog
from config import (
    APP_VERSION,
    AppConfig,
    auto_detect_ram_folder,
    get_bundled_ram_dir,
    get_config_dir,
    get_resource_path,
    load_config,
    save_config,
    sanitize_place_id,
)
from license_client import LicenseClient, LicenseVerifyResult, ReleaseInfo, is_newer_version
from ram_controller import AccountItem, RAMController, RAMError, enable_dpi_awareness, resolve_ram_exe
from ram_manager import (
    DEFAULT_RAM_GITHUB_REPO,
    compare_ram_versions,
    fetch_latest_ram_release,
    get_default_managed_ram_dir,
    get_installed_ram_info,
    install_or_update_ram,
    launch_via_ram_webserver,
    load_ram_settings,
    normalize_github_repo,
    ping_ram_webserver,
    save_ram_settings_ini,
)
from gem_ocr import (
    capture_window_jpeg_b64,
    close_popup_if_present,
    format_gem_compact,
    scan_windows_for_gems,
    send_window_input_norm,
)
from roblox_games import (
    POPULAR_ROBLOX_GAMES,
    extract_place_id_from_text,
    fetch_game_name_by_place_id,
    fetch_top_playing_games,
    format_game_choice,
    search_roblox_games,
)
from roblox_monitor import AccountMonitorState, RobloxMonitor
from telegram_notifier import TelegramNotifier
from ui_fonts import LOG_FONT, MONO_FONT, UI_FONT, init_app_fonts


# Dark palette matching Roblox Account Manager
BG_MAIN = "#181A1F"
BG_CARD = "#21242B"
BG_INPUT = "#2B303B"
BG_HOVER = "#343B48"
BORDER = "#313643"
FG_TEXT = "#ECEFF4"
FG_MUTED = "#9AA4B2"
ACCENT_BLUE = "#1E88E5"
ACCENT_BLUE_HOVER = "#2997F7"
ACCENT_GREEN = "#27AE60"
ACCENT_GREEN_HOVER = "#2ECC71"
ACCENT_TEAL = "#138D75"
ACCENT_TEAL_HOVER = "#1ABC9C"
ACCENT_RED = "#C0392B"
ACCENT_RED_HOVER = "#E74C3C"
ACCENT_AMBER = "#F39C12"

STATUS_COLORS = {
    "idle": FG_MUTED,
    "joining": ACCENT_BLUE_HOVER,
    "online": ACCENT_GREEN_HOVER,
    "checking": ACCENT_AMBER,
    "verify": "#FF9F43",
    "disconnected": ACCENT_RED_HOVER,
    "banned": ACCENT_RED_HOVER,
}


class _HoverTooltip:
    """Dark-themed bullet tooltip shown when hovering over settings or '?' badges."""

    def __init__(self, widget: tk.Widget, title: str, bullets: List[str], delay_ms: int = 260) -> None:
        self.widget = widget
        self.title = title
        self.bullets = bullets
        self.delay_ms = delay_ms
        self._after_id: Optional[str] = None
        self._tip_win: Optional[tk.Toplevel] = None
        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_leave, add="+")
        widget.bind("<Destroy>", self._on_leave, add="+")

    def _on_enter(self, _event=None) -> None:
        self._cancel()
        try:
            self._after_id = self.widget.after(self.delay_ms, self._show)
        except Exception:
            pass

    def _on_leave(self, _event=None) -> None:
        self._cancel()
        self._hide()

    def _cancel(self) -> None:
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _hide(self) -> None:
        if self._tip_win is not None:
            try:
                self._tip_win.destroy()
            except Exception:
                pass
            self._tip_win = None

    def _show(self) -> None:
        self._after_id = None
        if self._tip_win is not None:
            return
        try:
            if not self.widget.winfo_exists():
                return
            tip = tk.Toplevel(self.widget)
            tip.wm_overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.configure(bg="#0B1220")

            frame = tk.Frame(tip, bg="#0F172A", highlightbackground="#38BDF8", highlightthickness=1)
            frame.pack(fill="both", expand=True)

            if self.title:
                tk.Label(
                    frame,
                    text=self.title,
                    font=(UI_FONT, 9, "bold"),
                    fg="#38BDF8",
                    bg="#0F172A",
                    justify="left",
                    wraplength=340,
                ).pack(anchor="w", padx=10, pady=(7, 3))

            for idx, line in enumerate(self.bullets):
                pad_b = 7 if idx == len(self.bullets) - 1 else 2
                tk.Label(
                    frame,
                    text=f"• {line}",
                    font=(UI_FONT, 8),
                    fg="#E2E8F0",
                    bg="#0F172A",
                    justify="left",
                    wraplength=340,
                ).pack(anchor="w", padx=10, pady=(0, pad_b))

            tip.update_idletasks()
            tw = tip.winfo_reqwidth()
            th = tip.winfo_reqheight()
            sw = max(640, tip.winfo_screenwidth())
            sh = max(480, tip.winfo_screenheight())
            px = self.widget.winfo_pointerx() + 14
            py = self.widget.winfo_pointery() + 18
            if px + tw > sw - 12:
                px = max(12, self.widget.winfo_pointerx() - tw - 12)
            if py + th > sh - 24:
                py = max(12, self.widget.winfo_pointery() - th - 14)
            tip.geometry(f"+{px}+{py}")
            self._tip_win = tip
        except Exception:
            self._hide()


class _SingletonConflict(Exception):
    """Raised when a newly launched Roblox window caused Roblox to close an older window."""


class _RAMAuthExpiredError(RAMError):
    """Raised when RAM shows 'Invalid Authentication Ticket / Roblox signed you out'."""

    def __init__(self, username: str, raw_message: str = "") -> None:
        self.username = username
        self.raw_message = raw_message
        super().__init__(
            f"บัญชี '{username}' หลุดล็อกอินใน RAM (Invalid Authentication Ticket) — ต้อง Login ใหม่"
        )


class _SingleInstanceCrashError(_SingletonConflict):
    """Raised when Roblox crashes in 0.2s at startup due to poisoned SingleInstanceGuard (.shm/Event)."""


class _RAMBannedError(RAMError):
    """Raised when RAM or Roblox shows the account itself is banned or terminated."""

    def __init__(self, username: str, raw_message: str = "") -> None:
        self.username = username
        self.raw_message = raw_message
        super().__init__(
            f"บัญชี '{username}' โดนแบน/ระงับ — ข้ามอัตโนมัติในเซสชันนี้ (จนกว่าจะเปิดโปรแกรมใหม่)"
        )


class RobloxRejoinerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        init_app_fonts(self.root)
        self.controller = RAMController()
        self.monitor = RobloxMonitor()
        self.config: AppConfig = load_config()
        self.license_client = LicenseClient(self.config.license_api_url)
        self.account_client = AccountClient(self.config.license_api_url)
        self.license_info: Optional[LicenseVerifyResult] = None
        self._account_hub_dlg: Optional[AccountHubDialog] = None
        self._cloud_passphrase_cache: List[str] = [""]
        self._last_tg_err_log_at: float = 0.0
        self.telegram = TelegramNotifier(
            enabled=self.config.telegram_enabled,
            bot_token=self.config.telegram_bot_token,
            chat_id=self.config.telegram_chat_id,
            mode=self.config.telegram_notify_mode,
            silent_normal=self.config.telegram_silent_normal,
            mini_app_name=self.config.telegram_mini_app_name,
            on_error=self._on_telegram_send_error,
        )

        self.accounts: List[AccountItem] = []
        self.account_vars: Dict[str, tk.BooleanVar] = {}
        self.account_status_labels: Dict[str, tk.Label] = {}
        self.tracked_states: Dict[str, AccountMonitorState] = {}
        self.single_run_buttons: List[tk.Button] = []

        self.worker_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        self.skip_verify_event = threading.Event()
        self.is_running = False
        self.round_count = 0
        self._security_popups: Dict[int, tk.Toplevel] = {}
        self._dismissed_security_pids: set[int] = set()
        self._relogin_popup: Optional[tk.Toplevel] = None
        self._ram_dialog_lock = threading.Lock()
        self._physical_mouse_lock = threading.Lock()
        self._session_banned_accounts: Dict[str, str] = {}
        self._retesting_banned_accounts: set[str] = set()
        self._suppress_selection_trace = False
        self._login_prompted_once: set[str] = set()
        self._sec_scan_busy = False
        self._idle_sync_busy = False
        self._license_verify_busy = False
        self._game_dropdown_map: Dict[str, tuple[str, str]] = {}
        self._game_online_results: List[Dict[str, object]] = []
        self._game_search_after_id: Optional[str] = None
        self._game_search_seq = 0
        self._last_anti_afk_at = time.monotonic()
        self._last_macro_at = time.monotonic()
        self._next_anti_afk_delay = 600.0
        self._next_macro_delay = 30.0
        self._last_global_rejoin_at = 0.0
        self._anti_afk_macro_busy = False
        self._ram_click_busy = False
        self._per_pid_next_afk_at: Dict[int, float] = {}
        self._last_any_afk_sent_at: float = 0.0
        self._per_pid_next_rand_click_at: Dict[int, float] = {}
        self._last_any_rand_click_at: float = 0.0
        self._last_rand_click_pid: int = 0
        self._recent_ban_events: List[float] = []
        self._recent_529_events: List[float] = []
        self._current_run_mode: str = "idle"
        self._session_started_at_wall: float = time.time()
        self._farm_push_busy: bool = False
        self._last_farm_push_at: float = 0.0
        self._last_farm_sig: str = ""
        self._farm_heartbeat_jitter_sec: float = random.uniform(-30.0, 30.0)
        self._farm_table_missing: bool = False
        self._farm_last_err_log_at: float = 0.0
        self._gem_readings: Dict[str, Dict[str, object]] = {}
        self._gem_scan_busy: bool = False
        self._last_gem_scan_at: float = 0.0
        self._popup_check_last_at: Dict[int, float] = {}
        self._remote_verify_lock = threading.Lock()
        self._remote_verify_sessions: Dict[str, Dict[str, object]] = {}
        self._remote_verify_table_missing: bool = False
        self._per_account_verify_counts: Dict[str, int] = {}
        self._per_account_last_status: Dict[str, str] = {}
        self._last_pc_alert_at: float = 0.0
        self._night_mode_was_active: bool = False
        self._night_paused_verify_users: Set[str] = set()
        self._ui_btn_logged_in: Optional[bool] = None
        self._pid_start_wall_cache: Dict[int, float] = {}
        self._manual_rejoin_lock = threading.Lock()
        self._manual_rejoin_queue: List[str] = []
        self._manual_rejoin_event = threading.Event()

        self._setup_window()
        self._build_ui()
        self._apply_config_to_ui()

        self.root.bind("<Escape>", lambda _e: self.stop_work())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._update_ram_path_indicator()
        self._refresh_license_banner()
        self._update_account_buttons()
        self._auto_launch_ram_if_needed()
        self.refresh_accounts(initial=True, retry_left=5)
        for warn_msg in self.monitor.check_ram_multi_warnings(self.config.ram_folder):
            self.log(f"⚠ {warn_msg}", "warn")
        self._schedule_status_poll()
        self._schedule_idle_status_sync()
        self._schedule_security_scan()
        self._schedule_ram_trim()
        self._schedule_license_heartbeat()
        self._schedule_anti_afk_and_macro()
        self._schedule_live_telemetry()
        self._schedule_gem_ocr()
        self.root.after(6000, self._stealth_sweep)
        import sys
        if "--check" not in sys.argv:
            self.root.after(900, lambda: self._refresh_top_games_async(silent=True))

    def _setup_window(self) -> None:
        self.root.title(f"SAAS - Roblox Smart Auto-rejoin & Account System v{APP_VERSION}")
        self.root.geometry("1260x740")
        self.root.minsize(940, 640)
        self.root.configure(bg=BG_MAIN)
        try:
            ico = get_resource_path("assets/roblox.ico")
            if ico.is_file():
                self.root.iconbitmap(default=str(ico))
        except Exception:
            pass

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure("TFrame", background=BG_MAIN)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure(
            "Vertical.TScrollbar",
            background=BG_INPUT,
            troughcolor=BG_CARD,
            bordercolor=BG_CARD,
            arrowcolor=FG_MUTED,
        )

        # Top Menu Bar
        menubar = tk.Menu(self.root)
        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(
            label="เลือกตำแหน่ง Roblox Account Manager (Browse)...",
            command=self.browse_ram_folder,
        )
        settings_menu.add_command(
            label="ตั้งค่า RAM Engine (RAMSettings / Hidden / WebServer)...",
            command=self.open_ram_settings_dialog,
        )
        settings_menu.add_command(
            label="ติดตั้ง / อัปเดต RAM จาก GitHub...",
            command=self.open_ram_updater_dialog,
        )
        settings_menu.add_command(
            label="👤 เข้าสู่ระบบ / บัญชีสมาชิก / รับ Trial 7 วัน...",
            command=lambda: self.open_account_hub_dialog("account"),
        )
        settings_menu.add_command(
            label="💳 เติมวันใช้งาน / ซื้อคีย์ (PromptPay ในโปรแกรม)...",
            command=lambda: self.open_account_hub_dialog("topup"),
        )
        settings_menu.add_command(
            label="☁️ Cloud Sync — สำรอง/กู้คืนการตั้งค่า (E2EE)...",
            command=lambda: self.open_account_hub_dialog("cloud"),
        )
        settings_menu.add_command(
            label="จัดการ License Key & Server...",
            command=self.open_license_dialog,
        )
        settings_menu.add_command(
            label="ตรวจสอบและติดตั้งอัปเดตอัตโนมัติ...",
            command=self.open_update_dialog,
        )
        settings_menu.add_command(
            label="ตั้งค่า Telegram (Bot Token / Chat ID)...",
            command=self.open_telegram_settings_dialog,
        )
        settings_menu.add_command(
            label="เปิดโฟลเดอร์ไฟล์ Config (%APPDATA%)",
            command=self.open_config_folder,
        )
        settings_menu.add_separator()
        settings_menu.add_command(
            label="โหมด 100 จอ (กราฟิกต่ำสุด + 5 FPS + จอเล็กสุด + ปิดเสียง)",
            command=self.apply_ultra_low_10_mode,
        )
        settings_menu.add_command(
            label="คำนวณจำนวนหน้าจอที่เปิดได้สูงสุด...",
            command=self.open_max_windows_calculator,
        )
        settings_menu.add_command(
            label="ตั้งค่า Pagefile / เพิ่ม Virtual RAM (16 / 32 / 64 GB)...",
            command=self.open_pagefile_dialog,
        )
        settings_menu.add_command(
            label="คู่มือการตั้งค่าและการใช้งาน...",
            command=self.open_user_guide_dialog,
        )
        settings_menu.add_command(
            label="คืนค่ากราฟิก Roblox เดิม",
            command=self.restore_graphics_now,
        )
        settings_menu.add_separator()
        settings_menu.add_command(
            label="รีเซ็ต Multi-Roblox",
            command=self.reset_multi_roblox_now,
        )
        menubar.add_cascade(label="ตั้งค่า", menu=settings_menu)
        self.root.configure(menu=menubar)
        self._install_clipboard_bindings()

    def _read_clipboard_text(self) -> str:
        """Read Unicode text from Windows clipboard reliably (Tkinter + Win32 fallback)."""
        try:
            txt = self.root.clipboard_get()
            if isinstance(txt, str):
                return txt
        except Exception:
            pass
        try:
            import ctypes

            CF_UNICODETEXT = 13
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32.OpenClipboard.argtypes = [ctypes.c_void_p]
            user32.OpenClipboard.restype = ctypes.c_int
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = ctypes.c_int
            user32.GetClipboardData.argtypes = [ctypes.c_uint]
            user32.GetClipboardData.restype = ctypes.c_void_p
            kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalUnlock.restype = ctypes.c_int
            if user32.OpenClipboard(None):
                try:
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if handle:
                        ptr = kernel32.GlobalLock(handle)
                        if ptr:
                            try:
                                return ctypes.wstring_at(ptr)
                            finally:
                                kernel32.GlobalUnlock(handle)
                finally:
                    user32.CloseClipboard()
        except Exception:
            pass
        return ""

    def _install_clipboard_bindings(self) -> None:
        """
        Fix Ctrl+V / Ctrl+C / Ctrl+X / Ctrl+A on Windows Tkinter when keyboard layout
        is switched to Thai (layout-independent VK keycode) + add right-click Paste menu.
        """
        def _paste_into_entry(w: tk.Entry) -> None:
            clip = self._read_clipboard_text().replace("\r", "").replace("\n", "")
            if not clip:
                return
            try:
                if w.selection_present():
                    w.delete("sel.first", "sel.last")
            except Exception:
                pass
            w.insert("insert", clip)

        def _entry_ctrl_key(event: tk.Event) -> Optional[str]:
            w = event.widget
            if not isinstance(w, (tk.Entry, ttk.Entry)) or str(w.cget("state")) == "disabled":
                return None
            # When keyboard is English, Tkinter's built-in Entry bindings already handle Ctrl+V/C/X/A.
            # Only intercept when keyboard layout is non-English (e.g. Thai) to prevent double-paste!
            ks = (getattr(event, "keysym", "") or "").lower()
            if ks in ("v", "c", "x", "a"):
                return None
            kc = getattr(event, "keycode", 0)
            if kc == 86:  # Ctrl+V (Paste)
                _paste_into_entry(w)
                return "break"
            if kc == 65:  # Ctrl+A (Select All)
                w.select_range(0, "end")
                w.icursor("end")
                return "break"
            if kc == 67:  # Ctrl+C (Copy)
                try:
                    if w.selection_present():
                        sel = w.selection_get()
                        w.clipboard_clear()
                        w.clipboard_append(sel)
                except Exception:
                    pass
                return "break"
            if kc == 88:  # Ctrl+X (Cut)
                try:
                    if w.selection_present():
                        sel = w.selection_get()
                        w.clipboard_clear()
                        w.clipboard_append(sel)
                        w.delete("sel.first", "sel.last")
                except Exception:
                    pass
                return "break"
            return None

        def _entry_context_menu(event: tk.Event) -> None:
            w = event.widget
            if not isinstance(w, (tk.Entry, ttk.Entry)):
                return
            w.focus_set()
            menu = tk.Menu(self.root, tearoff=0)

            def _do_copy() -> None:
                try:
                    if w.selection_present():
                        sel = w.selection_get()
                        w.clipboard_clear()
                        w.clipboard_append(sel)
                except Exception:
                    pass

            def _do_cut() -> None:
                try:
                    if w.selection_present():
                        sel = w.selection_get()
                        w.clipboard_clear()
                        w.clipboard_append(sel)
                        w.delete("sel.first", "sel.last")
                except Exception:
                    pass

            def _do_select_all() -> None:
                w.select_range(0, "end")
                w.icursor("end")

            menu.add_command(label="วาง (Paste)", command=lambda: _paste_into_entry(w))
            menu.add_command(label="คัดลอก (Copy)", command=_do_copy)
            menu.add_command(label="ตัด (Cut)", command=_do_cut)
            menu.add_separator()
            menu.add_command(label="เลือกทั้งหมด (Select All)", command=_do_select_all)
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        self.root.bind_all("<Control-KeyPress>", _entry_ctrl_key)
        self.root.bind_class("Entry", "<Button-3>", _entry_context_menu)

    def _build_ui(self) -> None:
        # ── Top Header ──────────────────────────────────────────────────────────
        header = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        header.pack(fill="x", padx=12, pady=(10, 6))

        title_block = tk.Frame(header, bg=BG_CARD)
        title_block.pack(side="left", padx=14, pady=8)

        tk.Label(
            title_block,
            text="SAAS - Roblox Smart Auto-rejoin & Account System",
            font=(UI_FONT, 13, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w")

        status_row = tk.Frame(title_block, bg=BG_CARD)
        status_row.pack(anchor="w", pady=(2, 0))

        self.lbl_ram_status = tk.Label(
            status_row,
            text="● กำลังตรวจสอบ Roblox Account Manager...",
            font=(UI_FONT, 9),
            fg=ACCENT_AMBER,
            bg=BG_CARD,
        )
        self.lbl_ram_status.pack(side="left")

        self.lbl_roblox_count = tk.Label(
            status_row,
            text="   |   จอ Roblox: 0",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_roblox_count.pack(side="left")

        self.lbl_ram_usage = tk.Label(
            status_row,
            text="   |   RAM: --",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_ram_usage.pack(side="left")

        btn_block = tk.Frame(header, bg=BG_CARD)
        btn_block.pack(side="right", padx=10, pady=6)

        btn_row1 = tk.Frame(btn_block, bg=BG_CARD)
        btn_row1.pack(anchor="e", pady=(0, 4))
        btn_row2 = tk.Frame(btn_block, bg=BG_CARD)
        btn_row2.pack(anchor="e")

        self.btn_open_web = self._make_btn(
            btn_row1,
            "🌐 เข้าเว็บไซต์",
            lambda: self.license_client.open_portal("/"),
            bg="#0F4C5C",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_open_web.pack(side="left", padx=(0, 5))

        self.btn_farm_monitor = self._make_btn(
            btn_row1,
            "📊 สถานะฟาร์ม",
            lambda: self.license_client.open_portal("/monitor"),
            bg="#14532D",
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_farm_monitor.pack(side="left", padx=(0, 5))

        self.btn_user_guide = self._make_btn(
            btn_row1,
            "คู่มือ",
            self.open_user_guide_dialog,
            bg="#1F4A5C",
            hover="#0EA5E9",
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_user_guide.pack(side="left", padx=(0, 5))

        self.btn_calc_max = self._make_btn(
            btn_row1,
            "คำนวณจอสูงสุด",
            self.open_max_windows_calculator,
            bg="#4B3B8F",
            hover="#6C5CE7",
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_calc_max.pack(side="left", padx=(0, 5))

        self.btn_reset_multi = self._make_btn(
            btn_row1,
            "รีเซ็ต Multi-Roblox",
            self.reset_multi_roblox_now,
            bg="#4A3B18",
            hover=ACCENT_AMBER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_reset_multi.pack(side="left", padx=(0, 5))

        self.btn_close_all_rbx = self._make_btn(
            btn_row1,
            "ปิด Roblox ทั้งหมด",
            self.close_all_roblox_now,
            bg="#4A2323",
            hover=ACCENT_RED,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_close_all_rbx.pack(side="left")

        self.btn_launch_ram = self._make_btn(
            btn_row2,
            "เปิด RAM",
            self.launch_ram,
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_launch_ram.pack(side="left", padx=(0, 5))

        self.btn_toggle_ram_vis = self._make_btn(
            btn_row2,
            "👁 ซ่อน RAM",
            self.toggle_ram_visibility,
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_toggle_ram_vis.pack(side="left", padx=(0, 5))

        self.btn_ram_settings = self._make_btn(
            btn_row2,
            "⚙ ตั้งค่า RAM",
            self.open_ram_settings_dialog,
            bg="#1E3A5F",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_ram_settings.pack(side="left", padx=(0, 5))

        self.btn_refresh = self._make_btn(
            btn_row2,
            "โหลดรายชื่อใหม่",
            self.refresh_accounts,
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_refresh.pack(side="left")

        # ── RAM Folder Path Configuration Bar ───────────────────────────────────
        path_bar = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        path_bar.pack(fill="x", padx=12, pady=(0, 6))

        tk.Label(
            path_bar,
            text="โฟลเดอร์ Roblox Account Manager:",
            font=(UI_FONT, 9, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side="left", padx=(12, 6), pady=6)

        self.var_ram_folder = tk.StringVar(value="")
        self.ent_ram_folder = tk.Entry(
            path_bar,
            textvariable=self.var_ram_folder,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        self.ent_ram_folder.pack(side="left", fill="x", expand=True, pady=6, ipady=2)
        self.ent_ram_folder.bind("<FocusOut>", lambda _e: self._on_ram_folder_edited())
        self.ent_ram_folder.bind("<Return>", lambda _e: self._on_ram_folder_edited())

        self._make_btn(
            path_bar,
            "Browse...",
            self.browse_ram_folder,
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=3,
        ).pack(side="left", padx=(6, 6), pady=6)

        self._make_btn(
            path_bar,
            "โหลด/อัปเดต RAM",
            self.open_ram_updater_dialog,
            bg="#155E63",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        ).pack(side="left", padx=(0, 6), pady=6)

        self.lbl_ram_path_ok = tk.Label(
            path_bar,
            text="",
            font=(UI_FONT, 8, "bold"),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_ram_path_ok.pack(side="left", padx=(0, 8), pady=6)

        self.var_ram_hidden = tk.BooleanVar(value=False)
        self._make_check(
            path_bar,
            "ซ่อนหน้าต่าง RAM",
            self.var_ram_hidden,
            command=self._on_ram_hidden_toggled,
        ).pack(side="right", padx=(0, 8), pady=6)

        self.var_auto_launch_ram = tk.BooleanVar(value=True)
        self._make_check(path_bar, "เปิด RAM อัตโนมัติ", self.var_auto_launch_ram).pack(side="right", padx=(0, 8), pady=6)

        # ── License Key & Expiry Verification Bar ───────────────────────────────
        lic_bar = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        lic_bar.pack(fill="x", padx=12, pady=(0, 6))

        tk.Label(
            lic_bar,
            text="🔑 License Key:",
            font=(UI_FONT, 9, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(side="left", padx=(12, 6), pady=6)

        self.var_license_key = tk.StringVar(value="")
        self.ent_license_key = tk.Entry(
            lic_bar,
            textvariable=self.var_license_key,
            width=24,
            bg=BG_INPUT,
            fg="#7DD3FC",
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 9, "bold"),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        self.ent_license_key.pack(side="left", pady=6, ipady=2)
        self.ent_license_key.bind("<Return>", lambda _e: self.verify_license_from_bar())

        def _paste_license_bar() -> None:
            clip = self._read_clipboard_text().strip().upper()
            if clip:
                self.var_license_key.set(clip)
                self.ent_license_key.focus_set()
                self.ent_license_key.icursor("end")

        self._make_btn(
            lic_bar,
            "วาง Key",
            _paste_license_bar,
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        ).pack(side="left", padx=(6, 0), pady=6)

        self.btn_verify_license = self._make_btn(
            lic_bar,
            "ยืนยัน Key",
            self.verify_license_from_bar,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=3,
        )
        self.btn_verify_license.pack(side="left", padx=(6, 6), pady=6)

        self.btn_check_update = self._make_btn(
            lic_bar,
            "อัปเดต",
            self.open_update_dialog,
            bg="#155E63",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.btn_check_update.pack(side="left", padx=(0, 6), pady=6)

        self.btn_account_login = self._make_btn(
            lic_bar,
            "👤 เข้าสู่ระบบ",
            lambda: self.open_account_hub_dialog("account"),
            bg="#1E3A5F",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        )
        self.btn_account_login.pack(side="left", padx=(0, 6), pady=6)

        self.btn_inapp_topup = self._make_btn(
            lic_bar,
            "💳 เติมวัน / ซื้อคีย์",
            lambda: self.open_account_hub_dialog("topup"),
            bg="#1D4E6B",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        )
        self.btn_inapp_topup.pack(side="left", padx=(0, 6), pady=6)

        self.btn_cloud_sync = self._make_btn(
            lic_bar,
            "☁️ Cloud Sync",
            lambda: self.open_account_hub_dialog("cloud"),
            bg="#0F4C5C",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        )
        self.btn_cloud_sync.pack(side="left", padx=(0, 6), pady=6)

        self._discord_btn_icon = self._make_discord_icon(16)
        self.btn_discord_link = tk.Button(
            lic_bar,
            text=" Discord",
            image=self._discord_btn_icon if self._discord_btn_icon else "",
            compound="left",
            command=self.open_discord_link_dialog,
            bg="#5865F2",
            fg="#FFFFFF",
            activebackground="#4752C4",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        )
        self.btn_discord_link.bind("<Enter>", lambda _e: self.btn_discord_link.configure(bg="#4752C4"))
        self.btn_discord_link.bind("<Leave>", lambda _e: self.btn_discord_link.configure(bg="#5865F2"))
        self.btn_discord_link.pack(side="left", padx=(0, 8), pady=6)

        self.lbl_license_status = tk.Label(
            lic_bar,
            text="● กำลังตรวจสอบ License...",
            font=(UI_FONT, 8, "bold"),
            fg=ACCENT_AMBER,
            bg=BG_CARD,
        )
        self.lbl_license_status.pack(side="right", padx=(6, 12), pady=6)

        # ── Middle Split (Left: Accounts, Right: Settings & Controls) ───────────
        middle = tk.Frame(self.root, bg=BG_MAIN)
        middle.pack(fill="both", expand=True, padx=12, pady=4)
        self._middle_frame = middle
        middle.grid_columnconfigure(0, weight=5, uniform="col")
        middle.grid_columnconfigure(1, weight=6, uniform="col")
        middle.grid_rowconfigure(0, weight=1)

        # Left Panel: Account Checklist + Per-Account Live Status
        left_card = tk.Frame(middle, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        left_top = tk.Frame(left_card, bg=BG_CARD)
        left_top.pack(fill="x", padx=12, pady=(10, 6))

        tk.Label(
            left_top,
            text="รายชื่อ Username & สถานะ",
            font=(UI_FONT, 11, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(side="left")

        self.lbl_selected_count = tk.Label(
            left_top,
            text="เลือกแล้ว 0 / 0 ไอดี",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_selected_count.pack(side="right")

        sel_btns = tk.Frame(left_card, bg=BG_CARD)
        sel_btns.pack(fill="x", padx=12, pady=(0, 6))

        self._make_btn(
            sel_btns, "เลือกทั้งหมด", self.select_all_accounts, bg=BG_INPUT, hover=BG_HOVER, padx=8, pady=3
        ).pack(side="left", padx=(0, 5))
        self._make_btn(
            sel_btns, "ล้างที่เลือก", self.clear_all_accounts, bg=BG_INPUT, hover=BG_HOVER, padx=8, pady=3
        ).pack(side="left", padx=(0, 5))
        self._make_btn(
            sel_btns,
            "+ เพิ่มไอดี",
            self.add_ram_account_now,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=3,
        ).pack(side="right")

        # Live Account Safety Risk Indicator (updates dynamically as accounts are toggled)
        self.lbl_account_risk = tk.Label(
            left_card,
            text="💡 เลือกไอดีที่จะฟาร์ม (1–5 ไอดีปลอดภัยสุด • 11+ แนะนำโหมดเข้มงวดสุด)",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg="#151C28",
            anchor="w",
            padx=8,
            pady=4,
            cursor="hand2",
        )
        self.lbl_account_risk.pack(fill="x", padx=12, pady=(0, 6))
        self.lbl_account_risk.bind("<Button-1>", lambda _e: self.open_user_guide_dialog())
        self._attach_tooltip(
            self.lbl_account_risk,
            "🛡 เกณฑ์จำนวนไอดีที่ปลอดภัย vs เสี่ยงโดนแบน (ต่อ 1 IP)",
            [
                "1–5 ไอดี (🟢 ปลอดภัยมาก): ใช้ Preset ปลอดภัย + หน่วง 30 วิ + Anti-AFK",
                "6–10 ไอดี (🟡 ปานกลาง): หน่วง 30–40 วิ + เปิดล้าง RAM + ลดขนาดจอ",
                "11–15 ไอดี (🟠 เสี่ยงขึ้น): ใช้ Preset เข้มงวดสุด (Stealth) + สลับกะ (≤10 จอ) + พักเบรก",
                "16+ ไอดี (🔴 เสี่ยงสูงบน IP เดียว): ห้ามเปิดพร้อมกันหมด ต้องแบ่งกะหรือแยกเครื่อง/แยกเน็ต",
                "คลิกที่แถบนี้เพื่อเปิดคู่มือฉบับเต็ม",
            ],
        )

        list_wrap = tk.Frame(left_card, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        list_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.acc_canvas = tk.Canvas(list_wrap, bg=BG_MAIN, highlightthickness=0, bd=0)
        acc_scroll = ttk.Scrollbar(list_wrap, orient="vertical", command=self.acc_canvas.yview)
        self.acc_list_frame = tk.Frame(self.acc_canvas, bg=BG_MAIN)

        self.acc_list_frame.bind(
            "<Configure>",
            lambda _e: self.acc_canvas.configure(scrollregion=self.acc_canvas.bbox("all")),
        )
        self.acc_canvas_window = self.acc_canvas.create_window(
            (0, 0), window=self.acc_list_frame, anchor="nw"
        )
        self.acc_canvas.bind(
            "<Configure>",
            lambda e: self.acc_canvas.itemconfig(self.acc_canvas_window, width=e.width),
        )
        self.acc_canvas.configure(yscrollcommand=acc_scroll.set)

        self.acc_canvas.pack(side="left", fill="both", expand=True)
        acc_scroll.pack(side="right", fill="y")

        self.acc_canvas.bind("<Enter>", lambda _e: self._bind_mousewheel(self.acc_canvas, True))
        self.acc_canvas.bind("<Leave>", lambda _e: self._bind_mousewheel(self.acc_canvas, False))

        # Right Panel: Scrollable Settings + Fixed Control Footer
        right_card = tk.Frame(middle, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        right_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        # Scrollable form area so nothing clips even on smaller screens
        right_scroll_wrap = tk.Frame(right_card, bg=BG_CARD)
        right_scroll_wrap.pack(fill="both", expand=True)

        self.settings_canvas = tk.Canvas(right_scroll_wrap, bg=BG_CARD, highlightthickness=0, bd=0, height=60)
        settings_sb = ttk.Scrollbar(right_scroll_wrap, orient="vertical", command=self.settings_canvas.yview)
        form = tk.Frame(self.settings_canvas, bg=BG_CARD)

        form.bind(
            "<Configure>",
            lambda _e: self.settings_canvas.configure(scrollregion=self.settings_canvas.bbox("all")),
        )
        self.settings_win = self.settings_canvas.create_window((0, 0), window=form, anchor="nw")
        self.settings_canvas.bind(
            "<Configure>",
            lambda e: self.settings_canvas.itemconfig(self.settings_win, width=e.width),
        )
        self.settings_canvas.configure(yscrollcommand=settings_sb.set)

        self.settings_canvas.pack(side="left", fill="both", expand=True)
        settings_sb.pack(side="right", fill="y")

        self.settings_canvas.bind("<Enter>", lambda _e: self._bind_mousewheel(self.settings_canvas, True))
        self.settings_canvas.bind("<Leave>", lambda _e: self._bind_mousewheel(self.settings_canvas, False))

        # Inside Settings Form
        inner = tk.Frame(form, bg=BG_CARD)
        inner.pack(fill="x", padx=14, pady=(10, 6))

        # 1. Button & Click Mode
        tk.Label(inner, text="1. ปุ่มที่จะกด & วิธีคลิกใน RAM", font=(UI_FONT, 9, "bold"), fg=ACCENT_BLUE_HOVER, bg=BG_CARD).pack(anchor="w")

        self.var_action = tk.StringVar(value="Join Server")
        self._make_radio(
            inner,
            "ตัวหลัก Join Server + ตัวอื่น Follow (แนะนำ — เข้าเซิร์ฟเดียวกันอัตโนมัติ)",
            self.var_action,
            "MainJoinOthersFollow",
        ).pack(anchor="w", pady=(3, 1))

        act_row = tk.Frame(inner, bg=BG_CARD)
        act_row.pack(fill="x", pady=(0, 3))
        self._make_radio(act_row, "Join Server (ทุกไอดี)", self.var_action, "Join Server").pack(side="left", padx=(0, 14))
        self._make_radio(act_row, "Follow (ทุกไอดี)", self.var_action, "Follow").pack(side="left")

        main_acc_row = tk.Frame(inner, bg=BG_CARD)
        main_acc_row.pack(fill="x", pady=(1, 4))
        tk.Label(main_acc_row, text="บัญชีตัวหลัก:", font=(UI_FONT, 9, "bold"), fg="#38BDF8", bg=BG_CARD).pack(side="left", padx=(0, 6))
        self.var_main_account = tk.StringVar(value="")
        self.cmb_main_account = ttk.Combobox(
            main_acc_row,
            textvariable=self.var_main_account,
            state="readonly",
            width=22,
            font=(UI_FONT, 9),
        )
        self.cmb_main_account.pack(side="left", padx=(0, 6))
        self.cmb_main_account.bind("<<ComboboxSelected>>", lambda _e: self._on_place_job_changed())
        tk.Label(
            main_acc_row,
            text="(เข้าเกมก่อน ตัวอื่นกด Follow ตาม)",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side="left")

        # Searchable Game Selector + Place ID + Job ID / Private Server Link
        game_row = tk.Frame(inner, bg=BG_CARD)
        game_row.pack(fill="x", pady=(2, 2))
        tk.Label(
            game_row,
            text="เลือก/ค้นหาเกม:",
            font=(UI_FONT, 8, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(side="left", padx=(0, 6))
        self.var_game_search = tk.StringVar(value="")
        self.cmb_game_search = ttk.Combobox(
            game_row,
            textvariable=self.var_game_search,
            state="normal",
            width=36,
            font=(UI_FONT, 9),
        )
        self.cmb_game_search.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.cmb_game_search.bind("<<ComboboxSelected>>", self._on_game_selected)
        self.cmb_game_search.bind("<KeyRelease>", self._on_game_search_key)
        self.cmb_game_search.bind("<Return>", lambda _e: self._search_games_online_now(open_dropdown=True))

        self.btn_search_game = self._make_btn(
            game_row,
            "🔍 ค้นหา",
            lambda: self._search_games_online_now(open_dropdown=True),
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        )
        self.btn_search_game.pack(side="left", padx=(0, 3))

        self.btn_top_games = self._make_btn(
            game_row,
            "🔥 Top 20",
            lambda: self._refresh_top_games_async(silent=False, open_dropdown=True),
            bg="#4A2B18",
            hover=ACCENT_AMBER,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        )
        self.btn_top_games.pack(side="left", padx=(0, 3))

        self.btn_manage_games = self._make_btn(
            game_row,
            "+ เพิ่มเกม",
            self.open_manage_games_dialog,
            bg=ACCENT_TEAL,
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        )
        self.btn_manage_games.pack(side="left")

        self.lbl_game_hint = tk.Label(
            inner,
            text="💡 พิมพ์ชื่อเกมเพื่อ Search | กด ▼ เลือก 20 เกมฮิต (อัปเดตสด) | กด '+ เพิ่มเกม' เพื่อเพิ่ม List เกมเอง",
            font=(UI_FONT, 7),
            fg=FG_MUTED,
            bg=BG_CARD,
        )
        self.lbl_game_hint.pack(anchor="w", pady=(0, 2))

        vip_grid = tk.Frame(inner, bg=BG_CARD)
        vip_grid.pack(fill="x", pady=(0, 4))
        vip_grid.grid_columnconfigure(3, weight=1)

        tk.Label(vip_grid, text="Place ID:", font=(UI_FONT, 8, "bold"), fg=FG_MUTED, bg=BG_CARD).grid(row=0, column=0, sticky="w", pady=2)
        self.var_ram_place_id = tk.StringVar(value="")
        ent_place = tk.Entry(
            vip_grid,
            textvariable=self.var_ram_place_id,
            width=16,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 8),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_place.grid(row=0, column=1, sticky="w", padx=(4, 8), pady=2, ipady=2)
        ent_place.bind("<FocusOut>", lambda _e: self._on_place_job_changed(resolve_game_name=True))
        ent_place.bind("<Return>", lambda _e: self._on_place_job_changed(resolve_game_name=True))

        tk.Label(vip_grid, text="Job ID / VIP Link:", font=(UI_FONT, 8, "bold"), fg=FG_MUTED, bg=BG_CARD).grid(row=0, column=2, sticky="w", pady=2)
        self.var_ram_job_id = tk.StringVar(value="")
        ent_job = tk.Entry(
            vip_grid,
            textvariable=self.var_ram_job_id,
            bg=BG_INPUT,
            fg="#7DD3FC",
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 8),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_job.grid(row=0, column=3, sticky="ew", padx=(4, 4), pady=2, ipady=2)
        ent_job.bind("<FocusOut>", lambda _e: self._on_place_job_changed())
        ent_job.bind("<Return>", lambda _e: self._on_place_job_changed())

        def _paste_job_id() -> None:
            clip = self._read_clipboard_text().strip()
            if clip:
                self.var_ram_job_id.set(clip)
                self._on_place_job_changed()

        self._make_btn(
            vip_grid,
            "วาง",
            _paste_job_id,
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8),
            padx=6,
            pady=2,
        ).grid(row=0, column=4, padx=(0, 3), pady=2)

        self._make_btn(
            vip_grid,
            "ใส่ลง RAM",
            self._apply_place_job_to_ram_now,
            bg="#1D4E6B",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        ).grid(row=0, column=5, pady=2)

        clk_row = tk.Frame(inner, bg=BG_CARD)
        clk_row.pack(fill="x", pady=(0, 2))
        self.var_click_mode = tk.StringVar(value="real_click")
        self._make_radio(clk_row, "คลิกเมาส์จริง (แนะนำ)", self.var_click_mode, "real_click").pack(side="left", padx=(0, 12))
        self._make_radio(clk_row, "โหมดเบื้องหลัง (ไม่แย่งเมาส์)", self.var_click_mode, "background").pack(side="left")

        self.var_restore_cursor = tk.BooleanVar(value=True)
        self._make_check(inner, "คืนตำแหน่งเมาส์กลับที่เดิมหลังคลิก", self.var_restore_cursor).pack(anchor="w")

        # 2. Close Old Roblox Window before Rejoin
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tk.Label(inner, text="2. ปิดหน้าต่าง Roblox เก่าก่อน Rejoin", font=(UI_FONT, 9, "bold"), fg=ACCENT_BLUE_HOVER, bg=BG_CARD).pack(anchor="w")

        self.var_close_old = tk.BooleanVar(value=True)
        self._make_check(inner, "เปิดใช้การปิดหน้าต่าง Roblox เก่าก่อน Rejoin", self.var_close_old).pack(anchor="w", pady=(3, 2))

        scope_row = tk.Frame(inner, bg=BG_CARD)
        scope_row.pack(fill="x", padx=(18, 0), pady=(0, 2))
        self.var_close_scope = tk.StringVar(value="per_account")
        rb_per = self._make_radio(scope_row, "ปิดเฉพาะจอของไอดีนั้น (เหมาะสำหรับหลายจอ)", self.var_close_scope, "per_account")
        rb_per.pack(anchor="w")
        rb_all = self._make_radio(scope_row, "ปิดทุกจอ Roblox เก่าก่อนเริ่มรอบใหม่", self.var_close_scope, "all_before_round")
        rb_all.pack(anchor="w")
        self._attach_tooltip(
            rb_per,
            "ปิดเฉพาะจอของไอดีนั้น (แนะนำ)",
            [
                "ปิดและเปิดใหม่เฉพาะไอดีที่หลุด ไม่รบกวนไอดีอื่นที่ยังฟาร์มอยู่",
                "ลดโอกาสโดน Human Verification พร้อมกันหลายจอ",
            ],
        )
        self._attach_tooltip(
            rb_all,
            "ปิดทุกจอเก่าก่อนเริ่มรอบใหม่",
            [
                "ทยอยปิดทีละจอแบบสุ่มเวลา 2–5 วิ (ไม่ปิดพร้อมกันทีเดียว)",
                "คงหน้าต่างที่ติด Human Verification เปิดค้างไว้ให้เสมอ",
            ],
        )

        # 3. Timing & Loop Settings
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tk.Label(inner, text="3. หน่วงเวลา & โหมดวนลูปตั้งเวลา", font=(UI_FONT, 9, "bold"), fg=ACCENT_BLUE_HOVER, bg=BG_CARD).pack(anchor="w")

        t_grid = tk.Frame(inner, bg=BG_CARD)
        t_grid.pack(fill="x", pady=(4, 2))

        lbl_delay_acc = tk.Label(t_grid, text="หน่วงระหว่างไอดี (วิ) ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_delay_acc.grid(row=0, column=0, sticky="w", pady=2)
        self.var_delay_accounts = tk.StringVar(value="30.0")
        ent_delay_acc = self._make_entry(t_grid, self.var_delay_accounts, width=6)
        ent_delay_acc.grid(row=0, column=1, sticky="w", padx=(6, 14), pady=2)
        for _w in (lbl_delay_acc, ent_delay_acc):
            self._attach_tooltip(
                _w,
                "⏱ หน่วงเวลาระหว่างเปิดแต่ละไอดี",
                [
                    "ค่าเริ่มต้นแนะนำ: 30 วินาที (ปลอดภัยจาก HTTP 403 และ Human Verification)",
                    "เมื่อเปิดโหมดปลอดภัย ระบบจะสุ่มบวก/ลบเวลาให้อัตโนมัติ (±20–30%)",
                    "ไม่แนะนำตั้งต่ำกว่า 15 วิ หากเปิดหลายไอดีบน IP เดียว",
                ],
            )

        tk.Label(t_grid, text="หน่วงก่อนกดปุ่ม (วิ):", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).grid(row=0, column=2, sticky="w", pady=2)
        self.var_delay_click = tk.StringVar(value="0.3")
        self._make_entry(t_grid, self.var_delay_click, width=6).grid(row=0, column=3, sticky="w", padx=(6, 0), pady=2)

        lbl_pid_to = tk.Label(t_grid, text="รอ PID / เข้าเกมสูงสุด (วิ) ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_pid_to.grid(row=1, column=0, sticky="w", pady=2)
        self.var_pid_wait_timeout = tk.StringVar(value="60")
        ent_pid_to = self._make_entry(t_grid, self.var_pid_wait_timeout, width=6)
        ent_pid_to.grid(row=1, column=1, sticky="w", padx=(6, 14), pady=2)
        for _w in (lbl_pid_to, ent_pid_to):
            self._attach_tooltip(
                _w,
                "⏳ เวลารอโหลดเข้าเกมสูงสุด",
                [
                    "หากหน้าเกมโหลดค้างเกินเวลานี้ (โดยไม่ติด Security) จะปิดและเปิดใหม่ให้",
                    "ถ้าขึ้น Human Verification โปรแกรมจะเปิดหน้าต่างนั้นค้างไว้ตลอด ไม่ปิดอัตโนมัติ",
                    "เครื่องสเปกกลาง/RAM 8GB แนะนำ 60–90 วินาที",
                ],
            )
        tk.Label(t_grid, text="(ถ้าค้างเกินนี้จะปิดเปิดใหม่)", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).grid(row=1, column=2, columnspan=2, sticky="w", pady=2)

        loop_row = tk.Frame(inner, bg=BG_CARD)
        loop_row.pack(fill="x", pady=(4, 2))
        tk.Label(loop_row, text="วนลูปทุกๆ", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        self.var_loop_min = tk.StringVar(value="30")
        self._make_entry(loop_row, self.var_loop_min, width=5).pack(side="left", padx=5)
        tk.Label(loop_row, text="นาที", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        self.var_loop_sec = tk.StringVar(value="0")
        self._make_entry(loop_row, self.var_loop_sec, width=5).pack(side="left", padx=5)
        tk.Label(loop_row, text="วินาที", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")

        self.var_run_immediate = tk.BooleanVar(value=True)
        self._make_check(inner, "รันรอบแรกทันทีเมื่อกดเริ่มวนลูป", self.var_run_immediate).pack(anchor="w", pady=(2, 0))

        # 4. Auto-Reconnect Watchdog Settings
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tk.Label(inner, text="4. โหมดตรวจจับหลุดอัตโนมัติ (Auto-Reconnect)", font=(UI_FONT, 9, "bold"), fg=ACCENT_TEAL_HOVER, bg=BG_CARD).pack(anchor="w")

        w_grid = tk.Frame(inner, bg=BG_CARD)
        w_grid.pack(fill="x", pady=(4, 2))

        lbl_wd_iv = tk.Label(w_grid, text="เช็คทุกๆ (วิ) ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_wd_iv.grid(row=0, column=0, sticky="w", pady=2)
        self.var_wd_interval = tk.StringVar(value="5")
        ent_wd_iv = self._make_entry(w_grid, self.var_wd_interval, width=6)
        ent_wd_iv.grid(row=0, column=1, sticky="w", padx=(6, 14), pady=2)
        for _w in (lbl_wd_iv, ent_wd_iv):
            self._attach_tooltip(
                _w,
                "🛡 ความถี่ในการตรวจสุขภาพจอ (Watchdog)",
                [
                    "แนะนำ 30–60 วิ สำหรับเปิดฟาร์มยาว (ประหยัด CPU มาก)",
                    "ตรวจจับทั้งอาการหลุด Error 267/273/276/278/529 และจอค้าง",
                ],
            )

        lbl_wd_tp = tk.Label(w_grid, text="เช็คหลุด/ย้ายแมพ (วิ) ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_wd_tp.grid(row=0, column=2, sticky="w", pady=2)
        self.var_wd_teleport = tk.StringVar(value="12")
        ent_wd_tp = self._make_entry(w_grid, self.var_wd_teleport, width=6)
        ent_wd_tp.grid(row=0, column=3, sticky="w", padx=(6, 0), pady=2)
        for _w in (lbl_wd_tp, ent_wd_tp):
            self._attach_tooltip(
                _w,
                "🌀 ระยะเวลารอเมื่อเกมย้ายแมพ (Teleport Grace)",
                [
                    "แนะนำ 12–15 วิ เพื่อไม่ให้โปรแกรมเข้าใจผิดว่าหลุดตอนเกมกำลัง Teleport",
                    "หากเกมของคุณไม่มีย้ายแมพ สามารถตั้ง 5–10 วิได้",
                ],
            )
        tk.Label(w_grid, text="(ใส่ 0 = ไม่รอ, หลุดแล้วเปิดใหม่ทันที)", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).grid(row=1, column=0, columnspan=4, sticky="w", pady=(0, 2))

        self.var_wd_hung = tk.BooleanVar(value=True)
        self._make_check(inner, "ตรวจจับเกมค้าง (Not Responding เกิน 20 วิ)", self.var_wd_hung).pack(anchor="w", pady=(2, 0))

        self.var_wd_launch_init = tk.BooleanVar(value=True)
        self._make_check(inner, "เปิดทุกไอดีที่เลือกก่อนเริ่มเฝ้าระวัง (เพื่อผูก PID+Log แม่นยำ)", self.var_wd_launch_init).pack(anchor="w", pady=(1, 4))

        # 5. Low-Resolution & RAM Saver (Multi-Window Optimization)
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tk.Label(inner, text="5. ประหยัด RAM & โหมดเปิดหลายจอ", font=(UI_FONT, 9, "bold"), fg=ACCENT_GREEN_HOVER, bg=BG_CARD).pack(anchor="w")

        self.var_auto_trim_ram = tk.BooleanVar(value=True)
        self._make_check(inner, "ล้าง RAM ส่วนเกินอัตโนมัติ (เมื่อ RAM ≥ 75% กันกระตุก/SSD swap) + ลด Priority Roblox", self.var_auto_trim_ram).pack(anchor="w", pady=(3, 1))

        self.var_auto_resize = tk.BooleanVar(value=True)
        self._make_check(inner, "ย่อขนาดและจัดเรียงหน้าต่าง Roblox อัตโนมัติหลังเปิดเกม", self.var_auto_resize).pack(anchor="w", pady=(1, 1))

        self.var_auto_minimize = tk.BooleanVar(value=False)
        self._make_check(inner, "พับจอ Roblox ลง Taskbar อัตโนมัติหลังเปิดเกม (ลดโหลดการ์ดจอสูงสุด)", self.var_auto_minimize).pack(anchor="w", pady=(1, 1))

        self.var_stealth_hide = tk.BooleanVar(value=False)
        self._make_check(
            inner,
            "🫥 ซ่อนจอ Roblox แบบไม่เห็นบนหน้าจอ/Taskbar/Alt-Tab (ยังรันอยู่ — หน้าต่าง Security จะแสดงให้เอง)",
            self.var_stealth_hide,
            command=self._on_stealth_toggle,
        ).pack(anchor="w", pady=(1, 1))

        self.var_auto_mute = tk.BooleanVar(value=False)
        self._make_check(inner, "ปิดเสียงทุกหน้าต่าง Roblox อัตโนมัติ (ทั้งเพลง + เสียงเอฟเฟกต์)", self.var_auto_mute).pack(anchor="w", pady=(1, 2))

        res_row = tk.Frame(inner, bg=BG_CARD)
        res_row.pack(fill="x", pady=(2, 5))
        tk.Label(res_row, text="ขนาดจอ:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        self.var_res_preset = tk.StringVar(value="480x360")
        self._make_radio(res_row, "240x180", self.var_res_preset, "240x180").pack(side="left", padx=(4, 5))
        self._make_radio(res_row, "320x240", self.var_res_preset, "320x240").pack(side="left", padx=(0, 5))
        self._make_radio(res_row, "480x360", self.var_res_preset, "480x360").pack(side="left", padx=(0, 5))
        self._make_radio(res_row, "640x480", self.var_res_preset, "640x480").pack(side="left", padx=(0, 5))
        self._make_radio(res_row, "800x600", self.var_res_preset, "800x600").pack(side="left", padx=(0, 8))
        tk.Label(res_row, text="แถวละ:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        self.var_per_row = tk.StringVar(value="5")
        self._make_entry(res_row, self.var_per_row, width=4).pack(side="left", padx=(4, 4))
        tk.Label(res_row, text="จอ", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD).pack(side="left")

        opt_btns1 = tk.Frame(inner, bg=BG_CARD)
        opt_btns1.pack(fill="x", pady=(0, 4))
        self._make_btn(
            opt_btns1,
            "โหมด 100 จอ (Lv1 + 5FPS + 240x180 + ปิดเสียง)",
            self.apply_ultra_low_10_mode,
            bg="#1F4A34",
            hover=ACCENT_GREEN,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns1,
            "ล้าง RAM ตอนนี้",
            self.trim_ram_now,
            bg="#263B52",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns1,
            "คำนวณจอสูงสุด",
            self.open_max_windows_calculator,
            bg="#3B2F5C",
            hover="#6C5CE7",
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left")

        opt_btns2 = tk.Frame(inner, bg=BG_CARD)
        opt_btns2.pack(fill="x", pady=(0, 4))
        self._make_btn(
            opt_btns2,
            "ย่อ & เรียงจอ",
            self.tile_windows_now,
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns2,
            "พับจอ Roblox (ลด GPU)",
            self.minimize_windows_now,
            bg=BG_INPUT,
            hover=ACCENT_TEAL,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns2,
            "🫥 ซ่อนจอทันที",
            self.hide_windows_now,
            bg=BG_INPUT,
            hover=ACCENT_TEAL,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns2,
            "👁 แสดงจอกลับ",
            self.show_windows_now,
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns2,
            "คืนค่ากราฟิกเดิม",
            self.restore_graphics_now,
            bg=BG_INPUT,
            hover=BG_HOVER,
            font=(UI_FONT, 8),
            padx=8,
            pady=4,
        ).pack(side="left")

        opt_btns3 = tk.Frame(inner, bg=BG_CARD)
        opt_btns3.pack(fill="x", pady=(0, 4))
        self._make_btn(
            opt_btns3,
            "🔇 ปิดเสียงทุกจอ",
            self.mute_all_now,
            bg="#3D1F28",
            hover=ACCENT_RED_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns3,
            "🔊 เปิดเสียง",
            self.unmute_all_now,
            bg=BG_INPUT,
            hover=ACCENT_GREEN,
            font=(UI_FONT, 8),
            padx=8,
            pady=4,
        ).pack(side="left", padx=(0, 6))
        self._make_btn(
            opt_btns3,
            "Setup Pagefile (16/32/64 GB)",
            self.open_pagefile_dialog,
            bg="#4A3516",
            hover=ACCENT_AMBER,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        ).pack(side="left")

        # 6. Telegram Notifications (Per-Account Actions)
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tg_hdr = tk.Frame(inner, bg=BG_CARD)
        tg_hdr.pack(fill="x")
        lbl_tg_hdr = tk.Label(tg_hdr, text="6. แจ้งเตือน Telegram & กด Verify นอกบ้าน ?", font=(UI_FONT, 9, "bold"), fg="#38BDF8", bg=BG_CARD)
        lbl_tg_hdr.pack(side="left")
        self._attach_tooltip(
            lbl_tg_hdr,
            "📱 แจ้งเตือนมือถือ + กด Verify จากนอกบ้าน",
            [
                "สร้างบอทผ่าน @BotFather → พิมพ์ /newbot → ก๊อปปี้ Bot Token มาวาง",
                "ทักบอทตัวเอง (หรือเพิ่มบอทเป็น Admin ใน Channel) แล้วกดปุ่ม '🔍 ดึง ID'",
                "ใช้คู่กับ Chrome Remote Desktop เพื่อรีโมตจากมือถือมากด Verify ตอนอยู่นอกบ้าน",
            ],
        )
        self._make_btn(
            tg_hdr,
            "📱 โหลด Chrome Remote",
            self._open_chrome_remote_desktop_url,
            bg="#154360",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=1,
        ).pack(side="right")

        self.var_tg_enabled = tk.BooleanVar(value=True)
        self._make_check(inner, "เปิดส่งแจ้งเตือน Telegram", self.var_tg_enabled).pack(anchor="w", pady=(3, 1))

        self.var_tg_mode = tk.StringVar(value="all")
        tg_mode_box = tk.Frame(inner, bg=BG_CARD)
        tg_mode_box.pack(fill="x", padx=(14, 0), pady=(0, 4))
        self._make_radio(tg_mode_box, "1. แจ้งเตือนทุก action", self.var_tg_mode, "all").pack(anchor="w", pady=1)
        self._make_radio(tg_mode_box, "2. แจ้งเตือน Error และ Human Verification", self.var_tg_mode, "error_and_verify").pack(anchor="w", pady=1)
        self._make_radio(tg_mode_box, "3. แจ้งเตือนเฉพาะ Human Verification", self.var_tg_mode, "verify_only").pack(anchor="w", pady=1)
        self.var_tg_silent_normal = tk.BooleanVar(value=True)
        self._make_check(
            tg_mode_box,
            "🔕 ข้อความทั่วไปเงียบ (มีเสียงเฉพาะ Verify / Error)",
            self.var_tg_silent_normal,
            command=self._save_current_config,
        ).pack(anchor="w", pady=(2, 1))
        self.var_pc_alert_sound = tk.BooleanVar(value=True)
        pc_snd_row = tk.Frame(tg_mode_box, bg=BG_CARD)
        pc_snd_row.pack(fill="x", pady=(1, 1))
        self._make_check(
            pc_snd_row,
            "🔊 เสียงเตือนบนคอมเมื่อติด Verification",
            self.var_pc_alert_sound,
            command=self._save_current_config,
        ).pack(side="left")
        self._make_btn(
            pc_snd_row,
            "ลองเสียง",
            lambda: self._play_pc_verify_alert(force=True),
            bg="#263B52",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=6,
            pady=1,
        ).pack(side="left", padx=(6, 0))

        tg_grid = tk.Frame(inner, bg=BG_CARD)
        tg_grid.pack(fill="x", pady=(0, 4))
        tg_grid.grid_columnconfigure(1, weight=1)

        lbl_tg_tok = tk.Label(tg_grid, text="Bot Token ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_tg_tok.grid(row=0, column=0, sticky="w", pady=2)
        self.var_tg_token = tk.StringVar(value="")
        self.ent_tg_token = tk.Entry(
            tg_grid,
            textvariable=self.var_tg_token,
            show="•",
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        self.ent_tg_token.grid(row=0, column=1, sticky="ew", padx=(6, 6), pady=2)
        self.ent_tg_token.bind("<FocusOut>", lambda _e: self._save_current_config())
        self._attach_tooltip(
            lbl_tg_tok,
            "🤖 วิธีสร้าง Bot Token",
            [
                "1. เปิด Telegram ค้นหา @BotFather (ที่มีเครื่องหมายถูกสีฟ้า)",
                "2. พิมพ์ /newbot → ตั้งชื่อบอท → ตั้ง username ลงท้ายด้วย bot",
                "3. ก๊อปปี้รหัส HTTP API Token (เช่น 123456:ABC-DEF...) มาวางช่องนี้",
            ],
        )
        self._tg_token_visible = False
        self.btn_toggle_token = self._make_btn(
            tg_grid, "แสดง", self._toggle_tg_token_visibility, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 8), padx=8, pady=2
        )
        self.btn_toggle_token.grid(row=0, column=2, columnspan=2, sticky="ew", pady=2)

        lbl_tg_cid = tk.Label(tg_grid, text="Chat/Channel ID ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_tg_cid.grid(row=1, column=0, sticky="w", pady=2)
        self.var_tg_chat_id = tk.StringVar(value="")
        self.ent_tg_chat = tk.Entry(
            tg_grid,
            textvariable=self.var_tg_chat_id,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        self.ent_tg_chat.grid(row=1, column=1, sticky="ew", padx=(6, 4), pady=2)
        self.ent_tg_chat.bind("<FocusOut>", lambda _e: self._save_current_config())
        self._attach_tooltip(
            lbl_tg_cid,
            "🆔 วิธีหา Chat ID หรือ Channel ID",
            [
                "แชทส่วนตัว: กด Start บอทตัวเองแล้วส่งข้อความ 1 ครั้ง → กดปุ่ม '🔍 ดึง ID'",
                "Channel: เพิ่มบอทเป็น Admin ใน Channel แล้วโพสต์ 1 ข้อความ → กด '🔍 ดึง ID'",
                "เลข Channel ID จะขึ้นต้นด้วย -100xxxxxxxxxx (ระบบใส่ให้ทันที)",
            ],
        )
        self._make_btn(
            tg_grid, "🔍 ดึง ID", self.discover_telegram_chat_id_now, bg="#174E3E", hover=ACCENT_GREEN, font=(UI_FONT, 8, "bold"), padx=7, pady=2
        ).grid(row=1, column=2, padx=(0, 4), pady=2)
        self._make_btn(
            tg_grid, "ทดสอบส่ง", self.test_telegram_now, bg="#1D4E6B", hover=ACCENT_BLUE, font=(UI_FONT, 8, "bold"), padx=8, pady=2
        ).grid(row=1, column=3, pady=2)

        lbl_tg_mini = tk.Label(tg_grid, text="Mini App (VIP) ?:", font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_CARD)
        lbl_tg_mini.grid(row=2, column=0, sticky="w", pady=2)
        self.var_tg_mini_app = tk.StringVar(value="")
        ent_tg_mini = tk.Entry(
            tg_grid,
            textvariable=self.var_tg_mini_app,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_tg_mini.grid(row=2, column=1, sticky="ew", padx=(6, 4), pady=2)
        ent_tg_mini.bind("<FocusOut>", lambda _e: self._save_current_config())
        self._make_btn(
            tg_grid,
            "📋 คัดลอก URL",
            self._copy_mini_app_url,
            bg="#174E3E",
            hover=ACCENT_GREEN,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        ).grid(row=2, column=2, padx=(0, 4), pady=2)
        self._make_btn(
            tg_grid,
            "❓ วิธีตั้งค่า",
            self._show_mini_app_guide,
            bg="#263B52",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        ).grid(row=2, column=3, pady=2)
        self._attach_tooltip(
            lbl_tg_mini,
            "⚡ กด Verify ใน Telegram ทันที (สำหรับ VIP)",
            [
                "• แชทส่วนตัวกับบอท: ใช้ได้ทันทีอัตโนมัติ (ไม่ต้องกรอกช่องนี้)",
                "• กลุ่ม / Channel: กดปุ่ม '📋 คัดลอก URL' แล้วไปตั้งใน @BotFather (/newapp)",
                "  ตอน @BotFather ให้เลือกบอท (Select Bot) ให้กดเลือกบอทตัวเดียวกับ Token นี้",
                "  แล้วนำชื่อสั้นๆ (Short Name เช่น verify) มาวางในช่องนี้",
            ],
        )

        self.var_live_monitor = tk.BooleanVar(value=False)
        self._make_check(
            inner,
            "📡 ส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard (อัปเดตเมื่อสถานะเปลี่ยน / เช็กทุก 30 นาที)",
            self.var_live_monitor,
            command=self._on_live_monitor_toggle,
        ).pack(anchor="w", pady=(3, 0))

        gem_row = tk.Frame(inner, bg=BG_CARD)
        gem_row.pack(fill="x", pady=(3, 0))
        self.var_gem_ocr_enabled = tk.BooleanVar(value=False)
        self._make_check(
            gem_row,
            "💎 อ่าน Gem OCR ทุก",
            self.var_gem_ocr_enabled,
            command=self._on_gem_ocr_toggle,
        ).pack(side="left")
        self.var_gem_ocr_interval = tk.StringVar(value="30")
        cb_gem_iv = ttk.Combobox(
            gem_row,
            textvariable=self.var_gem_ocr_interval,
            values=["15", "30", "60"],
            width=3,
            state="readonly",
        )
        cb_gem_iv.pack(side="left", padx=(2, 2))
        cb_gem_iv.bind("<<ComboboxSelected>>", lambda _e: self._on_gem_interval_change())
        tk.Label(
            gem_row,
            text="นาที (15=VIP)",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(side="left", padx=(2, 6))
        self.var_gem_ocr_min_size = tk.StringVar(value="480x360")
        self._make_btn(
            gem_row,
            "สแกน Gem",
            self.scan_gems_now,
            bg="#1E4B63",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=2,
        ).pack(side="left")

        rv_row = tk.Frame(inner, bg=BG_CARD)
        rv_row.pack(fill="x", pady=(2, 0))
        self.var_remote_verify_enabled = tk.BooleanVar(value=True)
        self._make_check(
            rv_row,
            "📲 ส่งปุ่ม Remote Verify ไป Telegram (เปิดกดผ่านเว็บมือถือได้ทันที)",
            self.var_remote_verify_enabled,
            command=self._on_remote_verify_toggle,
        ).pack(anchor="w")

        pop_row = tk.Frame(inner, bg=BG_CARD)
        pop_row.pack(fill="x", pady=(1, 0))
        self.var_auto_close_popup = tk.BooleanVar(value=False)
        self._make_check(
            pop_row,
            "❎ ปิด Popup [X] อัตโนมัติก่อนสุ่มคลิก/Macro (Cooldown 3 นาที/จอ — ปิดไว้ลดหน่วง)",
            self.var_auto_close_popup,
            command=self._save_current_config,
        ).pack(anchor="w")

        # 7. Anti-AFK & Macro / Auto-Click
        tk.Frame(inner, bg=BORDER, height=1).pack(fill="x", pady=7)
        tk.Label(
            inner,
            text="7. โหมดปลอดภัย, Anti-AFK & Macro / Auto-Click",
            font=(UI_FONT, 9, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")

        safe_row = tk.Frame(inner, bg=BG_CARD)
        safe_row.pack(fill="x", pady=(3, 2))
        self.var_safe_anti_ban = tk.BooleanVar(value=True)
        chk_safe = self._make_check(
            safe_row,
            "🛡 โหมดปลอดภัยกันแบน (สุ่มเวลา + คูลดาวน์ + เบรกฉุกเฉิน)",
            self.var_safe_anti_ban,
            command=self._save_current_config,
        )
        chk_safe.pack(side="left")
        btn_ab = self._make_btn(
            safe_row,
            "⚙ ตั้งค่ากันแบนขั้นสุด",
            self.open_anti_ban_settings_dialog,
            bg="#1E3A5F",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=2,
        )
        btn_ab.pack(side="right")

        night_row = tk.Frame(inner, bg=BG_CARD)
        night_row.pack(fill="x", pady=(1, 2))
        self.var_night_mode_enabled = tk.BooleanVar(value=False)
        self._make_check(
            night_row,
            "🌙 โหมดตอนนอน (พักไอดีที่ติด Verify + ลด Rejoin)",
            self.var_night_mode_enabled,
            command=self._save_current_config,
        ).pack(side="left")
        self.var_night_start_hour = tk.StringVar(value="23")
        self.var_night_end_hour = tk.StringVar(value="7")
        tk.Label(night_row, text="เวลา", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left", padx=(6, 2))
        ent_ns = self._make_entry(night_row, self.var_night_start_hour, width=3)
        ent_ns.pack(side="left")
        ent_ns.bind("<FocusOut>", lambda _e: self._save_current_config())
        tk.Label(night_row, text=":00–", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        ent_ne = self._make_entry(night_row, self.var_night_end_hour, width=3)
        ent_ne.pack(side="left")
        ent_ne.bind("<FocusOut>", lambda _e: self._save_current_config())
        tk.Label(night_row, text=":00", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left", padx=(0, 6))
        self.var_night_mute_pc_alert = tk.BooleanVar(value=True)
        self._make_check(
            night_row,
            "🔕 ปิดเสียงคอม",
            self.var_night_mute_pc_alert,
            command=self._save_current_config,
        ).pack(side="left")
        self._make_btn(
            night_row,
            "👑 กลุ่มพักรายไอดี",
            self.open_vip_shift_groups_dialog,
            bg="#4B3813",
            hover="#D97706",
            font=(UI_FONT, 8, "bold"),
            padx=7,
            pady=1,
        ).pack(side="left", padx=(6, 0))
        for _w in (chk_safe, btn_ab):
            self._attach_tooltip(
                _w,
                "🛡 โหมดปลอดภัยกันแบน (ค่าเริ่มต้น: Preset ปลอดภัย)",
                [
                    "Preset ปลอดภัย: สุ่มเวลา ±20%, คูลดาวน์ 45 วิ, Panic Brake กันแบนยกเครื่อง",
                    "Preset เข้มงวดสุด (Stealth): แบ่งกะ + พักเบรก + สลับปิด–เปิดทีละตัวไม่ทำพร้อมกัน",
                    "คลิก '⚙ ตั้งค่ากันแบนขั้นสุด' เพื่อปรับ Preset และตารางพักเบรก",
                ],
            )

        afk_row = tk.Frame(inner, bg=BG_CARD)
        afk_row.pack(fill="x", pady=(3, 2))
        self.var_anti_afk_enabled = tk.BooleanVar(value=False)
        chk_afk = self._make_check(
            afk_row,
            "เปิดใช้ Anti-AFK (กันหลุด 20 นาที)",
            self.var_anti_afk_enabled,
            command=self._save_current_config,
        )
        chk_afk.pack(side="left")
        self._attach_tooltip(
            chk_afk,
            "🏃 Anti-AFK (แนะนำเปิดเมื่อปล่อยยาว)",
            [
                "กัน Roblox เตะด้วย Error 278 (idle for 20 minutes)",
                "แนะนำตั้งทุก 600–900 วิ (10–15 นาที) ยิ่งไม่หลุด ยิ่งไม่โดน Human Verification",
            ],
        )
        tk.Label(afk_row, text="ทำทุก (วิ):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left", padx=(10, 4))
        self.var_anti_afk_sec = tk.StringVar(value="600")
        ent_afk_sec = tk.Entry(
            afk_row,
            textvariable=self.var_anti_afk_sec,
            width=6,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            justify="center",
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_afk_sec.pack(side="left")
        ent_afk_sec.bind("<FocusOut>", lambda _e: self._save_current_config())

        macro_row = tk.Frame(inner, bg=BG_CARD)
        macro_row.pack(fill="x", pady=(2, 4))
        self.var_macro_enabled = tk.BooleanVar(value=False)
        self._make_check(
            macro_row,
            "เปิดใช้ Macro / Auto-Click",
            self.var_macro_enabled,
            command=self._save_current_config,
        ).pack(side="left")
        tk.Label(macro_row, text="ทำทุก (วิ):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left", padx=(10, 4))
        self.var_macro_sec = tk.StringVar(value="30")
        ent_macro_sec = tk.Entry(
            macro_row,
            textvariable=self.var_macro_sec,
            width=6,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            justify="center",
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_macro_sec.pack(side="left")
        ent_macro_sec.bind("<FocusOut>", lambda _e: self._save_current_config())

        rclick_row = tk.Frame(inner, bg=BG_CARD)
        rclick_row.pack(fill="x", pady=(2, 4))
        self.var_rand_click_enabled = tk.BooleanVar(value=False)
        self._make_check(
            rclick_row,
            "🖱 สุ่มคลิกจุดว่างปลอดภัยสลับทีละไอดี (หลบปุ่ม/HUD อัตโนมัติ)",
            self.var_rand_click_enabled,
            command=self._on_rand_click_toggle,
        ).pack(side="left")
        tk.Label(rclick_row, text="เฉลี่ยทุก (วิ):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left", padx=(8, 4))
        self.var_rand_click_sec = tk.StringVar(value="120")
        ent_rclick_sec = tk.Entry(
            rclick_row,
            textvariable=self.var_rand_click_sec,
            width=6,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            justify="center",
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_rclick_sec.pack(side="left")
        ent_rclick_sec.bind("<FocusOut>", lambda _e: self._save_current_config())

        macro_btns = tk.Frame(inner, bg=BG_CARD)
        macro_btns.pack(fill="x", pady=(0, 4))
        self.btn_macro_setup = self._make_btn(
            macro_btns,
            "🎯 ตั้งค่าจุด Macro (0 จุด)",
            self.open_macro_dialog,
            bg="#1E3A5F",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=8,
            pady=4,
        )
        self.btn_macro_setup.pack(side="left", padx=(0, 5))
        self._make_btn(
            macro_btns,
            "▶ Anti-AFK",
            self.test_anti_afk_now,
            bg=BG_INPUT,
            hover=ACCENT_TEAL,
            font=(UI_FONT, 8),
            padx=7,
            pady=4,
        ).pack(side="left", padx=(0, 5))
        self._make_btn(
            macro_btns,
            "▶ Macro",
            self.test_macro_now,
            bg=BG_INPUT,
            hover=ACCENT_GREEN,
            font=(UI_FONT, 8),
            padx=7,
            pady=4,
        ).pack(side="left", padx=(0, 5))
        self._make_btn(
            macro_btns,
            "🖱 ทดสอบสุ่มคลิก",
            self.test_random_click_now,
            bg=BG_INPUT,
            hover=ACCENT_AMBER,
            font=(UI_FONT, 8),
            padx=7,
            pady=4,
        ).pack(side="left")

        # Fixed Control Footer in Right Card
        footer = tk.Frame(right_card, bg=BG_CARD)
        footer.pack(fill="x", padx=14, pady=(4, 12))

        status_box = tk.Frame(footer, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        status_box.pack(fill="x", pady=(0, 8))

        self.lbl_run_state = tk.Label(
            status_box,
            text="สถานะ: พร้อมใช้งาน",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_MAIN,
            anchor="w",
        )
        self.lbl_run_state.pack(fill="x", padx=10, pady=(6, 1))

        self.lbl_countdown = tk.Label(
            status_box,
            text="เลือกโหมดด้านล่างเพื่อเริ่มทำงาน (กด Esc เพื่อหยุด)",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_MAIN,
            anchor="w",
        )
        self.lbl_countdown.pack(fill="x", padx=10, pady=(0, 6))

        ctrl_row = tk.Frame(footer, bg=BG_CARD)
        ctrl_row.pack(fill="x")
        ctrl_row.grid_columnconfigure(0, weight=1)
        ctrl_row.grid_columnconfigure(1, weight=1)

        self.btn_run_once = self._make_btn(
            ctrl_row,
            "▶  รัน 1 รอบทันที",
            lambda: self.start_work(mode="once"),
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 9, "bold"),
            pady=7,
        )
        self.btn_run_once.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_start_loop = self._make_btn(
            ctrl_row,
            "🔁  วนลูปตั้งเวลา",
            lambda: self.start_work(mode="loop"),
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            font=(UI_FONT, 9, "bold"),
            pady=7,
        )
        self.btn_start_loop.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.btn_watchdog = self._make_btn(
            ctrl_row,
            "🛡  เฝ้าระวังหลุดอัตโนมัติ (Auto-Reconnect)",
            lambda: self.start_work(mode="watchdog"),
            bg=ACCENT_TEAL,
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 10, "bold"),
            pady=8,
        )
        self.btn_watchdog.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(7, 0))

        self.btn_resume_verify = self._make_btn(
            ctrl_row,
            "▶  ทำต่อเลย (ข้ามรอ Security)",
            self.resume_after_verification,
            bg="#5A4212",
            hover=ACCENT_AMBER,
            font=(UI_FONT, 9, "bold"),
            pady=6,
        )
        self.btn_resume_verify.grid(row=2, column=0, sticky="ew", padx=(0, 4), pady=(7, 0))
        self.btn_resume_verify.configure(state="disabled")

        self.btn_stop = self._make_btn(
            ctrl_row,
            "⏹  หยุดการทำงาน (Esc)",
            self.stop_work,
            bg=ACCENT_RED,
            hover=ACCENT_RED_HOVER,
            font=(UI_FONT, 9, "bold"),
            pady=6,
        )
        self.btn_stop.grid(row=2, column=1, sticky="ew", padx=(4, 0), pady=(7, 0))
        self.btn_stop.configure(state="disabled")

        # ── Bottom Panel: Activity Log ──────────────────────────────────────────
        log_card = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        log_card.pack(before=self._middle_frame, side="bottom", fill="x", padx=12, pady=(4, 10))

        log_head = tk.Frame(log_card, bg=BG_CARD)
        log_head.pack(fill="x", padx=12, pady=(6, 4))

        tk.Label(
            log_head,
            text="บันทึกการทำงาน (Log)",
            font=(UI_FONT, 10, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(side="left")

        self._make_btn(
            log_head, "ล้าง Log", self.clear_log, bg=BG_INPUT, hover=BG_HOVER, padx=10, pady=2
        ).pack(side="right")

        log_wrap = tk.Frame(log_card, bg=BG_MAIN)
        log_wrap.pack(fill="x", padx=12, pady=(0, 8))

        self.txt_log = tk.Text(
            log_wrap,
            height=5,
            bg=BG_MAIN,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            font=(LOG_FONT, 9),
            relief="flat",
            state="disabled",
            wrap="word",
            padx=8,
            pady=6,
        )
        log_scroll = ttk.Scrollbar(log_wrap, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=log_scroll.set)

        self.txt_log.tag_configure("info", foreground="#CFD8E3")
        self.txt_log.tag_configure("success", foreground="#2ECC71")
        self.txt_log.tag_configure("warn", foreground="#F39C12")
        self.txt_log.tag_configure("error", foreground="#FF6B6B")

        self.txt_log.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

    # ── Widget Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _attach_tooltip(widget: tk.Widget, title: str, bullets: List[str]) -> _HoverTooltip:
        return _HoverTooltip(widget, title, bullets)

    def _open_chrome_remote_desktop_url(self) -> None:
        url = "https://remotedesktop.google.com/access"
        try:
            webbrowser.open(url)
            self.log(f"📱 เปิดหน้าติดตั้ง Chrome Remote Desktop แล้ว ({url})", "info")
        except Exception as exc:
            self.log(f"เปิดลิงก์ Chrome Remote Desktop ไม่สำเร็จ: {exc}", "error")

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        command,
        bg: str = BG_INPUT,
        hover: str = BG_HOVER,
        fg: str = FG_TEXT,
        font=(UI_FONT, 9, "bold"),
        padx: int = 12,
        pady: int = 5,
        width: Optional[int] = None,
    ) -> tk.Button:
        kwargs = dict(
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            disabledforeground="#7F8A9A",
            font=font,
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=padx,
            pady=pady,
        )
        if width is not None:
            kwargs["width"] = width
        btn = tk.Button(parent, **kwargs)
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover) if str(btn["state"]) != "disabled" else None)
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
        return btn

    def _make_radio(self, parent: tk.Widget, text: str, var: tk.StringVar, value: str) -> tk.Radiobutton:
        return tk.Radiobutton(
            parent,
            text=text,
            variable=var,
            value=value,
            command=self._save_current_config,
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            selectcolor=BG_MAIN,
            font=(UI_FONT, 9),
            highlightthickness=0,
            cursor="hand2",
        )

    def _make_check(
        self,
        parent: tk.Widget,
        text: str,
        var: tk.BooleanVar,
        command: Optional[Callable[[], None]] = None,
    ) -> tk.Checkbutton:
        return tk.Checkbutton(
            parent,
            text=text,
            variable=var,
            command=command or self._save_current_config,
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            selectcolor=BG_MAIN,
            font=(UI_FONT, 9),
            highlightthickness=0,
            cursor="hand2",
        )

    def _make_entry(self, parent: tk.Widget, var: tk.StringVar, width: int = 8) -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=var,
            width=width,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            justify="center",
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )

    def _bind_mousewheel(self, canvas: tk.Canvas, bind: bool) -> None:
        if bind:
            canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        else:
            canvas.unbind_all("<MouseWheel>")

    # ── Config Sync ─────────────────────────────────────────────────────────────

    def _apply_config_to_ui(self) -> None:
        self.var_ram_folder.set(self.config.ram_folder)
        self.var_ram_hidden.set(self.config.ram_hidden_mode)
        self.var_license_key.set(self.config.license_key)
        self.var_auto_launch_ram.set(self.config.auto_launch_ram)
        self.var_action.set(self.config.action)
        self.var_main_account.set(self.config.main_account_username)
        self.var_ram_place_id.set(self.config.ram_place_id)
        self._refresh_game_dropdown()
        if self.config.ram_place_id and self.config.selected_game_name:
            saved_lbl = format_game_choice(
                self.config.selected_game_name,
                self.config.ram_place_id,
                is_custom=any(g.get("place_id") == self.config.ram_place_id for g in self.config.saved_games),
            )
            self._game_dropdown_map[saved_lbl] = (self.config.selected_game_name, self.config.ram_place_id)
            self.var_game_search.set(saved_lbl)
        else:
            self._sync_game_display_from_place_id(self.config.ram_place_id, resolve_remote=bool(self.config.ram_place_id))
        self.var_ram_job_id.set(self.config.ram_job_id)
        self.var_click_mode.set(self.config.click_mode)
        self.var_delay_accounts.set(str(self.config.delay_between_accounts))
        self.var_delay_click.set(str(self.config.select_to_click_delay))
        self.var_pid_wait_timeout.set(str(int(self.config.pid_wait_timeout)))
        self.var_loop_min.set(str(self.config.loop_minutes))
        self.var_loop_sec.set(str(self.config.loop_seconds))
        self.var_run_immediate.set(self.config.run_immediately_on_loop)
        self.var_restore_cursor.set(self.config.restore_cursor)
        self.var_close_old.set(self.config.close_old_before_rejoin)
        self.var_close_scope.set(self.config.close_old_scope)
        self.var_wd_interval.set(str(int(self.config.watchdog_check_interval)))
        self.var_wd_teleport.set(str(int(self.config.watchdog_teleport_grace)))
        self.var_wd_hung.set(self.config.watchdog_detect_hung)
        self.var_wd_launch_init.set(self.config.watchdog_launch_initial)
        self.var_auto_trim_ram.set(self.config.auto_trim_ram)
        self.var_auto_resize.set(self.config.auto_resize_windows)
        self.var_auto_minimize.set(self.config.auto_minimize_windows)
        self.var_stealth_hide.set(self.config.stealth_hide_windows)
        self.var_auto_mute.set(self.config.auto_mute_audio)
        preset = f"{self.config.window_width}x{self.config.window_height}"
        if preset not in ("240x180", "320x240", "480x360", "640x480", "800x600"):
            preset = "480x360"
        self.var_res_preset.set(preset)
        self.var_per_row.set(str(self.config.windows_per_row))
        self.var_tg_enabled.set(self.config.telegram_enabled)
        self.var_tg_mode.set(self.config.telegram_notify_mode)
        self.var_tg_token.set(self.config.telegram_bot_token)
        self.var_tg_chat_id.set(self.config.telegram_chat_id)
        self.var_tg_silent_normal.set(self.config.telegram_silent_normal)
        self.var_tg_mini_app.set(self.config.telegram_mini_app_name)
        self.var_pc_alert_sound.set(self.config.pc_alert_sound_enabled)
        self.var_safe_anti_ban.set(self.config.safe_anti_ban_mode)
        self.var_night_mode_enabled.set(self.config.night_mode_enabled)
        self.var_night_start_hour.set(str(int(self.config.night_mode_start_hour)))
        self.var_night_end_hour.set(str(int(self.config.night_mode_end_hour)))
        self.var_night_mute_pc_alert.set(self.config.night_mode_mute_pc_alert)
        self.var_anti_afk_enabled.set(self.config.anti_afk_enabled)
        self.var_anti_afk_sec.set(str(int(self.config.anti_afk_interval_sec)))
        self.var_macro_enabled.set(self.config.macro_enabled)
        self.var_macro_sec.set(str(int(self.config.macro_interval_sec)))
        self.var_rand_click_enabled.set(self.config.random_screen_click_enabled)
        self.var_rand_click_sec.set(str(int(self.config.random_screen_click_interval_sec)))
        self.var_live_monitor.set(self.config.live_monitor_enabled)
        self.var_gem_ocr_enabled.set(self.config.gem_ocr_enabled)
        self.var_gem_ocr_interval.set(
            str(int(self.config.gem_ocr_interval_min))
            if int(self.config.gem_ocr_interval_min or 30) in (15, 30, 60)
            else "30"
        )
        self.var_gem_ocr_min_size.set(
            self.config.gem_ocr_min_size if self.config.gem_ocr_min_size in ("320x240", "480x360") else "480x360"
        )
        self.var_auto_close_popup.set(self.config.auto_close_popup_enabled)
        self.var_remote_verify_enabled.set(self.config.remote_verify_enabled)
        self._refresh_macro_btn_label()
        self.telegram.configure(
            self.config.telegram_enabled,
            self.config.telegram_bot_token,
            self.config.telegram_chat_id,
            self.config.telegram_notify_mode,
            silent_normal=self.config.telegram_silent_normal,
            mini_app_name=self.config.telegram_mini_app_name,
        )

    def _read_settings_from_ui(self) -> AppConfig:
        try:
            delay_acc = max(0.0, float(self.var_delay_accounts.get().strip()))
        except ValueError:
            raise ValueError("กรุณากรอก 'หน่วงระหว่างไอดี' เป็นตัวเลข (เช่น 8)")

        try:
            delay_click = max(0.0, float(self.var_delay_click.get().strip()))
        except ValueError:
            raise ValueError("กรุณากรอก 'หน่วงก่อนกดปุ่ม' เป็นตัวเลข (เช่น 0.3)")

        try:
            pid_wait_timeout = max(10.0, float(self.var_pid_wait_timeout.get().strip() or "60"))
        except ValueError:
            raise ValueError("กรุณากรอก 'รอ PID / เข้าเกมสูงสุด (วิ)' เป็นตัวเลขตั้งแต่ 10 ขึ้นไป (เช่น 60)")

        try:
            loop_min = max(0, int(self.var_loop_min.get().strip() or "0"))
            loop_sec = max(0, min(59, int(self.var_loop_sec.get().strip() or "0")))
        except ValueError:
            raise ValueError("กรุณากรอกเวลาวนลูป (นาที/วินาที) เป็นจำนวนเต็ม")

        try:
            wd_interval = max(2.0, float(self.var_wd_interval.get().strip() or "5"))
            wd_teleport = max(0.0, float(self.var_wd_teleport.get().strip() or "0"))
        except ValueError:
            raise ValueError("กรุณากรอกค่าตั้งเวลาตรวจจับหลุด (วินาที) เป็นตัวเลข")

        try:
            res_w, res_h = (int(v) for v in self.var_res_preset.get().split("x", 1))
        except Exception:
            res_w, res_h = 480, 360

        try:
            per_row = max(1, min(20, int(self.var_per_row.get().strip() or "5")))
        except ValueError:
            per_row = 5

        try:
            afk_sec = max(15, min(1140, int(self.var_anti_afk_sec.get().strip() or "600")))
        except ValueError:
            afk_sec = 600
        try:
            macro_sec = max(2, min(3600, int(self.var_macro_sec.get().strip() or "30")))
        except ValueError:
            macro_sec = 30
        try:
            rand_click_sec = max(15, min(3600, int(self.var_rand_click_sec.get().strip() or "120")))
        except ValueError:
            rand_click_sec = 120

        if self.accounts:
            selected = [
                acc.username
                for acc in self.accounts
                if self.account_vars.get(acc.username) and self.account_vars[acc.username].get()
            ]
        else:
            # Preserve saved selection when RAM is not yet connected so saving/closing never wipes it
            selected = list(self.config.selected_usernames)
        raw_mini = self.var_tg_mini_app.get().strip()
        clean_mini = TelegramNotifier._clean_mini_app_name(raw_mini)
        if clean_mini != raw_mini:
            self.var_tg_mini_app.set(clean_mini)
        return AppConfig(
            ram_folder=self.var_ram_folder.get().strip(),
            auto_launch_ram=self.var_auto_launch_ram.get(),
            ram_github_repo=self.config.ram_github_repo or DEFAULT_RAM_GITHUB_REPO,
            ram_hidden_mode=self.var_ram_hidden.get(),
            ram_use_webserver=self.config.ram_use_webserver,
            selected_usernames=selected,
            action=self.var_action.get(),
            main_account_username=self.var_main_account.get().strip(),
            ram_place_id=sanitize_place_id(self.var_ram_place_id.get()),
            ram_job_id=self.var_ram_job_id.get().strip(),
            click_mode=self.var_click_mode.get(),
            delay_between_accounts=delay_acc,
            select_to_click_delay=delay_click,
            pid_wait_timeout=pid_wait_timeout,
            loop_minutes=loop_min,
            loop_seconds=loop_sec,
            run_immediately_on_loop=self.var_run_immediate.get(),
            restore_cursor=self.var_restore_cursor.get(),
            close_old_before_rejoin=self.var_close_old.get(),
            close_old_scope=self.var_close_scope.get(),
            watchdog_check_interval=wd_interval,
            watchdog_teleport_grace=wd_teleport,
            watchdog_detect_hung=self.var_wd_hung.get(),
            watchdog_launch_initial=self.var_wd_launch_init.get(),
            auto_resize_windows=self.var_auto_resize.get(),
            window_width=res_w,
            window_height=res_h,
            windows_per_row=per_row,
            auto_trim_ram=self.var_auto_trim_ram.get(),
            ram_trim_min_pct=self.config.ram_trim_min_pct,
            auto_minimize_windows=self.var_auto_minimize.get(),
            stealth_hide_windows=self.var_stealth_hide.get(),
            auto_mute_audio=self.var_auto_mute.get(),
            telegram_enabled=self.var_tg_enabled.get(),
            telegram_notify_mode=self.var_tg_mode.get(),
            telegram_bot_token=self.var_tg_token.get().strip(),
            telegram_chat_id=self.var_tg_chat_id.get().strip(),
            telegram_silent_normal=self.var_tg_silent_normal.get(),
            telegram_mini_app_name=clean_mini,
            pc_alert_sound_enabled=self.var_pc_alert_sound.get(),
            safe_anti_ban_mode=self.var_safe_anti_ban.get(),
            night_mode_enabled=self.var_night_mode_enabled.get(),
            night_mode_start_hour=max(0, min(23, int((self.var_night_start_hour.get() or "23").strip())))
            if (self.var_night_start_hour.get() or "").strip().isdigit()
            else 23,
            night_mode_end_hour=max(0, min(23, int((self.var_night_end_hour.get() or "7").strip())))
            if (self.var_night_end_hour.get() or "").strip().isdigit()
            else 7,
            night_mode_mute_pc_alert=self.var_night_mute_pc_alert.get(),
            anti_ban_preset=self.config.anti_ban_preset,
            anti_ban_jitter_pct=self.config.anti_ban_jitter_pct,
            anti_ban_rejoin_cooldown_sec=self.config.anti_ban_rejoin_cooldown_sec,
            anti_ban_burst_max=self.config.anti_ban_burst_max,
            anti_ban_burst_pause_min=self.config.anti_ban_burst_pause_min,
            panic_brake_enabled=self.config.panic_brake_enabled,
            panic_ban_threshold=self.config.panic_ban_threshold,
            panic_error529_threshold=self.config.panic_error529_threshold,
            randomize_launch_order=self.config.randomize_launch_order,
            human_break_enabled=self.config.human_break_enabled,
            human_break_work_hours=self.config.human_break_work_hours,
            human_break_rest_minutes=self.config.human_break_rest_minutes,
            shift_rotation_enabled=self.config.shift_rotation_enabled,
            shift_max_concurrent=self.config.shift_max_concurrent,
            shift_duration_hours=self.config.shift_duration_hours,
            staggered_interleaved_rotation=self.config.staggered_interleaved_rotation,
            anti_afk_enabled=self.var_anti_afk_enabled.get(),
            anti_afk_interval_sec=afk_sec,
            macro_enabled=self.var_macro_enabled.get(),
            macro_interval_sec=macro_sec,
            macro_click_mode=self.config.macro_click_mode,
            macro_curved_mouse=self.config.macro_curved_mouse,
            macro_points=list(self.config.macro_points),
            random_screen_click_enabled=self.var_rand_click_enabled.get(),
            random_screen_click_interval_sec=rand_click_sec,
            banned_usernames=dict(self.config.banned_usernames),
            license_key=self.var_license_key.get().strip().upper() or self.config.license_key,
            license_api_url=self.config.license_api_url,
            live_monitor_enabled=self.var_live_monitor.get(),
            gem_ocr_enabled=self.var_gem_ocr_enabled.get(),
            gem_ocr_interval_min=(
                int(self.var_gem_ocr_interval.get())
                if self.var_gem_ocr_interval.get() in ("15", "30", "60")
                else 30
            ),
            gem_ocr_min_size=(
                self.var_gem_ocr_min_size.get()
                if self.var_gem_ocr_min_size.get() in ("320x240", "480x360")
                else "480x360"
            ),
            auto_close_popup_enabled=self.var_auto_close_popup.get(),
            remote_verify_enabled=self.var_remote_verify_enabled.get(),
            vip_shift_groups=dict(self.config.vip_shift_groups),
            username_userids=dict(self.config.username_userids),
            saved_games=list(self.config.saved_games),
            top_games_cache=list(self.config.top_games_cache),
            selected_game_name=self.config.selected_game_name,
        )

    def _save_current_config(self) -> None:
        try:
            self.config = self._read_settings_from_ui()
            self.telegram.configure(
                self.config.telegram_enabled,
                self.config.telegram_bot_token,
                self.config.telegram_chat_id,
                self.config.telegram_notify_mode,
                silent_normal=self.config.telegram_silent_normal,
                mini_app_name=self.config.telegram_mini_app_name,
            )
            save_config(self.config)
        except ValueError:
            pass

    @staticmethod
    def _sanitize_place_id(raw: str) -> str:
        extracted = extract_place_id_from_text(raw)
        return sanitize_place_id(extracted)

    def _remember_saved_game(self, name: str, place_id: str, set_selected: bool = True) -> None:
        clean_pid = self._sanitize_place_id(place_id)
        clean_name = " ".join((name or "").split()).strip()
        if not clean_pid or not clean_name:
            return
        rest = [g for g in self.config.saved_games if g.get("place_id") != clean_pid]
        self.config.saved_games = [{"name": clean_name, "place_id": clean_pid}, *rest][:50]
        if set_selected:
            self.config.ram_place_id = clean_pid
            self.config.selected_game_name = clean_name
        save_config(self.config)

    def _all_known_games(self) -> List[Dict[str, object]]:
        merged: List[Dict[str, object]] = []
        seen = set()
        for source_type, source in (
            ("online", self._game_online_results),
            ("custom", self.config.saved_games),
            ("top", self.config.top_games_cache),
            ("preset", POPULAR_ROBLOX_GAMES),
        ):
            for idx_item, item in enumerate(source, start=1):
                pid = str(item.get("place_id") or "").strip()
                name = str(item.get("name") or "").strip()
                if not pid or not name or pid in seen:
                    continue
                seen.add(pid)
                merged.append(
                    {
                        "name": name,
                        "place_id": pid,
                        "player_count": int(item.get("player_count") or 0),
                        "rank": int(item.get("rank") or idx_item) if source_type == "top" else 0,
                        "is_custom": source_type == "custom",
                    }
                )
        return merged

    def _refresh_game_dropdown(self, filter_query: str = "") -> List[str]:
        q = (filter_query or "").strip().lower()
        catalog = self._all_known_games()
        values: List[str] = []
        mapping: Dict[str, tuple[str, str]] = {}
        for item in catalog:
            name = str(item["name"])
            pid = str(item["place_id"])
            pcount = int(item.get("player_count") or 0)
            rank = int(item.get("rank") or 0)
            is_custom = bool(item.get("is_custom"))
            label = format_game_choice(
                name, pid, player_count=pcount if pcount > 0 else None, rank=rank if rank > 0 else None, is_custom=is_custom
            )
            if not q or q in name.lower() or q in pid or q in label.lower():
                values.append(label)
                mapping[label] = (name, pid)

        self._game_dropdown_map.update(mapping)
        self.cmb_game_search["values"] = values
        return values

    def _refresh_top_games_async(self, silent: bool = False, open_dropdown: bool = False) -> None:
        if not silent:
            self.lbl_game_hint.configure(
                text="🔥 กำลังโหลด 20 อันดับเกมที่มีคนเล่นมากที่สุดจาก Roblox...",
                fg=ACCENT_AMBER,
            )

        def _worker() -> None:
            try:
                top_list = fetch_top_playing_games(limit=20)
                err_msg = ""
            except Exception as exc:
                top_list = []
                err_msg = str(exc)

            def _apply() -> None:
                if err_msg or not top_list:
                    if not silent:
                        self.lbl_game_hint.configure(
                            text=f"โหลด Top 20 ไม่สำเร็จ ({err_msg[:50]})",
                            fg=ACCENT_AMBER,
                        )
                    return
                self.config.top_games_cache = top_list
                save_config(self.config)
                cur_q = self.var_game_search.get().strip()
                if cur_q in self._game_dropdown_map or not cur_q:
                    vals = self._refresh_game_dropdown("")
                else:
                    vals = self._refresh_game_dropdown(cur_q)
                if not silent:
                    self.lbl_game_hint.configure(
                        text=f"🔥 อัปเดต 20 อันดับเกมคนเล่นมากที่สุดแล้ว (รวมทั้งหมด {len(vals)} เกมใน Dropdown)",
                        fg=ACCENT_GREEN_HOVER,
                    )
                    if open_dropdown:
                        try:
                            self.cmb_game_search.focus_set()
                            self.cmb_game_search.event_generate("<Down>")
                        except Exception:
                            pass

            self.root.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _create_scrollable_dialog_body(self, dlg: tk.Toplevel) -> tk.Frame:
        """Create a Canvas + vertical Scrollbar + MouseWheel scrollable body frame for popups."""
        outer_wrap = tk.Frame(dlg, bg=BG_CARD)
        outer_wrap.pack(fill="both", expand=True)

        cv = tk.Canvas(outer_wrap, bg=BG_CARD, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(outer_wrap, orient="vertical", command=cv.yview)
        body = tk.Frame(cv, bg=BG_CARD)
        body.bind("<Configure>", lambda _e: cv.configure(scrollregion=cv.bbox("all")))
        win_id = cv.create_window((0, 0), window=body, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfig(win_id, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True, padx=(16, 4), pady=12)
        sb.pack(side="right", fill="y", pady=12)

        def _on_wheel(ev: tk.Event) -> None:
            if cv.winfo_exists():
                cv.yview_scroll(int(-1 * (ev.delta / 120)), "units")

        dlg.bind("<MouseWheel>", _on_wheel)
        return body

    def _fit_popup_to_screen(
        self,
        dlg: tk.Toplevel,
        content_widget: tk.Widget,
        min_w: int = 440,
        min_h: int = 260,
        pref_w: int = 0,
        pref_h: int = 0,
        pad_w: int = 48,
        pad_h: int = 36,
    ) -> None:
        """Auto-fit a popup to its rendered content, clamped to the current screen size & DPI."""
        dlg.update_idletasks()
        sw = max(640, dlg.winfo_screenwidth())
        sh = max(480, dlg.winfo_screenheight())
        req_w = max(min_w, pref_w, content_widget.winfo_reqwidth() + pad_w)
        req_h = max(min_h, pref_h, content_widget.winfo_reqheight() + pad_h)
        w = min(req_w, sw - 40)
        h = min(req_h, sh - 70)
        rx = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        ry = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 2)
        x = max(16, min(rx, sw - w - 16))
        y = max(16, min(ry, sh - h - 40))
        dlg.geometry(f"{w}x{h}+{x}+{y}")
        dlg.minsize(min(min_w, sw - 40), min(min_h, sh - 70))

    def open_manage_games_dialog(self) -> None:
        """Let user add custom Roblox games (Name + Place ID / URL) and manage their saved list."""
        dlg = tk.Toplevel(self.root)
        dlg.title("เพิ่ม & จัดการรายชื่อเกม Roblox ของคุณ")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = tk.Frame(dlg, bg=BG_CARD)
        body.pack(fill="both", expand=True, padx=18, pady=14)

        tk.Label(
            body,
            text="🎮 เพิ่มรายชื่อเกม Roblox & Place ID เอง",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text="เพิ่มเกมโปรดหรือเกมเปิดใหม่ที่ต้องการได้เอง พร้อมปุ่มดึงชื่อเกมอัตโนมัติจาก Place ID หรือลิงก์ Roblox",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 10))

        add_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        add_box.pack(fill="x", pady=(0, 10))
        add_grid = tk.Frame(add_box, bg=BG_MAIN)
        add_grid.pack(fill="x", padx=12, pady=10)
        add_grid.grid_columnconfigure(1, weight=1)

        tk.Label(add_grid, text="Place ID / ลิงก์เกม:", font=(UI_FONT, 8, "bold"), fg=FG_TEXT, bg=BG_MAIN).grid(
            row=0, column=0, sticky="w", pady=3
        )
        var_new_pid = tk.StringVar(value=self.var_ram_place_id.get().strip())
        ent_new_pid = tk.Entry(
            add_grid, textvariable=var_new_pid, bg=BG_INPUT, fg="#7DD3FC", insertbackground=FG_TEXT, relief="flat", font=(MONO_FONT, 9)
        )
        ent_new_pid.grid(row=0, column=1, sticky="ew", padx=(8, 6), pady=3, ipady=3)

        def _fetch_name_btn() -> None:
            pid = self._sanitize_place_id(var_new_pid.get())
            if not pid:
                messagebox.showwarning("Place ID ไม่ถูกต้อง", "กรุณากรอก Place ID หรือลิงก์ roblox.com/games/...", parent=dlg)
                return
            var_new_pid.set(pid)
            lbl_add_st.configure(text=f"กำลังดึงชื่อเกมของ Place ID {pid} ...", fg=ACCENT_AMBER)

            def _w() -> None:
                try:
                    nm = fetch_game_name_by_place_id(pid)
                except Exception:
                    nm = None

                def _done() -> None:
                    if not dlg.winfo_exists():
                        return
                    if nm:
                        var_new_name.set(nm)
                        lbl_add_st.configure(text=f"✅ พบชื่อเกม: {nm}", fg=ACCENT_GREEN_HOVER)
                    else:
                        lbl_add_st.configure(text="⚠ ดึงชื่อไม่สำเร็จ (กรุณาพิมพ์ชื่อเกมเองด้านล่าง)", fg=ACCENT_AMBER)

                self.root.after(0, _done)

            threading.Thread(target=_w, daemon=True).start()

        self._make_btn(
            add_grid, "ดึงชื่อจาก Roblox", _fetch_name_btn, bg=BG_INPUT, hover=ACCENT_BLUE, font=(UI_FONT, 8, "bold"), padx=8, pady=3
        ).grid(row=0, column=2, pady=3)

        tk.Label(add_grid, text="ชื่อเกม (ตั้งเองได้):", font=(UI_FONT, 8, "bold"), fg=FG_TEXT, bg=BG_MAIN).grid(
            row=1, column=0, sticky="w", pady=3
        )
        var_new_name = tk.StringVar(value="")
        tk.Entry(
            add_grid, textvariable=var_new_name, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", font=(UI_FONT, 9)
        ).grid(row=1, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=3, ipady=3)

        lbl_add_st = tk.Label(add_box, text="", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN, anchor="w")
        lbl_add_st.pack(fill="x", padx=12, pady=(0, 4))

        def _render_saved_list() -> None:
            for ch in list_frame.winfo_children():
                ch.destroy()
            if not self.config.saved_games:
                tk.Label(
                    list_frame,
                    text="ยังไม่มีเกมที่บันทึกไว้เอง (เพิ่มด้านบนหรือเลือกจากรายการหลัก)",
                    font=(UI_FONT, 9),
                    fg=FG_MUTED,
                    bg=BG_MAIN,
                ).pack(pady=30)
                return

            for idx_g, g in enumerate(self.config.saved_games):
                g_name = str(g.get("name") or "")
                g_pid = str(g.get("place_id") or "")
                rbg = "#1D2027" if idx_g % 2 == 0 else "#181A1F"
                r = tk.Frame(list_frame, bg=rbg)
                r.pack(fill="x", padx=4, pady=2)
                tk.Label(
                    r,
                    text=f"⭐ {g_name}   ({g_pid})",
                    font=(UI_FONT, 9),
                    fg=FG_TEXT,
                    bg=rbg,
                    anchor="w",
                ).pack(side="left", fill="x", expand=True, padx=8, pady=5)

                def _use_game(nm: str = g_name, pid_u: str = g_pid) -> None:
                    self.var_ram_place_id.set(pid_u)
                    self._remember_saved_game(nm, pid_u, set_selected=True)
                    self._refresh_game_dropdown()
                    lbl_sel = format_game_choice(nm, pid_u, is_custom=True)
                    self._game_dropdown_map[lbl_sel] = (nm, pid_u)
                    self.var_game_search.set(lbl_sel)
                    self.lbl_game_hint.configure(text=f"✅ เลือกเกม '{nm}' (Place ID: {pid_u}) แล้ว", fg=ACCENT_GREEN_HOVER)
                    self._on_place_job_changed(resolve_game_name=False)
                    dlg.destroy()

                def _del_game(pid_d: str = g_pid) -> None:
                    self.config.saved_games = [x for x in self.config.saved_games if x.get("place_id") != pid_d]
                    save_config(self.config)
                    self._refresh_game_dropdown()
                    _render_saved_list()

                self._make_btn(
                    r, "ลบ", _del_game, bg="#4A2323", hover=ACCENT_RED, font=(UI_FONT, 8), padx=8, pady=2
                ).pack(side="right", padx=(3, 6), pady=4)
                self._make_btn(
                    r, "เลือกใช้", _use_game, bg=ACCENT_BLUE, hover=ACCENT_BLUE_HOVER, font=(UI_FONT, 8, "bold"), padx=9, pady=2
                ).pack(side="right", padx=(4, 2), pady=4)

        def _save_new_game() -> None:
            pid = self._sanitize_place_id(var_new_pid.get())
            nm = " ".join(var_new_name.get().split()).strip()
            if not pid:
                messagebox.showwarning("Place ID ไม่ถูกต้อง", "กรุณากรอก Place ID หรือลิงก์เกม Roblox ให้ถูกต้อง", parent=dlg)
                return
            if not nm:
                nm = f"Custom Game ({pid})"
            var_new_pid.set(pid)
            self._remember_saved_game(nm, pid, set_selected=True)
            self.var_ram_place_id.set(pid)
            self._refresh_game_dropdown()
            lbl_sel = format_game_choice(nm, pid, is_custom=True)
            self._game_dropdown_map[lbl_sel] = (nm, pid)
            self.var_game_search.set(lbl_sel)
            self.lbl_game_hint.configure(text=f"✅ เพิ่มและเลือก '{nm}' (Place ID: {pid}) แล้ว", fg=ACCENT_GREEN_HOVER)
            self._on_place_job_changed(resolve_game_name=False)
            var_new_name.set("")
            lbl_add_st.configure(text=f"💾 เพิ่ม '{nm}' ลงใน List เรียบร้อยแล้ว!", fg=ACCENT_GREEN_HOVER)
            _render_saved_list()

        self._make_btn(
            add_box,
            "➕ เพิ่มเกมนี้ลงรายการ & เลือกใช้งานทันที",
            _save_new_game,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 9, "bold"),
            padx=12,
            pady=5,
        ).pack(anchor="w", padx=12, pady=(0, 10))

        tk.Label(
            body,
            text="รายชื่อเกมของฉัน (แสดงอยู่ด้านบนสุดใน Dropdown & จำค่าไว้ตลอด):",
            font=(UI_FONT, 9, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 4))

        list_wrap = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        list_wrap.pack(fill="both", expand=True, pady=(0, 10))
        c = tk.Canvas(list_wrap, bg=BG_MAIN, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(list_wrap, orient="vertical", command=c.yview)
        list_frame = tk.Frame(c, bg=BG_MAIN)
        list_frame.bind("<Configure>", lambda _e: c.configure(scrollregion=c.bbox("all")))
        win_id = c.create_window((0, 0), window=list_frame, anchor="nw")
        c.bind("<Configure>", lambda e: c.itemconfig(win_id, width=e.width))
        c.configure(yscrollcommand=sb.set)
        c.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        _render_saved_list()

        self._make_btn(
            body, "ปิด", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 9), padx=14, pady=5
        ).pack(anchor="e")
        self._fit_popup_to_screen(dlg, body, min_w=480, min_h=400, pref_w=580, pref_h=500)

    def _sync_game_display_from_place_id(self, place_id: str, resolve_remote: bool = False) -> None:
        clean_pid = self._sanitize_place_id(place_id)
        if not clean_pid:
            return
        for item in self._all_known_games():
            if str(item["place_id"]) == clean_pid:
                label = format_game_choice(str(item["name"]), clean_pid)
                self._game_dropdown_map[label] = (str(item["name"]), clean_pid)
                self.var_game_search.set(label)
                return

        if not resolve_remote:
            return

        def _worker() -> None:
            try:
                name = fetch_game_name_by_place_id(clean_pid)
            except Exception:
                name = None
            if not name:
                return

            def _apply() -> None:
                if self._sanitize_place_id(self.var_ram_place_id.get()) != clean_pid:
                    return
                self._remember_saved_game(name, clean_pid, set_selected=True)
                self._refresh_game_dropdown()
                label = format_game_choice(name, clean_pid, is_custom=True)
                self._game_dropdown_map[label] = (name, clean_pid)
                self.var_game_search.set(label)

            self.root.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_game_selected(self, _event: Optional[tk.Event] = None) -> None:
        if self._game_search_after_id:
            try:
                self.root.after_cancel(self._game_search_after_id)
            except Exception:
                pass
            self._game_search_after_id = None

        selected = self.var_game_search.get().strip()
        info = self._game_dropdown_map.get(selected)
        if info:
            name, pid = info
        else:
            pid = self._sanitize_place_id(selected)
            name = selected.split("  |  ", 1)[0].strip() if "  |  " in selected else f"Place {pid}"

        if not pid:
            return
        self.var_ram_place_id.set(pid)
        self._remember_saved_game(name, pid, set_selected=True)
        self._refresh_game_dropdown()
        clean_label = format_game_choice(name, pid, is_custom=True)
        self._game_dropdown_map[clean_label] = (name, pid)
        self.var_game_search.set(clean_label)
        self.lbl_game_hint.configure(
            text=f"✅ เลือกเกม '{name}' (Place ID: {pid}) แล้ว",
            fg=ACCENT_GREEN_HOVER,
        )
        self._on_place_job_changed(resolve_game_name=False)

    def _on_game_search_key(self, event: Optional[tk.Event] = None) -> None:
        if event is not None and getattr(event, "keysym", "") in ("Up", "Down", "Left", "Right", "Return", "Escape", "Tab"):
            return

        txt = self.var_game_search.get().strip()
        if txt in self._game_dropdown_map:
            return

        # If user pasted a full Roblox game URL directly into the search box
        if "roblox.com/games/" in txt.lower():
            pid = extract_place_id_from_text(txt)
            if pid:
                self.var_ram_place_id.set(pid)
                self._sync_game_display_from_place_id(pid, resolve_remote=True)
                self._on_place_job_changed(resolve_game_name=False)
                return

        local_matches = self._refresh_game_dropdown(txt)
        if not txt:
            self.lbl_game_hint.configure(
                text="💡 พิมพ์ชื่อเกมเพื่อ Search หรือกดลูกศร ▼ เลือกจากรายการเกมยอดนิยม (เติม Place ID ให้อัตโนมัติ)",
                fg=FG_MUTED,
            )
        elif local_matches:
            self.lbl_game_hint.configure(
                text=f"พบในรายการ {len(local_matches)} เกม (กด ▼ เพื่อเลือก หรือรอค้นหาออนไลน์จาก Roblox...)",
                fg="#7DD3FC",
            )
        else:
            self.lbl_game_hint.configure(
                text=f"กำลังค้นหา '{txt}' บน Roblox...",
                fg=ACCENT_AMBER,
            )

        if self._game_search_after_id:
            try:
                self.root.after_cancel(self._game_search_after_id)
            except Exception:
                pass
            self._game_search_after_id = None

        if len(txt) >= 2 and not txt.isdigit():
            self._game_search_after_id = self.root.after(
                450, lambda q=txt: self._search_games_online_now(query_override=q, open_dropdown=False)
            )

    def _search_games_online_now(self, query_override: Optional[str] = None, open_dropdown: bool = False) -> None:
        if self._game_search_after_id:
            try:
                self.root.after_cancel(self._game_search_after_id)
            except Exception:
                pass
            self._game_search_after_id = None

        raw_txt = (query_override if query_override is not None else self.var_game_search.get()).strip()
        if raw_txt in self._game_dropdown_map:
            raw_txt = self._game_dropdown_map[raw_txt][0]
        elif "  |  " in raw_txt:
            raw_txt = raw_txt.split("  |  ", 1)[0].strip()

        if raw_txt.isdigit() and len(raw_txt) >= 4:
            self.var_ram_place_id.set(raw_txt)
            self._sync_game_display_from_place_id(raw_txt, resolve_remote=True)
            self._on_place_job_changed(resolve_game_name=False)
            return

        if len(raw_txt) < 2:
            self._refresh_game_dropdown(raw_txt)
            if open_dropdown:
                try:
                    self.cmb_game_search.focus_set()
                    self.cmb_game_search.event_generate("<Down>")
                except Exception:
                    pass
            return

        self._game_search_seq += 1
        seq = self._game_search_seq
        self.lbl_game_hint.configure(text=f"🔎 กำลังค้นหาเกม '{raw_txt}' จาก Roblox...", fg=ACCENT_AMBER)

        def _worker() -> None:
            try:
                found = search_roblox_games(raw_txt, limit=18)
                err_msg = ""
            except Exception as exc:
                found = []
                err_msg = str(exc)

            def _apply() -> None:
                if seq != self._game_search_seq:
                    return
                if err_msg:
                    local_vals = self._refresh_game_dropdown(raw_txt)
                    self.lbl_game_hint.configure(
                        text=f"ค้นหาออนไลน์ไม่สำเร็จ (แสดงผลในเครื่อง {len(local_vals)} เกม): {err_msg[:60]}",
                        fg=ACCENT_AMBER,
                    )
                else:
                    self._game_online_results = found
                    vals: List[str] = []
                    for item in found:
                        lbl = format_game_choice(
                            str(item["name"]), str(item["place_id"]), int(item.get("player_count") or 0)
                        )
                        self._game_dropdown_map[lbl] = (str(item["name"]), str(item["place_id"]))
                        vals.append(lbl)
                    # Append matching local entries not already in live results
                    seen_p = {str(x["place_id"]) for x in found}
                    for item in self._all_known_games():
                        if str(item["place_id"]) in seen_p:
                            continue
                        if raw_txt.lower() in str(item["name"]).lower() or raw_txt in str(item["place_id"]):
                            lbl = format_game_choice(str(item["name"]), str(item["place_id"]))
                            self._game_dropdown_map[lbl] = (str(item["name"]), str(item["place_id"]))
                            vals.append(lbl)

                    if vals:
                        self.cmb_game_search["values"] = vals
                        self.lbl_game_hint.configure(
                            text=f"🎮 พบ {len(vals)} เกมสำหรับ '{raw_txt}' — กดเลือกจากรายการด้านบนได้เลย",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        if open_dropdown:
                            try:
                                self.cmb_game_search.focus_set()
                                self.cmb_game_search.event_generate("<Down>")
                            except Exception:
                                pass
                    else:
                        self._refresh_game_dropdown("")
                        self.lbl_game_hint.configure(
                            text=f"ไม่พบเกม '{raw_txt}' — ลองพิมพ์คำค้นอื่น หรือกรอก Place ID ตรงๆ ได้เลย",
                            fg=ACCENT_AMBER,
                        )

            self.root.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_place_job_changed(self, resolve_game_name: bool = False) -> None:
        raw_p = self.var_ram_place_id.get().strip()
        p_id = self._sanitize_place_id(raw_p)
        if p_id != raw_p and p_id:
            self.var_ram_place_id.set(p_id)
        if resolve_game_name and p_id:
            self._sync_game_display_from_place_id(p_id, resolve_remote=True)
        self._save_current_config()
        j_id = self.var_ram_job_id.get().strip()
        main_u = self.var_main_account.get().strip()
        # Sync directly into RAMSettings.ini (SavedPlaceId, SavedFollowUser, ShuffleJobId=false)
        self.controller.sync_ram_settings_ini(
            ram_folder=self.var_ram_folder.get().strip(),
            place_id=p_id,
            follow_user=main_u,
            disable_shuffle=bool(j_id),
        )
        if self.controller.get_status().connected:
            if p_id or j_id:
                self.controller.set_place_and_job_id(place_id=p_id, job_id=j_id)
            if main_u:
                self.controller.set_follow_username(main_u)

    def _apply_place_job_to_ram_now(self) -> None:
        self._save_current_config()
        p_id = self.var_ram_place_id.get().strip()
        j_id = self.var_ram_job_id.get().strip()
        main_u = self.var_main_account.get().strip()
        if not p_id and not j_id and not main_u:
            self.log("ยังไม่ได้กรอก Place ID หรือ Job ID / VIP Link", "warn")
            return
        ini_ok = self.controller.sync_ram_settings_ini(
            ram_folder=self.var_ram_folder.get().strip(),
            place_id=p_id,
            follow_user=main_u,
            disable_shuffle=bool(j_id),
        )
        p_ok, j_ok = self.controller.set_place_and_job_id(place_id=p_id, job_id=j_id)
        if main_u:
            self.controller.set_follow_username(main_u)
        if p_ok or j_ok or ini_ok:
            parts = []
            if p_ok or p_id:
                parts.append(f"Place ID={p_id}")
            if j_ok or j_id:
                parts.append("Job ID/VIP Link")
            if ini_ok:
                parts.append("บันทึก RAMSettings.ini แล้ว")
            self.log(f"💾 บันทึกและเติม {', '.join(parts)} ลงใน RAM เรียบร้อยแล้ว", "success")
        else:
            self.log("⚠ ยังไม่พบหน้าต่าง RAM สำหรับเติม Place ID / Job ID (ค่าถูกบันทึกไว้แล้ว จะเติมให้อัตโนมัติเมื่อเปิด RAM)", "warn")

    def open_config_folder(self) -> None:
        try:
            os.startfile(str(get_config_dir()))
        except Exception as exc:
            messagebox.showerror("เปิดโฟลเดอร์ไม่ได้", str(exc))

    def _update_ram_path_indicator(self) -> None:
        path_str = self.var_ram_folder.get().strip()
        exe = resolve_ram_exe(path_str)
        if exe:
            info = get_installed_ram_info(str(exe.parent))
            ver = info.get("version") or ""
            ver_txt = f" v{ver}" if ver else ""
            self.lbl_ram_path_ok.configure(text=f"● พบ RAM{ver_txt}", fg=ACCENT_GREEN_HOVER)
        elif path_str:
            self.lbl_ram_path_ok.configure(text="● ไม่พบไฟล์ .exe (กด โหลด/อัปเดต RAM)", fg=ACCENT_RED_HOVER)
        else:
            self.lbl_ram_path_ok.configure(text="● ยังไม่มี RAM (กด โหลด/อัปเดต RAM)", fg=ACCENT_AMBER)

    def _on_ram_folder_edited(self) -> None:
        raw = self.var_ram_folder.get().strip().strip('"')
        p = Path(raw) if raw else None
        if p and p.is_file() and p.name.lower().endswith(".exe"):
            raw = str(p.parent)
            self.var_ram_folder.set(raw)
        self._update_ram_path_indicator()
        self._save_current_config()

    def browse_ram_folder(self) -> None:
        initial = self.var_ram_folder.get().strip()
        if not initial or not Path(initial).exists():
            initial = "D:\\" if Path("D:\\").exists() else str(Path.home())

        chosen = filedialog.askdirectory(
            title="เลือกโฟลเดอร์ที่มี Roblox Account Manager.exe",
            initialdir=initial,
        )
        if not chosen:
            return

        folder = Path(chosen)
        exe = resolve_ram_exe(str(folder))
        self.var_ram_folder.set(str(folder))
        self._update_ram_path_indicator()
        self._save_current_config()

        if exe:
            self.log(f"📁 ตั้งค่าโฟลเดอร์ RAM เป็น: {folder} (พบ {exe.name})", "success")
            for warn_msg in self.monitor.check_ram_multi_warnings(str(folder)):
                self.log(f"⚠ {warn_msg}", "warn")
            if not self.controller.get_status().connected:
                if messagebox.askyesno(
                    "เปิด Roblox Account Manager",
                    f"พบไฟล์ {exe.name} เรียบร้อยแล้ว\nต้องการเปิด Roblox Account Manager ตอนนี้เลยหรือไม่?",
                ):
                    self.launch_ram()
        else:
            self.log(f"⚠ ไม่พบไฟล์ Roblox Account Manager.exe ในโฟลเดอร์ {folder}", "warn")
            messagebox.showwarning(
                "ไม่พบไฟล์ Roblox Account Manager.exe",
                f"ไม่พบไฟล์ 'Roblox Account Manager.exe' ในโฟลเดอร์:\n{folder}\n\n"
                "กรุณาเลือกโฟลเดอร์ที่มีไฟล์ Roblox Account Manager.exe อยู่ด้านในครับ",
            )

    def _auto_launch_ram_if_needed(self) -> None:
        """Auto-detect/install RAM in the app folder if missing, then auto-launch RAM if enabled."""
        if not resolve_ram_exe(self.config.ram_folder):
            detected = auto_detect_ram_folder()
            if detected:
                self.config.ram_folder = detected
                self.var_ram_folder.set(detected)
                save_config(self.config)
                self._update_ram_path_indicator()
                self.log(f"📁 ตรวจพบ RAM อัตโนมัติที่: {detected}", "info")

        exe = resolve_ram_exe(self.config.ram_folder)
        if not exe:
            self.log("⬇ ยังไม่พบ RAM — กำลังดาวน์โหลดและติดตั้งลงโฟลเดอร์โปรแกรมให้อัตโนมัติ...", "info")

            def _install_and_launch() -> None:
                try:
                    repo = normalize_github_repo(self.config.ram_github_repo)
                    rel = fetch_latest_ram_release(repo)
                    target = str(get_default_managed_ram_dir())
                    dest_dir = install_or_update_ram(target, rel)
                    dest_str = str(dest_dir)

                    def _apply() -> None:
                        self.config.ram_folder = dest_str
                        self.var_ram_folder.set(dest_str)
                        save_config(self.config)
                        self._update_ram_path_indicator()
                        self.log(
                            f"✅ ติดตั้ง RAM v{rel.version} อัตโนมัติเรียบร้อยที่: {dest_str}",
                            "success",
                        )
                        if self.config.auto_launch_ram and not self.controller.get_status().connected:
                            self._auto_launch_ram_if_needed()
                        self.refresh_accounts(initial=False, retry_left=3)

                    self.root.after(0, _apply)
                except Exception as exc:
                    self.log(
                        f"⚠ ติดตั้ง RAM อัตโนมัติไม่สำเร็จ ({exc}) — สามารถกดปุ่ม 'โหลด/อัปเดต RAM' เพื่อลองใหม่ได้",
                        "warn",
                    )

            threading.Thread(target=_install_and_launch, daemon=True).start()
            return

        if not self.config.auto_launch_ram:
            return
        if self.controller.get_status().connected:
            return

        def _worker() -> None:
            # Only clear stray tray Roblox process when no real Roblox games are open
            if self.monitor.count_game_clients() == 0:
                self.monitor.close_all_games(include_tray=True)
                time.sleep(0.5)
            try:
                self.controller.launch_ram(self.config.ram_folder)
                self.log(f"🚀 เปิด {exe.name} อัตโนมัติจาก {exe.parent}", "info")
                if self.config.ram_hidden_mode:
                    deadline = time.monotonic() + 12.0
                    while time.monotonic() < deadline:
                        if self.controller.find_main_window():
                            self.controller.set_main_window_visible(False)
                            self.log("👁 ซ่อนหน้าต่าง RAM ไว้เบื้องหลังอัตโนมัติ (คุมผ่าน Auto Rejoiner)", "info")
                            break
                        time.sleep(0.3)
            except RAMError as exc:
                self.log(str(exc), "error")

        threading.Thread(target=_worker, daemon=True).start()

    def _toggle_tg_token_visibility(self) -> None:
        self._tg_token_visible = not self._tg_token_visible
        self.ent_tg_token.configure(show="" if self._tg_token_visible else "•")
        self.btn_toggle_token.configure(text="ซ่อน" if self._tg_token_visible else "แสดง")

    def open_telegram_settings_dialog(self) -> None:
        """Open a dedicated Settings menu dialog for Telegram Bot Token & Chat ID."""
        dlg = tk.Toplevel(self.root)
        dlg.title("ตั้งค่าการแจ้งเตือน Telegram")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="ตั้งค่าการแจ้งเตือน Telegram (ทุก Action ราย ID)",
            font=(UI_FONT, 11, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 8))

        v_enabled = tk.BooleanVar(value=self.var_tg_enabled.get())
        v_mode = tk.StringVar(value=self.var_tg_mode.get())
        v_token = tk.StringVar(value=self.var_tg_token.get())
        v_chat = tk.StringVar(value=self.var_tg_chat_id.get())
        show_state = {"visible": False}

        tk.Checkbutton(
            body,
            text="เปิดใช้งานส่งแจ้งเตือน Telegram",
            variable=v_enabled,
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            selectcolor=BG_MAIN,
            font=(UI_FONT, 9),
            highlightthickness=0,
            cursor="hand2",
        ).pack(anchor="w", pady=(0, 4))

        mode_frame = tk.Frame(body, bg=BG_CARD)
        mode_frame.pack(fill="x", padx=(14, 0), pady=(0, 8))
        for m_label, m_val in (
            ("1. แจ้งเตือนทุก action", "all"),
            ("2. แจ้งเตือน error และ human verification", "error_and_verify"),
            ("3. แจ้งเตือนเฉพาะ human verification", "verify_only"),
        ):
            tk.Radiobutton(
                mode_frame,
                text=m_label,
                variable=v_mode,
                value=m_val,
                bg=BG_CARD,
                fg=FG_TEXT,
                activebackground=BG_CARD,
                activeforeground=FG_TEXT,
                selectcolor=BG_MAIN,
                font=(UI_FONT, 9),
                highlightthickness=0,
                cursor="hand2",
            ).pack(anchor="w", pady=1)

        grid = tk.Frame(body, bg=BG_CARD)
        grid.pack(fill="x")
        grid.grid_columnconfigure(1, weight=1)

        tk.Label(grid, text="Bot Token:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).grid(row=0, column=0, sticky="w", pady=5)
        ent_tok = tk.Entry(
            grid,
            textvariable=v_token,
            show="•",
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_tok.grid(row=0, column=1, sticky="ew", padx=(8, 6), pady=5, ipady=3)

        def _toggle_show() -> None:
            show_state["visible"] = not show_state["visible"]
            ent_tok.configure(show="" if show_state["visible"] else "•")
            btn_show.configure(text="ซ่อน" if show_state["visible"] else "แสดง")

        btn_show = self._make_btn(grid, "แสดง", _toggle_show, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 8), padx=8, pady=3)
        btn_show.grid(row=0, column=2, pady=5)

        tk.Label(grid, text="Chat ID:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).grid(row=1, column=0, sticky="w", pady=5)
        ent_cid = tk.Entry(
            grid,
            textvariable=v_chat,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_cid.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=5, ipady=3)

        lbl_status = tk.Label(body, text="", font=(UI_FONT, 9), fg=FG_MUTED, bg=BG_CARD, anchor="w")
        lbl_status.pack(fill="x", pady=(8, 6))

        btn_row = tk.Frame(body, bg=BG_CARD)
        btn_row.pack(fill="x", pady=(4, 0))

        def _do_test() -> None:
            tok = v_token.get().strip()
            cid = v_chat.get().strip()
            if not tok or not cid:
                lbl_status.configure(text="กรุณากรอก Bot Token และ Chat ID ก่อนทดสอบ", fg=ACCENT_AMBER)
                return
            lbl_status.configure(text="กำลังทดสอบส่งข้อความเข้า Telegram...", fg=ACCENT_BLUE_HOVER)

            def _worker() -> None:
                ok, msg = self.telegram.send_sync(
                    "ทดสอบการตั้งค่า Telegram จากเมนูตั้งค่า — เชื่อมต่อสำเร็จ!",
                    bot_token=tok,
                    chat_id=cid,
                )
                def _show() -> None:
                    if dlg.winfo_exists():
                        lbl_status.configure(
                            text=("✅ " + msg) if ok else ("❌ " + msg),
                            fg=ACCENT_GREEN_HOVER if ok else ACCENT_RED_HOVER,
                        )
                self.root.after(0, _show)

            threading.Thread(target=_worker, daemon=True).start()

        def _do_save() -> None:
            self.var_tg_enabled.set(v_enabled.get())
            self.var_tg_mode.set(v_mode.get())
            self.var_tg_token.set(v_token.get().strip())
            self.var_tg_chat_id.set(v_chat.get().strip())
            self._save_current_config()
            self.log(
                f"📨 บันทึกการตั้งค่า Telegram เรียบร้อย (เปิดใช้งาน: {'ใช่' if v_enabled.get() else 'ไม่'} | โหมด: {v_mode.get()} | Chat ID: {v_chat.get().strip()})",
                "success",
            )
            dlg.destroy()

        self._make_btn(btn_row, "ทดสอบส่ง", _do_test, bg="#1D4E6B", hover=ACCENT_BLUE, padx=12, pady=6).pack(side="left")
        self._make_btn(btn_row, "ยกเลิก", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, padx=12, pady=6).pack(side="right")
        self._make_btn(btn_row, "บันทึก", _do_save, bg=ACCENT_GREEN, hover=ACCENT_GREEN_HOVER, padx=16, pady=6).pack(side="right", padx=(0, 8))
        self._fit_popup_to_screen(dlg, body, min_w=440, min_h=240, pref_w=510, pref_h=270)

    def _refresh_macro_btn_label(self) -> None:
        if hasattr(self, "btn_macro_setup"):
            cnt = len(self.config.macro_points)
            self.btn_macro_setup.configure(text=f"🎯 ตั้งค่าจุด Macro ({cnt} จุด)")

    def test_anti_afk_now(self) -> None:
        def _w() -> None:
            skip = self._get_security_protected_pids()
            n = self.monitor.send_anti_afk_to_windows(exclude_pids=skip)
            if n > 0:
                self.log(f"🕹 Anti-AFK: ส่งคำสั่งขยับ/กระโดดเข้า {n} จอ Roblox แล้ว", "success")
            else:
                self.log("⚠ Anti-AFK: ยังไม่พบหน้าต่าง Roblox ที่ออนไลน์อยู่", "warn")

        threading.Thread(target=_w, daemon=True).start()

    def _on_rand_click_toggle(self) -> None:
        self._save_current_config()
        if self.var_rand_click_enabled.get() and (self.var_stealth_hide.get() or self.var_auto_minimize.get()):
            self.log(
                "💡 หมายเหตุ: 'สุ่มคลิกหน้าจอ' ใช้เมาส์คลิกบนหน้าต่างจริง — จอที่ถูกซ่อนหรือพับลง Taskbar จะถูกข้าม (Anti-AFK กดปุ่มเบื้องหลังยังทำงานได้ปกติแม้ซ่อนจอ)",
                "warn",
            )

    def test_macro_now(self) -> None:
        pts = list(self.config.macro_points)
        if not pts:
            messagebox.showinfo("ยังไม่มีจุด Macro", "กรุณากด '🎯 ตั้งค่าจุด Macro' เพื่อจับจุดคลิกหรือเพิ่มปุ่มก่อนครับ")
            self.open_macro_dialog()
            return
        cmode = self.config.macro_click_mode
        if cmode == "real_click" and (self._ram_click_busy or self._security_popups):
            self.log("⏳ กำลังคลิก RAM หรือติดหน้าต่าง Security อยู่ กรุณารอสักครู่แล้วลองใหม่", "warn")
            return
        safe_jitter = bool(self.var_safe_anti_ban.get())
        curved = bool(self.config.macro_curved_mouse)

        def _w() -> None:
            skip = self._get_security_protected_pids()
            if cmode == "real_click":
                if not self._physical_mouse_lock.acquire(blocking=False):
                    self.log("⏳ เมาส์กำลังถูกใช้งานโดยระบบอื่นอยู่ กรุณาลองใหม่อีกครั้ง", "warn")
                    return
                try:
                    n = self.monitor.run_macro_points_on_windows(
                        pts,
                        exclude_pids=skip,
                        click_mode=cmode,
                        human_jitter=safe_jitter,
                        curved_mouse=curved,
                    )
                finally:
                    self._physical_mouse_lock.release()
            else:
                n = self.monitor.run_macro_points_on_windows(
                    pts,
                    exclude_pids=skip,
                    click_mode=cmode,
                    human_jitter=safe_jitter,
                    curved_mouse=curved,
                )
            if n > 0:
                self.log(f"🎯 Macro: ส่ง {len(pts)} คำสั่งไปยัง {n} จอ Roblox เรียบร้อย", "success")
            else:
                self.log("⚠ Macro: ยังไม่พบหน้าต่าง Roblox ที่แสดงอยู่บนหน้าจอ", "warn")

        threading.Thread(target=_w, daemon=True).start()

    def test_random_click_now(self) -> None:
        if self._ram_click_busy or self._security_popups:
            self.log("⏳ กำลังคลิก RAM หรือติดหน้าต่าง Security อยู่ กรุณารอสักครู่แล้วลองใหม่", "warn")
            return
        restore_cur = bool(self.var_restore_cursor.get())

        def _w() -> None:
            if not self._physical_mouse_lock.acquire(blocking=False):
                self.log("⏳ เมาส์กำลังถูกใช้งานอยู่ กรุณารอสักครู่แล้วลองใหม่", "warn")
                return
            try:
                skip = self._get_security_protected_pids()
                all_procs = [
                    p
                    for p in self.monitor.list_game_processes(refresh_metadata=False, include_tray=False)
                    if p.hwnd and p.pid not in skip
                ]
                if not all_procs:
                    self.log("⚠ สุ่มคลิกหน้าจอ: ยังไม่พบหน้าต่าง Roblox ที่ออนไลน์อยู่", "warn")
                    return
                clickable = [p for p in all_procs if self.monitor.is_window_clickable_onscreen(p.pid)]
                if not clickable:
                    self.log("⚠ สุ่มคลิกหน้าจอไม่ได้: ทุกหน้าต่าง Roblox ถูกซ่อนหรือพับลง Taskbar อยู่ (ต้องเปิดแสดงบนหน้าจอ)", "warn")
                    return
                candidates = [p for p in clickable if p.pid != self._last_rand_click_pid] or clickable
                picked = random.choice(candidates)
                ok, detail = self.monitor.send_random_human_click_to_pid(picked.pid, restore_cursor=restore_cur)
                if ok:
                    self._last_rand_click_pid = picked.pid
                    uname_lbl = self._find_username_for_pid(picked.pid)
                    self.log(f"🖱 ทดสอบสุ่มคลิก [{uname_lbl}] (PID {picked.pid}) ที่ตำแหน่ง {detail} สำเร็จ", "success")
                else:
                    self.log(f"⚠ สุ่มคลิก PID {picked.pid} ไม่ได้ ({detail}) — ต้องเปิดหน้าต่างไว้บนจอ (ไม่พับ/ไม่ซ่อน)", "warn")
            finally:
                self._physical_mouse_lock.release()

        threading.Thread(target=_w, daemon=True).start()

    @staticmethod
    def _jittered_seconds(base_sec: float, pct: float = 0.20, enabled: bool = True) -> float:
        if not enabled or base_sec <= 0:
            return max(0.0, base_sec)
        low = max(1.0, base_sec * (1.0 - pct))
        high = max(low, base_sec * (1.0 + pct))
        return random.uniform(low, high)

    def _schedule_anti_afk_and_macro(self) -> None:
        """Background timer: staggered per-PID Anti-AFK, staggered per-PID Random Screen Click, and Macro."""
        try:
            afk_on = self.var_anti_afk_enabled.get()
            mac_on = self.var_macro_enabled.get() and bool(self.config.macro_points)
            rclick_on = self.var_rand_click_enabled.get()
            safe_mode = self.var_safe_anti_ban.get()
            if (afk_on or mac_on or rclick_on) and not self._anti_afk_macro_busy:
                now = time.monotonic()
                try:
                    afk_iv = max(15, min(1140, int(self.var_anti_afk_sec.get().strip() or "600")))
                except ValueError:
                    afk_iv = 600
                try:
                    mac_iv = max(2, min(3600, int(self.var_macro_sec.get().strip() or "30")))
                except ValueError:
                    mac_iv = 30
                try:
                    rc_iv = max(15, min(3600, int(self.var_rand_click_sec.get().strip() or "120")))
                except ValueError:
                    rc_iv = 120

                jitter_pct = max(0.05, min(0.40, float(self.config.anti_ban_jitter_pct) / 100.0))
                if not safe_mode:
                    self._next_macro_delay = float(mac_iv)
                elif self._next_macro_delay <= 0:
                    self._next_macro_delay = self._jittered_seconds(float(mac_iv), min(0.25, jitter_pct), True)

                cmode = self.config.macro_click_mode
                # Never steal mouse while RAM automation or Security popup is active!
                mouse_busy = self._ram_click_busy or bool(self._security_popups)
                do_mac = mac_on and (now - self._last_macro_at >= self._next_macro_delay) and not (cmode == "real_click" and mouse_busy)

                min_stagger_gap = min(20.0, max(5.0, afk_iv / 15.0)) if safe_mode else 2.0
                can_check_afk = afk_on and (now - self._last_any_afk_sent_at >= min_stagger_gap)

                # Staggered Random Screen Click: switch between accounts, unique randomized delays per account
                min_rc_gap = min(35.0, max(12.0, rc_iv * 0.25))
                can_check_rc = rclick_on and not mouse_busy and (now - self._last_any_rand_click_at >= min_rc_gap)

                if can_check_afk or do_mac or can_check_rc:
                    self._anti_afk_macro_busy = True
                    pts_copy = list(self.config.macro_points)
                    curved = self.config.macro_curved_mouse
                    restore_cur = self.var_restore_cursor.get()

                    def _bg() -> None:
                        try:
                            skip = self._get_security_protected_pids()
                            procs = self.monitor.list_game_processes(refresh_metadata=False, include_tray=False)
                            hwnd_by_pid = {p.pid: p.hwnd for p in procs if p.hwnd}
                            live_pids = set(hwnd_by_pid.keys())
                            now_bg = time.monotonic()

                            if can_check_afk:
                                max_afk_cap = now_bg + (afk_iv * (1.0 + jitter_pct))
                                for old_pid in list(self._per_pid_next_afk_at.keys()):
                                    if old_pid not in live_pids:
                                        self._per_pid_next_afk_at.pop(old_pid, None)
                                for pid in sorted(live_pids):
                                    if pid not in self._per_pid_next_afk_at:
                                        init_delay = random.uniform(max(10.0, afk_iv * 0.25), afk_iv * 1.15)
                                        self._per_pid_next_afk_at[pid] = now_bg + init_delay
                                    elif self._per_pid_next_afk_at[pid] > max_afk_cap:
                                        # Clamp down if user lowered afk_iv in UI (Fix #9)
                                        self._per_pid_next_afk_at[pid] = max_afk_cap
                                due = [
                                    (t_due, pid)
                                    for pid, t_due in self._per_pid_next_afk_at.items()
                                    if pid in live_pids and pid not in skip and now_bg >= t_due
                                ]
                                if due:
                                    due.sort(key=lambda item: item[0])
                                    _, target_pid = due[0]
                                    if self.monitor.send_anti_afk_to_pid(target_pid, human_jitter=safe_mode):
                                        self._last_any_afk_sent_at = time.monotonic()
                                        next_gap = self._jittered_seconds(float(afk_iv), jitter_pct, safe_mode)
                                        self._per_pid_next_afk_at[target_pid] = self._last_any_afk_sent_at + next_gap
                                        uname_lbl = self._find_username_for_pid(target_pid)
                                        self.log(
                                            f"🕹 Anti-AFK [{uname_lbl}] (PID {target_pid}) — รอบถัดไปของจอนี้ ~{int(next_gap)} วิ",
                                            "info",
                                        )
                                        for _, other_pid in due[1:]:
                                            self._per_pid_next_afk_at[other_pid] = max(
                                                self._per_pid_next_afk_at.get(other_pid, now_bg),
                                                self._last_any_afk_sent_at + random.uniform(min_stagger_gap, min_stagger_gap * 2.5),
                                            )

                            did_physical_rc = False
                            if can_check_rc and not self._ram_click_busy and not self._security_popups:
                                max_rc_cap = now_bg + (rc_iv * 1.45)
                                for old_pid in list(self._per_pid_next_rand_click_at.keys()):
                                    if old_pid not in live_pids:
                                        self._per_pid_next_rand_click_at.pop(old_pid, None)
                                for pid in sorted(live_pids):
                                    if pid not in self._per_pid_next_rand_click_at:
                                        # Wide random initial stagger so every window gets an independent human rhythm
                                        self._per_pid_next_rand_click_at[pid] = now_bg + random.uniform(
                                            min(25.0, rc_iv * 0.25), rc_iv * 1.35
                                        )
                                    elif self._per_pid_next_rand_click_at[pid] > max_rc_cap:
                                        self._per_pid_next_rand_click_at[pid] = max_rc_cap

                                clickable_pids = {
                                    pid for pid in live_pids if pid not in skip and self.monitor.is_window_clickable_onscreen(pid)
                                }
                                rc_due = [
                                    (t_due, pid)
                                    for pid, t_due in self._per_pid_next_rand_click_at.items()
                                    if pid in clickable_pids and now_bg >= t_due
                                ]
                                if rc_due and self._physical_mouse_lock.acquire(blocking=False):
                                    try:
                                        if not self._ram_click_busy and not self._security_popups:
                                            # Prefer switching to a DIFFERENT account than last clicked
                                            non_repeat = [x for x in rc_due if x[1] != self._last_rand_click_pid]
                                            pool = non_repeat if non_repeat else rc_due
                                            pool.sort(key=lambda item: item[0])
                                            _, rc_pid = pool[0]
                                            rc_hwnd = hwnd_by_pid.get(rc_pid)
                                            if rc_hwnd and self.config.auto_close_popup_enabled:
                                                now_pop = time.monotonic()
                                                if (now_pop - self._popup_check_last_at.get(rc_hwnd, 0.0)) >= 180.0:
                                                    self._popup_check_last_at[rc_hwnd] = now_pop
                                                    closed_pop, pop_pos = close_popup_if_present(rc_hwnd)
                                                    if closed_pop:
                                                        uname_pop = self._find_username_for_pid(rc_pid)
                                                        self.log(
                                                            f"❎ [{uname_pop}] ปิด Popup (ปุ่ม X {pop_pos}) อัตโนมัติก่อนสุ่มคลิก",
                                                            "info",
                                                        )
                                            ok_rc, pos_info = self.monitor.send_random_human_click_to_pid(
                                                rc_pid, restore_cursor=restore_cur
                                            )
                                            now_rc_done = time.monotonic()
                                            # Unique non-repeating random delay per account (±45% human variance)
                                            next_rc_gap = random.uniform(max(12.0, rc_iv * 0.55), max(20.0, rc_iv * 1.45))
                                            self._per_pid_next_rand_click_at[rc_pid] = now_rc_done + next_rc_gap
                                            if ok_rc:
                                                did_physical_rc = True
                                                self._last_any_rand_click_at = now_rc_done
                                                self._last_rand_click_pid = rc_pid
                                                uname_rc = self._find_username_for_pid(rc_pid)
                                                self.log(
                                                    f"🖱 สุ่มคลิก [{uname_rc}] (PID {rc_pid}) ที่ {pos_info} — คลิกจอนี้อีก ~{int(next_rc_gap)} วิ",
                                                    "info",
                                                )
                                                for _, other_pid in rc_due:
                                                    if other_pid != rc_pid:
                                                        self._per_pid_next_rand_click_at[other_pid] = max(
                                                            self._per_pid_next_rand_click_at.get(other_pid, now_rc_done),
                                                            now_rc_done + random.uniform(min_rc_gap, min_rc_gap * 2.2),
                                                        )
                                    finally:
                                        self._physical_mouse_lock.release()

                            if do_mac and not (cmode == "real_click" and (did_physical_rc or self._ram_click_busy or self._security_popups)):
                                if cmode == "real_click":
                                    if self._physical_mouse_lock.acquire(blocking=False):
                                        try:
                                            if not self._ram_click_busy and not self._security_popups:
                                                if self.config.auto_close_popup_enabled:
                                                    now_pop = time.monotonic()
                                                    for m_pid, m_hwnd in hwnd_by_pid.items():
                                                        if m_pid in skip:
                                                            continue
                                                        if (now_pop - self._popup_check_last_at.get(m_hwnd, 0.0)) < 180.0:
                                                            continue
                                                        self._popup_check_last_at[m_hwnd] = now_pop
                                                        closed_pop, pop_pos = close_popup_if_present(m_hwnd)
                                                        if closed_pop:
                                                            uname_pop = self._find_username_for_pid(m_pid)
                                                            self.log(
                                                                f"❎ [{uname_pop}] ปิด Popup (ปุ่ม X {pop_pos}) อัตโนมัติก่อน Macro",
                                                                "info",
                                                            )
                                                self._last_macro_at = time.monotonic()
                                                self._next_macro_delay = self._jittered_seconds(float(mac_iv), min(0.25, jitter_pct), safe_mode)
                                                n_mac = self.monitor.run_macro_points_on_windows(
                                                    pts_copy,
                                                    exclude_pids=skip,
                                                    click_mode=cmode,
                                                    human_jitter=safe_mode,
                                                    curved_mouse=curved,
                                                )
                                                if n_mac > 0:
                                                    self.log(
                                                        f"🎯 Macro อัตโนมัติ (รอบถัดไป ~{int(self._next_macro_delay)} วิ): ทำงาน {len(pts_copy)} จุดใน {n_mac} จอ",
                                                        "info",
                                                    )
                                        finally:
                                            self._physical_mouse_lock.release()
                                else:
                                    self._last_macro_at = time.monotonic()
                                    self._next_macro_delay = self._jittered_seconds(float(mac_iv), min(0.25, jitter_pct), safe_mode)
                                    n_mac = self.monitor.run_macro_points_on_windows(
                                        pts_copy,
                                        exclude_pids=skip,
                                        click_mode=cmode,
                                        human_jitter=safe_mode,
                                        curved_mouse=curved,
                                    )
                                    if n_mac > 0:
                                        self.log(
                                            f"🎯 Macro อัตโนมัติ (รอบถัดไป ~{int(self._next_macro_delay)} วิ): ทำงาน {len(pts_copy)} จุดใน {n_mac} จอ",
                                            "info",
                                        )
                        finally:
                            self._anti_afk_macro_busy = False

                    threading.Thread(target=_bg, daemon=True).start()
        except Exception:
            pass
        self.root.after(1000, self._schedule_anti_afk_and_macro)

    def open_anti_ban_settings_dialog(self) -> None:
        """Popup to configure all 5 Ultimate Anti-Ban / Human Simulation systems."""
        dlg = tk.Toplevel(self.root)
        dlg.title("🛡 ตั้งค่าโหมดกันแบนขั้นสุด — SAAS - Roblox Smart Auto-rejoin & Account System")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="🛡 ตั้งค่าโหมดกันแบนขั้นสุด (Stealth / Human Simulation)",
            font=(UI_FONT, 11, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text="ปรับแต่งระบบเบรกฉุกเฉิน สุ่มลำดับ ตารางพักเบรก สลับกะอัตโนมัติ และเมาส์โค้งเสมือนคนเล่นจริง",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(2, 8))

        v_safe = tk.BooleanVar(value=self.var_safe_anti_ban.get())
        v_preset = tk.StringVar(value=self.config.anti_ban_preset or "safe")
        v_panic = tk.BooleanVar(value=self.config.panic_brake_enabled)
        v_panic_ban = tk.StringVar(value=str(self.config.panic_ban_threshold))
        v_panic_529 = tk.StringVar(value=str(self.config.panic_error529_threshold))
        v_rand_order = tk.BooleanVar(value=self.config.randomize_launch_order)
        v_break = tk.BooleanVar(value=self.config.human_break_enabled)
        v_break_work = tk.StringVar(value=str(self.config.human_break_work_hours))
        v_break_rest = tk.StringVar(value=str(self.config.human_break_rest_minutes))
        v_shift = tk.BooleanVar(value=self.config.shift_rotation_enabled)
        v_shift_max = tk.StringVar(value=str(self.config.shift_max_concurrent))
        v_shift_hrs = tk.StringVar(value=str(self.config.shift_duration_hours))
        v_interleaved = tk.BooleanVar(value=self.config.staggered_interleaved_rotation)
        v_jitter = tk.StringVar(value=str(self.config.anti_ban_jitter_pct))
        v_cd = tk.StringVar(value=str(self.config.anti_ban_rejoin_cooldown_sec))
        v_burst_max = tk.StringVar(value=str(self.config.anti_ban_burst_max))
        v_burst_min = tk.StringVar(value=str(self.config.anti_ban_burst_pause_min))
        v_curved = tk.BooleanVar(value=self.config.macro_curved_mouse)

        preset_labels = {
            "normal": "ปกติ",
            "safe": "🛡 ปลอดภัย (ค่าเริ่มต้น)",
            "stealth": "🥷 เข้มงวดสุด (Stealth • สลับปิด–เปิดทีละตัว)",
            "custom": "กำหนดเอง",
        }
        v_preset_badge = tk.StringVar(value=f"Preset ปัจจุบัน: {preset_labels.get(v_preset.get(), preset_labels['safe'])}")

        def _apply_preset(level: str) -> None:
            v_safe.set(True)
            v_preset.set(level)
            v_preset_badge.set(f"Preset ปัจจุบัน: {preset_labels.get(level, level)}")
            if level == "normal":
                v_jitter.set("15")
                v_cd.set("30")
                v_burst_max.set("4")
                v_burst_min.set("5")
                v_panic.set(True)
                v_panic_ban.set("3")
                v_panic_529.set("5")
                v_rand_order.set(True)
                v_break.set(False)
                v_shift.set(False)
                v_interleaved.set(False)
                v_curved.set(True)
            elif level == "safe":
                v_jitter.set("20")
                v_cd.set("45")
                v_burst_max.set("3")
                v_burst_min.set("10")
                v_panic.set(True)
                v_panic_ban.set("2")
                v_panic_529.set("3")
                v_rand_order.set(True)
                v_break.set(False)
                v_shift.set(False)
                v_interleaved.set(False)
                v_curved.set(True)
            else:  # stealth
                v_jitter.set("30")
                v_cd.set("60")
                v_burst_max.set("2")
                v_burst_min.set("15")
                v_panic.set(True)
                v_panic_ban.set("2")
                v_panic_529.set("2")
                v_rand_order.set(True)
                v_break.set(True)
                v_break_work.set("6.0")
                v_break_rest.set("35")
                v_shift.set(True)
                v_shift_max.set("10")
                v_shift_hrs.set("4.0")
                v_interleaved.set(True)
                v_curved.set(True)

        preset_row = tk.Frame(body, bg=BG_CARD)
        preset_row.pack(fill="x", pady=(0, 4))
        tk.Label(preset_row, text="Preset ด่วน:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(side="left", padx=(0, 8))
        btn_p_norm = self._make_btn(preset_row, "ปกติ", lambda: _apply_preset("normal"), bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 8), padx=10, pady=3)
        btn_p_norm.pack(side="left", padx=(0, 6))
        btn_p_safe = self._make_btn(preset_row, "🛡 ปลอดภัย (ค่าเริ่มต้น)", lambda: _apply_preset("safe"), bg="#174E3E", hover=ACCENT_GREEN, font=(UI_FONT, 8, "bold"), padx=10, pady=3)
        btn_p_safe.pack(side="left", padx=(0, 6))
        btn_p_stealth = self._make_btn(preset_row, "🥷 เข้มงวดสุด (Stealth)", lambda: _apply_preset("stealth"), bg="#4A3516", hover=ACCENT_AMBER, font=(UI_FONT, 8, "bold"), padx=10, pady=3)
        btn_p_stealth.pack(side="left")
        self._attach_tooltip(
            btn_p_norm,
            "Preset: ปกติ (เหมาะกับ 1–3 ไอดี)",
            [
                "สุ่มเวลา ±15%, คูลดาวน์ 30 วิ, Burst 4 ครั้ง/15 นาที",
                "เปิด Panic Brake และสุ่มลำดับการเปิดไอดี",
            ],
        )
        self._attach_tooltip(
            btn_p_safe,
            "Preset: 🛡 ปลอดภัย (ค่าเริ่มต้นแนะนำสำหรับ 1–10 ไอดี)",
            [
                "สุ่มเวลา ±20%, คูลดาวน์รายไอดี 45 วิ, Burst 3 ครั้ง/15 นาที",
                "คู่กับหน่วงระหว่างไอดี 30 วิ ลด Human Verification และ Error 403",
            ],
        )
        self._attach_tooltip(
            btn_p_stealth,
            "Preset: 🥷 เข้มงวดสุด (แนะนำสำหรับ 11+ ไอดี / ปล่อย 24 ชม.)",
            [
                "สุ่มเวลา ±30%, คูลดาวน์ 60 วิ, เปิดพักเบรกและแบ่งกะอัตโนมัติ",
                "เปลี่ยนกะและพักเบรกแบบทำทีละตัวสลับกัน ไม่ปิดหรือเปิดพร้อมกันทีเดียว",
            ],
        )

        tk.Label(
            body,
            textvariable=v_preset_badge,
            font=(UI_FONT, 8, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 6))

        self._make_check(body, "เปิดใช้งานโหมดปลอดภัยกันแบน (Master Switch)", v_safe).pack(anchor="w", pady=(0, 6))

        def _entry_box(parent: tk.Widget, var: tk.StringVar, w: int = 6) -> tk.Entry:
            return tk.Entry(
                parent,
                textvariable=var,
                width=w,
                bg=BG_INPUT,
                fg=FG_TEXT,
                insertbackground=FG_TEXT,
                relief="flat",
                font=(UI_FONT, 9),
                justify="center",
                highlightbackground=BORDER,
                highlightcolor=ACCENT_BLUE,
                highlightthickness=1,
            )

        def _section(title: str) -> tk.Frame:
            box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
            box.pack(fill="x", pady=(0, 8))
            inner_b = tk.Frame(box, bg=BG_MAIN)
            inner_b.pack(fill="x", padx=12, pady=8)
            tk.Label(inner_b, text=title, font=(UI_FONT, 9, "bold"), fg="#38BDF8", bg=BG_MAIN).pack(anchor="w", pady=(0, 4))
            return inner_b

        # 1. Global Panic Brake
        s1 = _section("1. Global Panic Brake (เบรกฉุกเฉินกัน Ban Wave ยกเครื่อง)")
        self._make_check(s1, "เปิดเบรกฉุกเฉินทั้งระบบเมื่อพบอาการผิดปกติรัวๆ", v_panic).pack(anchor="w")
        r1 = tk.Frame(s1, bg=BG_MAIN)
        r1.pack(fill="x", pady=(4, 0))
        tk.Label(r1, text="หยุดทันทีเมื่อโดนแบนใหม่ ≥", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r1, v_panic_ban, 4).pack(side="left", padx=4)
        tk.Label(r1, text="ไอดี/ชม.  |  พักทั้งระบบเมื่อเจอ 529/429 ≥", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r1, v_panic_529, 4).pack(side="left", padx=4)
        tk.Label(r1, text="ครั้ง/10 นาที", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")

        # 2. Randomize Launch Order
        s2 = _section("2. สุ่มลำดับการเปิดไอดี (Randomize Launch Order)")
        self._make_check(
            s2,
            "สุ่มสลับลำดับการเปิดไอดีทุกรอบ (โหมดตัวหลัก Follow ยังคงเปิดตัวหลักก่อนเสมอ)",
            v_rand_order,
        ).pack(anchor="w")

        # 3. Human Break / Sleep Schedule
        s3 = _section("3. ตารางพักเบรกเหมือนคนเล่นจริง (Human Break / Sleep)")
        self._make_check(s3, "ปิดเกมพักเครื่องเป็นช่วงๆ อัตโนมัติ (สุ่มเวลาพัก ±15%)", v_break).pack(anchor="w")
        r3 = tk.Frame(s3, bg=BG_MAIN)
        r3.pack(fill="x", pady=(4, 0))
        tk.Label(r3, text="ฟาร์มต่อเนื่อง (ชม.):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r3, v_break_work, 5).pack(side="left", padx=(4, 12))
        tk.Label(r3, text="แล้วปิดเกมพัก (นาที):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r3, v_break_rest, 5).pack(side="left", padx=4)

        # 4. Batch / Shift Rotation
        s4 = _section("4. สลับกะอัตโนมัติ (Batch / Shift Rotation สำหรับ 15–20+ ไอดี)")
        self._make_check(s4, "แบ่งไอดีรันเป็นกะ (เช่น 20 ไอดี ออนไลน์พร้อมกันทีละ 10 ไอดีแล้วสลับ)", v_shift).pack(anchor="w")
        r4 = tk.Frame(s4, bg=BG_MAIN)
        r4.pack(fill="x", pady=(4, 0))
        tk.Label(r4, text="ออนไลน์พร้อมกันสูงสุด (ไอดี):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r4, v_shift_max, 5).pack(side="left", padx=(4, 12))
        tk.Label(r4, text="สลับกะทุก (ชม.):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r4, v_shift_hrs, 5).pack(side="left", padx=4)
        self._make_check(
            s4,
            "🥷 สลับปิด–เปิดทีละตัวแบบสลับกัน (โหมดเข้มงวดสุด: เปลี่ยนกะและพักเบรกทีละไอดีแบบสุ่มเวลา ไม่ทำพร้อมกันทีเดียว)",
            v_interleaved,
        ).pack(anchor="w", pady=(6, 0))

        # 5. Advanced Tuning & Curved Mouse
        s5 = _section("5. ปรับค่าสุ่มเวลา คูลดาวน์ & เมาส์โค้งเสมือนคนจริงใน Macro")
        r5a = tk.Frame(s5, bg=BG_MAIN)
        r5a.pack(fill="x", pady=(0, 4))
        tk.Label(r5a, text="สุ่มเวลา Jitter (±%):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r5a, v_jitter, 4).pack(side="left", padx=(4, 10))
        tk.Label(r5a, text="คูลดาวน์รายไอดี (วิ):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r5a, v_cd, 5).pack(side="left", padx=4)

        r5b = tk.Frame(s5, bg=BG_MAIN)
        r5b.pack(fill="x", pady=(0, 4))
        tk.Label(r5b, text="Rejoin สูงสุด/15 นาที:", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r5b, v_burst_max, 4).pack(side="left", padx=(4, 10))
        tk.Label(r5b, text="เกินแล้วพักไอดีนั้น (นาที):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        _entry_box(r5b, v_burst_min, 4).pack(side="left", padx=4)

        self._make_check(s5, "เลื่อนเมาส์แบบโค้ง (Bezier Curve) แทนการวาร์ปเมาส์ใน Macro คลิกจริง", v_curved).pack(anchor="w")

        foot = tk.Frame(body, bg=BG_CARD)
        foot.pack(fill="x", pady=(6, 0))

        def _save_anti_ban() -> None:
            try:
                parsed_panic_ban = max(1, min(10, int(v_panic_ban.get().strip() or "2")))
                parsed_panic_529 = max(2, min(20, int(v_panic_529.get().strip() or "3")))
                parsed_break_work = max(0.5, min(24.0, float(v_break_work.get().strip() or "6.0")))
                parsed_break_rest = max(5, min(240, int(v_break_rest.get().strip() or "30")))
                parsed_shift_max = max(1, min(50, int(v_shift_max.get().strip() or "10")))
                parsed_shift_hrs = max(0.5, min(24.0, float(v_shift_hrs.get().strip() or "4.0")))
                parsed_jitter = max(5, min(40, int(v_jitter.get().strip() or "20")))
                parsed_cd = max(15, min(300, int(v_cd.get().strip() or "45")))
                parsed_burst_max = max(2, min(10, int(v_burst_max.get().strip() or "3")))
                parsed_burst_min = max(2, min(60, int(v_burst_min.get().strip() or "10")))
            except ValueError:
                messagebox.showwarning("ค่าไม่ถูกต้อง", "กรุณากรอกตัวเลขให้ถูกต้องในทุกช่องครับ", parent=dlg)
                return
            self.var_safe_anti_ban.set(v_safe.get())
            self.config.safe_anti_ban_mode = v_safe.get()
            self.config.anti_ban_preset = v_preset.get()
            self.config.panic_brake_enabled = v_panic.get()
            self.config.panic_ban_threshold = parsed_panic_ban
            self.config.panic_error529_threshold = parsed_panic_529
            self.config.randomize_launch_order = v_rand_order.get()
            self.config.human_break_enabled = v_break.get()
            self.config.human_break_work_hours = parsed_break_work
            self.config.human_break_rest_minutes = parsed_break_rest
            self.config.shift_rotation_enabled = v_shift.get()
            self.config.shift_max_concurrent = parsed_shift_max
            self.config.shift_duration_hours = parsed_shift_hrs
            self.config.staggered_interleaved_rotation = v_interleaved.get()
            self.config.anti_ban_jitter_pct = parsed_jitter
            self.config.anti_ban_rejoin_cooldown_sec = parsed_cd
            self.config.anti_ban_burst_max = parsed_burst_max
            self.config.anti_ban_burst_pause_min = parsed_burst_min
            self.config.macro_curved_mouse = v_curved.get()
            self._save_current_config()
            self.log(
                f"🛡 บันทึกการตั้งค่ากันแบนขั้นสุดแล้ว (Preset: {self.config.anti_ban_preset} | Jitter ±{self.config.anti_ban_jitter_pct}% | "
                f"PanicBrake: {'เปิด' if self.config.panic_brake_enabled else 'ปิด'} | "
                f"สุ่มลำดับ: {'เปิด' if self.config.randomize_launch_order else 'ปิด'} | "
                f"พักเบรก: {'เปิด' if self.config.human_break_enabled else 'ปิด'} | "
                f"สลับกะ: {'เปิด' if self.config.shift_rotation_enabled else 'ปิด'} | "
                f"สลับทีละตัว: {'เปิด' if self.config.staggered_interleaved_rotation else 'ปิด'})",
                "success",
            )
            dlg.destroy()

        self._make_btn(foot, "ยกเลิก", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, padx=12, pady=6).pack(side="right")
        self._make_btn(foot, "💾 บันทึกการตั้งค่า", _save_anti_ban, bg=ACCENT_GREEN, hover=ACCENT_GREEN_HOVER, padx=14, pady=6).pack(side="right", padx=(0, 8))

        self._fit_popup_to_screen(dlg, body, min_w=540, min_h=460, pref_w=620, pref_h=620)

    def open_macro_dialog(self) -> None:
        """Popup to capture click points from Roblox windows, add key presses, and configure Macro mode."""
        dlg = tk.Toplevel(self.root)
        dlg.title("ตั้งค่า Macro / Auto-Click — SAAS - Roblox Smart Auto-rejoin & Account System")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="🎯 ตั้งค่าจุด Macro / Auto-Click (ใช้ได้พร้อมกันทุกจอ Roblox)",
            font=(UI_FONT, 11, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text="ระบบเก็บตำแหน่งคลิกเป็น % ของหน้าต่าง จึงทำงานตรงจุดเดียวกันได้ทุกจอแม้ย่อขนาดเรียงไว้",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=540,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        mode_row = tk.Frame(body, bg=BG_CARD)
        mode_row.pack(fill="x", pady=(0, 8))
        tk.Label(mode_row, text="วิธีคลิก:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(side="left")
        v_cmode = tk.StringVar(value=self.config.macro_click_mode)
        self._make_radio(mode_row, "คลิกเมาส์จริง (แนะนำ — คลิกติด Roblox 100%)", v_cmode, "real_click").pack(side="left", padx=(8, 8))
        self._make_radio(mode_row, "ส่งคลิกเบื้องหลัง", v_cmode, "background").pack(side="left")

        pts_holder: List[dict] = [dict(p) for p in self.config.macro_points]

        capture_card = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        capture_card.pack(fill="x", pady=(0, 10))
        cap_in = tk.Frame(capture_card, bg=BG_MAIN)
        cap_in.pack(fill="x", padx=12, pady=10)

        lbl_cap_status = tk.Label(
            cap_in,
            text="กดปุ่มจับตำแหน่ง แล้วนำเมาส์ไปวางบนปุ่มในหน้าต่าง Roblox ภายใน 3 วินาที",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_MAIN,
        )
        lbl_cap_status.pack(anchor="w", pady=(0, 6))

        cap_btns = tk.Frame(cap_in, bg=BG_MAIN)
        cap_btns.pack(fill="x")

        v_delay_ms = tk.StringVar(value="250")
        tk.Label(cap_btns, text="หน่วง(ms):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left", padx=(0, 4))
        tk.Entry(
            cap_btns,
            textvariable=v_delay_ms,
            width=6,
            bg=BG_INPUT,
            fg=FG_TEXT,
            relief="flat",
            font=(UI_FONT, 9),
            justify="center",
        ).pack(side="left", padx=(0, 10))

        list_frame = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        list_frame.pack(fill="both", expand=True, pady=(0, 10))

        def _render_pts() -> None:
            for w in list_frame.winfo_children():
                w.destroy()
            if not pts_holder:
                tk.Label(
                    list_frame,
                    text="ยังไม่มีจุด Macro — กด '🎯 จับจุดคลิก (3 วิ)' หรือ '+ เพิ่มปุ่มคีย์บอร์ด' ด้านบน",
                    font=(UI_FONT, 9),
                    fg=FG_MUTED,
                    bg=BG_MAIN,
                ).pack(pady=16)
                return
            for idx, pt in enumerate(pts_holder):
                row = tk.Frame(list_frame, bg=BG_MAIN)
                row.pack(fill="x", padx=10, pady=4)
                txt = f"{idx + 1}. {pt.get('label', '')}  (หน่วง {pt.get('delay_ms', 250)} ms)"
                tk.Label(row, text=txt, font=(UI_FONT, 9), fg=FG_TEXT, bg=BG_MAIN, anchor="w").pack(side="left", fill="x", expand=True)

                def _del(i: int = idx) -> None:
                    if 0 <= i < len(pts_holder):
                        pts_holder.pop(i)
                        _render_pts()

                self._make_btn(row, "ลบ", _del, bg="#3D1F28", hover=ACCENT_RED_HOVER, font=(UI_FONT, 8), padx=8, pady=2).pack(side="right")

        def _start_capture() -> None:
            try:
                d_ms = max(50, min(5000, int(v_delay_ms.get().strip() or "250")))
            except ValueError:
                d_ms = 250

            def _tick(rem: int) -> None:
                if not dlg.winfo_exists():
                    return
                if rem > 0:
                    lbl_cap_status.configure(text=f"⏳ เอาเมาส์ไปวางบนปุ่มในหน้าต่าง Roblox... ({rem})", fg=ACCENT_AMBER)
                    dlg.after(1000, lambda: _tick(rem - 1))
                else:
                    ok, msg, rx, ry = self.monitor.capture_roblox_cursor_ratio()
                    if ok:
                        pts_holder.append({
                            "action": "click",
                            "rx": round(rx, 4),
                            "ry": round(ry, 4),
                            "label": f"คลิกตำแหน่ง ({int(rx*100)}%, {int(ry*100)}%)",
                            "delay_ms": d_ms,
                        })
                        lbl_cap_status.configure(text=f"✅ {msg}", fg=ACCENT_GREEN_HOVER)
                        _render_pts()
                    else:
                        lbl_cap_status.configure(text=f"⚠ {msg}", fg=ACCENT_RED_HOVER)

            _tick(3)

        v_key_choice = tk.StringVar(value="Space")
        key_opts = ["Space", "E", "F", "R", "Q", "W", "A", "S", "D", "1", "2", "3", "4"]

        def _add_key() -> None:
            try:
                d_ms = max(50, min(5000, int(v_delay_ms.get().strip() or "250")))
            except ValueError:
                d_ms = 250
            k = v_key_choice.get().strip() or "Space"
            pts_holder.append({"action": "key", "key": k, "label": f"กดปุ่ม [{k}]", "delay_ms": d_ms})
            _render_pts()

        self._make_btn(
            cap_btns, "🎯 จับจุดคลิก (3 วิ)", _start_capture, bg=ACCENT_BLUE, hover=ACCENT_BLUE_HOVER, font=(UI_FONT, 8, "bold"), padx=10, pady=4
        ).pack(side="left", padx=(0, 8))

        cb_key = ttk.Combobox(cap_btns, textvariable=v_key_choice, values=key_opts, state="readonly", width=7)
        cb_key.pack(side="left", padx=(0, 4))
        self._make_btn(
            cap_btns, "+ เพิ่มปุ่มคีย์", _add_key, bg=BG_INPUT, hover=ACCENT_TEAL, font=(UI_FONT, 8, "bold"), padx=8, pady=4
        ).pack(side="left")

        _render_pts()

        foot = tk.Frame(body, bg=BG_CARD)
        foot.pack(fill="x", pady=(4, 0))

        def _clear_all() -> None:
            pts_holder.clear()
            _render_pts()

        def _save_macro() -> None:
            self.config.macro_click_mode = v_cmode.get()
            self.config.macro_points = pts_holder[:30]
            self._save_current_config()
            self._refresh_macro_btn_label()
            self.log(f"💾 บันทึก Macro เรียบร้อย ({len(self.config.macro_points)} จุด | โหมด: {self.config.macro_click_mode})", "success")
            dlg.destroy()

        self._make_btn(foot, "ล้างทั้งหมด", _clear_all, bg="#3D1F28", hover=ACCENT_RED_HOVER, padx=10, pady=6).pack(side="left")
        self._make_btn(foot, "ยกเลิก", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, padx=12, pady=6).pack(side="right")
        self._make_btn(foot, "💾 บันทึก Macro", _save_macro, bg=ACCENT_GREEN, hover=ACCENT_GREEN_HOVER, padx=14, pady=6).pack(side="right", padx=(0, 8))

        self._fit_popup_to_screen(dlg, body, min_w=500, min_h=380, pref_w=580, pref_h=440)

    def discover_telegram_chat_id_now(self) -> None:
        """Auto-discover Private Chat / Group / Channel ID via Telegram getUpdates."""
        tok = self.var_tg_token.get().strip()
        if not tok:
            messagebox.showwarning(
                "ยังไม่ได้กรอก Bot Token",
                "กรุณากรอก Bot Token จาก @BotFather ก่อน แล้วกด '🔍 ดึง ID' อีกครั้งครับ\n\n"
                "วิธีสั้นๆ:\n"
                "1. ค้นหา @BotFather ใน Telegram → พิมพ์ /newbot\n"
                "2. ก๊อปปี้ Bot Token มาวางในช่องด้านบน\n"
                "3. ทักหาบอทตัวเอง 1 ข้อความ (หรือเพิ่มบอทเป็น Admin ใน Channel แล้วโพสต์ 1 ข้อความ)\n"
                "4. กดปุ่ม '🔍 ดึง ID'",
            )
            return

        self.log("🔍 กำลังดึง Chat ID / Channel ID จาก Telegram...", "info")

        def _worker() -> None:
            ok, chats, msg = TelegramNotifier.discover_chat_ids(tok)
            if not ok or not chats:
                self.log(f"📨 ดึง Chat ID ไม่พบ: {msg}", "warn")
                self.root.after(0, lambda m=msg: messagebox.showinfo("ยังไม่พบ Chat ID", m))
                return

            def _apply_choices() -> None:
                if len(chats) == 1:
                    cid, label = chats[0]
                    self.var_tg_chat_id.set(cid)
                    self.var_tg_enabled.set(True)
                    self._save_current_config()
                    self.log(f"✅ ดึง Chat ID อัตโนมัติสำเร็จ: {label}", "success")
                    messagebox.showinfo("ดึง Chat ID สำเร็จ", f"ตั้งค่า Chat ID อัตโนมัติแล้ว:\n{label}\n\nลองกด 'ทดสอบส่ง' เพื่อยืนยันได้เลยครับ")
                    return

                picker = tk.Toplevel(self.root)
                picker.title("เลือก Chat ID / Channel ID — Telegram")
                picker.configure(bg=BG_CARD)
                picker.transient(self.root)
                picker.grab_set()
                tk.Label(
                    picker,
                    text="พบหลายห้องแชท/Channel ที่เชื่อมต่อกับบอทนี้ กรุณาเลือกห้องที่ต้องการรับแจ้งเตือน:",
                    font=(UI_FONT, 9, "bold"),
                    fg="#38BDF8",
                    bg=BG_CARD,
                    wraplength=420,
                    justify="left",
                ).pack(anchor="w", padx=14, pady=(12, 8))

                for cid, label in chats[:10]:
                    def _pick(c=cid, lb=label) -> None:
                        self.var_tg_chat_id.set(c)
                        self.var_tg_enabled.set(True)
                        self._save_current_config()
                        self.log(f"✅ เลือก Telegram Chat ID: {lb}", "success")
                        picker.destroy()

                    self._make_btn(
                        picker, label, _pick, bg=BG_INPUT, hover=ACCENT_BLUE, font=(UI_FONT, 9), padx=10, pady=6
                    ).pack(fill="x", padx=14, pady=3)

                self._make_btn(
                    picker, "ปิด", picker.destroy, bg=BG_MAIN, hover=BG_HOVER, padx=12, pady=5
                ).pack(anchor="e", padx=14, pady=(8, 12))

            self.root.after(0, _apply_choices)

        threading.Thread(target=_worker, daemon=True).start()

    def test_telegram_now(self) -> None:
        self._save_current_config()
        tok = self.var_tg_token.get().strip()
        cid = self.var_tg_chat_id.get().strip()
        if not tok or not cid:
            messagebox.showwarning("ข้อมูลไม่ครบ", "กรุณากรอก Bot Token และ Chat ID ก่อนทดสอบส่ง")
            return

        def _worker() -> None:
            ok, msg = self.telegram.send_sync(
                "ทดสอบการเชื่อมต่อ Roblox Auto Rejoiner — พร้อมส่งแจ้งเตือนทุก Action ราย ID แล้ว!",
                bot_token=tok,
                chat_id=cid,
            )
            if ok:
                self.log(f"📨 {msg}", "success")
            else:
                self.log(f"📨 ส่ง Telegram ไม่สำเร็จ: {msg}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    # ── Logging & Status ────────────────────────────────────────────────────────

    def log(self, message: str, level: str = "info") -> None:
        def _append() -> None:
            ts = datetime.now().strftime("%H:%M:%S")
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", f"[{ts}] {message}\n", level)
            # Keep tk.Text bounded (max ~1,200 lines) so long overnight runs never slow down the GUI thread
            try:
                line_cnt = int(str(self.txt_log.index("end-1c")).split(".")[0])
                if line_cnt > 1250:
                    self.txt_log.delete("1.0", f"{line_cnt - 1000}.0")
            except Exception:
                pass
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self.root.after(0, _append)

    def clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _set_run_banner(self, state_text: str, sub_text: str, color: str = FG_TEXT) -> None:
        def _update() -> None:
            self.lbl_run_state.configure(text=state_text, fg=color)
            self.lbl_countdown.configure(text=sub_text)

        self.root.after(0, _update)

    def _update_account_badge(self, username: str, status: str, detail: str) -> None:
        def _apply() -> None:
            lbl = self.account_status_labels.get(username)
            if lbl and lbl.winfo_exists():
                color = STATUS_COLORS.get(status, FG_MUTED)
                lbl.configure(text=f"● {detail}", fg=color)

        self.root.after(0, _apply)

    def _schedule_status_poll(self) -> None:
        self._update_status_bar()
        self.root.after(4000, self._schedule_status_poll)

    def _schedule_idle_status_sync(self) -> None:
        """Continuously detect running/closed Roblox windows per account even when idle."""
        if not self.is_running and self.accounts and not self._idle_sync_busy:
            self._detect_running_statuses_async(log_summary=False)
        self.root.after(8000, self._schedule_idle_status_sync)

    def _detect_running_statuses_async(self, log_summary: bool = False) -> None:
        """Resolve missing UserIDs (via Roblox public API) and match live Roblox windows."""
        if self._idle_sync_busy:
            return
        self._idle_sync_busy = True
        usernames_snapshot = [acc.username for acc in self.accounts]

        def _worker() -> None:
            try:
                # 1. Resolve any missing Username -> UserID via Roblox public API (cached in config)
                missing = [u for u in usernames_snapshot if u and u not in self.config.username_userids]
                if missing:
                    resolved = self.monitor.resolve_usernames_to_userids(missing)
                    if resolved:
                        changed = False
                        for uname, uid in resolved.items():
                            if self._remember_userid(uname, uid):
                                changed = True
                        if changed and log_summary:
                            self.log(
                                f"🔗 ดึงข้อมูล UserID อัตโนมัติสำเร็จ {len(resolved)} ไอดี (พร้อมตรวจจับหน้าต่าง Roblox ที่เปิดอยู่)",
                                "info",
                            )

                # 2. Match all currently running Roblox windows to their exact Username
                online_cnt, verify_cnt, disc_cnt = self._sync_all_states_by_userid(reset_missing_to_idle=True)
                total_live = online_cnt + verify_cnt + disc_cnt
                if log_summary and total_live > 0:
                    parts = []
                    if online_cnt:
                        parts.append(f"ออนไลน์ {online_cnt}")
                    if verify_cnt:
                        parts.append(f"รอยืนยัน Security {verify_cnt}")
                    if disc_cnt:
                        parts.append(f"หลุดจากเกม {disc_cnt}")
                    self.log(
                        f"🔍 ตรวจพบ Roblox ที่รันอยู่แล้ว {total_live} ไอดี ({', '.join(parts)}) — อัปเดตสถานะอัตโนมัติแล้ว",
                        "success",
                    )
            except Exception:
                pass
            finally:
                self._idle_sync_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _schedule_ram_trim(self) -> None:
        """Periodically trim RAM, close 401 Unauthorized zombie loops, and prune stale Roblox logs."""
        now_m = time.monotonic()
        last_prune = getattr(self, "_last_roblox_log_prune_at", 0.0)
        should_prune_logs = (last_prune == 0.0) or ((now_m - last_prune) >= 6 * 3600.0)
        if should_prune_logs:
            self._last_roblox_log_prune_at = now_m
        do_trim = bool(self.var_auto_trim_ram.get())

        def _bg_maint() -> None:
            if do_trim:
                try:
                    _used_gb, _total_gb, mem_pct = self.monitor.get_system_ram_gb()
                except Exception:
                    mem_pct = 100
                trim_min = max(0, min(98, int(getattr(self.config, "ram_trim_min_pct", 75))))
                if mem_pct >= trim_min:
                    self.monitor.trim_roblox_memory(set_low_priority=True)
                cleaned = self.monitor.cleanup_hidden_tray_zombies(min_age_seconds=35.0)
                if cleaned > 0:
                    self.log(f"🧹 ปิดโปรเซส Roblox Tray ค้างเบื้องหลัง {cleaned} ตัว (คืน RAM และกันไฟล์ Log เต็ม)", "info")
            # Always clean logged-out 401 Unauthorized SignalR loop zombies (never touches Security or online games)
            try:
                sec_pids = self._get_security_protected_pids()
                z_closed = self.monitor.cleanup_auth_401_zombies(
                    exclude_pids=sec_pids, min_age_seconds=90.0
                )
                if z_closed:
                    self.log(
                        f"🧹 ปิดจอ Roblox ค้างหลุดล็อกอิน (401 Unauthorized วนลูป) {len(z_closed)} ตัว (PID: {', '.join(str(p) for p in z_closed)}) — คืน RAM และลดสแปมเซิร์ฟเวอร์",
                        "warn",
                    )
            except Exception:
                pass
            if should_prune_logs:
                try:
                    del_cnt, freed_mb = self.monitor.prune_old_roblox_logs(max_age_hours=36.0, max_total_mb=250.0)
                    if del_cnt > 0:
                        self.log(
                            f"🗂 ลบไฟล์ Log Roblox เก่าที่ไม่ใช้งานแล้ว {del_cnt} ไฟล์ (คืนพื้นที่ {freed_mb:.1f} MB)",
                            "info",
                        )
                except Exception:
                    pass

        threading.Thread(target=_bg_maint, daemon=True).start()
        self.root.after(60000, self._schedule_ram_trim)

    def _refresh_license_banner(self) -> None:
        """Update the License Key status & expiry badge in the top bar."""
        def _apply() -> None:
            if not hasattr(self, "lbl_license_status"):
                return
            if not self.license_client.is_enforced:
                self.lbl_license_status.configure(text="● โหมดใช้งานในเครื่อง", fg=ACCENT_GREEN_HOVER)
                return
            info = self.license_info
            if info is None:
                if self.config.license_key:
                    self.lbl_license_status.configure(text="● กำลังตรวจสอบวันหมดอายุ...", fg=ACCENT_AMBER)
                else:
                    self.lbl_license_status.configure(text="● กรุณาใส่ License Key เพื่อเปิดใช้งาน", fg=ACCENT_RED_HOVER)
                return
            if info.ok and not info.is_expired_now():
                exp_str = info.format_expiry_local()
                color = ACCENT_AMBER if info.days_left <= 3 else ACCENT_GREEN_HOVER
                self.lbl_license_status.configure(
                    text=f"● ใช้งานได้ | เหลือ {info.days_left} วัน (หมดอายุ: {exp_str})",
                    fg=color,
                )
            else:
                reason = "หมดอายุแล้ว" if (info.ok and info.is_expired_now()) else (info.message or "License ไม่ถูกต้อง")
                if len(reason) > 48:
                    reason = reason[:45] + "..."
                self.lbl_license_status.configure(text=f"● {reason}", fg=ACCENT_RED_HOVER)

        self.root.after(0, _apply)

    def _verify_license_async(self, prompt_if_invalid: bool = False) -> None:
        """Verify saved License Key against server in background and update expiry badge."""
        if not self.license_client.is_enforced or self._license_verify_busy:
            self._refresh_license_banner()
            return
        key = self.var_license_key.get().strip().upper() or self.config.license_key
        if not key:
            self.license_info = LicenseVerifyResult(ok=False, message="ยังไม่ได้ใส่ License Key")
            self._refresh_license_banner()
            if prompt_if_invalid:
                self.log("🔑 กรุณาใส่ License Key ในแถบด้านบนแล้วกด 'ยืนยัน Key' เพื่อเปิดใช้งาน", "warn")
            return

        self._license_verify_busy = True
        self.lbl_license_status.configure(text="● กำลังตรวจสอบ License Key...", fg=ACCENT_BLUE_HOVER)

        def _worker() -> None:
            try:
                res = self.license_client.verify(key)
                self.license_info = res
                self._refresh_license_banner()
                if res.ok and not res.is_expired_now():
                    exp_str = res.format_expiry_local()
                    self.log(
                        f"🔑 ตรวจสอบ License สำเร็จ | เหลือ {res.days_left} วัน (หมดอายุ: {exp_str})",
                        "success",
                    )
                    if res.latest_release and is_newer_version(res.latest_release.version):
                        rel = res.latest_release
                        self.root.after(0, lambda v=rel.version: self._highlight_update_button(v))
                        self.log(
                            f"🆕 พบเวอร์ชันใหม่ v{rel.version} — กดปุ่ม 'อัปเดต' ด้านบนเพื่อดาวน์โหลดและติดตั้งอัตโนมัติ",
                            "warn",
                        )
                else:
                    msg = "License หมดอายุแล้ว กรุณาต่ออายุ" if (res.ok and res.is_expired_now()) else res.message
                    self.log(f"⛔ ตรวจสอบ License ไม่ผ่าน: {msg}", "error")
                    if prompt_if_invalid:
                        self.root.after(200, lambda: self.open_license_dialog(force_modal=False))
            finally:
                self._license_verify_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def verify_license_from_bar(self) -> None:
        key = self.var_license_key.get().strip().upper()
        self.var_license_key.set(key)
        self.config.license_key = key
        save_config(self.config)
        if not key:
            messagebox.showwarning("ยังไม่ได้กรอก License Key", "กรุณาวาง License Key ในช่องก่อนกดยืนยันครับ")
            return
        self._verify_license_async(prompt_if_invalid=False)

    def _ensure_roblox_player_installed(self) -> bool:
        """Verify Roblox Player is installed on this PC; offer 1-click official installer if missing."""
        if self.monitor.is_roblox_player_installed():
            return True
        self.log("⚠ ไม่พบตัวเกม Roblox Player (roblox-player:) บนเครื่องนี้", "warn")
        ask = messagebox.askyesno(
            "ไม่พบตัวเกม Roblox Player บนเครื่องนี้",
            "เครื่องนี้ยังไม่ได้ติดตั้งตัวเกม Roblox Player (เวอร์ชันเว็บจาก roblox.com)\n"
            "จึงขึ้นแจ้งเตือน 'Get an app to open this roblox-player link'\n\n"
            "ต้องการให้โปรแกรมดาวน์โหลดและเปิดตัวติดตั้ง Roblox Player ให้อัตโนมัติเลยหรือไม่?",
        )
        if ask:
            self.log("⬇ กำลังดาวน์โหลดตัวติดตั้ง Roblox Player...", "info")

            def _dl() -> None:
                ok, msg = self.monitor.download_and_launch_roblox_installer()
                if ok:
                    self.log(f"✅ {msg} — ติดตั้งเสร็จแล้วกดเริ่มทำงานใหม่อีกครั้งได้เลยครับ", "success")
                else:
                    self.log(f"❌ {msg}", "error")
                    self.root.after(0, lambda: messagebox.showerror("โหลด Roblox ไม่สำเร็จ", msg))

            threading.Thread(target=_dl, daemon=True).start()
        return False

    def _ensure_valid_license_for_run(self) -> bool:
        """Gate automation start on a valid, non-expired License Key."""
        if not self.license_client.is_enforced:
            return True

        typed_key = self.var_license_key.get().strip().upper()
        if typed_key and typed_key != self.config.license_key:
            self.config.license_key = typed_key
            save_config(self.config)
            self.license_info = None

        key = self.config.license_key
        if not key:
            messagebox.showwarning(
                "ต้องยืนยัน License Key",
                "กรุณาใส่ License Key แล้วกด 'ยืนยัน Key' ก่อนเริ่มทำงานครับ\n"
                "(สามารถรับสิทธิ์ทดลองใช้งานฟรี 7 วันได้ที่หน้าเว็บ)",
            )
            self.open_license_dialog(force_modal=False)
            return False

        # Re-verify synchronously if not yet verified or locally expired
        if self.license_info is None or not self.license_info.ok or self.license_info.is_expired_now():
            res = self.license_client.verify(key)
            self.license_info = res
            self._refresh_license_banner()

        if not self.license_info.ok or self.license_info.is_expired_now():
            reason = (
                "License Key ของคุณหมดอายุแล้ว กรุณาเติมวันใช้งานเพิ่มเติม"
                if (self.license_info.ok and self.license_info.is_expired_now())
                else self.license_info.message
            )
            self.log(f"⛔ ไม่สามารถเริ่มทำงานได้: {reason}", "error")
            messagebox.showerror("License ไม่สามารถใช้งานได้", reason)
            self.open_license_dialog(force_modal=False)
            return False

        return True

    def _schedule_license_heartbeat(self) -> None:
        """Re-verify License Key every 6 hours (±20m jitter) to stay well within Cloudflare Free 100k req/day at 1,000+ users."""
        if self.license_client.is_enforced and self.config.license_key:
            def _hb() -> None:
                res = self.license_client.verify(self.config.license_key)
                self.license_info = res
                self._refresh_license_banner()
                if not res.ok or res.is_expired_now():
                    reason = "License หมดอายุแล้ว กรุณาต่ออายุ" if (res.ok and res.is_expired_now()) else res.message
                    self.root.after(0, lambda m=reason: self._on_license_revoked(m))
                elif res.latest_release and is_newer_version(res.latest_release.version):
                    rel = res.latest_release
                    self.root.after(0, lambda v=rel.version: self._highlight_update_button(v))
                    self.log(
                        f"🆕 พบเวอร์ชันใหม่ v{rel.version} — กดปุ่ม 'อัปเดต' ด้านบนเพื่อดาวน์โหลดและติดตั้งอัตโนมัติ",
                        "warn",
                    )
            threading.Thread(target=_hb, daemon=True).start()
        next_ms = int((6 * 3600 + random.uniform(-1200, 1200)) * 1000)
        self.root.after(next_ms, self._schedule_license_heartbeat)

    def _update_account_buttons(self) -> None:
        if not hasattr(self, "btn_account_login"):
            return
        logged_in = self.account_client.is_logged_in
        self._ui_btn_logged_in = logged_in
        if logged_in:
            uname = (self.account_client.display_name or "").strip() or "สมาชิก"
            short = uname if len(uname) <= 22 else f"{uname[:19]}..."
            self.btn_account_login.configure(text=f"👤 {short}", bg="#174E3E")
        else:
            self.btn_account_login.configure(text="👤 เข้าสู่ระบบ", bg="#1E3A5F")

    def _apply_license_key_from_hub(self, key: str) -> None:
        clean = (key or "").strip().upper()
        if not clean:
            return
        self.config.license_key = clean
        self.var_license_key.set(clean)
        save_config(self.config)
        self._verify_license_async(prompt_if_invalid=False)

    def _apply_restored_cloud_config(self, restored_cfg: AppConfig, notes: List[str]) -> None:
        self.config = restored_cfg
        self._retesting_banned_accounts.clear()
        # Clear existing checkbox vars so refresh_accounts applies restored_cfg.selected_usernames
        self.account_vars = {}
        self.license_client = LicenseClient(self.config.license_api_url)
        self.account_client.set_api_base_url(self.config.license_api_url)
        save_config(self.config)
        self._apply_config_to_ui()
        self._update_ram_path_indicator()
        self.telegram.configure(
            self.config.telegram_enabled,
            self.config.telegram_bot_token,
            self.config.telegram_chat_id,
            self.config.telegram_notify_mode,
            silent_normal=self.config.telegram_silent_normal,
            mini_app_name=self.config.telegram_mini_app_name,
        )
        for n in notes:
            self.log(f"☁️ {n}", "success")
        if self.controller.get_status().connected:
            self.refresh_accounts()
        else:
            self._auto_launch_ram_if_needed()
            self.root.after(1800, lambda: self.refresh_accounts(initial=True, retry_left=4))

    def _get_live_config_for_sync(self) -> AppConfig:
        try:
            cfg = self._read_settings_from_ui()
            self.config = cfg
            return cfg
        except Exception:
            return self.config

    @staticmethod
    def _make_discord_icon(size: int = 16):
        """Render a crisp white Discord emblem icon via Pillow (zero external asset needed)."""
        try:
            from PIL import Image, ImageDraw, ImageTk

            s = size * 2
            im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((2, 6, s - 3, s - 7), radius=s // 4, fill=(255, 255, 255, 255))
            d.polygon([(5, s - 9), (9, s - 4), (12, s - 9)], fill=(255, 255, 255, 255))
            d.polygon([(s - 6, s - 9), (s - 10, s - 4), (s - 13, s - 9)], fill=(255, 255, 255, 255))
            er = max(2, s // 10)
            cy = s // 2
            d.ellipse((s // 3 - er, cy - er, s // 3 + er, cy + er), fill=(88, 101, 242, 255))
            d.ellipse((2 * s // 3 - er, cy - er, 2 * s // 3 + er, cy + er), fill=(88, 101, 242, 255))
            im = im.resize((size, size), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(im)
        except Exception:
            return None

    def open_discord_link_dialog(self) -> None:
        """Require SAAS login, check Discord link status; show code only if unlinked or requested."""
        if not self._require_saas_login("💬 เชื่อมบัญชี Discord"):
            return

        discord_url = "https://discord.gg/uqB98J8DM"
        dlg = tk.Toplevel(self.root)
        dlg.title("💬 เชื่อมบัญชี SAAS ↔ Discord")
        dlg.configure(bg=BG_CARD)
        dlg.geometry("470x220")
        dlg.resizable(False, False)
        dlg.transient(self.root)

        tk.Label(
            dlg,
            text="💬 เชื่อมบัญชี SAAS ↔ Discord",
            font=(UI_FONT, 12, "bold"),
            fg="#FFFFFF",
            bg=BG_CARD,
        ).pack(anchor="w", padx=18, pady=(14, 4))

        lbl_status = tk.Label(
            dlg,
            text="⏳ กำลังตรวจสอบสถานะการเชื่อม Discord...",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            justify="left",
        )
        lbl_status.pack(anchor="w", padx=18, pady=(0, 10))

        code_box = tk.Frame(dlg, bg=BG_INPUT, highlightbackground="#5865F2", highlightthickness=1)
        var_code = tk.StringVar(value="--------")
        tk.Label(
            code_box,
            text="รหัสเชื่อมบัญชี 8 หลัก (อายุ 10 นาที):",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_INPUT,
        ).pack(anchor="w", padx=12, pady=(8, 2))
        tk.Label(
            code_box,
            textvariable=var_code,
            font=("Consolas", 18, "bold"),
            fg="#A5B4FC",
            bg=BG_INPUT,
        ).pack(anchor="w", padx=12, pady=(0, 10))

        btn_row = tk.Frame(dlg, bg=BG_CARD)
        btn_row.pack(fill="x", padx=18, pady=(0, 10))

        lbl_hint = tk.Label(
            dlg,
            text="วิธีใช้: เข้า Discord Server → ห้อง #link-account → กด '🔗 กรอกรหัสเชื่อม 8 หลัก'",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        )

        def _copy_code() -> None:
            val = var_code.get().strip()
            if not val or val == "--------":
                return
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(val)
                self.root.update()
            except Exception:
                pass
            self.log(f"📋 คัดลอกรหัสเชื่อม Discord แล้ว: {val}", "success")
            lbl_status.configure(text=f"📋 คัดลอกรหัส {val} แล้ว — นำไปวางในห้อง #link-account ได้เลย", fg=ACCENT_GREEN_HOVER)

        def _show_code_ui(code: str, linked_name: str) -> None:
            if not dlg.winfo_exists():
                return
            if not code_box.winfo_ismapped():
                code_box.pack(fill="x", padx=18, pady=(0, 12), before=btn_row)
            if not btn_copy.winfo_ismapped():
                btn_copy.pack(side="left", padx=(0, 8), before=btn_discord)
            if not lbl_hint.winfo_ismapped():
                lbl_hint.pack(anchor="w", padx=18, pady=(4, 0))
            dlg.geometry("470x320")
            if code:
                var_code.set(code)
            if linked_name:
                lbl_status.configure(
                    text=f"✅ เชื่อมแล้วกับ Discord: {linked_name} (สร้างรหัสใหม่ให้แล้ว)",
                    fg=ACCENT_GREEN_HOVER,
                )
            else:
                lbl_status.configure(
                    text="นำรหัส 8 หลักด้านล่างไปกดปุ่ม 🔗 ในห้อง #link-account ของ Discord",
                    fg="#E2E8F0",
                )

        def _show_linked_ui(linked_name: str) -> None:
            if not dlg.winfo_exists():
                return
            code_box.pack_forget()
            btn_copy.pack_forget()
            lbl_hint.pack_forget()
            dlg.geometry("470x190")
            lbl_status.configure(
                text=f"✅ บัญชีนี้เชื่อมกับ Discord แล้ว ({linked_name or 'สมาชิก'})",
                fg=ACCENT_GREEN_HOVER,
            )

        def _gen_code() -> None:
            btn_gen.configure(state="disabled")
            lbl_status.configure(text="⏳ กำลังสร้างรหัสเชื่อม 8 หลัก...", fg=FG_MUTED)

            def _bg() -> None:
                try:
                    st = self.account_client.get_discord_link_status()
                    res = self.account_client.create_discord_link_code()
                    code = str(res.get("code") or "")
                    linked_name = str(st.get("discord_username") or "")

                    def _ui() -> None:
                        if not dlg.winfo_exists():
                            return
                        btn_gen.configure(state="normal")
                        _show_code_ui(code, linked_name)

                    self.root.after(0, _ui)
                except Exception as exc:
                    err_s = str(exc)[:120]
                    self.root.after(
                        0,
                        lambda: dlg.winfo_exists()
                        and (
                            btn_gen.configure(state="normal"),
                            lbl_status.configure(text=f"❌ สร้างรหัสไม่สำเร็จ: {err_s}", fg=ACCENT_RED_HOVER),
                        ),
                    )

            threading.Thread(target=_bg, daemon=True).start()

        def _init_status() -> None:
            btn_gen.configure(state="disabled")

            def _bg() -> None:
                try:
                    st = self.account_client.get_discord_link_status()
                    linked = bool(st.get("linked"))
                    linked_name = str(st.get("discord_username") or "")
                    if linked or linked_name:
                        def _ui_linked() -> None:
                            if not dlg.winfo_exists():
                                return
                            btn_gen.configure(state="normal")
                            _show_linked_ui(linked_name)
                        self.root.after(0, _ui_linked)
                        return

                    res = self.account_client.create_discord_link_code()
                    code = str(res.get("code") or "")

                    def _ui_unlinked() -> None:
                        if not dlg.winfo_exists():
                            return
                        btn_gen.configure(state="normal")
                        _show_code_ui(code, "")

                    self.root.after(0, _ui_unlinked)
                except Exception as exc:
                    err_s = str(exc)[:120]
                    self.root.after(
                        0,
                        lambda: dlg.winfo_exists()
                        and (
                            btn_gen.configure(state="normal"),
                            lbl_status.configure(text=f"❌ ตรวจสอบสถานะไม่สำเร็จ: {err_s}", fg=ACCENT_RED_HOVER),
                        ),
                    )

            threading.Thread(target=_bg, daemon=True).start()

        btn_gen = self._make_btn(btn_row, "🔑 ขอรหัสใหม่", _gen_code, bg="#5865F2", hover="#4752C4", font=(UI_FONT, 9, "bold"), padx=10, pady=5)
        btn_gen.pack(side="left", padx=(0, 8))
        btn_copy = self._make_btn(btn_row, "📋 คัดลอกรหัส", _copy_code, bg="#174E3E", hover=ACCENT_GREEN, font=(UI_FONT, 9, "bold"), padx=10, pady=5)
        btn_discord = self._make_btn(btn_row, "💬 เข้า Discord", lambda: webbrowser.open(discord_url), bg="#263B52", hover=ACCENT_BLUE, font=(UI_FONT, 9, "bold"), padx=10, pady=5)
        btn_discord.pack(side="left")

        _init_status()

    def open_account_hub_dialog(self, initial_tab: str = "account") -> None:
        if self._account_hub_dlg and self._account_hub_dlg.dlg.winfo_exists():
            self._account_hub_dlg.focus_tab(initial_tab)
            self._account_hub_dlg.dlg.lift()
            return
        self._account_hub_dlg = AccountHubDialog(
            root=self.root,
            account_client=self.account_client,
            current_hwid=self.license_client.hwid,
            get_config=self._get_live_config_for_sync,
            apply_license_key=self._apply_license_key_from_hub,
            apply_restored_config=self._apply_restored_cloud_config,
            on_auth_changed=self._update_account_buttons,
            log_fn=self.log,
            initial_tab=initial_tab,
            passphrase_cache=self._cloud_passphrase_cache,
        )

    def _on_license_revoked(self, reason: str) -> None:
        self.stop_work()
        self._refresh_license_banner()
        self.log(f"⛔ License ไม่สามารถใช้งานต่อได้: {reason}", "error")
        messagebox.showerror("License หมดอายุหรือถูกระงับ", reason)
        self.open_license_dialog(force_modal=False)

    def open_license_dialog(self, force_modal: bool = False) -> None:
        """Dialog to enter/verify License Key, inspect HWID, and check GitHub Releases updates."""
        dlg = tk.Toplevel(self.root)
        dlg.title("จัดการ License Key & อัปเดตเวอร์ชัน")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text=f"License & Auto-Updater (v{APP_VERSION})",
            font=(UI_FONT, 11, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 6))

        tk.Label(
            body,
            text=f"HWID เครื่องนี้: {self.license_client.hwid}",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 10))

        v_url = tk.StringVar(value=self.license_client.api_base_url)
        v_key = tk.StringVar(value=self.config.license_key)

        grid = tk.Frame(body, bg=BG_CARD)
        grid.pack(fill="x")
        grid.grid_columnconfigure(1, weight=1)

        tk.Label(grid, text="Server URL:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).grid(row=0, column=0, sticky="w", pady=4)
        tk.Entry(
            grid, textvariable=v_url, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT,
            relief="flat", font=(MONO_FONT, 9), highlightbackground=BORDER, highlightthickness=1,
        ).grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=4, ipady=3)

        tk.Label(grid, text="License Key:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).grid(row=1, column=0, sticky="w", pady=4)
        key_row = tk.Frame(grid, bg=BG_CARD)
        key_row.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=4)
        tk.Entry(
            key_row, textvariable=v_key, bg=BG_INPUT, fg=FG_TEXT, insertbackground=FG_TEXT,
            relief="flat", font=(MONO_FONT, 10, "bold"), highlightbackground=BORDER, highlightthickness=1,
        ).pack(side="left", fill="x", expand=True, ipady=3)

        def _paste_dialog_key() -> None:
            clip = self._read_clipboard_text().strip().upper()
            if clip:
                v_key.set(clip)

        self._make_btn(key_row, "วาง Key", _paste_dialog_key, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 8, "bold"), padx=8, pady=3).pack(side="left", padx=(6, 0))

        lbl_msg = tk.Label(body, text="", font=(UI_FONT, 9), fg=FG_MUTED, bg=BG_CARD, anchor="w", wraplength=470, justify="left")
        lbl_msg.pack(fill="x", pady=(10, 8))

        btn_row = tk.Frame(body, bg=BG_CARD)
        btn_row.pack(fill="x", pady=(6, 0))

        def _verify_now() -> None:
            url = v_url.get().strip().rstrip("/")
            key = v_key.get().strip().upper()
            self.config.license_api_url = url
            self.config.license_key = key
            self.var_license_key.set(key)
            self.license_client = LicenseClient(url)
            self.account_client.set_api_base_url(url)
            save_config(self.config)

            if not url:
                self.license_info = LicenseVerifyResult(ok=True, message="Local Dev Mode")
                self._refresh_license_banner()
                lbl_msg.configure(text="บันทึกแล้ว (โหมดใช้งานในเครื่อง — ยังไม่ได้เชื่อม Server URL)", fg=ACCENT_GREEN_HOVER)
                if not force_modal:
                    dlg.after(800, dlg.destroy)
                return

            lbl_msg.configure(text="กำลังตรวจสอบ License Key กับเซิร์ฟเวอร์...", fg=ACCENT_BLUE_HOVER)

            def _worker() -> None:
                res = self.license_client.verify(key)
                self.license_info = res
                self._refresh_license_banner()

                def _done() -> None:
                    if not dlg.winfo_exists():
                        return
                    if res.ok and not res.is_expired_now():
                        exp_str = res.format_expiry_local()
                        update_note = ""
                        if res.latest_release and is_newer_version(res.latest_release.version):
                            update_note = f"\n🆕 มีเวอร์ชันใหม่ v{res.latest_release.version} พร้อมดาวน์โหลด!"
                        lbl_msg.configure(
                            text=f"✅ ยืนยันสำเร็จ! เหลือวันใช้งานอีก {res.days_left} วัน (หมดอายุ: {exp_str}){update_note}",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        self.log(f"✅ ตรวจสอบ License สำเร็จ (เหลือ {res.days_left} วัน | หมดอายุ: {exp_str})", "success")
                        if res.latest_release and is_newer_version(res.latest_release.version):
                            self._highlight_update_button(res.latest_release.version)
                            if messagebox.askyesno(
                                "พบเวอร์ชันใหม่",
                                f"พบเวอร์ชันใหม่ v{res.latest_release.version} (ปัจจุบัน v{APP_VERSION})\n\n"
                                f"{res.latest_release.changelog}\n\nต้องการเปิดหน้าต่างอัปเดตอัตโนมัติตอนนี้หรือไม่?",
                            ):
                                dlg.destroy()
                                self.root.after(100, self.open_update_dialog)
                                return
                        dlg.after(900, dlg.destroy)
                    else:
                        msg = "License หมดอายุแล้ว กรุณาต่ออายุ" if (res.ok and res.is_expired_now()) else res.message
                        lbl_msg.configure(text=f"❌ {msg}", fg=ACCENT_RED_HOVER)

                self.root.after(0, _done)

            threading.Thread(target=_worker, daemon=True).start()

        self._make_btn(btn_row, "ยืนยัน & บันทึก Key", _verify_now, bg=ACCENT_GREEN, hover=ACCENT_GREEN_HOVER, padx=14, pady=6).pack(side="left")
        if self.license_client.api_base_url:
            self._make_btn(
                btn_row,
                "👤 เข้าสู่ระบบ / เติมวันในโปรแกรม",
                lambda: (dlg.destroy(), self.open_account_hub_dialog("account")),
                bg="#1D4E6B",
                hover=ACCENT_BLUE,
                padx=12,
                pady=6,
            ).pack(side="left", padx=(8, 0))
            self._make_btn(
                btn_row,
                "เปิดเว็บเติมวัน",
                lambda: self.license_client.open_portal("/topup"),
                bg=ACCENT_BLUE,
                hover=ACCENT_BLUE_HOVER,
                padx=12,
                pady=6,
            ).pack(side="left", padx=(8, 0))
        if not force_modal:
            self._make_btn(btn_row, "ปิด", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, padx=12, pady=6).pack(side="right")
        else:
            dlg.protocol("WM_DELETE_WINDOW", self._on_close)
        self._fit_popup_to_screen(dlg, body, min_w=460, min_h=280, pref_w=540, pref_h=320)

    def _highlight_update_button(self, new_version: str) -> None:
        if hasattr(self, "btn_check_update") and self.btn_check_update.winfo_exists():
            self.btn_check_update.configure(
                text=f"อัปเดต v{new_version}",
                bg=ACCENT_AMBER,
                activebackground="#F5B041",
            )

    def _launch_installer_and_exit(self, installer_path: Path) -> None:
        """
        Spawn a detached PowerShell helper that waits for this process to exit,
        runs the downloaded Inno Setup installer silently, and relaunches the updated app.
        """
        import subprocess
        import sys

        updates_dir = get_config_dir() / "updates"
        updates_dir.mkdir(parents=True, exist_ok=True)
        ps_path = updates_dir / "apply_update.ps1"

        current_pid = os.getpid()
        if getattr(sys, "frozen", False):
            relaunch_exe = str(Path(sys.executable).resolve())
            install_dir = str(Path(sys.executable).resolve().parent)
        else:
            install_dir = str(
                Path(os.environ.get("LOCALAPPDATA", ""))
                / "Programs"
                / "RobloxAutoRejoiner"
            )
            relaunch_exe = str(Path(install_dir) / "RobloxAutoRejoiner.exe")

        is_all_users = "program files" in install_dir.lower()
        scope_flag = "/ALLUSERS" if is_all_users else "/CURRENTUSER"

        inst_esc = str(installer_path).replace("'", "''")
        exe_esc = relaunch_exe.replace("'", "''")
        dir_esc = install_dir.replace("'", "''")
        log_esc = str(updates_dir / "update.log").replace("'", "''")
        ps_code = (
            "$ErrorActionPreference = 'Continue'\n"
            f"$logFile = '{log_esc}'\n"
            "function Write-Log($m) { Add-Content -Path $logFile -Value ((Get-Date -Format 'HH:mm:ss') + ' ' + $m) -Encoding UTF8 }\n"
            "Set-Content -Path $logFile -Value '=== Auto-Update Started ===' -Encoding UTF8\n"
            f"$oldPid = {current_pid}\n"
            "$deadline = (Get-Date).AddSeconds(12)\n"
            "while ((Get-Date) -lt $deadline) {\n"
            "    if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }\n"
            "    Start-Sleep -Milliseconds 300\n"
            "}\n"
            "if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) {\n"
            "    Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue\n"
            "    Start-Sleep -Milliseconds 600\n"
            "}\n"
            "# Also stop any duplicate/hidden RobloxAutoRejoiner.exe processes before replacing files\n"
            "$allOld = Get-Process -Name 'RobloxAutoRejoiner' -ErrorAction SilentlyContinue\n"
            "if ($allOld) {\n"
            "    foreach ($op in $allOld) {\n"
            "        Write-Log ('Stopping leftover process PID=' + $op.Id)\n"
            "        Stop-Process -Id $op.Id -Force -ErrorAction SilentlyContinue\n"
            "    }\n"
            "    Start-Sleep -Milliseconds 700\n"
            "}\n"
            "Write-Log 'Old process(es) exited. Launching installer...'\n"
            f"$setup = '{inst_esc}'\n"
            f"$argsList = @('/SP-', '/SILENT', '/SUPPRESSMSGBOXES', '{scope_flag}', '/DIR=\"{dir_esc}\"', '/CLOSEAPPLICATIONS', '/FORCECLOSEAPPLICATIONS', '/NORESTART')\n"
            "Write-Log ('Setup args: ' + ($argsList -join ' '))\n"
            "try {\n"
            "    $p = Start-Process -FilePath $setup -ArgumentList $argsList -PassThru\n"
            "    if (-not $p.WaitForExit(180000)) {\n"
            "        Write-Log 'Installer timed out after 180s — killing setup and any stuck app process'\n"
            "        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue\n"
            "        Get-Process -Name 'RobloxAutoRejoiner' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue\n"
            "    } else {\n"
            "        Write-Log ('Installer exited with code: ' + $p.ExitCode)\n"
            "    }\n"
            "} catch {\n"
            "    Write-Log ('Installer error: ' + $_.Exception.Message)\n"
            "}\n"
            "Start-Sleep -Milliseconds 800\n"
            "$candidates = @(\n"
            f"    '{exe_esc}',\n"
            '    (Join-Path $env:LOCALAPPDATA "Programs\\RobloxAutoRejoiner\\RobloxAutoRejoiner.exe"),\n'
            '    (Join-Path $env:ProgramFiles "RobloxAutoRejoiner\\RobloxAutoRejoiner.exe")\n'
            ")\n"
            "foreach ($c in $candidates) {\n"
            "    if ($c -and (Test-Path $c)) {\n"
            "        $workDir = Split-Path -Parent $c\n"
            "        Write-Log ('Relaunching: ' + $c + ' (cwd=' + $workDir + ')')\n"
            "        Start-Process -FilePath $c -WorkingDirectory $workDir\n"
            "        break\n"
            "    }\n"
            "}\n"
        )
        ps_path.write_text(ps_code, encoding="utf-8")

        # Note: NEVER combine DETACHED_PROCESS with CREATE_NO_WINDOW on Windows (mutually exclusive!)
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        CREATE_NO_WINDOW = 0x08000000
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(ps_path),
            ],
            cwd=str(updates_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
            close_fds=True,
        )

        # Save config, stop workers cleanly, and exit so Setup.exe can replace files immediately
        try:
            self.stop_event.set()
            self._save_current_config()
            self.telegram.close()
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def open_update_dialog(self) -> None:
        """Check latest release, download Setup.exe with progress bar, close app, and auto-install."""
        dlg = tk.Toplevel(self.root)
        dlg.title("อัปเดตโปรแกรมอัตโนมัติ — SAAS - Roblox Smart Auto-rejoin & Account System")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="🚀 อัปเดตโปรแกรมอัตโนมัติ (Auto-Updater)",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text=f"เวอร์ชันปัจจุบันบนเครื่องนี้: v{APP_VERSION}",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 10))

        info_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        info_box.pack(fill="both", expand=True, pady=(0, 10))

        lbl_ver = tk.Label(
            info_box,
            text="กำลังตรวจสอบเวอร์ชันล่าสุดจากเซิร์ฟเวอร์...",
            font=(UI_FONT, 10, "bold"),
            fg=ACCENT_BLUE_HOVER,
            bg=BG_MAIN,
            anchor="w",
        )
        lbl_ver.pack(fill="x", padx=12, pady=(10, 4))

        lbl_log = tk.Label(
            info_box,
            text="",
            font=(UI_FONT, 9),
            fg=FG_TEXT,
            bg=BG_MAIN,
            justify="left",
            anchor="nw",
            wraplength=475,
        )
        lbl_log.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        prog_var = tk.DoubleVar(value=0.0)
        prog_bar = ttk.Progressbar(body, variable=prog_var, maximum=100.0, mode="determinate")
        prog_bar.pack(fill="x", pady=(0, 4))

        lbl_progress = tk.Label(body, text="พร้อมตรวจสอบอัปเดต", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD, anchor="w")
        lbl_progress.pack(fill="x", pady=(0, 10))

        btn_row = tk.Frame(body, bg=BG_CARD)
        btn_row.pack(fill="x")

        state_box: Dict[str, object] = {"release": None, "downloading": False, "cancelled": False}

        def _on_close_dlg() -> None:
            state_box["cancelled"] = True
            if dlg.winfo_exists():
                dlg.destroy()

        dlg.protocol("WM_DELETE_WINDOW", _on_close_dlg)

        def _start_download_and_install() -> None:
            rel = state_box.get("release")
            if not isinstance(rel, ReleaseInfo) or state_box["downloading"]:
                return
            if self.is_running:
                if not messagebox.askyesno(
                    "กำลังทำงานอยู่",
                    "โปรแกรมกำลังรันเฝ้าระวังอยู่ การอัปเดตจะปิดโปรแกรมนี้ชั่วคราว (หน้าต่าง Roblox ที่เปิดอยู่จะไม่ถูกปิด)\nต้องการดำเนินการอัปเดตต่อหรือไม่?",
                    parent=dlg,
                ):
                    return

            state_box["downloading"] = True
            state_box["cancelled"] = False
            btn_install.configure(state="disabled", text="กำลังดาวน์โหลด...")
            btn_recheck.configure(state="disabled")
            prog_var.set(0.0)
            lbl_progress.configure(text="กำลังเชื่อมต่อและดาวน์โหลดไฟล์ตัวติดตั้ง...", fg=ACCENT_BLUE_HOVER)

            updates_dir = get_config_dir() / "updates"
            dest = updates_dir / f"RobloxAutoRejoiner_Setup_v{rel.version}.exe"

            def _progress(dl: int, total: int) -> None:
                def _ui() -> None:
                    if not dlg.winfo_exists():
                        return
                    dl_mb = dl / (1024 * 1024)
                    if total > 0:
                        pct = min(100.0, (dl * 100.0) / total)
                        tot_mb = total / (1024 * 1024)
                        prog_var.set(pct)
                        lbl_progress.configure(
                            text=f"กำลังดาวน์โหลด Setup.exe... {dl_mb:.2f} / {tot_mb:.2f} MB ({pct:.0f}%)",
                            fg=ACCENT_BLUE_HOVER,
                        )
                    else:
                        lbl_progress.configure(
                            text=f"กำลังดาวน์โหลด Setup.exe... {dl_mb:.2f} MB",
                            fg=ACCENT_BLUE_HOVER,
                        )
                self.root.after(0, _ui)

            def _worker() -> None:
                ok, res_msg = self.license_client.download_installer(
                    download_url=rel.download_url,
                    dest_path=dest,
                    expected_sha256=rel.sha256,
                    progress_cb=_progress,
                    cancel_check=lambda: bool(state_box["cancelled"]),
                )

                def _finish() -> None:
                    state_box["downloading"] = False
                    if not ok:
                        if dlg.winfo_exists():
                            btn_install.configure(state="normal", text="ดาวน์โหลด & ติดตั้งอัปเดตอัตโนมัติ")
                            btn_recheck.configure(state="normal")
                            lbl_progress.configure(text=f"❌ {res_msg}", fg=ACCENT_RED_HOVER)
                        self.log(f"❌ อัปเดตไม่สำเร็จ: {res_msg}", "error")
                        return

                    if dlg.winfo_exists():
                        prog_var.set(100.0)
                        lbl_progress.configure(
                            text="✅ ดาวน์โหลดเสร็จแล้ว! กำลังปิดโปรแกรมเดิมและติดตั้งอัปเดตอัตโนมัติ...",
                            fg=ACCENT_GREEN_HOVER,
                        )
                    self.log(f"🚀 ดาวน์โหลดตัวอัปเดต v{rel.version} สำเร็จ — กำลังปิดโปรแกรมและติดตั้งอัตโนมัติ...", "success")
                    self.root.after(500, lambda: self._launch_installer_and_exit(dest))

                self.root.after(0, _finish)

            threading.Thread(target=_worker, daemon=True).start()

        def _check_latest() -> None:
            if state_box["downloading"]:
                return
            lbl_ver.configure(text="กำลังตรวจสอบเวอร์ชันล่าสุดจากเซิร์ฟเวอร์...", fg=ACCENT_BLUE_HOVER)
            lbl_log.configure(text="")
            lbl_progress.configure(text="กำลังเชื่อมต่อเซิร์ฟเวอร์...", fg=FG_MUTED)
            btn_install.configure(state="disabled")

            def _worker() -> None:
                rel, msg = self.license_client.fetch_latest_release()

                def _show() -> None:
                    if not dlg.winfo_exists():
                        return
                    if not rel:
                        lbl_ver.configure(text="❌ ไม่สามารถตรวจสอบเวอร์ชันล่าสุดได้", fg=ACCENT_RED_HOVER)
                        lbl_log.configure(text=msg)
                        lbl_progress.configure(text="ลองกดตรวจสอบใหม่อีกครั้ง", fg=ACCENT_AMBER)
                        return

                    state_box["release"] = rel
                    newer = is_newer_version(rel.version)
                    if newer:
                        self._highlight_update_button(rel.version)
                        lbl_ver.configure(
                            text=f"🆕 พบเวอร์ชันใหม่ v{rel.version} พร้อมอัปเดต! (ปัจจุบัน v{APP_VERSION})",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        btn_install.configure(
                            state="normal",
                            bg=ACCENT_GREEN,
                            text=f"ดาวน์โหลด & อัปเดตเป็น v{rel.version} ทันที",
                        )
                        lbl_progress.configure(
                            text="กดปุ่มด้านล่าง ระบบจะดาวน์โหลด ปิดโปรแกรมเดิม ติดตั้ง และเปิดใหม่ให้อัตโนมัติ",
                            fg=ACCENT_GREEN_HOVER,
                        )
                    else:
                        lbl_ver.configure(
                            text=f"✅ คุณกำลังใช้งานเวอร์ชันล่าสุดแล้ว (v{APP_VERSION})",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        btn_install.configure(
                            state="disabled",
                            bg=BG_INPUT,
                            text="เป็นเวอร์ชันล่าสุดแล้ว",
                        )
                        lbl_progress.configure(
                            text=f"เวอร์ชันบนเซิร์ฟเวอร์คือ v{rel.version} — โปรแกรมของคุณเป็นเวอร์ชันปัจจุบันเรียบร้อยแล้ว",
                            fg=FG_MUTED,
                        )
                    lbl_log.configure(text=rel.changelog or "อัปเดตปรับปรุงความเสถียรและแก้ไขบั๊กล่าสุด")

                self.root.after(0, _show)

            threading.Thread(target=_worker, daemon=True).start()

        btn_install = self._make_btn(
            btn_row,
            "ดาวน์โหลด & ติดตั้งอัปเดตอัตโนมัติ",
            _start_download_and_install,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            padx=12,
            pady=6,
        )
        btn_install.pack(side="left")
        btn_install.configure(state="disabled")

        btn_recheck = self._make_btn(
            btn_row,
            "เช็คใหม่",
            _check_latest,
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            padx=10,
            pady=6,
        )
        btn_recheck.pack(side="left", padx=(8, 0))

        self._make_btn(
            btn_row,
            "ปิด",
            _on_close_dlg,
            bg=BG_INPUT,
            hover=BG_HOVER,
            padx=12,
            pady=6,
        ).pack(side="right")

        self._fit_popup_to_screen(dlg, body, min_w=460, min_h=300, pref_w=560, pref_h=370)
        _check_latest()

    def _is_account_banned_for_session(self, username: str) -> bool:
        if not username or username in self._retesting_banned_accounts:
            return False
        return bool(username in self._session_banned_accounts or username in self.config.banned_usernames)

    def _clear_account_banned(self, username: str) -> None:
        """Clear persistent & session ban status once the user re-checks and successfully enters the game."""
        if not username:
            return
        self._retesting_banned_accounts.discard(username)
        self._session_banned_accounts.pop(username, None)
        st = self.tracked_states.get(username)
        if st:
            st.banned_in_session = False
        if username in self.config.banned_usernames:
            self.config.banned_usernames.pop(username, None)
            save_config(self.config)
            self.log(f"🔓 [{username}] เข้าเกมได้สำเร็จ — ปลดสถานะโดนแบนเรียบร้อย", "success")

    def _mark_account_banned_for_session(
        self, username: str, reason: str = "", notify: bool = True, trigger_panic: bool = True
    ) -> None:
        clean_reason = " ".join((reason or "").split())[:120] or "Account Banned / Terminated"
        if not username:
            self.log(
                f"⛔ ตรวจพบแจ้งเตือนบัญชีโดนแบนใน RAM ({clean_reason})",
                "error",
            )
            return
        was_persisted_before = username in self.config.banned_usernames
        was_retesting = username in self._retesting_banned_accounts
        self._retesting_banned_accounts.discard(username)
        already_marked = (username in self._session_banned_accounts or was_persisted_before) and not was_retesting
        self._session_banned_accounts[username] = clean_reason
        self.config.banned_usernames[username] = clean_reason
        if username in self.config.selected_usernames:
            self.config.selected_usernames = [u for u in self.config.selected_usernames if u != username]
        save_config(self.config)

        def _uncheck_ui() -> None:
            var = self.account_vars.get(username)
            if var is not None and var.get():
                var.set(False)
            self._update_selected_counter()

        self.root.after(0, _uncheck_ui)

        st = self.tracked_states.setdefault(username, AccountMonitorState(username=username))
        if st.pid and self.monitor.is_pid_alive(st.pid):
            try:
                self.monitor.close_pid(st.pid)
            except Exception:
                pass
        st.pid = None
        st.log_path = None
        st.awaiting_verification = False
        st.verification_notified = False
        st.auth_expired = False
        st.banned_in_session = True
        st.status = "banned"
        st.status_detail = "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)"
        self._update_account_badge(username, "banned", st.status_detail)
        if not already_marked:
            self.log(
                f"⛔ [{username}] ตรวจพบบัญชีโดนแบน ({clean_reason}) — เอาเครื่องหมายติ๊กออกและติดสถานะโดนแบน จนกว่าจะติ๊กเลือกใหม่และเข้าเกมได้",
                "error",
            )
            if notify:
                self.telegram.notify(
                    "⛔",
                    "พบบัญชีโดนแบน — เอาติ๊กออกและข้ามอัตโนมัติ",
                    clean_reason,
                    username=username,
                    category="error",
                )
            # Global Panic Brake (System 1): count ONLY newly discovered live bans during active run (never preflight scans)
            if (
                trigger_panic
                and self.is_running
                and not was_persisted_before
                and self.config.safe_anti_ban_mode
                and self.config.panic_brake_enabled
            ):
                now_b = time.monotonic()
                self._recent_ban_events = [t for t in self._recent_ban_events if now_b - t <= 3600.0]
                self._recent_ban_events.append(now_b)
                if len(self._recent_ban_events) >= max(1, int(self.config.panic_ban_threshold)):
                    ban_cnt = len(self._recent_ban_events)
                    self._recent_ban_events.clear()
                    self.stop_event.set()
                    msg_pb = (
                        f"🚨 PANIC BRAKE ทำงาน! พบไอดีโดนแบนใหม่ {ban_cnt} ไอดีภายใน 1 ชม. "
                        "— หยุดเปิด/Rejoin ทั้งหมดทันทีเพื่อป้องกันโดน Ban Wave ยกเครื่อง"
                    )
                    self.log(msg_pb, "error")
                    self._set_run_banner(
                        "🚨 PANIC BRAKE: หยุดฉุกเฉินกันแบนยกเครื่อง",
                        f"โดนแบนใหม่ {ban_cnt} ไอดีใน 1 ชม. — กรุณาตรวจสอบก่อนรันต่อ",
                        ACCENT_RED_HOVER,
                    )
                    self.telegram.notify("🚨", "PANIC BRAKE หยุดฉุกเฉิน!", msg_pb, username=username, category="error")

    def _preflight_check_banned_accounts(
        self, usernames: List[str], log_summary: bool = True
    ) -> List[str]:
        cleaned = [u for u in usernames if u]
        pending = [u for u in cleaned if not self._is_account_banned_for_session(u)]
        if pending:
            known_uids = dict(self.config.username_userids)
            for u in pending:
                st = self.tracked_states.get(u)
                if st and st.userid and u not in known_uids:
                    known_uids[u] = st.userid
            try:
                banned_map = self.monitor.detect_banned_usernames(pending, known_userids=known_uids)
            except Exception:
                banned_map = {}
            for u, why in banned_map.items():
                self._mark_account_banned_for_session(u, why, trigger_panic=False)
        active = [u for u in cleaned if not self._is_account_banned_for_session(u)]
        skipped_cnt = len(cleaned) - len(active)
        if log_summary and skipped_cnt > 0:
            self.log(
                f"⛔ ข้ามบัญชีที่โดนแบนอัตโนมัติ {skipped_cnt} ไอดี (เหลือทำงาน {len(active)} ไอดี) จนกว่าจะติ๊กเลือกใหม่และเข้าเกมได้",
                "warn",
            )
        return active

    def _check_ram_error_dialogs(self) -> tuple[List[str], List[str]]:
        if not self._ram_dialog_lock.acquire(blocking=False):
            return [], []
        try:
            auth_msgs, ban_msgs = self.controller.dismiss_ram_error_dialogs()
            launch_errs = self.controller.pop_launch_error_dialogs()
            if launch_errs:
                if self.monitor.repair_roblox_player_registry():
                    self.log(
                        "🔧 ตรวจพบ RAM แจ้งเปิด Roblox ไม่ได้ — ซ่อม Registry (roblox-player:) ให้อัตโนมัติแล้ว",
                        "warn",
                    )
                else:
                    self.log(
                        "❌ RAM แจ้ง 'Failed to launch Roblox / Application not found' — ไม่พบตัวเกม Roblox Player บนเครื่องนี้",
                        "error",
                    )
                    self.stop_event.set()
                    self.root.after(0, self._ensure_roblox_player_installed)
            return auth_msgs, ban_msgs
        except Exception:
            return [], []
        finally:
            self._ram_dialog_lock.release()

    def _check_ram_auth_dialogs(self) -> List[str]:
        auth_msgs, _ban_msgs = self._check_ram_error_dialogs()
        return auth_msgs

    def _schedule_security_scan(self) -> None:
        """Continuously detect any Roblox Security prompt across ALL live Roblox windows."""
        if not self._sec_scan_busy:
            self._sec_scan_busy = True

            def _scan() -> None:
                idle_auth_msgs: List[str] = []
                idle_ban_msgs: List[str] = []
                idle_auth_user = ""
                try:
                    found = self.monitor.scan_active_security_prompts()
                    if not self.is_running:
                        idle_auth_msgs, idle_ban_msgs = self._check_ram_error_dialogs()
                        if idle_auth_msgs or idle_ban_msgs:
                            sel = self.controller.get_selected_usernames()
                            idle_auth_user = sel[0] if sel else ""
                except Exception:
                    found = []
                finally:
                    self._sec_scan_busy = False
                if idle_ban_msgs:
                    self._mark_account_banned_for_session(idle_auth_user, idle_ban_msgs[0])
                elif idle_auth_msgs and idle_auth_user:
                    if self._is_account_banned_for_session(idle_auth_user):
                        pass
                    elif idle_auth_user in self._login_prompted_once:
                        self._mark_account_banned_for_session(
                            idle_auth_user,
                            f"Login ใหม่แล้วไม่สำเร็จ ({idle_auth_msgs[0]})",
                        )
                    elif not (self._relogin_popup and self._relogin_popup.winfo_exists()):
                        st = self.tracked_states.get(idle_auth_user)
                        self._handle_ram_auth_expired(
                            idle_auth_user,
                            st,
                            wait_for_user=False,
                            raw_message=idle_auth_msgs[0],
                        )
                self.root.after(0, lambda: self._handle_global_security_scan(found))

            threading.Thread(target=_scan, daemon=True).start()
        self.root.after(3500, self._schedule_security_scan)

    def _find_username_for_pid(self, pid: int) -> str:
        for u, st in self.tracked_states.items():
            if st.pid == pid:
                return u
        return f"Roblox PID {pid}"

    def _handle_global_security_scan(self, found: List) -> None:
        active_pids = {pid for pid, _ in found}

        # Auto-close popups for PIDs that finished verification or exited
        for pid in list(self._security_popups.keys()):
            if pid not in active_pids:
                popup = self._security_popups.pop(pid, None)
                if popup and popup.winfo_exists():
                    popup.destroy()
                self._dismissed_security_pids.discard(pid)
                self._recloak_pid_later(pid)
                uname = self._find_username_for_pid(pid)
                if self.monitor.is_pid_alive(pid):
                    st = self.tracked_states.get(uname)
                    log_p = st.log_path if st else self.monitor.resolve_log_for_pid(pid)
                    is_conn = self.monitor.is_log_connected(log_p) or self.monitor.has_active_game_udp(pid)
                    is_fail, _why = self.monitor.is_log_challenge_failed(log_p)
                    if is_conn:
                        self.log(f"✅ [{uname}] ผ่านหน้ายืนยัน Security และเข้าเกมแล้ว!", "success")
                        self._stop_remote_verify_session(uname, status="resolved")
                        self.telegram.notify("🟢", "ยืนยัน Security ผ่านและเข้าเกมแล้ว", f"PID {pid}", username=uname)
                        if st:
                            st.awaiting_verification = False
                            st.verification_notified = False
                            st.verify_started_at = None
                            st.challenge_completed_at = None
                            st.status = "online"
                            st.status_detail = f"ออนไลน์ (PID {pid})"
                            self._update_account_badge(uname, "online", st.status_detail)
                    elif is_fail:
                        self._stop_remote_verify_session(uname, status="expired")
                        self.log(
                            f"⚠️ [{uname}] Security หมดเวลาหรือเกิด Error (PID {pid}) — เตรียมปิดและ Rejoin ใหม่",
                            "warn",
                        )
                        if st:
                            st.awaiting_verification = False
                            st.verification_notified = False
                            st.verify_started_at = None
                            st.challenge_completed_at = None
                            st.needs_security_rejoin = True
                            st.status = "disconnected"
                            st.status_detail = "Verify หมดเวลา/Error — เตรียม Rejoin"
                            self._update_account_badge(uname, "disconnected", st.status_detail)
                    elif st:
                        self._stop_remote_verify_session(uname, status="resolved")
                        st.awaiting_verification = False
                        st.verification_notified = False
                        if st.challenge_completed_at is None:
                            st.challenge_completed_at = time.monotonic()
                        st.status = "joining"
                        st.status_detail = f"กำลังเข้าเกม... (PID {pid})"
                        self._update_account_badge(uname, "joining", st.status_detail)
                elif uname in self.tracked_states:
                    self._stop_remote_verify_session(uname, status="closed")
                    st = self.tracked_states[uname]
                    st.awaiting_verification = False
                    st.verification_notified = False
                    st.status = "disconnected"
                    st.status_detail = "ปิด/แครช"
                    self._update_account_badge(uname, "disconnected", "ปิด/แครช")

        # Clean up dismissed set for PIDs no longer showing Security
        self._dismissed_security_pids.intersection_update(active_pids)

        # Pop up Always-on-Top alert for newly detected Security prompts
        for pid, _log_path in found:
            if pid in self._security_popups or pid in self._dismissed_security_pids:
                continue
            uname = self._find_username_for_pid(pid)
            if uname in self.tracked_states:
                st = self.tracked_states[uname]
                st.awaiting_verification = True
                st.status = "verify"
                st.status_detail = "รอกดยืนยัน Security"
                self._update_account_badge(uname, "verify", "รอกดยืนยัน Security")
            self._show_security_popup(pid, uname)

    def _fit_toast_top_right(
        self,
        popup: tk.Toplevel,
        content_widget: tk.Widget,
        min_w: int = 430,
        min_h: int = 185,
        y_hint: Optional[int] = None,
    ) -> None:
        """Auto-fit top-right notification popup to rendered DPI/content size without clipping or overlapping."""
        popup.update_idletasks()
        sw = max(640, popup.winfo_screenwidth())
        sh = max(480, popup.winfo_screenheight())
        req_w = max(min_w, content_widget.winfo_reqwidth() + 16)
        req_h = max(min_h, content_widget.winfo_reqheight() + 14)
        w = min(req_w, sw - 40)
        h = min(req_h, sh - 70)
        x = max(16, sw - w - 24)
        if y_hint is not None:
            y = max(20, min(y_hint, sh - h - 40))
        else:
            y = 24
            for existing in list(self._security_popups.values()):
                try:
                    if existing is not popup and existing.winfo_exists():
                        bottom = existing.winfo_y() + existing.winfo_height() + 12
                        if bottom > y:
                            y = bottom
                except Exception:
                    pass
            if y + h > sh - 50:
                y = 24
        popup.geometry(f"{w}x{h}+{x}+{y}")
        popup.minsize(min(min_w, sw - 40), min(min_h, sh - 70))

    def _show_security_popup(self, pid: int, label: str) -> None:
        """Display an Always-on-Top alert popup and bring the Roblox Security window up."""
        if pid in self._security_popups and self._security_popups[pid].winfo_exists():
            return

        self.monitor.bring_pid_window_to_front(pid)
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

        self.log(
            f"🔔 [{label}] ตรวจพบหน้าต่างยืนยัน Security — แสดงหน้าต่างแจ้งเตือนแล้ว กรุณากดปุ่มค้างไว้ด้วยตัวเอง",
            "warn",
        )
        self._trigger_remote_verify_alert(
            username=label,
            pid=pid,
            title="ขึ้นหน้ายืนยันความเป็นมนุษย์ (Security)",
            detail=(
                f"PID {pid} — แตะยืนยันด้วยตัวเอง โปรแกรมหยุดรอให้แล้ว\n"
                "💡 แนะนำกดค้างรอบแรก ~2.5–4.0 วิ (ถ้าไม่ผ่าน รอบถัดไปลอง ~4.5–6.5 วิ)"
            ),
        )

        popup = tk.Toplevel(self.root)
        popup.title("🔔 แจ้งเตือนยืนยัน Security — Roblox")
        popup.configure(bg=BG_CARD)
        popup.resizable(True, True)
        popup.attributes("-topmost", True)

        border = tk.Frame(popup, bg=BG_CARD, highlightbackground="#FF9F43", highlightthickness=2)
        border.pack(fill="both", expand=True)

        tk.Label(
            border,
            text="🔔 Roblox ขึ้นหน้ายืนยันความเป็นมนุษย์ (Security)",
            font=(UI_FONT, 11, "bold"),
            fg="#FF9F43",
            bg=BG_CARD,
        ).pack(anchor="w", padx=14, pady=(12, 4))

        tk.Label(
            border,
            text=f"หน้าต่าง: {label} (PID {pid})\nกรุณากดปุ่ม 'กดค้างไว้' ด้วยตัวเองที่หน้าต่าง Roblox\n(โปรแกรมจะเปิดหน้าต่างนี้ค้างไว้ให้ ไม่ปิด/ไม่ล็อกอินซ้ำอัตโนมัติ)",
            font=(UI_FONT, 9),
            fg=FG_TEXT,
            bg=BG_CARD,
            justify="left",
            wraplength=480,
        ).pack(anchor="w", padx=14, pady=(0, 12))

        btns = tk.Frame(border, bg=BG_CARD)
        btns.pack(fill="x", padx=14, pady=(0, 12))

        def _focus_rbx() -> None:
            self.monitor.bring_pid_window_to_front(pid)

        def _dismiss() -> None:
            self._dismissed_security_pids.add(pid)
            self._security_popups.pop(pid, None)
            if popup.winfo_exists():
                popup.destroy()
            if self.is_running:
                self.skip_verify_event.set()

        self._make_btn(
            btns,
            "ดึงหน้าต่าง Roblox ขึ้นมา",
            _focus_rbx,
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            padx=12,
            pady=6,
        ).pack(side="left", padx=(0, 8))

        self._make_btn(
            btns,
            "ปิดแจ้งเตือน / ทำต่อ",
            _dismiss,
            bg=BG_INPUT,
            hover=BG_HOVER,
            padx=12,
            pady=6,
        ).pack(side="right")

        popup.protocol("WM_DELETE_WINDOW", _dismiss)
        self._fit_toast_top_right(popup, border, min_w=430, min_h=185)
        self._security_popups[pid] = popup
        popup.lift()

    def _show_ram_relogin_popup(
        self,
        username: str,
        done_evt: Optional[threading.Event] = None,
        choice_holder: Optional[List[str]] = None,
    ) -> None:
        """Display Always-on-Top guide popup when RAM detects an expired/signed-out account cookie."""
        if self._relogin_popup and self._relogin_popup.winfo_exists():
            try:
                self._relogin_popup.destroy()
            except Exception:
                pass
            self._relogin_popup = None

        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

        popup = tk.Toplevel(self.root)
        popup.title("🔑 บัญชีหลุดล็อกอิน — Login ใหม่ใน RAM")
        popup.configure(bg=BG_CARD)
        popup.resizable(True, True)
        popup.attributes("-topmost", True)

        border = tk.Frame(popup, bg=BG_CARD, highlightbackground=ACCENT_RED_HOVER, highlightthickness=2)
        border.pack(fill="both", expand=True)

        tk.Label(
            border,
            text="🔑 RAM แจ้งหลุดล็อกอิน (Invalid Authentication Ticket)",
            font=(UI_FONT, 11, "bold"),
            fg=ACCENT_RED_HOVER,
            bg=BG_CARD,
        ).pack(anchor="w", padx=14, pady=(12, 4))

        target_label = username or "บัญชีที่เลือกใน RAM"
        tk.Label(
            border,
            text=(
                f"บัญชี: {target_label}\n"
                "Roblox ดีดบัญชีนี้ออกจากระบบ (Cookie หมดอายุ)\n"
                "ระบบปิดแจ้งเตือน RAM, ดึงหน้าต่าง RAM และกด 'Add Account' ให้แล้ว\n"
                "กรุณา Login บัญชีนี้ใหม่ใน RAM แล้วกดปุ่มด้านล่าง"
            ),
            font=(UI_FONT, 9),
            fg=FG_TEXT,
            bg=BG_CARD,
            justify="left",
            wraplength=500,
        ).pack(anchor="w", padx=14, pady=(0, 12))

        btns = tk.Frame(border, bg=BG_CARD)
        btns.pack(fill="x", padx=14, pady=(0, 12))

        def _reopen_ram() -> None:
            threading.Thread(
                target=lambda: self.controller.open_ram_relogin_prompt(username, click_add_account=True),
                daemon=True,
            ).start()

        def _done_rejoin() -> None:
            self._relogin_popup = None
            if popup.winfo_exists():
                popup.destroy()
            if self.config.ram_hidden_mode:
                self.controller.set_main_window_visible(False)
            if done_evt is not None and choice_holder is not None:
                choice_holder[:] = ["rejoin"]
                done_evt.set()
            elif username and not self.is_running:
                self.run_single_account(username)

        def _skip() -> None:
            self._relogin_popup = None
            if popup.winfo_exists():
                popup.destroy()
            if self.config.ram_hidden_mode:
                self.controller.set_main_window_visible(False)
            if username and not self._is_account_banned_for_session(username):
                self._mark_account_banned_for_session(
                    username,
                    "ไม่ได้ Login ใหม่ / ข้ามบัญชี (ถือว่าโดนแบน/ระงับ — ข้ามจนเปิดโปรแกรมใหม่)",
                    notify=False,
                )
            if done_evt is not None and choice_holder is not None:
                choice_holder[:] = ["skip"]
                done_evt.set()

        self._make_btn(
            btns,
            "เปิด RAM / Add Account",
            _reopen_ram,
            bg=ACCENT_BLUE,
            hover=ACCENT_BLUE_HOVER,
            padx=10,
            pady=6,
        ).pack(side="left", padx=(0, 6))

        self._make_btn(
            btns,
            "Login เสร็จแล้ว → Rejoin",
            _done_rejoin,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            padx=10,
            pady=6,
        ).pack(side="left", padx=(0, 6))

        self._make_btn(
            btns,
            "ข้าม / ปิด",
            _skip,
            bg=BG_INPUT,
            hover=BG_HOVER,
            padx=10,
            pady=6,
        ).pack(side="right")

        popup.protocol("WM_DELETE_WINDOW", _skip)
        self._fit_toast_top_right(popup, border, min_w=470, min_h=215, y_hint=235)
        self._relogin_popup = popup
        popup.lift()

    def _handle_ram_auth_expired(
        self,
        username: str,
        state: Optional[AccountMonitorState],
        wait_for_user: bool = True,
        raw_message: str = "",
    ) -> str:
        """
        Handle RAM's 'Invalid Authentication Ticket' error:
        1) Dismiss all stacked OK error dialogs in RAM.
        2) Mark account as auth_expired, log, and notify Telegram.
        3) Focus RAM, select account, and click 'Add Account' so user can re-login.
        4) Show Always-on-Top guide popup (and optionally wait until user finishes login).
        """
        self._check_ram_error_dialogs()
        if username:
            if self._is_account_banned_for_session(username):
                return "skip"
            known_uids = dict(self.config.username_userids)
            if state is not None and state.userid:
                known_uids[username] = state.userid
            try:
                banned_hit = self.monitor.detect_banned_usernames([username], known_userids=known_uids)
            except Exception:
                banned_hit = {}
            if username in banned_hit:
                self._mark_account_banned_for_session(username, banned_hit[username])
                return "skip"
            if username in self._login_prompted_once:
                self._mark_account_banned_for_session(
                    username,
                    f"ขึ้นหน้า Login แล้วแต่ยังไม่สำเร็จ ({raw_message or 'คาดว่าบัญชีโดนแบน/ระงับ'})",
                )
                return "skip"
            self._login_prompted_once.add(username)
        elif self._relogin_popup and self._relogin_popup.winfo_exists():
            return "skip"
        label = username or "RAM"
        if state is not None:
            state.auth_expired = True
            state.pid = None
            state.log_path = None
            state.awaiting_verification = False
            state.verification_notified = False
            state.status = "disconnected"
            state.status_detail = "หลุดล็อกอิน — Login ใหม่ใน RAM"
        if username:
            self._update_account_badge(username, "disconnected", "หลุดล็อกอิน — Login ใหม่ใน RAM")

        self._set_run_banner(
            f"🔑 {label} หลุดล็อกอินใน RAM!",
            "ดึงหน้าต่าง RAM และกด 'Add Account' ให้แล้ว — กรุณา Login ใหม่แล้วกดปุ่มที่แจ้งเตือน",
            ACCENT_RED_HOVER,
        )
        ram_note = "ดึง RAM และเปิด Add Account ให้แล้ว"
        try:
            _ok, ram_note = self.controller.open_ram_relogin_prompt(username, click_add_account=True)
        except Exception as exc:
            ram_note = f"เปิด Add Account ไม่สำเร็จ: {exc}"

        self.log(
            f"🔑 [{label}] Cookie หลุด/หมดอายุ (Invalid Authentication Ticket) — {ram_note}",
            "error",
        )
        self.telegram.notify(
            "🔑",
            "บัญชีหลุดล็อกอินใน RAM (Invalid Authentication Ticket)",
            f"กรุณา Login บัญชีนี้ใหม่ใน RAM ({ram_note})",
            username=username or None,
            category="error",
        )

        done_evt = threading.Event() if wait_for_user else None
        choice_holder = ["skip"] if wait_for_user else None
        self.root.after(
            0,
            lambda u=username, d=done_evt, c=choice_holder: self._show_ram_relogin_popup(u, d, c),
        )

        if wait_for_user and done_evt is not None and choice_holder is not None:
            while not self.stop_event.is_set() and not done_evt.wait(0.25):
                pass
            if self.stop_event.is_set():
                def _close_pop() -> None:
                    if self._relogin_popup and self._relogin_popup.winfo_exists():
                        self._relogin_popup.destroy()
                    self._relogin_popup = None
                    if self.config.ram_hidden_mode:
                        self.controller.set_main_window_visible(False)

                self.root.after(0, _close_pop)
                return "stop"
            if self.config.ram_hidden_mode:
                self.controller.set_main_window_visible(False)
            if choice_holder[0] == "skip" and username and not self._is_account_banned_for_session(username):
                self._mark_account_banned_for_session(
                    username,
                    "ไม่ได้ Login ใหม่ / ข้ามบัญชี (ถือว่าโดนแบน/ระงับ)",
                    notify=False,
                )
            return choice_holder[0]
        return "skip"

    def _update_status_bar(self) -> None:
        """Poll RAM/Roblox counts asynchronously off the Tkinter main thread (eliminates periodic UI stutter)."""
        if getattr(self, "_status_bar_busy", False):
            return
        self._status_bar_busy = True
        ram_folder_snap = self.config.ram_folder or self.var_ram_folder.get().strip()

        def _bg() -> None:
            try:
                status = self.controller.get_status()
                rbx_count = self.monitor.count_game_clients()
                used_gb, total_gb, pct = self.monitor.get_system_ram_gb()
                vis: Optional[bool] = None
                ver_s = ""
                has_exe = False
                if status.connected:
                    now_m = time.monotonic()
                    cached_info = getattr(self, "_ram_info_cache", None)
                    cached_at = float(getattr(self, "_ram_info_cache_at", 0.0))
                    cached_dir = str(getattr(self, "_ram_info_cache_dir", ""))
                    if cached_info is not None and cached_dir == ram_folder_snap and (now_m - cached_at) < 60.0:
                        ram_info = cached_info
                    else:
                        ram_info = get_installed_ram_info(ram_folder_snap)
                        self._ram_info_cache = ram_info
                        self._ram_info_cache_at = now_m
                        self._ram_info_cache_dir = ram_folder_snap
                    ver_s = f" v{ram_info['version']}" if ram_info.get("version") else ""
                    vis = self.controller.is_main_window_visible()
                else:
                    has_exe = bool(resolve_ram_exe(ram_folder_snap))

                def _apply() -> None:
                    try:
                        self.lbl_roblox_count.configure(text=f"   |   จอ Roblox: {rbx_count}")
                        ram_color = ACCENT_RED_HOVER if pct >= 90 else (ACCENT_AMBER if pct >= 80 else FG_MUTED)
                        self.lbl_ram_usage.configure(
                            text=f"   |   RAM: {used_gb}/{total_gb} GB ({pct}%)", fg=ram_color
                        )
                        if status.connected:
                            if vis is False:
                                vis_note = " (ซ่อนเบื้องหลัง)"
                            elif status.is_minimized:
                                vis_note = " (พับหน้าต่างอยู่)"
                            else:
                                vis_note = ""
                            self.lbl_ram_status.configure(
                                text=f"● เชื่อมต่อ RAM{ver_s} ({status.account_count} ไอดี){vis_note}",
                                fg=ACCENT_GREEN_HOVER,
                            )
                            if hasattr(self, "btn_toggle_ram_vis"):
                                self.btn_toggle_ram_vis.configure(
                                    text="👁 แสดง RAM" if vis is False else "👁 ซ่อน RAM",
                                    state="normal",
                                )
                        else:
                            self.lbl_ram_status.configure(
                                text=(
                                    "● ยังไม่ได้เปิด RAM (กด 'เปิด RAM')"
                                    if has_exe
                                    else "● ยังไม่ได้ติดตั้ง RAM (กด 'โหลด/อัปเดต RAM')"
                                ),
                                fg=ACCENT_AMBER if has_exe else ACCENT_RED_HOVER,
                            )
                            if hasattr(self, "btn_toggle_ram_vis"):
                                self.btn_toggle_ram_vis.configure(text="👁 ซ่อน RAM", state="disabled")
                    except Exception:
                        pass

                self.root.after(0, _apply)
            except Exception:
                pass
            finally:
                self._status_bar_busy = False

        threading.Thread(target=_bg, daemon=True).start()

    # ── Managed RAM Engine (Phase 1–4: Updater, Settings, Visibility, Accounts) ─

    def _on_ram_hidden_toggled(self) -> None:
        hidden = self.var_ram_hidden.get()
        self._save_current_config()
        if self.controller.get_status().connected:
            self.controller.set_main_window_visible(not hidden)
            self._update_status_bar()
            self.log(
                "👁 ซ่อนหน้าต่าง RAM ไว้เบื้องหลังแล้ว (คุมทุกอย่างจาก Auto Rejoiner)"
                if hidden
                else "👁 แสดงหน้าต่าง RAM ขึ้นมาแล้ว",
                "info",
            )

    def toggle_ram_visibility(self) -> None:
        vis = self.controller.is_main_window_visible()
        if vis is None:
            self.launch_ram()
            return
        new_visible = not vis
        self.controller.set_main_window_visible(new_visible)
        self.var_ram_hidden.set(not new_visible)
        self._save_current_config()
        self._update_status_bar()

    def _restart_ram_preserving_mode(self, folder: str, log_prefix: str = "") -> None:
        exe = resolve_ram_exe(folder)
        if not exe:
            return
        self.controller.launch_ram(str(exe.parent))
        if self.config.ram_hidden_mode:
            deadline = time.monotonic() + 12.0
            while time.monotonic() < deadline:
                if self.controller.find_main_window():
                    self.controller.set_main_window_visible(False)
                    break
                time.sleep(0.3)
        self.log(f"{log_prefix}เปิด {exe.name} ใหม่เรียบร้อยแล้ว", "success")
        self.root.after(2200, self.refresh_accounts)

    def add_ram_account_now(self) -> None:
        """Launch RAM's Add Account window directly from Auto Rejoiner."""
        ram_dir = self.var_ram_folder.get().strip() or self.config.ram_folder
        if not resolve_ram_exe(ram_dir):
            if messagebox.askyesno(
                "ยังไม่ได้ติดตั้ง RAM",
                "ไม่พบโปรแกรม Roblox Account Manager ในเครื่อง\n"
                "ต้องการดาวน์โหลดและติดตั้งจาก GitHub อัตโนมัติเลยหรือไม่?",
            ):
                self.open_ram_updater_dialog()
            return

        if not self.controller.get_status().connected:
            self.launch_ram()
            self.log("กำลังเปิด RAM เพื่อเพิ่มไอดี — รอสักครู่แล้วกด '+ เพิ่มไอดี' อีกครั้งหากหน้าต่างยังไม่ขึ้น", "info")
            return

        def _worker() -> None:
            try:
                ok, msg = self.controller.trigger_ram_account_action(
                    ("add account",), show_window=True
                )
                self.log(
                    "➕ เปิดหน้า Login เพิ่มไอดีใน RAM แล้ว — เมื่อล็อกอินเสร็จกด 'โหลดรายชื่อใหม่' เพื่อดึงไอดีเข้า Auto Rejoiner"
                    if ok
                    else f"⚠ {msg}",
                    "info" if ok else "warn",
                )
                self.root.after(0, self._update_status_bar)
            except RAMError as exc:
                self.log(f"เปิดหน้า Add Account ไม่สำเร็จ: {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def open_ram_browser_for_account(self, username: str) -> None:
        def _worker() -> None:
            try:
                ok, msg = self.controller.trigger_ram_account_action(
                    ("open browser", "launch browser"), username=username, show_window=True
                )
                self.log(
                    f"🌐 [{username}] เปิดหน้าต่าง Browser จาก RAM แล้ว" if ok else f"⚠ [{username}] {msg}",
                    "info" if ok else "warn",
                )
            except RAMError as exc:
                self.log(f"เปิด Browser ไม่สำเร็จ ({username}): {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def relogin_ram_account(self, username: str) -> None:
        def _worker() -> None:
            try:
                _ok, note = self.controller.open_ram_relogin_prompt(username, click_add_account=True)
                self.log(f"🔑 [{username}] {note} (ล็อกอินใหม่เสร็จแล้วกด 'โหลดรายชื่อใหม่')", "info")
            except RAMError as exc:
                self.log(f"เปิดหน้า Login ใหม่ไม่สำเร็จ ({username}): {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def remove_ram_account(self, username: str) -> None:
        if not messagebox.askyesno(
            "ลบไอดีออกจาก RAM",
            f"ต้องการส่งคำสั่งลบไอดี '{username}' ใน Roblox Account Manager หรือไม่?\n"
            "(ระบบจะดึงหน้าต่าง RAM และกดปุ่ม Remove ของไอดีนี้ให้ — กรุณากดยืนยันในหน้าต่าง RAM)",
        ):
            return

        def _worker() -> None:
            try:
                ok, msg = self.controller.trigger_ram_account_action(
                    ("remove",), username=username, show_window=True
                )
                self.log(
                    f"🗑 [{username}] ส่งคำสั่ง Remove ใน RAM แล้ว (กดรีเฟรชหลังยืนยันเสร็จ)" if ok else f"⚠ {msg}",
                    "warn" if ok else "error",
                )
            except RAMError as exc:
                self.log(f"ลบไอดีไม่สำเร็จ ({username}): {exc}", "error")

        threading.Thread(target=_worker, daemon=True).start()

    def open_ram_updater_dialog(self) -> None:
        """Phase 1: Check/install/update Roblox Account Manager directly from GitHub while keeping accounts safe."""
        dlg = tk.Toplevel(self.root)
        dlg.title("ติดตั้ง / อัปเดต Roblox Account Manager จาก GitHub")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="📦 ติดตั้ง & อัปเดต Roblox Account Manager (RAM) จาก GitHub",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")

        cur_folder = self.var_ram_folder.get().strip() or self.config.ram_folder
        installed = get_installed_ram_info(cur_folder)
        target_dir_display = cur_folder if cur_folder else str(get_default_managed_ram_dir())
        cur_ver = installed.get("version") or "-"
        cur_status_txt = (
            f"ติดตั้งแล้ว: v{cur_ver} ({installed['exe']})"
            if installed.get("installed")
            else f"ยังไม่ได้ติดตั้ง — จะติดตั้งอัตโนมัติลงใน: {target_dir_display}"
        )
        lbl_cur = tk.Label(
            body,
            text=cur_status_txt,
            font=(UI_FONT, 8),
            fg=ACCENT_GREEN_HOVER if installed.get("installed") else ACCENT_AMBER,
            bg=BG_CARD,
            wraplength=540,
            justify="left",
        )
        lbl_cur.pack(anchor="w", pady=(2, 8))

        repo_row = tk.Frame(body, bg=BG_CARD)
        repo_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            repo_row, text="GitHub Repo:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD
        ).pack(side="left", padx=(0, 6))
        var_repo = tk.StringVar(value=self.config.ram_github_repo or DEFAULT_RAM_GITHUB_REPO)
        ent_repo = tk.Entry(
            repo_row,
            textvariable=var_repo,
            bg=BG_INPUT,
            fg="#7DD3FC",
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 9),
            highlightbackground=BORDER,
            highlightcolor=ACCENT_BLUE,
            highlightthickness=1,
        )
        ent_repo.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))

        def _reset_repo() -> None:
            var_repo.set(DEFAULT_RAM_GITHUB_REPO)

        self._make_btn(
            repo_row, "ค่าเริ่มต้น", _reset_repo, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 8), padx=8, pady=3
        ).pack(side="left", padx=(0, 6))

        btn_recheck = self._make_btn(
            repo_row, "🔍 เช็กเวอร์ชัน", lambda: _check_now(), bg=ACCENT_BLUE, hover=ACCENT_BLUE_HOVER, font=(UI_FONT, 8, "bold"), padx=9, pady=3
        )
        btn_recheck.pack(side="left")

        tk.Label(
            body,
            text="🛡 ปลอดภัย: ระบบจะสำรองและรักษา AccountData.json / RAMSettings.ini / Theme เดิมไว้ทั้งหมด ไม่สูญหาย",
            font=(UI_FONT, 8),
            fg=ACCENT_TEAL_HOVER,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 6))

        info_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        info_box.pack(fill="both", expand=True, pady=(0, 8))

        lbl_latest = tk.Label(
            info_box,
            text="กำลังตรวจสอบเวอร์ชัน RAM ล่าสุดจาก GitHub...",
            font=(UI_FONT, 10, "bold"),
            fg=ACCENT_AMBER,
            bg=BG_MAIN,
            anchor="w",
            justify="left",
            wraplength=515,
        )
        lbl_latest.pack(fill="x", padx=12, pady=(10, 4))

        txt_notes = tk.Text(
            info_box,
            height=6,
            bg=BG_MAIN,
            fg=FG_MUTED,
            relief="flat",
            font=(UI_FONT, 9),
            wrap="word",
        )
        txt_notes.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        txt_notes.insert("1.0", "กำลังเชื่อมต่อ api.github.com ...")
        txt_notes.configure(state="disabled")

        var_prog = tk.DoubleVar(value=0.0)
        prog_bar = ttk.Progressbar(body, variable=var_prog, maximum=100)
        prog_bar.pack(fill="x", pady=(0, 4))

        lbl_prog = tk.Label(
            body, text="พร้อมตรวจสอบ", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_CARD, anchor="w"
        )
        lbl_prog.pack(fill="x", pady=(0, 8))

        foot = tk.Frame(body, bg=BG_CARD)
        foot.pack(fill="x")

        state_holder: dict = {"release": None, "busy": False}

        btn_install = self._make_btn(
            foot,
            "⬇ ติดตั้ง / อัปเดต RAM จาก GitHub",
            lambda: _start_install(),
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 9, "bold"),
            padx=14,
            pady=6,
        )
        btn_install.configure(state="disabled")
        btn_install.pack(side="left")

        btn_close = self._make_btn(
            foot, "ปิด", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 9), padx=14, pady=6
        )
        btn_close.pack(side="right")

        def _set_notes(text: str) -> None:
            if not dlg.winfo_exists():
                return
            txt_notes.configure(state="normal")
            txt_notes.delete("1.0", "end")
            txt_notes.insert("1.0", text)
            txt_notes.configure(state="disabled")

        def _check_now() -> None:
            if state_holder["busy"]:
                return
            repo_clean = normalize_github_repo(var_repo.get())
            var_repo.set(repo_clean)
            self.config.ram_github_repo = repo_clean
            save_config(self.config)
            btn_install.configure(state="disabled")
            lbl_latest.configure(text=f"กำลังเช็ก {repo_clean} ...", fg=ACCENT_AMBER)
            lbl_prog.configure(text="กำลังดึงข้อมูล Release จาก GitHub...", fg=FG_MUTED)

            def _worker() -> None:
                try:
                    rel = fetch_latest_ram_release(repo_clean)
                    state_holder["release"] = rel
                except Exception as exc:
                    err = str(exc)

                    def _err() -> None:
                        if not dlg.winfo_exists():
                            return
                        lbl_latest.configure(text=f"❌ เช็กอัปเดตไม่สำเร็จ ({repo_clean})", fg=ACCENT_RED_HOVER)
                        lbl_prog.configure(text=err, fg=ACCENT_RED_HOVER)
                        _set_notes(err)

                    self.root.after(0, _err)
                    return

                def _ok() -> None:
                    if not dlg.winfo_exists():
                        return
                    inst_now = get_installed_ram_info(self.var_ram_folder.get().strip() or self.config.ram_folder)
                    size_mb = rel.asset_size / (1024 * 1024) if rel.asset_size else 0.0
                    is_installed = bool(inst_now.get("installed"))
                    cur_v = inst_now.get("version") or "0.0.0"
                    cmp = compare_ram_versions(rel.version, cur_v) if is_installed else 1
                    if not is_installed:
                        lbl_latest.configure(
                            text=f"📥 พร้อมติดตั้ง RAM v{rel.version} ({rel.asset_name} — {size_mb:.2f} MB)",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        btn_install.configure(text=f"⬇ ติดตั้ง RAM v{rel.version} เดี๋ยวนี้", state="normal")
                    elif cmp > 0:
                        lbl_latest.configure(
                            text=f"🎉 พบ RAM เวอร์ชันใหม่ v{rel.version} (เครื่องคุณใช้ v{cur_v})",
                            fg=ACCENT_GREEN_HOVER,
                        )
                        btn_install.configure(text=f"⬇ อัปเดตเป็น v{rel.version}", state="normal")
                    else:
                        lbl_latest.configure(
                            text=f"✅ RAM ของคุณเป็นเวอร์ชันล่าสุดแล้ว (v{cur_v}) — สามารถติดตั้งทับซ้ำได้ถ้าไฟล์เสีย",
                            fg="#38BDF8",
                        )
                        btn_install.configure(text=f"🔁 ติดตั้งซ้ำ / ซ่อมไฟล์ v{rel.version}", state="normal")

                    notes = rel.release_notes or f"แหล่งที่มา: https://github.com/{rel.repo}\nไฟล์: {rel.asset_name}"
                    _set_notes(notes)
                    lbl_prog.configure(text=f"พร้อมใช้งาน ({rel.repo} | {rel.tag_name})", fg=FG_MUTED)

                self.root.after(0, _ok)

            threading.Thread(target=_worker, daemon=True).start()

        def _start_install() -> None:
            rel = state_holder.get("release")
            if not rel or state_holder["busy"]:
                return
            state_holder["busy"] = True
            btn_install.configure(state="disabled")
            btn_recheck.configure(state="disabled")
            btn_close.configure(state="disabled")

            target = self.var_ram_folder.get().strip() or self.config.ram_folder or str(get_default_managed_ram_dir())

            def _prog(stage: str, got: int, total: int) -> None:
                def _ui() -> None:
                    if not dlg.winfo_exists():
                        return
                    if stage == "downloading":
                        pct = (got * 100.0 / total) if total > 0 else 50.0
                        var_prog.set(min(95.0, pct))
                        lbl_prog.configure(
                            text=f"กำลังดาวน์โหลด {got / (1024 * 1024):.2f} / {max(got, total) / (1024 * 1024):.2f} MB...",
                            fg="#7DD3FC",
                        )
                    else:
                        var_prog.set(96.0)
                        lbl_prog.configure(text="กำลังสำรองข้อมูลผู้ใช้ + แตกไฟล์ติดตั้ง RAM...", fg=ACCENT_AMBER)

                self.root.after(0, _ui)

            def _worker() -> None:
                try:
                    dest_dir = install_or_update_ram(
                        target_folder=target,
                        release=rel,
                        stop_ram_cb=lambda: self.monitor.close_ram_processes(),
                        progress_cb=_prog,
                    )

                    def _done() -> None:
                        self.var_ram_folder.set(str(dest_dir))
                        self.config.ram_folder = str(dest_dir)
                        self._update_ram_path_indicator()
                        self._save_current_config()
                        if dlg.winfo_exists():
                            var_prog.set(100.0)
                            lbl_prog.configure(text=f"✅ ติดตั้ง RAM v{rel.version} สำเร็จ!", fg=ACCENT_GREEN_HOVER)
                        self.log(f"📦 ติดตั้ง / อัปเดต RAM v{rel.version} สำเร็จที่ {dest_dir} (ข้อมูลบัญชีเดิมปลอดภัย)", "success")
                        threading.Thread(
                            target=lambda: self._restart_ram_preserving_mode(str(dest_dir), "🚀 "),
                            daemon=True,
                        ).start()
                        if dlg.winfo_exists():
                            btn_close.configure(state="normal")
                            messagebox.showinfo(
                                "ติดตั้ง / อัปเดต RAM สำเร็จ",
                                f"ติดตั้ง Roblox Account Manager v{rel.version} สำเร็จแล้ว\n"
                                f"ตำแหน่ง: {dest_dir}\n\n"
                                "กำลังเปิด RAM และโหลดรายชื่อบัญชีให้อัตโนมัติครับ",
                                parent=dlg,
                            )
                            dlg.destroy()

                    self.root.after(0, _done)
                except Exception as exc:
                    err = str(exc)

                    def _fail() -> None:
                        state_holder["busy"] = False
                        if dlg.winfo_exists():
                            btn_install.configure(state="normal")
                            btn_recheck.configure(state="normal")
                            btn_close.configure(state="normal")
                            lbl_prog.configure(text=f"❌ ผิดพลาด: {err}", fg=ACCENT_RED_HOVER)
                            messagebox.showerror("ติดตั้ง RAM ไม่สำเร็จ", err, parent=dlg)

                    self.root.after(0, _fail)

            threading.Thread(target=_worker, daemon=True).start()

        self._fit_popup_to_screen(dlg, body, min_w=480, min_h=360, pref_w=600, pref_h=450)
        _check_now()

    def open_ram_settings_dialog(self) -> None:
        """Phase 2: Unified RAM Settings editor (RAMSettings.ini + Hidden Engine + WebServer + GitHub source)."""
        ram_dir = self.var_ram_folder.get().strip() or self.config.ram_folder
        if not resolve_ram_exe(ram_dir):
            if messagebox.askyesno(
                "ยังไม่ได้ติดตั้ง RAM",
                "ยังไม่พบไฟล์ Roblox Account Manager.exe\n"
                "ต้องการเปิดหน้าติดตั้ง RAM จาก GitHub ทันทีเลยหรือไม่?",
            ):
                self.open_ram_updater_dialog()
            return

        ini_data = load_ram_settings(ram_dir)
        installed_info = get_installed_ram_info(ram_dir)

        dlg = tk.Toplevel(self.root)
        dlg.title("ตั้งค่า Roblox Account Manager (RAM Engine Settings)")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        top_hdr = tk.Frame(body, bg=BG_CARD)
        top_hdr.pack(fill="x")
        tk.Label(
            top_hdr,
            text="⚙️ ตั้งค่า RAM Engine & ควบคุมทั้งหมดใน Auto Rejoiner",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(side="left")
        self._make_btn(
            top_hdr,
            "📦 อัปเดต RAM (GitHub)",
            lambda: (dlg.destroy(), self.open_ram_updater_dialog()),
            bg="#155E63",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right")

        ver_txt = f"v{installed_info['version']}" if installed_info.get("version") else "-"
        tk.Label(
            body,
            text=f"เวอร์ชัน RAM ปัจจุบัน: {ver_txt}  |  ตำแหน่ง: {ram_dir}",
            font=(UI_FONT, 8),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 10))

        # Section 1: GitHub Source + Engine Mode
        sec1 = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        sec1.pack(fill="x", pady=(0, 8))
        tk.Label(
            sec1,
            text="1. แหล่งอัปเดต Git & การควบคุมจาก Auto Rejoiner",
            font=(UI_FONT, 9, "bold"),
            fg=ACCENT_BLUE_HOVER,
            bg=BG_MAIN,
        ).pack(anchor="w", padx=12, pady=(8, 4))

        repo_line = tk.Frame(sec1, bg=BG_MAIN)
        repo_line.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(repo_line, text="GitHub Repo:", font=(UI_FONT, 8, "bold"), fg=FG_TEXT, bg=BG_MAIN).pack(side="left", padx=(0, 6))
        var_git_repo = tk.StringVar(value=self.config.ram_github_repo or DEFAULT_RAM_GITHUB_REPO)
        tk.Entry(
            repo_line,
            textvariable=var_git_repo,
            bg=BG_INPUT,
            fg="#7DD3FC",
            insertbackground=FG_TEXT,
            relief="flat",
            font=(MONO_FONT, 9),
        ).pack(side="left", fill="x", expand=True, ipady=2)

        var_hidden_opt = tk.BooleanVar(value=self.config.ram_hidden_mode)
        var_ws_opt = tk.BooleanVar(value=self.config.ram_use_webserver or ini_data.enable_webserver)
        var_ws_port = tk.StringVar(value=str(ini_data.webserver_port))

        tk.Checkbutton(
            sec1,
            text="ซ่อนหน้าต่าง RAM ไว้เบื้องหลัง (Hidden Engine Mode — คุมทุกอย่างผ่าน Auto Rejoiner)",
            variable=var_hidden_opt,
            bg=BG_MAIN,
            fg=FG_TEXT,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            selectcolor=BG_CARD,
            font=(UI_FONT, 9),
            anchor="w",
        ).pack(anchor="w", padx=12, pady=1)

        ws_line = tk.Frame(sec1, bg=BG_MAIN)
        ws_line.pack(fill="x", padx=12, pady=(1, 8))
        tk.Checkbutton(
            ws_line,
            text="เปิด RAM Local WebServer API (สั่ง Join/Follow เบื้องหลังไม่แย่งเมาส์ | localhost เท่านั้น)",
            variable=var_ws_opt,
            bg=BG_MAIN,
            fg=FG_TEXT,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            selectcolor=BG_CARD,
            font=(UI_FONT, 9),
        ).pack(side="left")
        tk.Label(ws_line, text="Port:", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left", padx=(8, 4))
        tk.Entry(
            ws_line, textvariable=var_ws_port, width=6, bg=BG_INPUT, fg=FG_TEXT, relief="flat", font=(MONO_FONT, 9)
        ).pack(side="left", ipady=1)

        # Section 2: RAMSettings.ini checkboxes
        sec2 = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        sec2.pack(fill="both", expand=True, pady=(0, 8))
        tk.Label(
            sec2,
            text="2. ตั้งค่าภายใน Roblox Account Manager (RAMSettings.ini)",
            font=(UI_FONT, 9, "bold"),
            fg=ACCENT_BLUE_HOVER,
            bg=BG_MAIN,
        ).pack(anchor="w", padx=12, pady=(8, 4))

        var_multi = tk.BooleanVar(value=ini_data.enable_multi_rbx)
        var_autoclose = tk.BooleanVar(value=ini_data.auto_close_last_process)
        var_cookie_ref = tk.BooleanVar(value=ini_data.auto_cookie_refresh)
        var_save_pw = tk.BooleanVar(value=ini_data.save_passwords)
        var_hide_user = tk.BooleanVar(value=ini_data.hide_usernames)
        var_hide_alert = tk.BooleanVar(value=ini_data.hide_rbx_alert)
        var_shuffle = tk.BooleanVar(value=ini_data.shuffle_job_id)
        var_cef = tk.BooleanVar(value=ini_data.use_cefsharp_browser)
        var_chk_upd = tk.BooleanVar(value=ini_data.check_for_updates)
        var_unlock_fps = tk.BooleanVar(value=ini_data.unlock_fps)
        var_max_fps = tk.StringVar(value=str(ini_data.max_fps_value))
        var_join_delay = tk.StringVar(value=str(ini_data.account_join_delay_ms))

        checks_grid = tk.Frame(sec2, bg=BG_MAIN)
        checks_grid.pack(fill="x", padx=12, pady=2)
        checks_grid.grid_columnconfigure(0, weight=1)
        checks_grid.grid_columnconfigure(1, weight=1)

        chk_defs = [
            (var_multi, "Multi Roblox (เปิดหลายจอพร้อมกัน — แนะนำเปิด)", 0, 0),
            (var_autoclose, "Auto Close Last Process (ปิดจอเก่า — แนะนำปิด)", 0, 1),
            (var_cookie_ref, "Auto Cookie Refresh (ต่ออายุ Cookie อัตโนมัติ)", 1, 0),
            (var_save_pw, "Save Passwords (บันทึกรหัสผ่านไว้ใน RAM)", 1, 1),
            (var_hide_alert, "Hide Roblox Alert (ซ่อนกล่องเตือนเปิดซ้ำ)", 2, 0),
            (var_shuffle, "Shuffle Job ID (สุ่ม Job ID — แนะนำปิดสำหรับ VIP)", 2, 1),
            (var_hide_user, "Hide Usernames (ซ่อนชื่อบัญชีในหน้า RAM)", 3, 0),
            (var_cef, "Use CefSharp Browser (เบราว์เซอร์ในตัว RAM)", 3, 1),
            (var_chk_upd, "RAM เช็กอัปเดตเองตอนเปิดโปรแกรม", 4, 0),
        ]
        for v, lbl_t, r_i, c_i in chk_defs:
            tk.Checkbutton(
                checks_grid,
                text=lbl_t,
                variable=v,
                bg=BG_MAIN,
                fg=FG_TEXT,
                activebackground=BG_MAIN,
                activeforeground=FG_TEXT,
                selectcolor=BG_CARD,
                font=(UI_FONT, 8),
                anchor="w",
            ).grid(row=r_i, column=c_i, sticky="w", padx=(0, 8), pady=1)

        num_row = tk.Frame(sec2, bg=BG_MAIN)
        num_row.pack(fill="x", padx=12, pady=(8, 10))
        tk.Label(num_row, text="AccountJoinDelay (ms):", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left")
        tk.Entry(num_row, textvariable=var_join_delay, width=7, bg=BG_INPUT, fg=FG_TEXT, relief="flat", font=(MONO_FONT, 9)).pack(
            side="left", padx=(4, 14), ipady=1
        )
        tk.Checkbutton(
            num_row,
            text="Unlock FPS (ใน RAM)",
            variable=var_unlock_fps,
            bg=BG_MAIN,
            fg=FG_TEXT,
            activebackground=BG_MAIN,
            activeforeground=FG_TEXT,
            selectcolor=BG_CARD,
            font=(UI_FONT, 8),
        ).pack(side="left")
        tk.Label(num_row, text="Max FPS:", font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN).pack(side="left", padx=(6, 4))
        tk.Entry(num_row, textvariable=var_max_fps, width=5, bg=BG_INPUT, fg=FG_TEXT, relief="flat", font=(MONO_FONT, 9)).pack(
            side="left", ipady=1
        )

        tk.Label(
            body,
            text="ℹ️ การบันทึกจะปิด RAM ชั่วคราว → เขียน RAMSettings.ini อย่างปลอดภัย → เปิด RAM กลับมาใหม่ให้อัตโนมัติ",
            font=(UI_FONT, 8),
            fg=ACCENT_AMBER,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 8))

        foot = tk.Frame(body, bg=BG_CARD)
        foot.pack(fill="x")

        def _save_and_apply() -> None:
            try:
                ws_port_v = max(1024, min(65535, int(var_ws_port.get().strip() or "7963")))
                max_fps_v = max(15, min(999, int(var_max_fps.get().strip() or "120")))
                delay_ms_v = max(0, min(30000, int(var_join_delay.get().strip() or "2500")))
            except ValueError:
                messagebox.showwarning("ค่าตัวเลขไม่ถูกต้อง", "กรุณากรอก Port, Delay และ Max FPS เป็นตัวเลขจำนวนเต็ม", parent=dlg)
                return

            self.config.ram_github_repo = normalize_github_repo(var_git_repo.get())
            self.config.ram_hidden_mode = bool(var_hidden_opt.get())
            self.config.ram_use_webserver = bool(var_ws_opt.get())
            self.var_ram_hidden.set(self.config.ram_hidden_mode)
            self._save_current_config()

            ini_data.enable_multi_rbx = bool(var_multi.get())
            ini_data.auto_close_last_process = bool(var_autoclose.get())
            ini_data.auto_cookie_refresh = bool(var_cookie_ref.get())
            ini_data.save_passwords = bool(var_save_pw.get())
            ini_data.hide_usernames = bool(var_hide_user.get())
            ini_data.hide_rbx_alert = bool(var_hide_alert.get())
            ini_data.shuffle_job_id = bool(var_shuffle.get())
            ini_data.use_cefsharp_browser = bool(var_cef.get())
            ini_data.check_for_updates = bool(var_chk_upd.get())
            ini_data.unlock_fps = bool(var_unlock_fps.get())
            ini_data.max_fps_value = max_fps_v
            ini_data.account_join_delay_ms = delay_ms_v
            ini_data.enable_webserver = bool(var_ws_opt.get())
            ini_data.webserver_port = ws_port_v
            ini_data.allow_launch_account = True
            ini_data.allow_get_accounts = True
            ini_data.every_request_requires_password = False
            ini_data.allow_external_connections = False

            dlg.destroy()

            def _apply_worker() -> None:
                closed = self.monitor.close_ram_processes()
                if closed > 0:
                    time.sleep(0.7)
                ini_out = save_ram_settings_ini(ram_dir, ini_data)
                self.log(
                    f"⚙️ บันทึก {ini_out.name} สำเร็จ (MultiRbx={ini_data.enable_multi_rbx}, WebServer={ini_data.enable_webserver}:{ini_data.webserver_port}, Hidden={self.config.ram_hidden_mode})",
                    "success",
                )
                try:
                    self._restart_ram_preserving_mode(ram_dir, "🚀 ")
                except Exception as exc:
                    self.log(f"เปิด RAM ใหม่หลังบันทึกค่าไม่สำเร็จ: {exc}", "error")

            threading.Thread(target=_apply_worker, daemon=True).start()

        self._make_btn(
            foot,
            "💾 บันทึก & รีสตาร์ท RAM เพื่อใช้ค่าใหม่",
            _save_and_apply,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            font=(UI_FONT, 9, "bold"),
            padx=14,
            pady=6,
        ).pack(side="left")

        self._make_btn(
            foot, "ยกเลิก", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, font=(UI_FONT, 9), padx=14, pady=6
        ).pack(side="right")
        self._fit_popup_to_screen(dlg, body, min_w=500, min_h=400, pref_w=620, pref_h=620)

    # ── Header Actions ──────────────────────────────────────────────────────────

    def apply_ultra_low_10_mode(self) -> None:
        ok, msg = self.monitor.apply_lowest_graphics_settings(fps_cap=5, mute_audio=True)
        self.log(f"🚀 [โหมด 100 จอ] {msg} | ตั้งขนาดจอเล็กสุด 240x180 (Roblox จะย่อให้เล็กที่สุดเท่าที่รองรับ)", "success" if ok else "error")
        self.var_auto_trim_ram.set(True)
        self.var_auto_resize.set(True)
        self.var_auto_mute.set(True)
        if self.var_gem_ocr_enabled.get():
            self.log("💎 คงขนาดจอเล็กสุดไว้ตามที่ตั้งค่า (ตอนสแกน Gem จะขยายชั่วคราวเป็น 480x360 แล้วคืนกลับอัตโนมัติ)", "info")
        self.var_res_preset.set("240x180")
        self._save_current_config()
        self.trim_ram_now()

    def mute_all_now(self) -> None:
        self.var_auto_mute.set(True)
        self._save_current_config()

        def _worker() -> None:
            cnt = self.monitor.set_all_roblox_mute(True)
            self.log(
                f"🔇 ปิดเสียงทุกหน้าต่าง Roblox (เพลง + เอฟเฟกต์) เรียบร้อยแล้ว ({cnt} ช่องเสียง)"
                if cnt > 0
                else "🔇 เปิดโหมดปิดเสียงอัตโนมัติแล้ว (ยังไม่พบหน้าต่าง Roblox ที่กำลังเล่นเสียง)",
                "success" if cnt > 0 else "info",
            )

        threading.Thread(target=_worker, daemon=True).start()

    def unmute_all_now(self) -> None:
        self.var_auto_mute.set(False)
        self._save_current_config()

        def _worker() -> None:
            cnt = self.monitor.set_all_roblox_mute(False)
            self.log(
                f"🔊 เปิดเสียงหน้าต่าง Roblox กลับมาแล้ว ({cnt} ช่องเสียง)",
                "info",
            )

        threading.Thread(target=_worker, daemon=True).start()

    def open_max_windows_calculator(self) -> None:
        """Analyze PC hardware (RAM, Pagefile, CPU, GPU VRAM) and estimate max Roblox windows."""
        dlg = tk.Toplevel(self.root)
        dlg.title("คำนวณจำนวนหน้าจอ Roblox ที่เปิดได้สูงสุด")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        body = self._create_scrollable_dialog_body(dlg)

        tk.Label(
            body,
            text="📊 คำนวณจำนวนหน้าจอ Roblox ที่เครื่องนี้เปิดได้สูงสุด",
            font=(UI_FONT, 12, "bold"),
            fg="#A29BFE",
            bg=BG_CARD,
        ).pack(anchor="w")

        tk.Label(
            body,
            text="วิเคราะห์จากสเปคเครื่องจริง (RAM, Pagefile, CPU, การ์ดจอ VRAM) แบบเรียลไทม์",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 10))

        # Hardware spec box
        spec_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        spec_box.pack(fill="x", pady=(0, 10))
        lbl_specs = tk.Label(
            spec_box,
            text="กำลังสแกนสเปคเครื่อง...",
            font=(LOG_FONT, 9),
            fg=FG_TEXT,
            bg=BG_MAIN,
            justify="left",
            anchor="w",
        )
        lbl_specs.pack(fill="x", padx=12, pady=10)

        # 3-column result cards
        cards = tk.Frame(body, bg=BG_CARD)
        cards.pack(fill="x", pady=(0, 10))
        cards.grid_columnconfigure(0, weight=1, uniform="calc")
        cards.grid_columnconfigure(1, weight=1, uniform="calc")
        cards.grid_columnconfigure(2, weight=1, uniform="calc")

        def _make_card(col: int, title: str, subtitle: str, accent: str) -> tk.Label:
            c = tk.Frame(cards, bg=BG_MAIN, highlightbackground=accent, highlightthickness=1)
            c.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 5, 0 if col == 2 else 5))
            tk.Label(c, text=title, font=(UI_FONT, 9, "bold"), fg=accent, bg=BG_MAIN).pack(pady=(10, 2))
            lbl_num = tk.Label(c, text="-- จอ", font=(UI_FONT, 20, "bold"), fg=FG_TEXT, bg=BG_MAIN)
            lbl_num.pack(pady=2)
            tk.Label(
                c, text=subtitle, font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN, wraplength=155, justify="center"
            ).pack(padx=6, pady=(0, 10))
            return lbl_num

        lbl_normal = _make_card(0, "โหมดปกติ", "กราฟิกปกติ\nเปิดหน้าต่างไว้", ACCENT_BLUE_HOVER)
        lbl_low = _make_card(1, "โหมด 100 จอ", "Lv1 + 5FPS + 240x180\n+ ปิดเสียง + ล้าง RAM", ACCENT_GREEN_HOVER)
        lbl_ultra = _make_card(2, "โหมดสูงสุด", "โหมด 100 จอ +\nพับจอ + Pagefile", "#A29BFE")

        # Bottleneck & Recommendations
        rec_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        rec_box.pack(fill="both", expand=True, pady=(0, 10))
        lbl_rec = tk.Label(
            rec_box,
            text="",
            font=(UI_FONT, 9),
            fg=FG_TEXT,
            bg=BG_MAIN,
            justify="left",
            anchor="nw",
            wraplength=540,
        )
        lbl_rec.pack(fill="both", expand=True, padx=12, pady=10)

        def _populate() -> None:
            rep = self.monitor.get_hardware_capacity_report()
            vram_txt = f"{rep['gpu_vram_gb']} GB VRAM" if rep["gpu_vram_gb"] > 0 else "Shared VRAM"
            live_line = (
                f"\nRoblox ที่เปิดอยู่ตอนนี้ : {rep['live_roblox_count']} จอ (เฉลี่ย ~{int(rep['avg_roblox_mb'])} MB/จอ)"
                if rep["live_roblox_count"] > 0
                else "\nRoblox ที่เปิดอยู่ตอนนี้ : 0 จอ"
            )
            spec_text = (
                f"CPU                : {rep['cpu_name']} ({rep['cpu_threads']} Threads)\n"
                f"RAM จริง           : {rep['total_ram_gb']} GB (ใช้ไป {rep['used_ram_gb']} GB / {rep['ram_pct']}% | ว่าง {rep['avail_ram_gb']} GB)\n"
                f"Pagefile / Commit  : Pagefile ~{rep['pagefile_gb']} GB (รวม Commit {rep['total_commit_gb']} GB | ว่าง {rep['avail_commit_gb']} GB)\n"
                f"การ์ดจอ (GPU)      : {rep['gpu_name']} ({vram_txt})"
                f"{live_line}"
            )
            lbl_specs.configure(text=spec_text)
            lbl_normal.configure(text=f"{rep['normal_max']} จอ")
            lbl_low.configure(text=f"{rep['low_mode_max']} จอ")
            lbl_ultra.configure(text=f"{rep['ultra_max']} จอ")

            lim = rep["limits_detail"]
            rec_lines = [
                f"⚡ คอขวดหลักของเครื่องนี้: {rep['bottleneck']}",
                f"   (เพดานแยกตามชิ้นส่วน — RAM: {lim['ram']} จอ | Pagefile: {lim['commit']} จอ | VRAM: {lim['vram']} จอ | CPU: {lim['cpu']} จอ)",
                "",
                "💡 คำแนะนำ:",
            ] + [f"• {r}" for r in rep["recommendations"]]
            lbl_rec.configure(text="\n".join(rec_lines))

            self.log(
                f"📊 คำนวณจอสูงสุด: โหมดปกติ {rep['normal_max']} จอ | โหมด 100 จอ {rep['low_mode_max']} จอ | โหมดสูงสุด (+พับจอ) {rep['ultra_max']} จอ (คอขวด: {rep['bottleneck']})",
                "info",
            )

        btn_row = tk.Frame(body, bg=BG_CARD)
        btn_row.pack(fill="x")

        def _apply_max_mode() -> None:
            self.var_auto_minimize.set(True)
            self.apply_ultra_low_10_mode()
            dlg.destroy()

        self._make_btn(
            btn_row,
            "เปิดใช้โหมด 100 จอ + พับจออัตโนมัติ",
            _apply_max_mode,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            padx=10,
            pady=6,
        ).pack(side="left")
        self._make_btn(
            btn_row,
            "Setup Pagefile (16/32/64 GB)",
            lambda: (dlg.destroy(), self.open_pagefile_dialog()),
            bg="#4A3516",
            hover=ACCENT_AMBER,
            padx=10,
            pady=6,
        ).pack(side="left", padx=(6, 0))
        self._make_btn(
            btn_row,
            "คำนวณใหม่",
            _populate,
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            padx=10,
            pady=6,
        ).pack(side="left", padx=(6, 0))
        self._make_btn(
            btn_row,
            "ปิด",
            dlg.destroy,
            bg=BG_INPUT,
            hover=BG_HOVER,
            padx=12,
            pady=6,
        ).pack(side="right")

        _populate()
        self._fit_popup_to_screen(dlg, body, min_w=480, min_h=380, pref_w=610, pref_h=520)

    def open_pagefile_dialog(self) -> None:
        """Dialog to configure Windows Pagefile (Virtual RAM): 16 GB / 32 GB / 64 GB or Auto."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Setup Pagefile — เพิ่ม Virtual RAM (16 / 32 / 64 GB)")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        outer_wrap = tk.Frame(dlg, bg=BG_CARD)
        outer_wrap.pack(fill="both", expand=True)

        pf_canvas = tk.Canvas(outer_wrap, bg=BG_CARD, highlightthickness=0, bd=0)
        pf_sb = ttk.Scrollbar(outer_wrap, orient="vertical", command=pf_canvas.yview)
        body = tk.Frame(pf_canvas, bg=BG_CARD)
        body.bind(
            "<Configure>",
            lambda _e: pf_canvas.configure(scrollregion=pf_canvas.bbox("all")),
        )
        pf_win = pf_canvas.create_window((0, 0), window=body, anchor="nw")
        pf_canvas.bind(
            "<Configure>",
            lambda e: pf_canvas.itemconfig(pf_win, width=e.width),
        )
        pf_canvas.configure(yscrollcommand=pf_sb.set)
        pf_canvas.pack(side="left", fill="both", expand=True, padx=(16, 4), pady=12)
        pf_sb.pack(side="right", fill="y", pady=12)

        def _on_pf_wheel(ev: tk.Event) -> None:
            if pf_canvas.winfo_exists():
                pf_canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units")

        dlg.bind("<MouseWheel>", _on_pf_wheel)

        tk.Label(
            body,
            text="💾 ตั้งค่า Pagefile (เพิ่ม Virtual RAM บน SSD)",
            font=(UI_FONT, 12, "bold"),
            fg=ACCENT_AMBER,
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text="ช่วยขยายหน่วยความจำเสมือน (Commit Limit) ให้เปิด Roblox หลายจอได้มากขึ้นโดยไม่เด้ง/แครช",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        # Current RAM & Pagefile Info
        rep = self.monitor.get_hardware_capacity_report()
        drives = self.monitor.list_fixed_drives_gb() or [("C:", 0.0, 0.0)]

        info_box = tk.Frame(body, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        info_box.pack(fill="x", pady=(0, 10))
        cfg_pf = self.monitor.get_configured_pagefile_summary()
        lbl_pf_info = tk.Label(
            info_box,
            text=(
                f"RAM จริง (Physical) : {rep['total_ram_gb']} GB\n"
                f"Pagefile ใช้งานจริง  : ~{rep['pagefile_gb']} GB (Commit รวม {rep['total_commit_gb']} GB)\n"
                f"ค่าที่ตั้งไว้ในระบบ   : {cfg_pf or 'อัตโนมัติ'} (มีผลหลัง Restart)"
            ),
            font=(LOG_FONT, 9),
            fg=FG_TEXT,
            bg=BG_MAIN,
            justify="left",
            anchor="w",
        )
        lbl_pf_info.pack(fill="x", padx=12, pady=8)

        # Drive selection (wrapped grid so 2-4+ drives never clip horizontally)
        drv_wrap = tk.Frame(body, bg=BG_CARD)
        drv_wrap.pack(fill="x", pady=(0, 10))
        tk.Label(
            drv_wrap,
            text="เลือกไดรฟ์ SSD ที่เก็บ Pagefile:",
            font=(UI_FONT, 9, "bold"),
            fg=FG_TEXT,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(0, 4))

        drv_grid = tk.Frame(drv_wrap, bg=BG_CARD)
        drv_grid.pack(fill="x")
        var_drive = tk.StringVar(value=drives[0][0])
        for idx_d, (d_letter, free_gb, total_gb) in enumerate(drives):
            tk.Radiobutton(
                drv_grid,
                text=f"{d_letter} (ว่าง {free_gb} / {total_gb} GB)",
                variable=var_drive,
                value=d_letter,
                bg=BG_CARD,
                fg=FG_TEXT,
                activebackground=BG_CARD,
                activeforeground=FG_TEXT,
                selectcolor=BG_MAIN,
                font=(UI_FONT, 9),
                highlightthickness=0,
                cursor="hand2",
            ).grid(row=idx_d // 2, column=idx_d % 2, sticky="w", padx=(0, 14), pady=1)

        # Preset Size Cards (16 GB / 32 GB / 64 GB)
        tk.Label(body, text="เลือกขนาด Pagefile (Virtual RAM) ที่ต้องการตั้งค่า:", font=(UI_FONT, 9, "bold"), fg=FG_TEXT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))

        cards = tk.Frame(body, bg=BG_CARD)
        cards.pack(fill="x", pady=(0, 10))
        cards.grid_columnconfigure(0, weight=1, uniform="pf")
        cards.grid_columnconfigure(1, weight=1, uniform="pf")
        cards.grid_columnconfigure(2, weight=1, uniform="pf")

        lbl_status = tk.Label(body, text="", font=(UI_FONT, 9), fg=FG_MUTED, bg=BG_CARD, wraplength=540, justify="left", anchor="w")

        def _apply_size(size_gb: int) -> None:
            drv = var_drive.get()
            if size_gb > 0:
                if not messagebox.askyesno(
                    "ยืนยันการตั้งค่า Pagefile",
                    f"ต้องการตั้งค่า Pagefile (Virtual RAM) ขนาด {size_gb} GB บนไดรฟ์ {drv} ใช่หรือไม่?\n\n"
                    "• Windows จะเด้งหน้าต่างขอสิทธิ์ผู้ดูแลระบบ (UAC) กรุณากด Yes\n"
                    "• หลังปรับเสร็จ แนะนำให้ Restart เครื่อง 1 ครั้งเพื่อให้มีผลสมบูรณ์",
                    parent=dlg,
                ):
                    return
            else:
                if not messagebox.askyesno(
                    "คืนค่า Pagefile อัตโนมัติ",
                    "ต้องการคืนค่า Pagefile ให้ Windows จัดการอัตโนมัติ (System Managed) ใช่หรือไม่?",
                    parent=dlg,
                ):
                    return

            lbl_status.configure(text="กำลังขอสิทธิ์ผู้ดูแลระบบ (UAC) และตั้งค่า Pagefile...", fg=ACCENT_BLUE_HOVER)

            def _worker() -> None:
                ok, msg = self.monitor.apply_pagefile_setting(get_config_dir(), size_gb=size_gb, drive=drv)

                def _done() -> None:
                    self.log(f"💾 {msg}", "success" if ok else "error")
                    if dlg.winfo_exists():
                        lbl_status.configure(
                            text=("✅ " + msg + " — แนะนำให้ Restart เครื่อง 1 ครั้ง") if ok else ("❌ " + msg),
                            fg=ACCENT_GREEN_HOVER if ok else ACCENT_RED_HOVER,
                        )
                        if ok:
                            new_cfg_pf = self.monitor.get_configured_pagefile_summary()
                            lbl_pf_info.configure(
                                text=(
                                    f"RAM จริง (Physical) : {rep['total_ram_gb']} GB\n"
                                    f"Pagefile ใช้งานจริง  : ~{rep['pagefile_gb']} GB (Commit รวม {rep['total_commit_gb']} GB)\n"
                                    f"ค่าที่ตั้งไว้ในระบบ   : {new_cfg_pf or 'อัตโนมัติ'} (รอ Restart)"
                                )
                            )
                    if ok:
                        restart_now = messagebox.askyesno(
                            "ตั้งค่า Pagefile สำเร็จ — แนะนำให้ Restart เครื่อง",
                            f"{msg}\n\n"
                            "⚠️ แนะนำให้รีสตาร์ทเครื่อง (Restart Windows) 1 ครั้ง เพื่อให้ค่า Pagefile ใหม่เริ่มทำงานเต็มประสิทธิภาพ\n\n"
                            "ต้องการรีสตาร์ทเครื่องตอนนี้เลยหรือไม่? (กด No เพื่อรีสตาร์ทเองภายหลัง)",
                            parent=dlg if dlg.winfo_exists() else self.root,
                        )
                        if restart_now:
                            import subprocess
                            subprocess.Popen(["shutdown", "/r", "/t", "5"], creationflags=0x08000000)
                            self.log("🔄 กำลังรีสตาร์ท Windows ใน 5 วินาที...", "warn")

                self.root.after(0, _done)

            threading.Thread(target=_worker, daemon=True).start()

        presets = [
            (0, 16, "16 GB", "เหมาะสำหรับ RAM 8–16 GB\n(เปิด ~10–14 จอ)", ACCENT_BLUE_HOVER, "#1B334D"),
            (1, 32, "32 GB (แนะนำ)", "เหมาะสำหรับเปิด 15–30 จอ\nสมดุลที่สุดสำหรับ SSD", ACCENT_GREEN_HOVER, "#1A3D2D"),
            (2, 64, "64 GB", "สายเปิดหนัก 30–100 จอ\n(ต้องมีพื้นที่ว่าง ≥ 74 GB)", "#A29BFE", "#2E254B"),
        ]
        for col, gb, title, desc, accent, btn_bg in presets:
            c = tk.Frame(cards, bg=BG_MAIN, highlightbackground=accent, highlightthickness=1)
            c.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 5, 0 if col == 2 else 5))
            tk.Label(c, text=title, font=(UI_FONT, 10, "bold"), fg=accent, bg=BG_MAIN).pack(pady=(10, 4))
            tk.Label(c, text=desc, font=(UI_FONT, 8), fg=FG_MUTED, bg=BG_MAIN, justify="center").pack(padx=6, pady=(0, 8))
            self._make_btn(
                c,
                f"ตั้งเป็น {gb} GB",
                lambda s=gb: _apply_size(s),
                bg=btn_bg,
                hover=accent,
                font=(UI_FONT, 8, "bold"),
                padx=10,
                pady=5,
            ).pack(fill="x", padx=10, pady=(0, 10))

        # Restart recommendation notice
        warn_box = tk.Frame(body, bg="#2C2212", highlightbackground=ACCENT_AMBER, highlightthickness=1)
        warn_box.pack(fill="x", pady=(0, 8))
        tk.Label(
            warn_box,
            text="⚠️ คำแนะนำสำคัญ: หลังกดตั้งค่า Pagefile เสร็จแล้ว แนะนำให้ Restart เครื่อง 1 ครั้ง\nเพื่อให้ Windows สร้างไฟล์ pagefile.sys ขนาดใหม่และเปิดใช้งาน Virtual RAM ได้เต็มที่",
            font=(UI_FONT, 8, "bold"),
            fg="#FDE68A",
            bg="#2C2212",
            justify="left",
            anchor="w",
            wraplength=540,
        ).pack(fill="x", padx=10, pady=7)

        lbl_status.pack(fill="x", pady=(0, 6))

        foot = tk.Frame(body, bg=BG_CARD)
        foot.pack(fill="x", pady=(0, 4))
        self._make_btn(
            foot,
            "คืนค่าอัตโนมัติ (Windows Auto)",
            lambda: _apply_size(0),
            bg=BG_INPUT,
            hover=ACCENT_BLUE,
            font=(UI_FONT, 8, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left")
        self._make_btn(
            foot,
            "ปิด",
            dlg.destroy,
            bg=BG_INPUT,
            hover=BG_HOVER,
            padx=14,
            pady=6,
        ).pack(side="right")

        # Auto-fit dialog to actual rendered content on any screen/DPI scaling
        dlg.update_idletasks()
        sw = max(640, dlg.winfo_screenwidth())
        sh = max(500, dlg.winfo_screenheight())
        req_w = max(610, body.winfo_reqwidth() + 48)
        req_h = max(490, body.winfo_reqheight() + 36)
        w = min(req_w, sw - 40)
        h = min(req_h, sh - 70)
        rx = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        ry = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 2)
        x = max(16, min(rx, sw - w - 16))
        y = max(16, min(ry, sh - h - 40))
        dlg.geometry(f"{w}x{h}+{x}+{y}")
        dlg.minsize(min(540, sw - 40), min(420, sh - 70))

    def open_user_guide_dialog(self) -> None:
        """Open a clean, scrollable Thai setup & troubleshooting guide for customers."""
        dlg = tk.Toplevel(self.root)
        dlg.title("คู่มือการตั้งค่าและการใช้งาน — SAAS - Roblox Smart Auto-rejoin & Account System")
        dlg.configure(bg=BG_CARD)
        dlg.resizable(True, True)
        dlg.transient(self.root)
        dlg.grab_set()

        sw = max(640, dlg.winfo_screenwidth())
        sh = max(480, dlg.winfo_screenheight())
        w = min(680, sw - 40)
        h = min(580, sh - 70)
        rx = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        ry = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // 2)
        dlg.geometry(f"{w}x{h}+{max(16, min(rx, sw - w - 16))}+{max(16, min(ry, sh - h - 40))}")
        dlg.minsize(min(500, sw - 40), min(380, sh - 70))

        head = tk.Frame(dlg, bg=BG_CARD)
        head.pack(fill="x", padx=18, pady=(14, 8))
        tk.Label(
            head,
            text="📖 คู่มือการตั้งค่าและการใช้งาน SAAS - Roblox Smart Auto-rejoin & Account System",
            font=(UI_FONT, 12, "bold"),
            fg="#38BDF8",
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            head,
            text="ขั้นตอนเริ่มต้นใช้งานสำหรับมือใหม่ การตั้งค่าหลายจอ การเชื่อม Telegram และวิธีแก้ปัญหาที่พบบ่อย",
            font=(UI_FONT, 9),
            fg=FG_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 0))

        body_wrap = tk.Frame(dlg, bg=BG_MAIN, highlightbackground=BORDER, highlightthickness=1)
        body_wrap.pack(fill="both", expand=True, padx=18, pady=(0, 10))

        txt = tk.Text(
            body_wrap,
            bg=BG_MAIN,
            fg=FG_TEXT,
            font=(UI_FONT, 9),
            relief="flat",
            wrap="word",
            padx=14,
            pady=12,
            spacing1=2,
            spacing2=2,
            spacing3=4,
        )
        sb = ttk.Scrollbar(body_wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        txt.tag_configure("h1", font=(UI_FONT, 10, "bold"), foreground="#38BDF8", spacing1=8, spacing3=3)
        txt.tag_configure("ok", font=(UI_FONT, 9, "bold"), foreground="#2ECC71")
        txt.tag_configure("warn", font=(UI_FONT, 9, "bold"), foreground="#F39C12")
        txt.tag_configure("body", font=(UI_FONT, 9), foreground=FG_TEXT)

        sections = [
            (
                "1. ติดตั้ง & ควบคุม RAM ใน Auto Rejoiner ตัวเดียว (Managed RAM Engine)",
                "• ไม่ต้องโหลดแยกเอง: กดปุ่ม 'โหลด/อัปเดต RAM' (หรือเมนู ตั้งค่า → ติดตั้ง/อัปเดต RAM จาก GitHub) โปรแกรมจะดาวน์โหลดและติดตั้ง Roblox Account Manager (ic3w0lf22/roblox-account-manager) ให้ทันที หรือเปลี่ยนเป็น Repo/Fork อื่นได้เอง\n"
                "• อัปเดต RAM ได้ปลอดภัย 100%: ระบบจะสำรองไฟล์บัญชี (AccountData.json) และค่าเดิม (RAMSettings.ini) ไว้ครบไม่สูญหาย\n"
                "• กดปุ่ม '⚙ ตั้งค่า RAM' ด้านบนเพื่อปรับแต่ง Multi-Roblox, Cookie Refresh, Unlock FPS, Delay, และเปิดใช้ RAM Local WebServer API\n"
                "• สามารถติ๊ก 'ซ่อนหน้าต่าง RAM' (หรือกดปุ่ม '👁 ซ่อน RAM / แสดง RAM') เพื่อให้ Auto Rejoiner คุม RAM อยู่เบื้องหลังได้ในหน้าต่างเดียว",
            ),
            (
                "2. เปิดกี่ไอดีปลอดภัย vs เสี่ยงโดนแบน (เกณฑ์ต่อ 1 อินเทอร์เน็ต/IP)",
                "• 🟢 1–5 ไอดี (ปลอดภัยมาก): ใช้ Preset '🛡 ปลอดภัย' (ค่าเริ่มต้น) + หน่วงระหว่างไอดี 30 วิ + เปิด Anti-AFK\n"
                "• 🟡 6–10 ไอดี (ปานกลาง): ใช้ Preset '🛡 ปลอดภัย' + หน่วง 30–40 วิ + เปิดล้าง RAM อัตโนมัติ + ลดขนาดหน้าต่าง (480x360)\n"
                "• 🟠 11–15 ไอดี (ความเสี่ยงเริ่มสูง): แนะนำเปลี่ยนเป็น Preset '🥷 เข้มงวดสุด (Stealth)' → เปิดแบ่งกะ (ออนไลน์พร้อมกันไม่เกิน 8–10 จอ) + เปิดพักเบรก ระบบจะสลับปิด–เปิดทีละตัวแบบสุ่มเวลาไม่ทำพร้อมกันทีเดียว\n"
                "• 🔴 16+ ไอดีขึ้นไป (เสี่ยงสูงบน IP เดียว): ห้ามเปิดพร้อมกันทั้งหมดบนเน็ตเส้นเดียว — ต้องแบ่งกะไม่เกิน 8–10 จอ/กะ หรือกระจายเครื่อง/แยกอินเทอร์เน็ต",
            ),
            (
                "3. วิธีสร้างบอท Telegram & หา Chat ID / Channel ID แบบละเอียด",
                "• ขั้นที่ 1 สร้างบอท: เปิดแอป Telegram → ค้นหา @BotFather (มีติ๊กถูกสีฟ้า) → กด Start → พิมพ์ /newbot → ตั้งชื่อบอทและ username (ลงท้ายด้วย bot เช่น myfarm_bot) → ก๊อปปี้ HTTP API Token มาวางในช่อง 'Bot Token'\n"
                "• ขั้นที่ 2 กรณีรับแจ้งเตือนแชทส่วนตัว (ง่ายสุด): กดลิงก์บอทที่คุณเพิ่งสร้าง → กด Start แล้วพิมพ์ทักอะไรก็ได้ 1 ข้อความ → กลับมาในโปรแกรมแล้วกดปุ่ม '🔍 ดึง ID' ระบบจะดึง Chat ID มาใส่ให้ทันที\n"
                "• ขั้นที่ 3 กรณีส่งเข้ากลุ่มหรือ Channel: สร้าง Channel ใน Telegram → เข้าเมนู Administrators เพิ่มบอทของคุณเป็น Admin → โพสต์ข้อความ 1 ครั้งใน Channel → กดปุ่ม '🔍 ดึง ID' ในโปรแกรมจะได้เลข Channel ID ที่ขึ้นต้นด้วย -100xxxxxxxxxx (หรือใช้ @userinfobot ก็ได้)\n"
                "• ขั้นที่ 4: กดปุ่ม 'ทดสอบส่ง' หากข้อความเด้งเข้ามือถือแสดงว่าพร้อมใช้งานแล้ว (เลือกรับแจ้งเตือนได้ 3 ระดับ)",
            ),
            (
                "4. ใช้คู่กับ Chrome Remote Desktop เพื่อกด Human Verification จากนอกบ้าน",
                "• ทำไมต้องใช้: เมื่อคุณไม่อยู่หน้าคอมแล้ว Roblox ขึ้นหน้า Human Verification โปรแกรมจะเปิดหน้าต่างนั้นค้างรอไว้ให้ตลอด (ไม่ปิดและไม่ล็อกอินซ้ำ) พร้อมส่งแจ้งเตือนเข้า Telegram ทันที\n"
                "• ตั้งค่าบนคอมที่เปิดบอท (ทำครั้งเดียว): กดปุ่ม '📱 โหลด Chrome Remote Desktop' ด้านล่าง (remotedesktop.google.com/access) → ล็อกอินบัญชี Google → กดดาวน์โหลดติดตั้ง → ตั้งชื่อคอมและรหัส PIN 6 หลัก\n"
                "• ตั้งค่าบนมือถือ: โหลดแอป 'Chrome Remote Desktop' จาก App Store (iOS) หรือ Google Play (Android) แล้วล็อกอินบัญชี Google เดียวกัน\n"
                "• วิธีใช้งานจริง: พอมือถือเด้งแจ้งเตือน Telegram ว่าขึ้น Security → เปิดแอป Chrome Remote Desktop → จิ้มกดปุ่มค้างไว้บนจอคอมได้เลย พอยืนยันผ่านโปรแกรมจะเฝ้าระวังฟาร์มต่ออัตโนมัติ!",
            ),
            (
                "5. เข้าสู่ระบบในโปรแกรม, เติมวัน PromptPay & Cloud Sync",
                "• กดปุ่ม '👤 เข้าสู่ระบบ' ในโปรแกรม (รองรับอีเมล/รหัสผ่าน, สมัครใหม่, ลืมรหัสผ่าน และเข้าสู่ระบบด้วย Gmail)\n"
                "• กดปุ่ม '💳 เติมวัน / ซื้อคีย์' เพื่อรับสิทธิ์ทดลองฟรี 7 วัน, รีเซ็ต HWID ย้ายเครื่อง, หรือสแกนจ่าย PromptPay + แนบสลิปตรวจอัตโนมัติในโปรแกรมทันที\n"
                "• กดปุ่ม '☁️ Cloud Sync' เพื่อสำรองการตั้งค่า Auto Rejoiner + RAMSettings.ini (+ AccountData.json แบบ Opt-in) โดยเข้ารหัส AES-256-GCM จากเครื่องคุณก่อนส่งขึ้น Cloud",
            ),
            (
                "6. เลือกเกม (Top 20 / Search), Private Server, โหมด Follow & ปล่อยบอทระยะยาว",
                "• ช่อง 'เลือก/ค้นหาเกม': เลือกจาก Top 20 หรือพิมพ์ค้นหาชื่อเกม / วางลิงก์ roblox.com/games/...\n"
                "• วาง Private Server Link ในช่อง Job ID / VIP Link แล้วกด 'ใส่ลง RAM'\n"
                "• แนะนำเปิด 'Anti-AFK (ทุก 10–15 นาที)' เพื่อกัน Error 278 (หลุด 20 นาที), เปิด 'ล้าง RAM อัตโนมัติ', และเลือกปิดจอเก่าแบบ 'ปิดเฉพาะจอของไอดีนั้น'\n"
                "• ระบบช่วยดูแลระยะยาวอัตโนมัติ: ปิดจอค้าง 401 Unauthorized วนลูป และลบไฟล์ Log Roblox เก่าอัตโนมัติไม่ให้ไดรฟ์ C เต็ม",
            ),
            (
                "7. โหมด 100 จอ, คำนวณจอสูงสุด, Pagefile & การแก้ปัญหาที่พบบ่อย (FAQ)",
                "• เปิดจอใหม่แล้วจอเก่าปิด: กด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้ง หรือตรวจใน '⚙ ตั้งค่า RAM' ให้เปิด Multi Roblox และปิด Auto Close Last Process\n"
                "• ขึ้น Invalid Authentication Ticket: โปรแกรมจะเปิดหน้า Login ใหม่ให้อัตโนมัติ เพียง Login เสร็จแล้วกด 'Login เสร็จแล้ว → Rejoin'\n"
                "• RAM เต็ม / แครชเมื่อเปิดหลายจอ: ขยาย Windows Pagefile 32–64 GB + เปิด 'โหมด 100 จอ' + ปรับกราฟิกในเกมเป็นระดับ 1",
            ),
        ]

        for heading, content in sections:
            txt.insert("end", f"{heading}\n", "h1")
            txt.insert("end", f"{content}\n\n", "body")
        txt.configure(state="disabled")

        foot = tk.Frame(dlg, bg=BG_CARD)
        foot.pack(fill="x", padx=18, pady=(0, 14))

        self._make_btn(
            foot,
            "📦 ติดตั้ง / อัปเดต RAM",
            lambda: (dlg.destroy(), self.open_ram_updater_dialog()),
            bg="#155E63",
            hover=ACCENT_TEAL_HOVER,
            font=(UI_FONT, 9, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left")

        self._make_btn(
            foot,
            "📱 โหลด Chrome Remote Desktop",
            self._open_chrome_remote_desktop_url,
            bg="#154360",
            hover=ACCENT_BLUE,
            font=(UI_FONT, 9, "bold"),
            padx=10,
            pady=6,
        ).pack(side="left", padx=(8, 0))

        if self.license_client.api_base_url:
            self._make_btn(
                foot,
                "🎬 ดูคลิปการ์ตูนสอนบนเว็บ",
                lambda: self.license_client.open_portal("/guide"),
                bg="#4A3516",
                hover=ACCENT_AMBER,
                font=(UI_FONT, 9, "bold"),
                padx=10,
                pady=6,
            ).pack(side="left", padx=(8, 0))

        self._make_btn(
            foot,
            "ปิดคู่มือ",
            dlg.destroy,
            bg=ACCENT_GREEN,
            hover=ACCENT_GREEN_HOVER,
            padx=16,
            pady=6,
        ).pack(side="right")

    def trim_ram_now(self) -> None:
        def _worker() -> None:
            before_used, total_gb, _ = self.monitor.get_system_ram_gb()
            count = self.monitor.trim_roblox_memory(set_low_priority=True)
            time.sleep(0.3)
            after_used, _, pct = self.monitor.get_system_ram_gb()
            saved = max(0.0, round(before_used - after_used, 2))
            if count > 0:
                self.log(
                    f"🧹 ล้าง RAM ส่วนเกิน + ลด Priority แล้ว {count} โปรเซส (RAM: {before_used} -> {after_used}/{total_gb} GB, {pct}% | คืนได้ ~{saved} GB)",
                    "success",
                )
            else:
                self.log(f"ยังไม่มีโปรเซส Roblox ให้ล้าง RAM (RAM ปัจจุบัน: {after_used}/{total_gb} GB, {pct}%)", "info")
            self.root.after(100, self._update_status_bar)

        threading.Thread(target=_worker, daemon=True).start()

    def minimize_windows_now(self) -> None:
        def _worker() -> None:
            # Never minimize a Roblox window that is currently awaiting human Security verification
            skip = self._get_security_protected_pids()
            count = self.monitor.minimize_all_roblox_windows(exclude_pids=skip)
            if count > 0:
                self.log(f"🗕 พับหน้าต่าง Roblox ลง Taskbar แล้ว {count} จอ (ช่วยลดโหลดการ์ดจอและ VRAM)", "success")
            else:
                self.log("ไม่มีหน้าต่าง Roblox ที่เปิดกางอยู่ให้พับ", "info")

        threading.Thread(target=_worker, daemon=True).start()

    def restore_graphics_now(self) -> None:
        self.var_auto_mute.set(False)
        self._save_current_config()
        ok, msg = self.monitor.restore_graphics_settings()
        self.log(msg, "info" if ok else "warn")

    def tile_windows_now(self) -> None:
        try:
            cfg = self._read_settings_from_ui()
        except ValueError:
            cfg = self.config

        def _worker() -> None:
            count, (aw, ah) = self.monitor.resize_and_tile_windows(
                cfg.window_width, cfg.window_height, per_row=cfg.windows_per_row
            )
            if count > 0:
                self.log(
                    f"📐 จัดเรียงหน้าต่าง Roblox แล้ว {count} จอ (แถวละ {cfg.windows_per_row} จอ เหลื่อมกัน | ขนาด {aw}x{ah})",
                    "success",
                )
            else:
                self.log("ไม่พบหน้าต่างเกม Roblox ที่เปิดอยู่สำหรับจัดเรียง", "info")

        threading.Thread(target=_worker, daemon=True).start()

    def reset_multi_roblox_now(self) -> None:
        if self.is_running:
            messagebox.showinfo("กำลังทำงานอยู่", "กรุณากดหยุดการทำงานก่อนรีเซ็ต Multi-Roblox")
            return
        self._save_current_config()
        ram_dir = self.var_ram_folder.get().strip()
        if not resolve_ram_exe(ram_dir):
            messagebox.showwarning(
                "ยังไม่ได้ตั้งค่าโฟลเดอร์ RAM",
                "กรุณากดปุ่ม 'Browse...' เลือกโฟลเดอร์ที่มี Roblox Account Manager.exe ก่อนครับ",
            )
            return
        active_games = self.monitor.count_game_clients()
        if active_games > 0:
            ok = messagebox.askyesno(
                "รีเซ็ต Multi-Roblox",
                f"พบจอ Roblox กำลังเปิดอยู่ {active_games} จอ\n"
                "การรีเซ็ต Multi-Roblox จะปิด Roblox ทั้งหมด (รวม Tray), แก้ RAMSettings.ini "
                "(ปิด AutoCloseLastProcess / เปิด EnableMultiRbx) แล้วเปิด Roblox Account Manager ใหม่\n\n"
                "ต้องการดำเนินการต่อหรือไม่?",
            )
            if not ok:
                return

        def _worker() -> None:
            self._set_run_banner(
                "กำลังรีเซ็ต Multi-Roblox...",
                "ปิด RAM + ปิด Roblox ทั้งหมด + อัปเดต RAMSettings.ini + เปิด RAM ใหม่",
                ACCENT_AMBER,
            )
            closed_ram, closed_rbx, changes, exe = self.monitor.reset_multi_roblox(self.config.ram_folder)
            for st in self.tracked_states.values():
                st.pid = None
                st.log_path = None
                st.awaiting_verification = False
                st.verification_notified = False
                st.status = "idle"
                st.status_detail = "พร้อม"
                self._update_account_badge(st.username, "idle", "พร้อม")

            self.log(
                f"🔧 รีเซ็ต Multi-Roblox เรียบร้อย (ปิด RAM {closed_ram}, ปิด Roblox {closed_rbx}) | "
                + ", ".join(changes),
                "success",
            )
            self.telegram.notify(
                "🔧",
                "รีเซ็ต Multi-Roblox เรียบร้อย",
                f"ปิด RAM {closed_ram}, ปิด Roblox {closed_rbx} | " + ", ".join(changes),
            )
            if exe:
                self.log(f"เปิด {exe.name} ใหม่แล้ว รอโหลดรายชื่อสักครู่...", "info")
                if self.config.ram_hidden_mode:
                    deadline = time.monotonic() + 10.0
                    while time.monotonic() < deadline:
                        if self.controller.find_main_window():
                            self.controller.set_main_window_visible(False)
                            break
                        time.sleep(0.3)
                self._set_run_banner(
                    "สถานะ: รีเซ็ต Multi-Roblox สำเร็จ",
                    "RAM เปิดขึ้นมาใหม่แล้ว พร้อมใช้งานหลายจอ",
                    ACCENT_GREEN_HOVER,
                )
                self.root.after(3000, self.refresh_accounts)
            else:
                self.log("ไม่พบ Roblox Account Manager.exe กรุณาเปิดโปรแกรมเอง", "warn")
                self._set_run_banner("สถานะ: ตั้งค่าแล้ว", "กรุณาเปิด Roblox Account Manager ใหม่", ACCENT_AMBER)

        threading.Thread(target=_worker, daemon=True).start()

    def close_all_roblox_now(self) -> None:
        def _worker() -> None:
            self.log("⏳ กำลังทยอยปิดหน้าต่าง Roblox แบบสุ่มเวลา (1.5–4.0 วิ/จอ) เพื่อป้องกันโดนตรวจจับ...", "info")
            closed = self.monitor.close_all_games(include_tray=True, stagger_range=(1.5, 4.0))
            for st in self.tracked_states.values():
                st.pid = None
                st.log_path = None
                st.awaiting_verification = False
                st.verification_notified = False
                st.status = "idle"
                st.status_detail = "พร้อม"
                self._update_account_badge(st.username, "idle", "พร้อม")
            if closed > 0:
                self.log(f"ปิดหน้าต่าง Roblox เก่าเรียบร้อยแล้ว (รวม Tray ทั้งหมด {closed} โปรเซส)", "warn")
                self.telegram.notify("🗑", "ปิดหน้าต่าง Roblox ทั้งหมด", f"ปิดทั้งหมด {closed} โปรเซส (รวม Tray)")
            else:
                self.log("ไม่มีโปรเซส Roblox เปิดอยู่", "info")
            self.root.after(300, self._update_status_bar)

        threading.Thread(target=_worker, daemon=True).start()

    def launch_ram(self) -> None:
        self._save_current_config()
        status = self.controller.get_status()
        if status.connected:
            if not self.config.ram_hidden_mode:
                self.controller.set_main_window_visible(True)
            self.log("Roblox Account Manager เปิดใช้งานอยู่แล้ว", "info")
            return
        ram_dir = self.var_ram_folder.get().strip()
        if not resolve_ram_exe(ram_dir):
            self.open_ram_updater_dialog()
            return
        try:
            exe = self.controller.launch_ram(ram_dir)
            self.log(f"กำลังเปิด {exe} ...", "info")
            if self.config.ram_hidden_mode:
                def _hide_later() -> None:
                    deadline = time.monotonic() + 12.0
                    while time.monotonic() < deadline:
                        if self.controller.find_main_window():
                            self.controller.set_main_window_visible(False)
                            self.root.after(0, self._update_status_bar)
                            break
                        time.sleep(0.3)

                threading.Thread(target=_hide_later, daemon=True).start()
            self.root.after(2500, self.refresh_accounts)
        except RAMError as exc:
            self.log(str(exc), "error")
            messagebox.showerror("เปิด RAM ไม่สำเร็จ", str(exc))

    def refresh_accounts(self, initial: bool = False, retry_left: int = 0) -> None:
        self._update_status_bar()
        try:
            accounts = self.controller.get_accounts()
        except RAMError as exc:
            self.accounts = []
            self._render_account_list(error_msg=str(exc))
            if initial and retry_left > 0:
                self.root.after(2000, lambda: self.refresh_accounts(initial=True, retry_left=retry_left - 1))
            elif not initial:
                self.log(str(exc), "warn")
            return

        if self.account_vars:
            checked_set = {u for u, var in self.account_vars.items() if var.get()}
        elif self.config.selected_usernames:
            checked_set = set(self.config.selected_usernames)
        else:
            checked_set = {acc.username for acc in accounts}

        self.accounts = accounts
        self.account_vars = {}
        self._suppress_selection_trace = True
        try:
            for acc in accounts:
                is_banned_now = (
                    acc.username in self._session_banned_accounts or acc.username in self.config.banned_usernames
                ) and acc.username not in self._retesting_banned_accounts
                var = tk.BooleanVar(value=(acc.username in checked_set) and not is_banned_now)
                var.trace_add("write", lambda *_a: self._on_selection_changed())
                self.account_vars[acc.username] = var
                st = self.tracked_states.setdefault(acc.username, AccountMonitorState(username=acc.username))
                if not st.userid and acc.username in self.config.username_userids:
                    st.userid = self.config.username_userids[acc.username]
                if is_banned_now:
                    st.banned_in_session = True
                    st.status = "banned"
                    st.status_detail = "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)"
        finally:
            self._suppress_selection_trace = False

        self._render_account_list()
        self._update_selected_counter()
        # Populate Main Account selector dropdown for MainJoinOthersFollow mode
        all_names = [acc.username for acc in accounts]
        if hasattr(self, "cmb_main_account"):
            self.cmb_main_account["values"] = all_names
            cur_main = self.var_main_account.get().strip() or self.config.main_account_username
            if cur_main in all_names:
                self.var_main_account.set(cur_main)
            elif all_names:
                self.var_main_account.set(all_names[0])
                self.config.main_account_username = all_names[0]
        self.log(f"โหลดรายชื่อจาก Roblox Account Manager สำเร็จ ({len(accounts)} ไอดี)", "success")
        # Auto-restore saved Place ID / Job ID (Private Server Link) into RAM so reopening RAM never loses it
        p_id = self.var_ram_place_id.get().strip() or self.config.ram_place_id
        j_id = self.var_ram_job_id.get().strip() or self.config.ram_job_id
        if p_id or j_id:
            p_ok, j_ok = self.controller.set_place_and_job_id(place_id=p_id, job_id=j_id)
            if p_ok or j_ok:
                self.log("🔗 เติม Place ID / Job ID (VIP Server) ที่บันทึกไว้ลงใน RAM อัตโนมัติแล้ว", "info")
        # Immediately detect status of any Roblox windows that are already running
        self._detect_running_statuses_async(log_summary=True)
        # Background check for permanently banned accounts so UI badges update immediately
        if all_names:
            threading.Thread(
                target=lambda names=list(all_names): self._preflight_check_banned_accounts(names, log_summary=False),
                daemon=True,
            ).start()

    def _render_account_list(self, error_msg: str = "") -> None:
        for child in self.acc_list_frame.winfo_children():
            child.destroy()
        self.single_run_buttons = []
        self.account_status_labels = {}

        if error_msg:
            tk.Label(
                self.acc_list_frame,
                text=f"{error_msg}\n\nเปิด Roblox Account Manager แล้วกด 'โหลดรายชื่อใหม่'",
                font=(UI_FONT, 9),
                fg=FG_MUTED,
                bg=BG_MAIN,
                justify="center",
                wraplength=310,
            ).pack(pady=40, padx=16)
            self._update_selected_counter()
            return

        if not self.accounts:
            tk.Label(
                self.acc_list_frame,
                text="ไม่พบรายชื่อบัญชีใน Roblox Account Manager",
                font=(UI_FONT, 9),
                fg=FG_MUTED,
                bg=BG_MAIN,
            ).pack(pady=40)
            self._update_selected_counter()
            return

        for idx, acc in enumerate(self.accounts):
            is_persist_banned = (
                acc.username in self.config.banned_usernames
                and acc.username not in self._retesting_banned_accounts
            )
            if is_persist_banned and acc.username in self.account_vars:
                self._suppress_selection_trace = True
                try:
                    self.account_vars[acc.username].set(False)
                finally:
                    self._suppress_selection_trace = False
            row_bg = "#1D2027" if idx % 2 == 0 else "#181A1F"
            row = tk.Frame(self.acc_list_frame, bg=row_bg)
            row.pack(fill="x", padx=4, pady=2)

            # Pack right-side action buttons FIRST so long usernames/status text never clip or hide ▶ Rejoin
            btn_one = self._make_btn(
                row,
                "▶ Rejoin",
                lambda u=acc.username: self.run_single_account(u),
                bg=BG_INPUT,
                hover=ACCENT_BLUE,
                font=(UI_FONT, 8, "bold"),
                padx=8,
                pady=3,
            )
            btn_one.pack(side="right", padx=(3, 8), pady=6)
            self.single_run_buttons.append(btn_one)

            btn_browser = self._make_btn(
                row,
                "🌐",
                lambda u=acc.username: self.open_ram_browser_for_account(u),
                bg=BG_INPUT,
                hover="#0EA5E9",
                font=(UI_FONT, 8),
                padx=6,
                pady=3,
            )
            btn_browser.pack(side="right", padx=(2, 0), pady=6)

            left_col = tk.Frame(row, bg=row_bg)
            left_col.pack(side="left", fill="x", expand=True, padx=(6, 4), pady=4)

            label_text = acc.username if not acc.alias else f"{acc.username} ({acc.alias})"

            def _on_acc_chk_click(u: str = acc.username) -> None:
                v = self.account_vars.get(u)
                if v is not None and v.get() and (u in self._session_banned_accounts or u in self.config.banned_usernames):
                    # Temporarily allow re-testing in memory; persistent ban in config.json clears ONLY after entering game
                    self._retesting_banned_accounts.add(u)
                    self._session_banned_accounts.pop(u, None)
                    st_u = self.tracked_states.get(u)
                    if st_u:
                        st_u.banned_in_session = False
                        st_u.status = "idle"
                        st_u.status_detail = "รอทดสอบเข้าเกม (เคยโดนแบน)"
                    self._update_account_badge(u, "idle", "รอทดสอบเข้าเกม (เคยโดนแบน)")
                    self.log(f"🔄 [{u}] ติ๊กเลือกใหม่แล้ว — พร้อมให้ลองเข้าเกม (ปลดสถานะแบนถาวรเมื่อเข้าเกมได้จริง)", "info")
                elif v is not None and not v.get() and u in self._retesting_banned_accounts:
                    self._retesting_banned_accounts.discard(u)
                    if u in self.config.banned_usernames:
                        st_u = self.tracked_states.get(u)
                        if st_u:
                            st_u.banned_in_session = True
                            st_u.status = "banned"
                            st_u.status_detail = "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)"
                        self._update_account_badge(u, "banned", "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)")
                self._on_selection_changed()

            chk = tk.Checkbutton(
                left_col,
                text=label_text,
                variable=self.account_vars[acc.username],
                command=_on_acc_chk_click,
                bg=row_bg,
                fg=FG_TEXT,
                activebackground=row_bg,
                activeforeground=FG_TEXT,
                selectcolor=BG_CARD,
                font=(UI_FONT, 10),
                anchor="w",
                highlightthickness=0,
                cursor="hand2",
            )
            chk.pack(anchor="w")

            st = self.tracked_states.get(acc.username) or AccountMonitorState(username=acc.username)
            if is_persist_banned:
                st.banned_in_session = True
                st.status = "banned"
                st.status_detail = "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)"
            lbl_st = tk.Label(
                left_col,
                text=f"● {st.status_detail}",
                font=(UI_FONT, 8),
                fg=STATUS_COLORS.get(st.status, FG_MUTED),
                bg=row_bg,
                anchor="w",
            )
            lbl_st.pack(anchor="w", padx=(22, 0))
            self.account_status_labels[acc.username] = lbl_st

            def _popup_acc_menu(event: tk.Event, u: str = acc.username) -> None:
                m = tk.Menu(self.root, tearoff=0)
                m.add_command(label=f"▶ Rejoin '{u}'", command=lambda: self.run_single_account(u))
                m.add_command(label=f"🌐 เปิด Browser Roblox ({u})", command=lambda: self.open_ram_browser_for_account(u))
                m.add_command(label="🔑 Login ใหม่ใน RAM (Add Account)", command=lambda: self.relogin_ram_account(u))
                m.add_separator()
                m.add_command(
                    label="📋 คัดลอก Username",
                    command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(u)),
                )
                m.add_command(label=f"🗑 ลบ '{u}' ออกจาก RAM...", command=lambda: self.remove_ram_account(u))
                try:
                    m.tk_popup(event.x_root, event.y_root)
                finally:
                    m.grab_release()

            for w_bind in (row, left_col, chk, lbl_st):
                w_bind.bind("<Button-3>", _popup_acc_menu)

    def _on_selection_changed(self) -> None:
        if self._suppress_selection_trace:
            return
        self._update_selected_counter()
        self._save_current_config()

    def _update_selected_counter(self) -> None:
        total = len(self.accounts)
        selected = sum(1 for var in self.account_vars.values() if var.get())
        self.lbl_selected_count.configure(text=f"เลือกแล้ว {selected} / {total} ไอดี")
        if hasattr(self, "lbl_account_risk"):
            if selected == 0:
                self.lbl_account_risk.configure(
                    text="💡 เลือกไอดีที่จะฟาร์ม (1–5 ไอดีปลอดภัยสุด • 11+ แนะนำโหมดเข้มงวดสุด)",
                    fg=FG_MUTED,
                    bg="#151C28",
                )
            elif selected <= 5:
                self.lbl_account_risk.configure(
                    text=f"🟢 ปลอดภัยมาก ({selected} ไอดี): ใช้ Preset ปลอดภัย + หน่วง 30 วิ + Anti-AFK",
                    fg="#2ECC71",
                    bg="#10291F",
                )
            elif selected <= 10:
                self.lbl_account_risk.configure(
                    text=f"🟡 ปานกลาง ({selected} ไอดี): หน่วง 30–40 วิ + เปิดล้าง RAM + ลดขนาดจอ",
                    fg="#F7C948",
                    bg="#2B2412",
                )
            elif selected <= 15:
                self.lbl_account_risk.configure(
                    text=f"🟠 เสี่ยงสูงขึ้น ({selected} ไอดี): แนะนำ Preset เข้มงวดสุด + สลับกะ (≤10 จอ) + พักเบรก",
                    fg="#FF9F43",
                    bg="#301E11",
                )
            else:
                self.lbl_account_risk.configure(
                    text=f"🔴 เสี่ยงโดนแบนสูงบน IP เดียว ({selected} ไอดี): ต้องแบ่งกะไม่เกิน 8–10 จอ หรือแยกเน็ต",
                    fg="#FF6B6B",
                    bg="#33151A",
                )

    def select_all_accounts(self) -> None:
        skipped_ban = 0
        self._suppress_selection_trace = True
        try:
            for u, var in self.account_vars.items():
                if self._is_account_banned_for_session(u):
                    var.set(False)
                    skipped_ban += 1
                else:
                    var.set(True)
        finally:
            self._suppress_selection_trace = False
        self._on_selection_changed()
        if skipped_ban > 0:
            self.log(f"⛔ ข้าม {skipped_ban} ไอดีที่โดนแบนระหว่างเลือกทั้งหมด (หากต้องการลองใหม่ให้ติ๊กทีละไอดี)", "info")

    def clear_all_accounts(self) -> None:
        self._suppress_selection_trace = True
        try:
            for u, var in self.account_vars.items():
                var.set(False)
                if u in self._retesting_banned_accounts:
                    self._retesting_banned_accounts.discard(u)
                    if u in self.config.banned_usernames:
                        self._update_account_badge(u, "banned", "⛔ โดนแบน (เอาติ๊กออก — ติ๊กเลือกใหม่เพื่อลองเข้า)")
        finally:
            self._suppress_selection_trace = False
        self._on_selection_changed()

    # ── Core Per-Account Rejoin Helper ──────────────────────────────────────────

    def _remember_userid(self, username: str, userid: Optional[str]) -> bool:
        """
        Bind username <-> userid strictly 1-to-1 without ever stealing another account's
        already-known userid. Returns True if this userid belongs to `username`, False if it
        belongs to a different known account.
        """
        if not userid:
            return True
        userid = str(userid)

        # If this userid ALREADY belongs to a different known username, refuse to steal it!
        for other_u, other_uid in self.config.username_userids.items():
            if other_u != username and other_uid == userid:
                return False

        # If this username ALREADY has a verified different userid, refuse to overwrite it!
        existing_uid = self.config.username_userids.get(username)
        if existing_uid and existing_uid != userid:
            return False

        st = self.tracked_states.get(username)
        if st:
            st.userid = userid
        if existing_uid != userid:
            self.config.username_userids[username] = userid
            save_config(self.config)
        return True

    def _find_owner_username_for_userid(self, userid: Optional[str]) -> Optional[str]:
        if not userid:
            return None
        uid_str = str(userid)
        for u, known_uid in self.config.username_userids.items():
            if known_uid == uid_str:
                return u
        return None

    def _sync_all_states_by_userid(self, reset_missing_to_idle: bool = False) -> tuple[int, int, int]:
        """
        Match every live Roblox game window to its true owner Username by exact UserID.
        Prevents any late-starting window from ever being attributed to the wrong account,
        and automatically detects already-running Roblox windows on startup or while idle.
        Returns (online_count, verify_count, disconnected_count).
        """
        online_count = 0
        verify_count = 0
        disc_count = 0
        if not self.config.username_userids:
            return (0, 0, 0)
        live = self.monitor.list_game_processes_with_userids(refresh_metadata=True)
        uid_to_procs: Dict[str, List] = {}
        for p in live:
            if p.userid:
                uid_to_procs.setdefault(p.userid, []).append(p)

        for username, known_uid in list(self.config.username_userids.items()):
            procs = uid_to_procs.get(known_uid)
            st = self.tracked_states.setdefault(username, AccountMonitorState(username=username, userid=known_uid))
            st.userid = known_uid

            if not procs:
                if reset_missing_to_idle and (st.pid is not None or st.status != "idle"):
                    if st.pid is None or not self.monitor.is_pid_alive(st.pid):
                        st.pid = None
                        st.log_path = None
                        st.awaiting_verification = False
                        st.status = "idle"
                        st.status_detail = "พร้อม"
                        self._update_account_badge(username, "idle", "พร้อม")
                elif st.pid is not None and not self.monitor.is_pid_alive(st.pid) and st.status == "online":
                    st.pid = None
                    st.log_path = None
                    st.status = "disconnected"
                    st.status_detail = "หน้าต่างปิดไปแล้ว"
                    self._update_account_badge(username, "disconnected", st.status_detail)
                    disc_count += 1
                continue

            # If multiple live windows exist for the exact same UserID (e.g. Error 276 duplicate),
            # prefer the healthiest online window (not disconnected, active UDP, newest) and close extras.
            if len(procs) > 1:
                udp_pids = self.monitor.get_pids_with_active_game_udp()
                def _proc_score(proc_item) -> tuple[int, int, int, int]:
                    d_flag, _ = self.monitor.is_log_disconnected(proc_item.log_path)
                    has_u = (udp_pids is not None and proc_item.pid in udp_pids)
                    sec_flag = self.monitor.is_log_awaiting_security(proc_item.log_path)
                    is_tracked = 1 if proc_item.pid == st.pid else 0
                    return (0 if d_flag else 1, 1 if has_u else 0, 0 if sec_flag else 1, is_tracked)

                ranked = sorted(procs, key=_proc_score, reverse=True)
                chosen = ranked[0]
                chosen_online = (udp_pids is not None and chosen.pid in udp_pids) or self.monitor.is_log_connected(chosen.log_path)
                closed_dups = 0
                for dup in ranked[1:]:
                    # Never close a Human Verification window unless another window of the same account is already online
                    if self.monitor.is_log_awaiting_security(dup.log_path) and not chosen_online:
                        continue
                    d_flag, _ = self.monitor.is_log_disconnected(dup.log_path)
                    has_u = (udp_pids is not None and dup.pid in udp_pids)
                    # Always close disconnected/no-UDP duplicate windows (Error 276), or any duplicate during active run
                    if d_flag or not has_u or not reset_missing_to_idle:
                        if closed_dups > 0:
                            time.sleep(random.uniform(1.0, 2.5))
                        self.monitor.close_pid(dup.pid)
                        closed_dups += 1
                        self.log(
                            f"♻️ [{username}] ปิดหน้าต่างซ้ำ (PID {dup.pid}) ที่ทำให้ขึ้น Error 276 — คงไว้เฉพาะ PID {chosen.pid}",
                            "warn",
                        )
            else:
                chosen = procs[0]
            rebound = chosen.pid != st.pid
            st.pid = chosen.pid
            st.log_path = chosen.log_path
            if rebound:
                st.log_offset = (
                    chosen.log_path.stat().st_size
                    if (chosen.log_path and chosen.log_path.is_file())
                    else 0
                )
                st.verification_notified = False
                st.pending_disconnect_at = None
                st.hung_since = None

            if self.monitor.is_log_awaiting_security(chosen.log_path):
                st.awaiting_verification = True
                st.status = "verify"
                st.status_detail = "รอกดยืนยัน Security"
                self._update_account_badge(username, "verify", st.status_detail)
                verify_count += 1
            else:
                st.awaiting_verification = False
                is_disc, _reason = self.monitor.is_log_disconnected(chosen.log_path)
                if not is_disc and not self.monitor.has_active_game_udp(chosen.pid):
                    # Only flag UDP-missing as disconnected if process has been running >= 25s
                    started = self.monitor._get_process_start_time(chosen.pid)
                    if started is None or (time.time() - started) >= 25.0:
                        is_disc = True
                if is_disc:
                    st.status = "disconnected"
                    st.status_detail = f"หลุดจากเกม (PID {chosen.pid})"
                    self._update_account_badge(username, "disconnected", st.status_detail)
                    disc_count += 1
                else:
                    st.status = "online"
                    st.status_detail = f"ออนไลน์ (PID {chosen.pid})"
                    self._update_account_badge(username, "online", st.status_detail)
                    online_count += 1

        return (online_count, verify_count, disc_count)

    def _close_old_for_account(self, username: str, cfg: AppConfig, force_pid: bool = False) -> None:
        """Close old Roblox window(s) for a specific account by tracked PID AND by matching UserID."""
        if not cfg.close_old_before_rejoin and not force_pid:
            return
        state = self.tracked_states.get(username)
        closed_any = False

        # Never auto-close a live Human Verification window unless explicitly forced
        if (
            not force_pid
            and state
            and state.pid
            and self.monitor.is_pid_alive(state.pid)
            and (state.awaiting_verification or (state.log_path and self.monitor.is_log_awaiting_security(state.log_path)))
        ):
            self.log(
                f"🛡 [{username}] คงหน้าต่างยืนยัน Security (PID {state.pid}) เปิดค้างไว้ — ไม่ปิดและไม่ล็อกอินใหม่",
                "warn",
            )
            return

        if state and state.pid and self.monitor.is_pid_alive(state.pid):
            old_pid = state.pid
            self.log(f"[{username}] ปิดหน้าต่าง Roblox เก่า (PID {old_pid})...", "warn")
            self.telegram.notify("🗑", "ปิดหน้าต่าง Roblox เก่าก่อน Rejoin", f"PID {old_pid}", username=username)
            self.monitor.close_pid(old_pid)
            state.pid = None
            state.log_path = None
            state.log_offset = 0
            closed_any = True

        # Also close any other live Roblox window logged into the exact same UserID (staggered)
        known_uid = (state.userid if state else None) or self.config.username_userids.get(username)
        if known_uid:
            dup_closed = self.monitor.close_pids_by_userid(
                known_uid, stagger_range=(1.0, 2.5), stop_event=self.stop_event
            )
            for dpid in dup_closed:
                self.log(f"[{username}] ปิดหน้าต่างเก่าที่ตรง UserID {known_uid} (PID {dpid}) เพื่อกันเปิดซ้ำ", "warn")
                self.telegram.notify(
                    "🗑",
                    "ปิดหน้าต่างเก่าที่ตรง UserID เดียวกัน",
                    f"PID {dpid} | UserID {known_uid}",
                    username=username,
                )
                closed_any = True

        if closed_any:
            # Randomized post-close cooldown so Roblox clears the session naturally & avoids robotic timing
            wait_after_close = random.uniform(2.5, 5.5)
            self.stop_event.wait(wait_after_close)

    def _deduplicate_same_userid(self, username: str, state: AccountMonitorState, cfg: AppConfig) -> None:
        """If two live Roblox windows belong to the same UserID, close the older duplicate."""
        if not cfg.close_old_before_rejoin or not state.pid or not state.userid:
            return
        closed = self.monitor.close_pids_by_userid(
            state.userid, exclude_pid=state.pid, stagger_range=(1.0, 2.5), stop_event=self.stop_event
        )
        for old_pid in closed:
            self.log(
                f"⚠ [{username}] พบหน้าต่างซ้ำของ UserID {state.userid} (PID เก่า {old_pid}) -> ปิดตัวเก่าให้แล้ว (เก็บ PID {state.pid})",
                "warn",
            )
            self.telegram.notify(
                "♻️",
                "ปิดหน้าต่างซ้ำ UserID เดียวกัน",
                f"ปิด PID เก่า {old_pid} | คงไว้ PID {state.pid} (UserID {state.userid})",
                username=username,
            )

    def _try_adopt_existing_pid(self, username: str, state: AccountMonitorState) -> bool:
        """Before declaring an account missing, adopt a live window ONLY on exact UserID match."""
        known_uid = state.userid or self.config.username_userids.get(username)
        if not known_uid:
            return False

        used_pids = {
            st.pid
            for u, st in self.tracked_states.items()
            if u != username and st.pid and self.monitor.is_pid_alive(st.pid)
        }
        live = self.monitor.list_game_processes_with_userids(refresh_metadata=True)
        for proc in live:
            if proc.userid == known_uid and proc.pid not in used_pids:
                state.pid = proc.pid
                state.log_path = proc.log_path
                state.userid = known_uid
                state.log_offset = (
                    proc.log_path.stat().st_size
                    if (proc.log_path and proc.log_path.is_file())
                    else 0
                )
                state.status = "online"
                state.status_detail = f"ออนไลน์ (PID {proc.pid})"
                self._update_account_badge(username, "online", state.status_detail)
                self.log(f"[{username}] จับคู่กับหน้าต่างที่เปิดอยู่แล้วได้ตรง UserID {known_uid} (PID {proc.pid}) — ไม่เปิดซ้ำ", "info")
                return True
        return False

    def _other_tracked_pids(self, username: str) -> Set[int]:
        """Return live PIDs currently owned by any OTHER tracked account."""
        return {
            st.pid
            for u, st in self.tracked_states.items()
            if u != username and st.pid and self.monitor.is_pid_alive(st.pid)
        }

    def _try_bind_late_pid(
        self,
        username: str,
        state: AccountMonitorState,
        before_pids: Set[int],
        cfg: AppConfig,
    ) -> bool:
        """
        Safely bind a newly-appeared or already-open PID to `username` ONLY if it is not
        owned by another tracked account and its UserID does not belong to someone else.
        """
        if self._try_adopt_existing_pid(username, state):
            self._deduplicate_same_userid(username, state, cfg)
            return True

        exclude = before_pids | self._other_tracked_pids(username)
        late_proc = self.monitor.try_capture_new_game_pid(exclude)
        if not late_proc or late_proc.pid in self._other_tracked_pids(username):
            return False

        true_owner = self._find_owner_username_for_userid(late_proc.userid)
        if true_owner and true_owner != username:
            owner_st = self.tracked_states.setdefault(
                true_owner, AccountMonitorState(username=true_owner, userid=late_proc.userid)
            )
            owner_st.userid = late_proc.userid
            owner_st.pid = late_proc.pid
            owner_st.log_path = late_proc.log_path
            self._deduplicate_same_userid(true_owner, owner_st, cfg)
            self.log(
                f"⚠ [{username}] พบหน้าต่างเปิดช้าเป็นของ '{true_owner}' (PID {late_proc.pid}) — คืนให้เจ้าของจริงแล้ว (ไม่แย่ง PID)",
                "warn",
            )
            return False

        state.pid = late_proc.pid
        state.log_path = late_proc.log_path
        known_uid = late_proc.userid or state.userid or self.config.username_userids.get(username)
        if known_uid:
            if self._remember_userid(username, known_uid):
                self.monitor.cache_pid_userid(late_proc.pid, known_uid)
                self._deduplicate_same_userid(username, state, cfg)
        state.status = "joining"
        state.status_detail = f"กำลังโหลดเข้าเกม (PID {late_proc.pid})"
        self._update_account_badge(username, "joining", state.status_detail)
        self.log(f"[{username}] จับ PID ที่เปิดช้าได้แล้ว (PID {late_proc.pid})", "info")
        return True

    def _cleanup_unowned_stray_pids(self, before_pids: Set[int], username: str) -> None:
        """
        After a failed launch / PID timeout, first re-sync all known accounts by UserID so we never
        misclassify another account's window, then close ONLY genuinely unowned or `username`-owned strays.
        """
        self._sync_all_states_by_userid(reset_missing_to_idle=False)
        protected_sec = self._get_security_protected_pids()
        owned_pids = {
            st.pid
            for st in self.tracked_states.values()
            if st.pid and self.monitor.is_pid_alive(st.pid)
        }
        stray_candidates = list(self.monitor.get_all_roblox_pids() - before_pids)
        if len(stray_candidates) > 1:
            random.shuffle(stray_candidates)
        closed_strays = 0
        for stray_pid in stray_candidates:
            if stray_pid in owned_pids or stray_pid in protected_sec or not self.monitor.is_pid_alive(stray_pid):
                continue
            log_p = self.monitor.resolve_log_for_pid(stray_pid)
            if log_p and self.monitor.is_log_awaiting_security(log_p):
                # Never kill a window showing Human Verification!
                continue
            uid = self.monitor.extract_userid_from_log(log_p) if log_p else None
            uid_owner = self._find_owner_username_for_userid(uid) if uid else None
            if uid_owner and uid_owner != username:
                owner_st = self.tracked_states.setdefault(
                    uid_owner, AccountMonitorState(username=uid_owner, userid=uid)
                )
                if not owner_st.pid or not self.monitor.is_pid_alive(owner_st.pid):
                    owner_st.pid = stray_pid
                    owner_st.log_path = log_p
                continue
            if closed_strays > 0:
                if self.stop_event.wait(random.uniform(1.0, 2.5)):
                    break
            self.monitor.close_pid(stray_pid)
            closed_strays += 1

    def _get_effective_main_account(self, usernames: List[str], cfg: AppConfig) -> str:
        """Resolve a deterministic non-banned main account shared by launch ordering and action selection."""
        configured = (cfg.main_account_username or "").strip()
        if configured and not self._is_account_banned_for_session(configured):
            for u in list(usernames) + list(cfg.selected_usernames):
                if u.lower() == configured.lower():
                    return u
            return configured
        for u in cfg.selected_usernames:
            if not self._is_account_banned_for_session(u):
                return u
        for u in usernames:
            if not self._is_account_banned_for_session(u):
                return u
        return usernames[0] if usernames else (cfg.selected_usernames[0] if cfg.selected_usernames else "")

    def _resolve_action_for_account(self, username: str, cfg: AppConfig) -> tuple[str, str]:
        """
        Return (ram_button_action, follow_target_username) for a given account.
        In 'MainJoinOthersFollow' mode: main account uses 'Join Server', all others 'Follow' main.
        """
        if cfg.action == "MainJoinOthersFollow":
            main_u = self._get_effective_main_account(cfg.selected_usernames, cfg)
            if not main_u or username.lower() == main_u.lower():
                return "Join Server", ""
            return "Follow", main_u
        return cfg.action, ""

    def _order_usernames_main_first(self, usernames: List[str], cfg: AppConfig) -> List[str]:
        """Put effective main account at index 0 when MainJoinOthersFollow is active, and optionally shuffle rest."""
        do_shuffle = bool(cfg.safe_anti_ban_mode and cfg.randomize_launch_order)
        if cfg.action != "MainJoinOthersFollow":
            out = list(usernames)
            if do_shuffle:
                random.shuffle(out)
            return out
        main_u = self._get_effective_main_account(usernames, cfg).lower()
        if not main_u:
            out = list(usernames)
            if do_shuffle:
                random.shuffle(out)
            return out
        ordered = [u for u in usernames if u.lower() == main_u]
        others = [u for u in usernames if u.lower() != main_u]
        if do_shuffle:
            random.shuffle(others)
        ordered.extend(others)
        return ordered

    def _launch_and_track_account(
        self,
        username: str,
        cfg: AppConfig,
        capture_timeout: float = 15.0,
        close_own_old: bool = True,
    ) -> AccountMonitorState:
        """Close old window (if configured), click RAM to join, and bind new PID + log file."""
        if self._is_account_banned_for_session(username):
            raise _RAMBannedError(username, self._session_banned_accounts.get(username, ""))
        effective_action, follow_target = self._resolve_action_for_account(username, cfg)
        action_label = f"Follow → {follow_target}" if (effective_action == "Follow" and follow_target) else effective_action

        state = self.tracked_states.setdefault(username, AccountMonitorState(username=username))
        if not state.userid and username in self.config.username_userids:
            state.userid = self.config.username_userids[username]
        state.auth_expired = False
        state.status = "joining"
        state.status_detail = f"กำลัง {action_label}..."
        self._update_account_badge(username, "joining", state.status_detail)

        if close_own_old:
            self._close_old_for_account(username, cfg)

        restored_ver = self.monitor.sync_roblox_registry_to_running_version()
        if restored_ver:
            self.log(
                f"🛡 ตรวจพบ Roblox แอบสลับ Channel เบื้องหลัง — ล็อก Registry กลับเป็น {restored_ver} ให้ตรงกับจอที่เปิดอยู่แล้ว (กันตัวติดตั้งปิดทุกจอ)",
                "warn",
            )

        self._check_ram_error_dialogs()
        before_pids = self.monitor.get_all_roblox_pids()
        launch_wall_ts = time.time()
        eff_click_mode = "background" if self.config.ram_hidden_mode else cfg.click_mode

        ws_launched = False
        if self.config.ram_use_webserver:
            ini_ws = load_ram_settings(cfg.ram_folder or self.config.ram_folder)
            if ini_ws.enable_webserver and ini_ws.allow_launch_account and ping_ram_webserver(ini_ws.webserver_port):
                if effective_action == "Join Server" and cfg.ram_place_id and "share?code=" not in cfg.ram_job_id.lower():
                    ws_ok, _ws_msg = launch_via_ram_webserver(
                        username=username,
                        place_id=cfg.ram_place_id,
                        job_id=cfg.ram_job_id,
                        port=ini_ws.webserver_port,
                    )
                    ws_launched = ws_ok
                elif effective_action == "Follow" and follow_target:
                    tgt_uid = self.config.username_userids.get(follow_target) or (
                        self.tracked_states.get(follow_target).userid if self.tracked_states.get(follow_target) else None
                    )
                    if tgt_uid:
                        ws_ok, _ws_msg = launch_via_ram_webserver(
                            username=username,
                            follow_userid=str(tgt_uid),
                            port=ini_ws.webserver_port,
                        )
                        ws_launched = ws_ok

        if not ws_launched:
            self._ram_click_busy = True
            try:
                if eff_click_mode == "real_click":
                    with self._physical_mouse_lock:
                        self.controller.rejoin_account(
                            username=username,
                            action=effective_action,
                            click_mode=eff_click_mode,
                            select_to_click_delay=cfg.select_to_click_delay,
                            restore_cursor=cfg.restore_cursor,
                            follow_target=follow_target,
                            place_id=cfg.ram_place_id,
                            job_id=cfg.ram_job_id,
                        )
                else:
                    self.controller.rejoin_account(
                        username=username,
                        action=effective_action,
                        click_mode=eff_click_mode,
                        select_to_click_delay=cfg.select_to_click_delay,
                        restore_cursor=cfg.restore_cursor,
                        follow_target=follow_target,
                        place_id=cfg.ram_place_id,
                        job_id=cfg.ram_job_id,
                    )
            finally:
                self._ram_click_busy = False

        time.sleep(0.25)
        immediate_auth_err, immediate_ban_err = self._check_ram_error_dialogs()
        if immediate_ban_err:
            raise _RAMBannedError(username, immediate_ban_err[0])
        if immediate_auth_err:
            raise _RAMAuthExpiredError(username, immediate_auth_err[0])

        now = time.monotonic()
        state.launched_at = now
        state.last_rejoin_at = now
        state.pending_disconnect_at = None
        state.pending_reason = ""
        state.hung_since = None
        state.awaiting_verification = False
        state.verification_notified = False
        state.verify_started_at = None
        state.challenge_completed_at = None
        state.needs_security_rejoin = False
        state.closed_by_singleton_conflict = False
        state.pid = None
        state.log_path = None
        state.log_offset = 0

        if capture_timeout > 0:
            self._set_run_banner(
                f"กำลังเปิด: {username}",
                f"กด '{action_label}' แล้ว — กำลังรอหน้าต่าง Roblox เปิดขึ้น...",
                ACCENT_BLUE_HOVER,
            )
            auth_err_hits: List[str] = []
            ban_err_hits: List[str] = []

            def _abort_on_ram_auth() -> bool:
                a_hits, b_hits = self._check_ram_error_dialogs()
                if b_hits:
                    ban_err_hits.extend(b_hits)
                    return True
                if a_hits:
                    auth_err_hits.extend(a_hits)
                    return True
                return False

            first_wait = min(capture_timeout, 10.0)
            search_before = before_pids | self._other_tracked_pids(username)
            proc = self.monitor.wait_for_new_game_pid(
                before_pids=search_before,
                timeout=first_wait,
                stop_event=self.stop_event,
                abort_check=_abort_on_ram_auth,
            )
            if ban_err_hits:
                raise _RAMBannedError(username, ban_err_hits[0])
            if auth_err_hits:
                raise _RAMAuthExpiredError(username, auth_err_hits[0])
            rem_wait = max(0.0, capture_timeout - first_wait)
            if proc is None and not self.stop_event.is_set():
                if self._try_adopt_existing_pid(username, state):
                    self._deduplicate_same_userid(username, state, cfg)
                    return state
                new_pids_started = self.monitor.get_all_roblox_pids() - search_before
                if not new_pids_started:
                    if _abort_on_ram_auth():
                        if ban_err_hits:
                            raise _RAMBannedError(username, ban_err_hits[0])
                        raise _RAMAuthExpiredError(username, auth_err_hits[0])
                    self.log(
                        f"🔁 [{username}] ยังไม่พบโปรเซส Roblox เริ่มทำงานภายใน {int(first_wait)} วิ — ส่งคำสั่งกด {action_label} ซ้ำให้อัตโนมัติ",
                        "warn",
                    )
                    try:
                        self.controller.rejoin_account(
                            username=username,
                            action=effective_action,
                            click_mode="background",
                            select_to_click_delay=0.25,
                            restore_cursor=cfg.restore_cursor,
                            follow_target=follow_target,
                            place_id=cfg.ram_place_id,
                            job_id=cfg.ram_job_id,
                        )
                    except RAMError as retry_exc:
                        self.log(f"[{username}] กด {action_label} ซ้ำไม่สำเร็จ: {retry_exc}", "warn")
                    time.sleep(0.25)
                    if _abort_on_ram_auth():
                        if ban_err_hits:
                            raise _RAMBannedError(username, ban_err_hits[0])
                        raise _RAMAuthExpiredError(username, auth_err_hits[0])
                    rem_wait = max(rem_wait, 14.0)
                if rem_wait > 0 and not self.stop_event.is_set():
                    proc = self.monitor.wait_for_new_game_pid(
                        before_pids=before_pids | self._other_tracked_pids(username),
                        timeout=rem_wait,
                        stop_event=self.stop_event,
                        abort_check=_abort_on_ram_auth,
                    )
                    if ban_err_hits:
                        raise _RAMBannedError(username, ban_err_hits[0])
                    if auth_err_hits:
                        raise _RAMAuthExpiredError(username, auth_err_hits[0])
            if proc is None and not self.stop_event.is_set():
                si_crash = self.monitor.detect_recent_single_instance_crash(launch_wall_ts)
                if si_crash:
                    raise _SingleInstanceCrashError(si_crash)
            if proc and proc.pid in self._other_tracked_pids(username):
                proc = None
            if proc:
                true_owner = self._find_owner_username_for_userid(proc.userid)
                if true_owner and true_owner != username:
                    # Late-arriving or duplicate window belongs to another account — hand it to its true owner
                    # and immediately deduplicate so Error 276 doesn't linger!
                    owner_st = self.tracked_states.setdefault(
                        true_owner, AccountMonitorState(username=true_owner, userid=proc.userid)
                    )
                    owner_st.userid = proc.userid
                    owner_st.pid = proc.pid
                    owner_st.log_path = proc.log_path
                    self._deduplicate_same_userid(true_owner, owner_st, cfg)
                    owner_st.status = "online"
                    owner_st.status_detail = f"ออนไลน์ (PID {proc.pid})"
                    self._update_account_badge(true_owner, "online", owner_st.status_detail)
                    state.pid = None
                    state.log_path = None
                    state.status = "disconnected"
                    state.status_detail = "ยังไม่ได้เปิด (จะลองใหม่)"
                    self._update_account_badge(username, "disconnected", state.status_detail)
                    self.log(
                        f"⚠ [{username}] พบหน้าต่างที่โผล่มาเป็นของ '{true_owner}' (PID {proc.pid}) — คืนให้เจ้าของจริงและปิดจอซ้ำแล้ว",
                        "warn",
                    )
                else:
                    state.pid = proc.pid
                    state.log_path = proc.log_path
                    if proc.userid:
                        self._remember_userid(username, proc.userid)
                        state.userid = proc.userid
                        self._deduplicate_same_userid(username, state, cfg)
                    # Remember PID -> UserID in memory even if Roblox later prunes the log file
                    known_uid = proc.userid or state.userid or self.config.username_userids.get(username)
                    if known_uid:
                        self.monitor.cache_pid_userid(proc.pid, known_uid)
                    if self.monitor.is_log_awaiting_security(proc.log_path):
                        state.awaiting_verification = True
                        state.status = "verify"
                        state.status_detail = "รอกดยืนยัน Security"
                        self._update_account_badge(username, "verify", state.status_detail)
                    elif self.monitor.is_log_connected(proc.log_path):
                        state.status = "online"
                        state.status_detail = f"ออนไลน์ (PID {proc.pid})"
                        self._update_account_badge(username, "online", state.status_detail)
                    else:
                        state.status = "joining"
                        state.status_detail = f"กำลังโหลดเข้าเกม (PID {proc.pid})"
                        self._update_account_badge(username, "joining", state.status_detail)
                    log_note = f" | Log: {proc.log_path.name}" if proc.log_path else ""
                    self.log(f"[{username}] เปิดหน้าต่าง Roblox แล้ว (PID {proc.pid}{log_note}) — กำลังรอเข้าเกม / เช็ค Security...", "info")
                    uid_note = f" | UserID {proc.userid}" if proc.userid else ""
                    self.telegram.notify(
                        "✅",
                        f"กด {action_label} และเปิดหน้าต่างเกมแล้ว",
                        f"PID {proc.pid}{uid_note}",
                        username=username,
                    )
            else:
                state.status = "joining"
                state.status_detail = "รอดึง PID..."
                self._update_account_badge(username, "joining", "รอดึง PID...")
                self.telegram.notify(
                    "🚀",
                    f"เลือกไอดีและกด {action_label} แล้ว",
                    "กำลังรอหน้าต่างเกมเปิดขึ้น...",
                    username=username,
                )
        return state

    # ── Automation Execution ────────────────────────────────────────────────────

    def _set_controls_running(self, running: bool) -> None:
        def _apply() -> None:
            self.is_running = running
            state_idle = "disabled" if running else "normal"
            state_run = "normal" if running else "disabled"
            self.btn_run_once.configure(state=state_idle)
            self.btn_start_loop.configure(state=state_idle)
            self.btn_watchdog.configure(state=state_idle)
            self.btn_stop.configure(state=state_run)
            # Keep per-account ▶ Rejoin buttons clickable even while Watchdog / Loop is active
            for b in self.single_run_buttons:
                if b.winfo_exists():
                    b.configure(state="normal")

        self.root.after(0, _apply)

    def _clear_manual_rejoin_queue(self) -> None:
        with self._manual_rejoin_lock:
            self._manual_rejoin_queue.clear()
            self._manual_rejoin_event.clear()

    def _enqueue_manual_rejoin(self, username: str) -> bool:
        with self._manual_rejoin_lock:
            if username in self._manual_rejoin_queue:
                self._manual_rejoin_event.set()
                return False
            self._manual_rejoin_queue.append(username)
            self._manual_rejoin_event.set()
            return True

    def _pop_manual_rejoin(self) -> Optional[str]:
        with self._manual_rejoin_lock:
            if not self._manual_rejoin_queue:
                self._manual_rejoin_event.clear()
                return None
            u = self._manual_rejoin_queue.pop(0)
            if not self._manual_rejoin_queue:
                self._manual_rejoin_event.clear()
            return u

    def _process_manual_rejoin_queue(self, cfg: AppConfig) -> int:
        """Execute queued single-account ▶ Rejoin requests safely on the active worker thread."""
        done_count = 0
        while not self.stop_event.is_set():
            username = self._pop_manual_rejoin()
            if not username:
                break
            if self._is_account_banned_for_session(username):
                self.log(
                    f"⛔ ข้ามคำสั่ง Rejoin '{username}': บัญชีติดสถานะโดนแบน (ติ๊กเลือกใหม่เพื่อลองเข้า)",
                    "warn",
                )
                continue
            try:
                if not self._preflight_check_banned_accounts([username], log_summary=False):
                    self.log(f"⛔ [{username}] ตรวจพบว่าบัญชีโดนแบน — ข้ามการ Rejoin", "warn")
                    continue
                self.log(f"⚡ [{username}] กำลัง Rejoin ทันทีตามคำสั่ง (ไม่หยุดโหมดปัจจุบัน)...", "info")
                self._set_run_banner(
                    f"⚡ กำลัง Rejoin ทันที: {username}",
                    "ปิดจอเก่าของไอดีนี้ (ถ้ามี) แล้วเปิดเข้าเกมใหม่...",
                    ACCENT_BLUE_HOVER,
                )
                st = self.tracked_states.setdefault(username, AccountMonitorState(username=username))
                st.auth_expired = False
                st.pending_disconnect_at = None
                st.hung_since = None
                self._launch_and_track_account(
                    username=username,
                    cfg=cfg,
                    capture_timeout=12.0,
                    close_own_old=bool(cfg.close_old_before_rejoin),
                )
                st.rejoin_count += 1
                done_count += 1
                self.log(f"⚡ [{username}] Rejoin ทันทีสำเร็จ (ระบบเฝ้าระวัง/วนลูปยังทำงานต่อตามปกติ)", "success")
            except _SingleInstanceCrashError as exc:
                self.log(f"⛔ [{username}] {exc} — แนะนำกด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้ง", "error")
            except _RAMBannedError as exc:
                self._mark_account_banned_for_session(exc.username, exc.raw_message)
            except _RAMAuthExpiredError as exc:
                self._handle_ram_auth_expired(
                    exc.username,
                    self.tracked_states.get(exc.username),
                    wait_for_user=False,
                    raw_message=exc.raw_message,
                )
            except RAMError as exc:
                self.log(f"ผิดพลาดขณะ Rejoin ({username}): {exc}", "error")
            except Exception as exc:
                self.log(f"ผิดพลาดขณะ Rejoin ({username}): {exc}", "error")
        return done_count

    def run_single_account(self, username: str) -> None:
        if self._is_account_banned_for_session(username):
            self.log(
                f"⛔ ข้าม '{username}': บัญชีติดสถานะโดนแบน (หากต้องการลองเข้าใหม่ ให้ติ๊กเลือกช่องหน้าชื่อไอดีนี้ก่อน)",
                "warn",
            )
            self._set_run_banner(
                f"⛔ ข้าม: {username}",
                "บัญชีติดสถานะโดนแบน — ติ๊กเลือกช่องหน้าชื่อไอดีนี้ใหม่หากต้องการลองเข้าเกม",
                ACCENT_RED_HOVER,
            )
            return

        # If Watchdog / Loop / Run-Once is already running, queue this account to run immediately
        # on the active worker thread without stopping automation or colliding over RAM clicks.
        if self.is_running:
            added = self._enqueue_manual_rejoin(username)
            if added:
                self._update_account_badge(username, "joining", "⚡ รอคิว Rejoin ทันที...")
                self.log(
                    f"⚡ [{username}] รับคำสั่ง Rejoin ทันทีแล้ว — กำลังสลับมาเปิดไอดีนี้โดยไม่หยุดโหมดปัจจุบัน",
                    "info",
                )
            else:
                self.log(f"⚡ [{username}] อยู่ในคิว Rejoin ทันทีแล้ว กำลังรอทำรายการ", "info")
            return

        if not self._ensure_valid_license_for_run():
            return
        if not self._ensure_roblox_player_installed():
            return
        try:
            cfg = self._read_settings_from_ui()
        except ValueError as exc:
            messagebox.showwarning("ค่าที่กรอกไม่ถูกต้อง", str(exc))
            return

        save_config(cfg)
        self.telegram.configure(
            cfg.telegram_enabled, cfg.telegram_bot_token, cfg.telegram_chat_id, cfg.telegram_notify_mode
        )
        self.stop_event.clear()
        self._clear_manual_rejoin_queue()
        self._set_controls_running(True)

        def _worker() -> None:
            try:
                if not self._preflight_check_banned_accounts([username], log_summary=False):
                    self._set_run_banner(
                        f"⛔ ข้าม: {username}",
                        "ตรวจพบว่าบัญชีนี้โดนแบน — เอาติ๊กออกและติดสถานะโดนแบนอัตโนมัติ",
                        ACCENT_RED_HOVER,
                    )
                    return
                self._set_run_banner(
                    f"กำลัง Rejoin: {username}",
                    f"ปิดจอเก่าเฉพาะ {username} (ถ้ามี) แล้วกดปุ่ม '{cfg.action}'...",
                    ACCENT_BLUE_HOVER,
                )
                # Single-account Rejoin must ONLY close this account's own old window, never other accounts!
                close_own = bool(cfg.close_old_before_rejoin)

                if self.monitor.count_game_clients() == 0:
                    self._preflight_multi_roblox()
                before_live = {
                    s.pid: s.log_path
                    for u, s in self.tracked_states.items()
                    if u != username and s.pid and s.log_path and self.monitor.is_pid_alive(s.pid)
                }
                self._launch_and_track_account(
                    username=username,
                    cfg=cfg,
                    capture_timeout=12.0,
                    close_own_old=close_own,
                )
                if before_live:
                    kicked = self.monitor.detect_singleton_kicks(before_live)
                    if kicked:
                        victims = [self._find_username_for_pid(p) for p in kicked]
                        self.log(
                            f"⛔ เปิด {username} แล้วจอเก่า ({', '.join(victims)}) ถูก Roblox ปิดเอง — Multi-Roblox ไม่ทำงาน แนะนำกด 'รีเซ็ต Multi-Roblox'",
                            "error",
                        )
                        self._set_run_banner(
                            "⛔ Multi-Roblox ชนกัน",
                            "จอเก่าเด้งออก: กด 'รีเซ็ต Multi-Roblox' ด้านบนก่อนเปิดหลายจอ",
                            ACCENT_RED_HOVER,
                        )
                        return
                self.log(f"เลือก '{username}' -> กด '{cfg.action}' สำเร็จ", "success")
                self._set_run_banner("สถานะ: เสร็จสิ้น", f"Rejoin {username} เรียบร้อยแล้ว", ACCENT_GREEN_HOVER)
            except _SingleInstanceCrashError as exc:
                self.log(f"⛔ [{username}] {exc} — แนะนำกด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้ง", "error")
                self.telegram.notify("❌", "Roblox แครชตอนเปิด (SingleInstanceGuard)", str(exc), username=username, category="error")
                self._set_run_banner(
                    "⛔ Roblox แครชตอนเปิด (Tray ค้าง)",
                    "กด 'รีเซ็ต Multi-Roblox' ด้านบน 1 ครั้งเพื่อเคลียร์ ROBLOX_singletonEvent",
                    ACCENT_RED_HOVER,
                )
            except _RAMBannedError as exc:
                self._mark_account_banned_for_session(exc.username, exc.raw_message)
                self._set_run_banner(
                    f"⛔ ข้าม: {username}",
                    "บัญชีโดนแบน — ข้ามอัตโนมัติจนกว่าจะเปิดโปรแกรมใหม่",
                    ACCENT_RED_HOVER,
                )
            except _RAMAuthExpiredError as exc:
                self._handle_ram_auth_expired(
                    exc.username,
                    self.tracked_states.get(exc.username),
                    wait_for_user=False,
                    raw_message=exc.raw_message,
                )
            except RAMError as exc:
                self.log(f"ผิดพลาด ({username}): {exc}", "error")
                self.telegram.notify("❌", f"กด {cfg.action} ไม่สำเร็จ", str(exc).splitlines()[0], username=username, category="error")
                self._set_run_banner("สถานะ: เกิดข้อผิดพลาด", str(exc).splitlines()[0], ACCENT_RED_HOVER)
            except Exception as exc:
                self.log(f"ผิดพลาด ({username}): {exc}", "error")
                self._set_run_banner("สถานะ: เกิดข้อผิดพลาด", str(exc).splitlines()[0], ACCENT_RED_HOVER)
            finally:
                if not self.stop_event.is_set() and self._manual_rejoin_event.is_set():
                    self._process_manual_rejoin_queue(cfg)
                self._set_controls_running(False)

        self.worker_thread = threading.Thread(target=_worker, daemon=True)
        self.worker_thread.start()

    def start_work(self, mode: str) -> None:
        if self.is_running:
            return
        if not self._ensure_valid_license_for_run():
            return
        if not self._ensure_roblox_player_installed():
            return

        try:
            cfg = self._read_settings_from_ui()
        except ValueError as exc:
            messagebox.showwarning("ค่าที่กรอกไม่ถูกต้อง", str(exc))
            return

        if not cfg.selected_usernames:
            messagebox.showwarning("ยังไม่ได้เลือกไอดี", "กรุณาติ๊กเลือก Username อย่างน้อย 1 ไอดีก่อนเริ่มทำงาน")
            return

        interval_sec = cfg.loop_minutes * 60 + cfg.loop_seconds
        if mode == "loop" and interval_sec <= 0:
            messagebox.showwarning("เวลาวนลูปไม่ถูกต้อง", "กรุณาตั้งเวลาวนลูปมากกว่า 0 วินาที")
            return

        status = self.controller.get_status()
        if not status.connected:
            messagebox.showwarning("ไม่พบ Roblox Account Manager", status.error)
            return

        save_config(cfg)
        self.telegram.configure(
            cfg.telegram_enabled, cfg.telegram_bot_token, cfg.telegram_chat_id, cfg.telegram_notify_mode
        )
        self.stop_event.clear()
        self._clear_manual_rejoin_queue()
        self.round_count = 0
        self._current_run_mode = mode
        self._session_started_at_wall = time.time()
        for u in cfg.selected_usernames:
            if u in self.tracked_states:
                self.tracked_states[u].auth_expired = False
        self._set_controls_running(True)

        self.worker_thread = threading.Thread(
            target=self._run_worker,
            args=(cfg, mode, interval_sec),
            daemon=True,
        )
        self.worker_thread.start()

    def _set_verify_resume_enabled(self, enabled: bool) -> None:
        def _apply() -> None:
            if enabled:
                self.btn_resume_verify.configure(state="normal", bg=ACCENT_AMBER)
            else:
                self.btn_resume_verify.configure(state="disabled", bg="#5A4212")

        self.root.after(0, _apply)

    def resume_after_verification(self) -> None:
        self.skip_verify_event.set()
        self.log("ผู้ใช้กด 'ทำต่อเลย' — ดำเนินการต่อ...", "info")

    def _recloak_pid_later(self, pid: int) -> None:
        """After Security verification finishes, hide that window again if stealth mode is on."""
        if not pid:
            return

        def _w() -> None:
            time.sleep(2.5)
            try:
                if (
                    self.config.stealth_hide_windows
                    and pid not in self._security_popups
                    and self.monitor.is_pid_alive(pid)
                ):
                    for h in self.monitor.find_windows_for_pid(pid, visible_only=False):
                        self.monitor._cloak_hwnd(h)
            except Exception:
                pass

        threading.Thread(target=_w, daemon=True).start()

    def _close_all_security_popups(self) -> None:
        def _do() -> None:
            for pid in list(self._security_popups.keys()):
                popup = self._security_popups.pop(pid, None)
                if popup and popup.winfo_exists():
                    popup.destroy()
            self._dismissed_security_pids.clear()

        self.root.after(0, _do)

    def _close_security_popup_for_pid(self, pid: Optional[int]) -> None:
        if not pid:
            return
        def _do() -> None:
            popup = self._security_popups.pop(pid, None)
            if popup and popup.winfo_exists():
                popup.destroy()
            self._dismissed_security_pids.discard(pid)
            self._recloak_pid_later(pid)
        self.root.after(0, _do)

    def _wait_for_human_verification(
        self, username: str, state: AccountMonitorState, max_wait_seconds: float = 0.0
    ) -> bool:
        """
        Pause automation and bring the Roblox Security window to the front so the user
        can complete human verification manually.
        NEVER auto-closes or auto-relogins a Human Verification window even when stuck
        for a long time (prevents duplicate logins / Error 276 / anti-bot escalation).
        The user can either complete verification, close the window manually, or click
        'ทำต่อเลย' to continue managing other accounts while leaving this window open.
        Returns False ONLY if the user stopped the app.
        """
        _ = max_wait_seconds  # Intentionally never auto-closes on timeout
        self.skip_verify_event.clear()
        state.needs_security_rejoin = False
        state.awaiting_verification = True
        if state.verify_started_at is None:
            state.verify_started_at = time.monotonic()
        wait_start = state.verify_started_at
        state.status = "verify"
        state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
        self._update_account_badge(username, "verify", state.status_detail)

        brought = self.monitor.bring_pid_window_to_front(state.pid) if state.pid else False
        if state.pid:
            self.root.after(0, lambda p=state.pid, u=username: self._show_security_popup(p, u))
        else:
            fallback_url = f"{self.account_client.site_url}/verify"
            self.telegram.notify(
                "🔔",
                "ขึ้นหน้ายืนยันความเป็นมนุษย์ (Security)",
                "กรุณากดปุ่มค้างไว้ด้วยตัวเอง โปรแกรมเปิดหน้าต่างทิ้งไว้ให้แล้ว (ไม่ปิด/ไม่ล็อกอินซ้ำ)",
                username=username,
                category="verify",
                button_text=f"🔓 เปิดหน้า Verify: {username}",
                button_url=fallback_url,
                use_mini_app=self.account_client.is_vip,
            )
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass

        focus_note = " (ดึงหน้าต่างขึ้นมาด้านหน้าแล้ว)" if brought else ""
        self.log(
            f"🔔 [{username}] พบหน้าต่างยืนยัน Security{focus_note} — เปิดหน้าต่างทิ้งไว้รอให้กดยืนยัน (จะไม่ปิดและไม่ล็อกอินใหม่อัตโนมัติ • กด 'ทำต่อเลย' เพื่อข้ามไปดูแลไอดีอื่นได้)",
            "warn",
        )
        self._set_verify_resume_enabled(True)
        warned_stuck = False

        try:
            while not self.stop_event.is_set() and not self.skip_verify_event.is_set():
                res = self.monitor.poll_verification_state(state)
                if res == "online":
                    self._close_security_popup_for_pid(state.pid)
                    self._clear_account_banned(username)
                    self._update_account_badge(username, "online", state.status_detail)
                    self.log(f"✅ [{username}] ยืนยัน Security ผ่านและเข้าเกมแล้ว! ทำงานต่ออัตโนมัติ", "success")
                    return True
                if res == "dead":
                    self._close_security_popup_for_pid(state.pid)
                    state.pid = None
                    state.log_path = None
                    state.awaiting_verification = False
                    state.verification_notified = False
                    state.verify_started_at = None
                    state.challenge_completed_at = None
                    # Do NOT force immediate re-login here — avoid colliding with Roblox session cleanup
                    state.needs_security_rejoin = False
                    state.status = "disconnected"
                    state.status_detail = "หน้าต่างถูกปิด"
                    self._update_account_badge(username, "disconnected", "หน้าต่างถูกปิด")
                    self.log(
                        f"ℹ️ [{username}] หน้าต่างยืนยัน Security ถูกปิดแล้ว — ไม่ล็อกอินซ้ำทันที (รอ Watchdog ตามคูลดาวน์หรือกด ▶ Rejoin เอง)",
                        "warn",
                    )
                    return True
                if res == "failed":
                    self._close_security_popup_for_pid(state.pid)
                    self._stop_remote_verify_session(username, status="expired")
                    state.awaiting_verification = False
                    state.verification_notified = False
                    state.verify_started_at = None
                    state.challenge_completed_at = None
                    state.needs_security_rejoin = True
                    state.status = "disconnected"
                    state.status_detail = "Verify หมดเวลา/Error 529 — เตรียม Rejoin"
                    self._update_account_badge(username, "disconnected", state.status_detail)
                    self.log(
                        f"⚠️ [{username}] Security หมดเวลาหรือเกิด Error — ออกจากหน้าจอรอ Verify เพื่อปิดและ Rejoin ใหม่",
                        "warn",
                    )
                    return True

                elapsed = max(0.0, time.monotonic() - wait_start)
                mins_e, secs_e = divmod(int(elapsed), 60)
                if elapsed >= 60.0 and not warned_stuck:
                    warned_stuck = True
                    self.log(
                        f"⏳ [{username}] รอยืนยัน Security นานแล้ว ({mins_e:02d}:{secs_e:02d}) — ยังคงเปิดหน้าต่างทิ้งไว้ให้ (ไม่ปิด/ไม่ล็อกอินใหม่ • กด 'ทำต่อเลย' เพื่อไปดูแลไอดีอื่นต่อได้)",
                        "warn",
                    )
                banner_sub = (
                    "กำลังโหลดเข้าเกมหลังยืนยัน... (รอเชื่อมเซิร์ฟเวอร์)"
                    if state.challenge_completed_at is not None
                    else f"เปิดหน้าต่างทิ้งไว้ให้แล้ว (ไม่ปิด/ไม่ล็อกอินซ้ำอัตโนมัติ) • รอแล้ว {mins_e:02d}:{secs_e:02d} — กดยืนยันเอง หรือกด 'ทำต่อเลย' เพื่อไปดูแลไอดีอื่น"
                )
                self._set_run_banner(
                    f"🔔 หยุดรอ: {username} ขึ้นหน้ายืนยัน Security",
                    banner_sub,
                    "#FF9F43",
                )
                self.stop_event.wait(0.5)

            if self.skip_verify_event.is_set():
                # Keep the verification window OPEN & protected (do NOT clear awaiting_verification!)
                if state.pid and self.monitor.is_pid_alive(state.pid):
                    self._dismissed_security_pids.add(state.pid)
                    state.awaiting_verification = True
                    state.verification_notified = True
                    state.status = "verify"
                    state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                    self._update_account_badge(username, "verify", state.status_detail)
                    self.log(
                        f"⏭ [{username}] ข้ามไปดูแลไอดีอื่นก่อน โดยยังคงหน้าต่างยืนยัน Security (PID {state.pid}) เปิดค้างไว้ (ไม่ปิด/ไม่ล็อกอินซ้ำ)",
                        "info",
                    )
                else:
                    state.awaiting_verification = False
                    state.verification_notified = False
                    state.verify_started_at = None
                state.needs_security_rejoin = False
                self.skip_verify_event.clear()
                return True
            return False
        finally:
            self._set_verify_resume_enabled(False)

    def stop_work(self) -> None:
        if not self.is_running:
            return
        self._clear_manual_rejoin_queue()
        self.stop_event.set()
        self.skip_verify_event.set()
        self.log("กำลังหยุดการทำงานตามคำสั่ง...", "warn")
        self._set_run_banner("สถานะ: กำลังหยุด...", "รอจบขั้นตอนปัจจุบัน", ACCENT_AMBER)

    def _sleep_interruptible(
        self,
        seconds: float,
        title: str = "",
        countdown_prefix: str = "",
        manual_rejoin_cfg: Optional[AppConfig] = None,
    ) -> bool:
        if seconds <= 0:
            return not self.stop_event.is_set()

        end_time = time.monotonic() + seconds
        while not self.stop_event.is_set():
            if manual_rejoin_cfg is not None and self._manual_rejoin_event.is_set():
                self._process_manual_rejoin_queue(manual_rejoin_cfg)
                if self.stop_event.is_set():
                    return False
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                return True
            if countdown_prefix:
                mins, secs = divmod(int(remaining + 0.999), 60)
                hrs, mins = divmod(mins, 60)
                time_str = f"{hrs:02d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"
                self._set_run_banner(
                    title or "สถานะ: รอเริ่มรอบถัดไป",
                    f"{countdown_prefix} {time_str}",
                    ACCENT_AMBER,
                )
            self.stop_event.wait(min(0.25, remaining))
        return False

    @staticmethod
    def _is_error_276_or_273(reason: str, log_path: Optional[Path] = None) -> bool:
        """Detect Error 276 / 273 ('same account launched on another device')."""
        low = (reason or "").lower()
        if any(k in low for k in ("another device", "same account", "276", "273")):
            return True
        if log_path and log_path.is_file():
            try:
                size = log_path.stat().st_size
                with log_path.open("rb") as fh:
                    fh.seek(max(0, size - 65536))
                    tail = fh.read().decode("utf-8", errors="ignore").lower()
                if any(k in tail for k in ("another device", "same account", "error code: 276", "error code: 273")):
                    return True
            except Exception:
                pass
        return False

    def _handle_error_276_recovery(self, username: str, st: AccountMonitorState, reason: str = "") -> bool:
        """
        Handle Error 276 / 273:
        1. Close the kicked PID immediately.
        2. Recheck EVERY account ID against all live Roblox PIDs so mappings are 100% accurate.
        3. Return True if this account is already online on another valid PID (no relaunch needed),
           or False if the account still needs to be relaunched after the full ID recheck.
        """
        kicked_pid = st.pid
        if kicked_pid and self.monitor.is_pid_alive(kicked_pid):
            self.monitor.close_pid(kicked_pid)
            self._sleep_interruptible(0.8)

        st.pid = None
        st.log_path = None
        st.log_offset = 0
        st.awaiting_verification = False
        st.verification_notified = False
        st.verify_started_at = None
        st.challenge_completed_at = None
        st.pending_disconnect_at = None
        st.pending_reason = ""

        self.log(
            f"🔄 [{username}] พบ Error 276/273 (PID {kicked_pid or '-'}) — ปิดหน้าต่างนี้แล้วกำลังสแกน Recheck ทุกไอดีให้ตรง PID ใหม่ก่อนรัน...",
            "warn",
        )
        online_cnt, verify_cnt, disc_cnt = self._sync_all_states_by_userid(reset_missing_to_idle=True)
        self.log(
            f"🔎 Recheck ทุกไอดีกับ PID เรียบร้อย (ออนไลน์ {online_cnt} | รอ Security {verify_cnt} | หลุด/รอเปิด {disc_cnt})",
            "info",
        )

        # After syncing every ID against live PIDs, check if `username` already has another healthy window online
        if st.pid and self.monitor.is_pid_alive(st.pid) and (
            self.monitor.has_active_game_udp(st.pid) or self.monitor.is_log_connected(st.log_path)
        ):
            st.status = "online"
            st.status_detail = f"ออนไลน์ (PID {st.pid})"
            self._update_account_badge(username, "online", st.status_detail)
            self.log(
                f"♻️ [{username}] หลัง Recheck พบว่ามีหน้าต่างที่ยังออนไลน์อยู่แล้ว (PID {st.pid}) — ไม่เปิดซ้ำ",
                "success",
            )
            return True

        st.status = "disconnected"
        st.status_detail = "ติด Error 276 — เตรียมเปิดใหม่"
        self._update_account_badge(username, "disconnected", st.status_detail)
        return False

    def _wait_for_any_active_security(self) -> bool:
        """
        Ensure NO currently running Roblox window is waiting on a Security verification prompt
        before launching the next account. Returns False if user stopped execution.
        """
        while not self.stop_event.is_set():
            active = self.monitor.scan_active_security_prompts()
            # Skip PIDs the user explicitly dismissed
            pending = [(pid, lp) for pid, lp in active if pid not in self._dismissed_security_pids]
            if not pending:
                return True
            pid, log_path = pending[0]
            uname = self._find_username_for_pid(pid)
            st = self.tracked_states.get(uname)
            if st is None:
                st = AccountMonitorState(username=uname, pid=pid, log_path=log_path)
            else:
                st.pid = pid
                st.log_path = log_path
            if not self._wait_for_human_verification(uname, st, max_wait_seconds=self.config.pid_wait_timeout):
                return False
            if st.needs_security_rejoin and uname in self.tracked_states:
                try:
                    self._sync_all_states_by_userid()
                    if st.pid and self.monitor.is_pid_alive(st.pid) and (
                        self.monitor.is_log_connected(st.log_path) or self.monitor.has_active_game_udp(st.pid)
                    ):
                        st.needs_security_rejoin = False
                        self._update_account_badge(uname, "online", f"ออนไลน์ (PID {st.pid})")
                        continue
                    self._close_old_for_account(uname, self.config, force_pid=True)
                    self._sleep_interruptible(3.0)
                    self._launch_and_track_account(uname, self.config, capture_timeout=18.0, close_own_old=False)
                except RAMError as exc:
                    self.log(f"[{uname}] เปิดใหม่หลัง Security ไม่สำเร็จ: {exc}", "error")
            # Loop again in case another window is also waiting on Security
        return False

    def _auto_reset_multi_roblox_blocking(self, reason: str) -> bool:
        """
        Worker-thread helper: close RAM + ALL Roblox (incl. tray), fix RAMSettings.ini,
        relaunch RAM FIRST so it owns the Multi-Roblox lock, then wait until RAM is ready.
        """
        now = time.monotonic()
        last = getattr(self, "_last_auto_multi_reset", 0.0)
        if last and now - last < 120.0:
            self.log("⛔ เพิ่งรีเซ็ต Multi-Roblox ไปแล้วไม่ถึง 2 นาที — ไม่รีเซ็ตซ้ำเพื่อกันวนลูป", "error")
            return False
        self._last_auto_multi_reset = now

        self.log(f"🔧 Multi-Roblox ไม่ทำงาน ({reason}) — กำลังรีเซ็ตให้อัตโนมัติ: ปิด RAM + Roblox ทั้งหมด แล้วเปิด RAM ใหม่ก่อน", "warn")
        self.telegram.notify("🔧", "Multi-Roblox ชนกัน — กำลังรีเซ็ตอัตโนมัติ", reason, category="error")
        self._set_run_banner(
            "🔧 กำลังรีเซ็ต Multi-Roblox อัตโนมัติ...",
            "ปิด RAM + Roblox ทั้งหมด (รวม Tray) → เปิด RAM ใหม่ก่อน → เปิดไอดีต่อ",
            ACCENT_AMBER,
        )
        closed_ram, closed_rbx, _changes, exe = self.monitor.reset_multi_roblox(self.config.ram_folder)
        for st in self.tracked_states.values():
            st.pid = None
            st.log_path = None
            st.awaiting_verification = False
            st.verification_notified = False
            st.closed_by_singleton_conflict = False
            st.status = "idle"
            st.status_detail = "พร้อม"
            self._update_account_badge(st.username, "idle", "พร้อม")
        if not exe:
            self.log("❌ ไม่พบ Roblox Account Manager.exe สำหรับเปิดใหม่", "error")
            return False

        deadline = time.monotonic() + 45.0
        while not self.stop_event.is_set():
            status = self.controller.get_status()
            if status.connected and status.account_count > 0:
                break
            if time.monotonic() > deadline:
                self.log("❌ เปิด RAM ใหม่แล้วแต่รอโหลดรายชื่อเกิน 45 วินาที", "error")
                return False
            self.stop_event.wait(1.0)
        if self.stop_event.is_set():
            return False
        self.stop_event.wait(2.0)

        if self.monitor.multi_roblox_lock_ok() is False:
            self.log(
                "❌ RAM เปิดใหม่แล้วแต่ยังไม่ถือล็อก Multi-Roblox — กรุณาเปิดตั้งค่า RAM (รูปฟันเฟือง) แล้วติ๊ก 'Multi Roblox' ให้เปิดอยู่",
                "error",
            )
            return False

        try:
            if self.config.ram_hidden_mode:
                self.controller.set_main_window_visible(False)
            self.controller.set_place_and_job_id(place_id=self.config.ram_place_id, job_id=self.config.ram_job_id)
            if self.config.main_account_username:
                self.controller.set_follow_username(self.config.main_account_username)
        except Exception:
            pass
        self.root.after(0, self.refresh_accounts)
        self.log(f"✅ รีเซ็ต Multi-Roblox สำเร็จ (ปิด RAM {closed_ram}, ปิด Roblox {closed_rbx}) — RAM ถือล็อกแล้ว เปิดหลายจอได้ปกติ", "success")
        return True

    def _preflight_multi_roblox(self) -> bool:
        """Before running: make sure RAM truly owns the Multi-Roblox lock (else new windows kick old ones)."""
        if self.monitor.count_game_clients() == 0:
            # Clear hidden tray zombies that could be holding Roblox's singleton lock
            if self.monitor.close_all_games(include_tray=True):
                time.sleep(0.5)
            if self.monitor.multi_roblox_lock_ok() is False:
                self.log("⚠ ตรวจพบ RAM ไม่ได้ถือล็อก Multi-Roblox (เปิดจอใหม่จะเตะจอเก่าหลุด)", "warn")
                self._last_auto_multi_reset = 0.0
                self._auto_reset_multi_roblox_blocking("ตรวจก่อนเริ่มทำงาน")
        return not self.stop_event.is_set()

    def _execute_one_round(self, cfg: AppConfig) -> bool:
        for attempt in range(2):
            try:
                ok = self._execute_one_round_inner(cfg)
                if ok and not self.stop_event.is_set() and self._manual_rejoin_event.is_set():
                    self._process_manual_rejoin_queue(cfg)
                return ok
            except _SingletonConflict as exc:
                self.log(f"⛔ {exc}", "error")
                if attempt == 0 and self._auto_reset_multi_roblox_blocking(str(exc)):
                    self.round_count = max(0, self.round_count - 1)
                    self.log("🔁 เริ่มรอบใหม่หลังรีเซ็ต Multi-Roblox", "info")
                    continue
                self._set_run_banner(
                    "⛔ หยุด: Multi-Roblox ไม่ทำงาน",
                    "เปิดตั้งค่า RAM ติ๊ก Multi Roblox → กด 'รีเซ็ต Multi-Roblox' แล้วลองใหม่",
                    ACCENT_RED_HOVER,
                )
                self.stop_event.set()
                return False
        return False

    def _execute_one_round_inner(self, cfg: AppConfig) -> bool:
        usernames = [
            u
            for u in self._order_usernames_main_first(cfg.selected_usernames, cfg)
            if not self._is_account_banned_for_session(u)
        ]
        total = len(usernames)
        if total == 0:
            self.log("⛔ ไม่มีไอดีที่สามารถรันได้ (ทุกไอดีที่เลือกโดนแบนในเซสชันนี้)", "warn")
            self._set_run_banner(
                "⛔ ข้ามทุกไอดีที่โดนแบนแล้ว",
                "ทุกไอดีที่เลือกโดนแบนในเซสชันนี้ — ปิดเปิดโปรแกรมใหม่เพื่อรีเซ็ต",
                ACCENT_RED_HOVER,
            )
            return True
        self.round_count += 1
        mode_desc = (
            f"ตัวหลัก ({cfg.main_account_username or usernames[0]}) Join Server -> ตัวอื่น Follow"
            if cfg.action == "MainJoinOthersFollow"
            else cfg.action
        )
        self.log(
            f"─── เริ่มรอบที่ {self.round_count}: {total} ไอดี | โหมด: {mode_desc} | ปิดจอเก่า: {cfg.close_old_before_rejoin} ({cfg.close_old_scope}) ───",
            "info",
        )
        self.telegram.notify(
            "▶️",
            f"เริ่มรันรอบที่ {self.round_count} ({total} ไอดี)",
            f"โหมด: {mode_desc} | รายชื่อ: {', '.join(usernames)}",
        )

        # Close ALL old Roblox game windows upfront if selected (staggered random delay, preserving Security windows)
        if cfg.close_old_before_rejoin and cfg.close_old_scope == "all_before_round":
            protected_pids = self._get_security_protected_pids()
            self._set_run_banner(
                "กำลังทยอยปิดหน้าต่าง Roblox เก่าแบบสุ่มเวลา...",
                "ทยอยปิดทีละจอแบบสุ่ม 2–5 วิ (คงหน้าต่าง Security ไว้)",
                ACCENT_AMBER,
            )
            closed = self.monitor.close_all_games(
                exclude_pids=protected_pids,
                stagger_range=(2.0, 5.0),
                stop_event=self.stop_event,
            )
            for u in usernames:
                st = self.tracked_states.get(u)
                if st and (not st.pid or st.pid not in protected_pids):
                    st.pid = None
                    st.log_path = None
            if self.stop_event.is_set():
                return False
            if closed > 0:
                cool_s = random.uniform(4.0, 8.0)
                self.log(
                    f"ทยอยปิดหน้าต่าง Roblox เก่าแล้ว {closed} จอ (สุ่มเว้นระยะปิด) — พักเคลียร์เซสชัน {cool_s:.1f} วิ",
                    "warn",
                )
                if not self._sleep_interruptible(cool_s):
                    return False

        close_per_account = cfg.close_old_before_rejoin and cfg.close_old_scope == "per_account"

        for idx, username in enumerate(usernames, start=1):
            if self.stop_event.is_set():
                return False
            if self._is_account_banned_for_session(username):
                continue

            # NEVER launch the next account while ANY existing Roblox window is stuck on Security!
            if not self._wait_for_any_active_security():
                return False

            eff_act, fol_tgt = self._resolve_action_for_account(username, cfg)
            act_txt = f"Follow → {fol_tgt}" if (eff_act == "Follow" and fol_tgt) else eff_act

            state: Optional[AccountMonitorState] = self.tracked_states.get(username)
            # Never re-login an account whose Human Verification window is still open!
            if (
                state
                and state.pid
                and self.monitor.is_pid_alive(state.pid)
                and (state.awaiting_verification or self.monitor.is_log_awaiting_security(state.log_path))
            ):
                state.awaiting_verification = True
                state.status = "verify"
                state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                self._update_account_badge(username, "verify", state.status_detail)
                self.log(
                    f"🛡 [{username}] มีหน้าต่างยืนยัน Security เปิดค้างอยู่แล้ว (PID {state.pid}) — ข้ามการเปิดซ้ำเพื่อกันชนกัน",
                    "warn",
                )
                continue

            t_start = time.monotonic()

            # Up to 2 automatic retries (3 attempts total) if PID wait >60s, Error 529, or slow Security timeout
            for retry_attempt in range(3):
                if self.stop_event.is_set():
                    return False

                retry_note = f" (ลองใหม่ครั้งที่ {retry_attempt}/2)" if retry_attempt > 0 else ""
                self._set_run_banner(
                    f"กำลังเปิด ({idx}/{total}): {username}{retry_note}",
                    f"เลือก '{username}' แล้วกด '{act_txt}'...",
                    ACCENT_BLUE_HOVER,
                )
                t_start = time.monotonic()
                before_all_pids = self.monitor.get_all_roblox_pids()
                # Remember other accounts' live windows so we can detect if this launch kicks them
                before_live = {
                    s.pid: s.log_path
                    for u, s in self.tracked_states.items()
                    if u != username and s.pid and s.log_path and self.monitor.is_pid_alive(s.pid)
                }
                try:
                    capture_wait = min(max(cfg.delay_between_accounts, 12.0), 25.0)
                    state = self._launch_and_track_account(
                        username=username,
                        cfg=cfg,
                        capture_timeout=capture_wait,
                        close_own_old=close_per_account or (retry_attempt > 0),
                    )
                except _RAMBannedError as exc:
                    self._mark_account_banned_for_session(username, exc.raw_message)
                    need_retry = False
                    break
                except _RAMAuthExpiredError as exc:
                    st_cur = self.tracked_states.setdefault(username, AccountMonitorState(username=username))
                    choice = self._handle_ram_auth_expired(
                        username,
                        st_cur,
                        wait_for_user=True,
                        raw_message=exc.raw_message,
                    )
                    if choice == "stop":
                        return False
                    if choice == "rejoin":
                        st_cur.auth_expired = False
                        continue
                    break
                except RAMError as exc:
                    self.log(f"[{idx}/{total}] '{username}' ผิดพลาด: {exc}", "error")
                    self.telegram.notify("❌", f"เข้าเกมไม่สำเร็จ ({idx}/{total})", str(exc).splitlines()[0], username=username, category="error")
                    self._update_account_badge(username, "disconnected", "ผิดพลาด")

                # Immediately catch singleton kick before waiting on Security or game load
                if before_live:
                    kicked_now = self.monitor.detect_singleton_kicks(before_live)
                    if kicked_now:
                        victims = [self._find_username_for_pid(p) for p in kicked_now]
                        raise _SingletonConflict(
                            f"เปิด {username} แล้วจอเก่า ({', '.join(victims)}) ถูก Roblox ปิดเอง — Multi-Roblox ไม่ทำงาน"
                        )

                # Phase A: Wait up to pid_wait_timeout until account enters game ('online'), completes Security,
                # OR times out / hits Error 529/276 -> close stuck window and retry automatically!
                wait_limit = max(10.0, float(cfg.pid_wait_timeout))
                stuck_deadline = t_start + wait_limit
                last_global_sec_scan = 0.0
                need_retry = False
                while not self.stop_event.is_set():
                    now_m = time.monotonic()
                    if before_live:
                        kicked_mid = self.monitor.detect_singleton_kicks(before_live)
                        if kicked_mid:
                            victims = [self._find_username_for_pid(p) for p in kicked_mid]
                            raise _SingletonConflict(
                                f"เปิด {username} แล้วจอเก่า ({', '.join(victims)}) ถูก Roblox ปิดเอง — Multi-Roblox ไม่ทำงาน"
                            )

                    # If still waiting for PID, keep checking newly spawned processes & existing UserID windows safely!
                    if state and state.pid is None:
                        self._try_bind_late_pid(username, state, before_all_pids, cfg)

                    if state and state.pid:
                        if not state.userid and state.log_path:
                            uid = self.monitor.extract_userid_from_log(state.log_path)
                            if uid:
                                owner = self._find_owner_username_for_userid(uid)
                                if owner and owner != username:
                                    owner_st = self.tracked_states.setdefault(
                                        owner, AccountMonitorState(username=owner, userid=uid)
                                    )
                                    owner_st.pid = state.pid
                                    owner_st.log_path = state.log_path
                                    state.pid = None
                                    state.log_path = None
                                elif self._remember_userid(username, uid):
                                    self._deduplicate_same_userid(username, state, cfg)

                        poll = self.monitor.poll_verification_state(state)
                        if poll == "banned":
                            self._mark_account_banned_for_session(username, state.status_detail)
                            need_retry = False
                            break
                        if poll == "verify":
                            if not self._wait_for_human_verification(username, state, max_wait_seconds=wait_limit):
                                return False
                            if state.awaiting_verification and state.pid and self.monitor.is_pid_alive(state.pid):
                                # User pressed 'ทำต่อเลย' — leave this Human Verification window open & move on
                                need_retry = False
                                break
                            if state.needs_security_rejoin:
                                need_retry = True
                                break
                            # After passing Security, check again if entered game or needs a moment
                            if self.monitor.poll_verification_state(state) == "online":
                                self._clear_account_banned(username)
                                self._update_account_badge(username, "online", f"ออนไลน์ (PID {state.pid})")
                                self.log(f"✅ [{username}] เข้าเกมสำเร็จแล้ว (PID {state.pid})", "success")
                                if cfg.auto_mute_audio and state.pid:
                                    self.monitor.set_all_roblox_mute(True, {state.pid})
                                break
                            stuck_deadline = max(stuck_deadline, time.monotonic() + 25.0)
                            continue
                        if poll == "online":
                            self._update_account_badge(username, "online", f"ออนไลน์ (PID {state.pid})")
                            self.log(f"✅ [{username}] เข้าเกมสำเร็จแล้ว (PID {state.pid})", "success")
                            if cfg.auto_mute_audio and state.pid:
                                self.monitor.set_all_roblox_mute(True, {state.pid})
                            break
                        if poll in ("failed", "dead"):
                            if (
                                poll == "failed"
                                and state.pid
                                and self.monitor.is_pid_alive(state.pid)
                                and (state.awaiting_verification or self.monitor.is_log_awaiting_security(state.log_path))
                            ):
                                state.awaiting_verification = True
                                state.status = "verify"
                                state.status_detail = "รอตรวจสอบ Security (เปิดค้างไว้)"
                                self._update_account_badge(username, "verify", state.status_detail)
                                need_retry = False
                                break
                            if poll == "dead" and (
                                self.monitor.did_log_handoff_to_installer(state.log_path)
                                or self.monitor.is_roblox_installer_running()
                            ):
                                state.pid = None
                                state.log_path = None
                                state.status = "joining"
                                state.status_detail = "รอ Roblox สลับเวอร์ชัน/เปิดจอใหม่..."
                                self._update_account_badge(username, "joining", state.status_detail)
                                self.log(
                                    f"🔄 [{username}] Roblox กำลังสลับเวอร์ชัน/Channel ผ่าน RobloxPlayerInstaller — รอจับ PID ใหม่โดยไม่กด Join ซ้ำ (กัน Error 276)...",
                                    "info",
                                )
                                stuck_deadline = max(stuck_deadline, time.monotonic() + 35.0)
                                self.stop_event.wait(0.8)
                                continue
                            if self._is_error_276_or_273(state.status_detail, state.log_path):
                                if self._handle_error_276_recovery(username, state, state.status_detail):
                                    need_retry = False
                                    break
                                need_retry = True
                                break
                            if state.pid and self.monitor.is_pid_alive(state.pid):
                                self.monitor.close_pid(state.pid)
                            state.pid = None
                            state.log_path = None
                            self._update_account_badge(username, "disconnected", "ติด Error/ปิด — เปิดใหม่")
                            self.log(f"❌ [{username}] เข้าเกมไม่สำเร็จ (เช่น Error 529 / จอปิด) — จะปิดและเปิดใหม่", "warn")
                            need_retry = True
                            break

                    # Periodically scan ALL live Roblox windows in case Security appeared on any window
                    if now_m - last_global_sec_scan >= 1.2:
                        last_global_sec_scan = now_m
                        active_sec = [
                            p for p in self.monitor.scan_active_security_prompts()
                            if p[0] not in self._dismissed_security_pids
                        ]
                        if active_sec:
                            if not self._wait_for_any_active_security():
                                return False
                            if state and state.needs_security_rejoin:
                                need_retry = True
                                break
                            stuck_deadline = max(stuck_deadline, time.monotonic() + 25.0)
                            continue

                    rem_stuck = stuck_deadline - now_m
                    if rem_stuck <= 0:
                        if (
                            state
                            and state.pid
                            and self.monitor.is_pid_alive(state.pid)
                            and (state.awaiting_verification or self.monitor.is_log_awaiting_security(state.log_path))
                        ):
                            state.awaiting_verification = True
                            state.status = "verify"
                            state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                            self._update_account_badge(username, "verify", state.status_detail)
                            self.log(
                                f"🛡 [{username}] หน้าต่างยืนยัน Security (PID {state.pid}) ยังเปิดอยู่ — เปิดทิ้งไว้ให้ (ไม่ปิดและไม่ล็อกอินซ้ำ)",
                                "warn",
                            )
                            need_retry = False
                            break
                        if state and state.pid and self.monitor.is_pid_alive(state.pid):
                            self.log(
                                f"⏰ [{username}] รอเข้าเกมค้างเกิน {int(wait_limit)} วินาที (PID {state.pid}) — ปิดหน้าต่างที่ค้างและเปิดใหม่ให้อัตโนมัติ",
                                "warn",
                            )
                            self.monitor.close_pid(state.pid)
                            self._sleep_interruptible(random.uniform(2.5, 5.0))
                        else:
                            self._cleanup_unowned_stray_pids(before_all_pids, username)
                            self._sleep_interruptible(random.uniform(2.5, 5.0))
                            self.log(
                                f"⏰ [{username}] รอดึง PID เกิน {int(wait_limit)} วินาที — ปิดตัวค้างและเปิดใหม่ให้อัตโนมัติ",
                                "warn",
                            )
                        if state:
                            state.pid = None
                            state.log_path = None
                            state.status = "disconnected"
                            state.status_detail = f"ค้างเกิน {int(wait_limit)} วิ — เปิดใหม่"
                            self._update_account_badge(username, "disconnected", state.status_detail)
                        need_retry = True
                        break

                    wait_label = "รอดึง PID..." if (not state or state.pid is None) else "รอยืนยันเข้าเกม / ตรวจจับหน้า Security..."
                    self._set_run_banner(
                        f"กำลังรอเข้าเกม ({idx}/{total}): {username}{retry_note}",
                        f"{wait_label} (ปิดเปิดใหม่ถ้าค้างใน {rem_stuck:.0f} วิ)",
                        ACCENT_BLUE_HOVER,
                    )
                    self.stop_event.wait(0.4)

                if self.stop_event.is_set():
                    return False
                if not need_retry:
                    break
                if retry_attempt >= 2:
                    if username in self._login_prompted_once and (state is None or state.status != "online"):
                        self._mark_account_banned_for_session(
                            username,
                            "ขึ้นหน้า Login แล้วแต่ยังเข้าเกมไม่สำเร็จ — ถือว่าบัญชีโดนแบน/ระงับ",
                        )
                    else:
                        self.log(f"❌ [{username}] ลองปิดและเปิดใหม่ครบ 2 ครั้งแล้วยังค้าง — ข้ามไปไอดีถัดไป (Watchdog จะคอยเปิดซ้ำให้อีก)", "error")
                    break
                self.log(f"🔄 [{username}] ปิดตัวค้างแล้วกำลังเปิดใหม่อัตโนมัติ...", "info")
                self._sleep_interruptible(1.5)

            if self.stop_event.is_set():
                return False
            if (
                username in self._login_prompted_once
                and not self._is_account_banned_for_session(username)
                and (state is None or state.status != "online")
            ):
                self._mark_account_banned_for_session(
                    username,
                    "ขึ้นหน้า Login แล้วแต่ยังเข้าเกมไม่สำเร็จ — ถือว่าบัญชีโดนแบน/ระงับ",
                )
                continue

            if before_live:
                kicked = self.monitor.detect_singleton_kicks(before_live)
                if kicked:
                    victims = [self._find_username_for_pid(p) for p in kicked]
                    raise _SingletonConflict(
                        f"เปิด {username} แล้วจอเก่า ({', '.join(victims)}) ถูก Roblox ปิดเอง — Multi-Roblox ไม่ทำงาน"
                    )

            # If this was the Main account in MainJoinOthersFollow mode and alts will Follow next,
            # give Roblox Presence ~3.5s after entering game so Follow finds the server immediately!
            if (
                cfg.action == "MainJoinOthersFollow"
                and idx == 1
                and total > 1
                and not self.stop_event.is_set()
                and state
                and state.status == "online"
            ):
                self._set_run_banner(
                    f"✅ ตัวหลัก {username} เข้าเกมแล้ว!",
                    "รอ Roblox อัปเดตสถานะ 3 วินาที ก่อนให้ไอดีอื่นกด Follow ตาม...",
                    ACCENT_GREEN_HOVER,
                )
                self.stop_event.wait(3.5)

            # Phase B: Wait any remaining delay_between_accounts (with human jitter if safe mode) before launching the next account
            if idx < total and cfg.delay_between_accounts > 0:
                jpct = max(0.05, min(0.40, float(cfg.anti_ban_jitter_pct) / 100.0))
                target_delay = self._jittered_seconds(cfg.delay_between_accounts, jpct, cfg.safe_anti_ban_mode)
                elapsed = time.monotonic() - t_start
                rem_total = target_delay - elapsed
                if rem_total > 0:
                    end_wait = time.monotonic() + rem_total
                    while not self.stop_event.is_set():
                        if state and state.pid:
                            poll_b = self.monitor.poll_verification_state(state)
                            if poll_b == "banned":
                                self._mark_account_banned_for_session(username, state.status_detail)
                                break
                            if poll_b == "verify":
                                if not self._wait_for_human_verification(username, state, max_wait_seconds=wait_limit):
                                    return False
                                break
                        rem = end_wait - time.monotonic()
                        if rem <= 0:
                            break
                        self._set_run_banner(
                            f"เข้าเกมแล้ว ({idx}/{total}): {username}",
                            f"ไอดีถัดไป: {usernames[idx]} ในอีก {rem:.1f} วินาที",
                            ACCENT_GREEN_HOVER,
                        )
                        self.stop_event.wait(min(0.4, rem))
            elif state and state.pid and not state.userid and state.log_path:
                uid = self.monitor.extract_userid_from_log(state.log_path)
                if uid:
                    self._remember_userid(username, uid)
                    self._deduplicate_same_userid(username, state, cfg)

        # Re-sync all live windows by exact UserID after round finishes
        self._sync_all_states_by_userid()

        if cfg.auto_resize_windows and not self.stop_event.is_set():
            count, (aw, ah) = self.monitor.resize_and_tile_windows(
                cfg.window_width, cfg.window_height, per_row=cfg.windows_per_row
            )
            if count > 0:
                self.log(
                    f"📐 จัดเรียงหน้าต่าง Roblox อัตโนมัติแล้ว {count} จอ (แถวละ {cfg.windows_per_row} จอ | {aw}x{ah})",
                    "info",
                )

        if cfg.auto_minimize_windows and not self.stop_event.is_set():
            skip = self._get_security_protected_pids()
            min_cnt = self.monitor.minimize_all_roblox_windows(exclude_pids=skip)
            if min_cnt > 0:
                self.log(f"🗕 พับจอ Roblox ลง Taskbar อัตโนมัติแล้ว {min_cnt} จอ", "info")

        if cfg.stealth_hide_windows and not self.stop_event.is_set():
            skip = self._get_security_protected_pids()
            hid = self.monitor.cloak_all_roblox_windows(exclude_pids=skip)
            if hid > 0:
                self.log(f"🫥 ซ่อนจอ Roblox แบบไม่เห็นแล้ว {hid} จอ (ยังรันอยู่เบื้องหลัง)", "info")

        if cfg.auto_trim_ram and not self.stop_event.is_set():
            trimmed = self.monitor.trim_roblox_memory(set_low_priority=True)
            if trimmed > 0:
                self.log(f"🧹 ล้าง RAM ส่วนเกิน + ปรับ Priority Below Normal แล้ว {trimmed} โปรเซส", "info")

        if cfg.auto_mute_audio and not self.stop_event.is_set():
            muted = self.monitor.set_all_roblox_mute(True)
            if muted > 0:
                self.log(f"🔇 ปิดเสียงทุกหน้าต่าง Roblox (เพลง + เอฟเฟกต์) แล้ว {muted} ช่องเสียง", "info")

        used_gb, total_gb, pct = self.monitor.get_system_ram_gb()
        self.log(f"จบการทำงานรอบที่ {self.round_count} เรียบร้อยแล้ว", "success")
        self.telegram.notify(
            "🏁",
            f"จบรอบที่ {self.round_count} เรียบร้อยแล้ว ({total} ไอดี)",
            f"RAM ปัจจุบัน: {used_gb}/{total_gb} GB ({pct}%)",
        )
        return not self.stop_event.is_set()

    def _run_watchdog(self, cfg: AppConfig) -> None:
        """Outer Watchdog coordinator supporting Batch/Shift Rotation (4) and Human Break/Sleep Schedule (3)."""
        all_valid = [
            u
            for u in self._order_usernames_main_first(cfg.selected_usernames, cfg)
            if not self._is_account_banned_for_session(u)
        ]
        if not all_valid:
            self.log("⛔ ไม่มีไอดีที่ใช้งานได้สำหรับเฝ้าระวัง (ทุกไอดีโดนแบนหรือถูกเอาติ๊กออกแล้ว)", "warn")
            self._set_run_banner(
                "⛔ ข้ามทุกไอดีที่โดนแบนแล้ว",
                "ติ๊กเลือกไอดีใหม่เพื่อลองเข้าเกม หรือเพิ่มไอดีอื่น",
                ACCENT_RED_HOVER,
            )
            return

        use_shift = bool(
            cfg.safe_anti_ban_mode
            and cfg.shift_rotation_enabled
            and len(all_valid) > max(1, int(cfg.shift_max_concurrent))
        )
        batch_size = max(1, int(cfg.shift_max_concurrent))
        if use_shift:
            # Keep main_account_username present in EVERY shift if MainJoinOthersFollow mode is used (Fix #3)
            main_u_low = (cfg.main_account_username or "").strip().lower()
            has_shared_main = (
                cfg.action == "MainJoinOthersFollow"
                and main_u_low
                and any(u.lower() == main_u_low for u in all_valid)
                and batch_size >= 2
            )
            if has_shared_main:
                main_exact = next(u for u in all_valid if u.lower() == main_u_low)
                alts = [u for u in all_valid if u.lower() != main_u_low]
                alt_per_shift = max(1, batch_size - 1)
                shifts = [
                    [main_exact] + alts[i : i + alt_per_shift]
                    for i in range(0, len(alts), alt_per_shift)
                ]
            else:
                shifts = [all_valid[i : i + batch_size] for i in range(0, len(all_valid), batch_size)]
        else:
            shifts = [all_valid]
        shift_idx = 0
        skip_initial_next = False
        work_deadline: Optional[float] = (
            time.monotonic() + self._jittered_seconds(cfg.human_break_work_hours * 3600.0, 0.10, cfg.safe_anti_ban_mode)
            if (cfg.safe_anti_ban_mode and cfg.human_break_enabled)
            else None
        )

        if use_shift:
            inter_note = " | 🥷 สลับปิด–เปิดทีละตัว" if self._use_stealth_interleaved(cfg) else ""
            self.log(
                f"🔁 เปิดโหมดสลับกะอัตโนมัติ: {len(all_valid)} ไอดี → แบ่ง {len(shifts)} กะ (กะละไม่เกิน {batch_size} ไอดี | สลับทุก ~{cfg.shift_duration_hours} ชม.{inter_note})",
                "info",
            )
        if work_deadline is not None:
            brk_note = " | 🥷 ทยอยออกทีละตัว" if self._use_stealth_interleaved(cfg) else ""
            self.log(
                f"😴 เปิดตารางพักเบรกเสมือนคนเล่นจริง: ฟาร์ม ~{cfg.human_break_work_hours} ชม. แล้วปิดเกมพัก ~{cfg.human_break_rest_minutes} นาที{brk_note}",
                "info",
            )

        while not self.stop_event.is_set():
            cur_batch = [u for u in shifts[shift_idx] if not self._is_account_banned_for_session(u)]
            if not cur_batch:
                if len(shifts) > 1:
                    shift_idx = (shift_idx + 1) % len(shifts)
                    skip_initial_next = False
                    if all(all(self._is_account_banned_for_session(u) for u in sh) for sh in shifts):
                        break
                    continue
                break

            shift_label = f" [กะ {shift_idx + 1}/{len(shifts)}]" if len(shifts) > 1 else ""
            shift_deadline: Optional[float] = (
                time.monotonic() + self._jittered_seconds(cfg.shift_duration_hours * 3600.0, 0.10, cfg.safe_anti_ban_mode)
                if len(shifts) > 1
                else None
            )

            outcome = self._run_watchdog_session(
                cfg=cfg,
                usernames=cur_batch,
                shift_deadline=shift_deadline,
                break_deadline=work_deadline,
                shift_label=shift_label,
                skip_initial_launch=skip_initial_next,
            )
            skip_initial_next = False

            if self.stop_event.is_set() or outcome == "stopped":
                break

            if outcome == "human_break":
                rest_sec = self._jittered_seconds(cfg.human_break_rest_minutes * 60.0, 0.15, cfg.safe_anti_ban_mode)
                if self._use_stealth_interleaved(cfg):
                    if not self._stealth_gradual_human_break(cfg, cur_batch, rest_sec):
                        break
                else:
                    self.log(
                        f"😴 ครบเวลาฟาร์มแล้ว — ทยอยปิดจอ Roblox เพื่อพักเบรกเหมือนคนเล่นจริง ({int(rest_sec // 60)} นาที {int(rest_sec % 60)} วิ)",
                        "warn",
                    )
                    self.telegram.notify(
                        "😴",
                        "เริ่มช่วงพักเบรกอัตโนมัติ (Human Break)",
                        f"ปิดเกมพัก ~{int(rest_sec // 60)} นาที เพื่อป้องกันการออนไลน์ 24 ชม. ต่อเนื่อง",
                    )
                    protected_hb = self._get_security_protected_pids()
                    self.monitor.close_all_games(
                        include_tray=True,
                        exclude_pids=protected_hb,
                        stagger_range=(2.5, 6.0),
                        stop_event=self.stop_event,
                    )
                    if not protected_hb:
                        self._close_all_security_popups()
                    for u_rst in cur_batch:
                        st_r = self.tracked_states.get(u_rst)
                        if st_r and not self._is_account_banned_for_session(u_rst):
                            if st_r.pid and st_r.pid in protected_hb:
                                continue
                            st_r.pid = None
                            st_r.log_path = None
                            st_r.awaiting_verification = False
                            st_r.status = "idle"
                            st_r.status_detail = "😴 พักเบรก"
                            self._update_account_badge(u_rst, "idle", "😴 พักเบรก")
                    rest_end = time.monotonic() + rest_sec
                    while not self.stop_event.is_set():
                        rem = rest_end - time.monotonic()
                        if rem <= 0:
                            break
                        mins, secs = divmod(int(rem + 0.999), 60)
                        self._set_run_banner(
                            "😴 กำลังพักเบรกเสมือนคนเล่นจริง (Human Break)",
                            f"กลับมาฟาร์มต่ออัตโนมัติในอีก {mins:02d}:{secs:02d} (กด Esc เพื่อหยุด)",
                            ACCENT_AMBER,
                        )
                        self.stop_event.wait(min(1.0, rem))
                    if self.stop_event.is_set():
                        break
                self.log("☀️ หมดเวลาพักเบรกแล้ว — กลับมาเริ่มฟาร์มต่ออัตโนมัติทีละตัว!", "success")
                work_deadline = time.monotonic() + self._jittered_seconds(
                    cfg.human_break_work_hours * 3600.0, 0.10, cfg.safe_anti_ban_mode
                )
                if len(shifts) > 1:
                    shift_idx = (shift_idx + 1) % len(shifts)
                continue

            if outcome == "rotate_shift":
                next_idx = (shift_idx + 1) % len(shifts)
                next_batch = [u for u in shifts[next_idx] if not self._is_account_banned_for_session(u)]
                if self._use_stealth_interleaved(cfg):
                    if not self._stealth_interleaved_shift_rotation(
                        cfg, cur_batch, next_batch, next_idx + 1, len(shifts)
                    ):
                        break
                    skip_initial_next = True
                else:
                    self.log(
                        f"🔁 ครบเวลากะ {shift_idx + 1}/{len(shifts)} — ปิดจอกะเก่าและสลับไปยังกะ {next_idx + 1}/{len(shifts)} อัตโนมัติ",
                        "info",
                    )
                    self.telegram.notify(
                        "🔁",
                        f"สลับกะอัตโนมัติ → กะ {next_idx + 1}/{len(shifts)}",
                        f"ปิดจอกะเดิมและเตรียมเปิด {len(next_batch)} ไอดีของกะใหม่",
                    )
                    protected_sh = self._get_security_protected_pids()
                    self.monitor.close_all_games(
                        include_tray=True,
                        exclude_pids=protected_sh,
                        stagger_range=(2.5, 6.0),
                        stop_event=self.stop_event,
                    )
                    if not protected_sh:
                        self._close_all_security_popups()
                    for u_rst in cur_batch:
                        st_r = self.tracked_states.get(u_rst)
                        if st_r and not self._is_account_banned_for_session(u_rst):
                            if st_r.pid and st_r.pid in protected_sh:
                                continue
                            st_r.pid = None
                            st_r.log_path = None
                            st_r.awaiting_verification = False
                            st_r.status = "idle"
                            st_r.status_detail = "🔁 รอกะถัดไป"
                            self._update_account_badge(u_rst, "idle", "🔁 รอกะถัดไป")
                    gap_s = random.uniform(15.0, 28.0)
                    self._set_run_banner(
                        f"🔁 กำลังสลับไปยังกะ {next_idx + 1}/{len(shifts)}",
                        f"พักก่อนเปิดกะใหม่ {gap_s:.0f} วินาที...",
                        ACCENT_BLUE_HOVER,
                    )
                    if self.stop_event.wait(gap_s):
                        break
                shift_idx = next_idx
                continue

    def _use_stealth_interleaved(self, cfg: AppConfig) -> bool:
        """True when Stealth / staggered one-by-one interleaved rotation & log-off should be used."""
        return bool(
            cfg.safe_anti_ban_mode
            and (cfg.staggered_interleaved_rotation or cfg.anti_ban_preset == "stealth")
        )

    def _close_single_account_gracefully(
        self, username: str, status_label: str, protected_pids: Set[int]
    ) -> bool:
        """Close ONLY one specific account's Roblox window(s), never touching Human Verification PIDs."""
        st = self.tracked_states.get(username)
        closed_any = False
        if st and st.pid and self.monitor.is_pid_alive(st.pid):
            if st.pid in protected_pids or st.awaiting_verification or (
                st.log_path and self.monitor.is_log_awaiting_security(st.log_path)
            ):
                self.log(
                    f"🛡 [{username}] คงหน้าต่างยืนยัน Security (PID {st.pid}) เปิดค้างไว้ระหว่างสลับกะ/พักเบรก",
                    "warn",
                )
                return False
            self.monitor.close_pid(st.pid)
            closed_any = True

        known_uid = (st.userid if st else None) or self.config.username_userids.get(username)
        if known_uid:
            for proc in self.monitor.find_pids_by_userid(known_uid):
                if proc.pid in protected_pids or self.monitor.is_log_awaiting_security(proc.log_path):
                    continue
                if self.monitor.close_pid(proc.pid):
                    closed_any = True

        if st and not self._is_account_banned_for_session(username):
            st.pid = None
            st.log_path = None
            st.awaiting_verification = False
            st.verification_notified = False
            st.status = "idle"
            st.status_detail = status_label
            self._update_account_badge(username, "idle", status_label)
        return closed_any

    def _stealth_gradual_human_break(
        self, cfg: AppConfig, cur_batch: List[str], rest_sec: float
    ) -> bool:
        """
        Stealth mode Human Break: gradually log off accounts one-by-one in random order
        with randomized human-like gaps instead of closing everything simultaneously.
        """
        targets = [u for u in cur_batch if not self._is_account_banned_for_session(u)]
        random.shuffle(targets)
        total_t = len(targets)
        break_start = time.monotonic()

        self.log(
            f"🥷 ครบเวลาฟาร์มแล้ว (โหมดเข้มงวดสุด) — ทยอย Log Off ทีละตัวแบบสุ่ม ({total_t} ไอดี) เพื่อพักเบรก ~{int(rest_sec // 60)} นาที",
            "warn",
        )
        self.telegram.notify(
            "😴",
            "เริ่มทยอยพักเบรกทีละตัว (Stealth Human Break)",
            f"ทยอยออกจากเกมทีละตัว ({total_t} ไอดี) แล้วพัก ~{int(rest_sec // 60)} นาที",
        )

        # Keep total wind-down smooth and proportional (e.g. 10–28s/account, capped at ~25% of rest_sec)
        max_gap = min(28.0, max(10.0, (rest_sec * 0.25) / max(1, total_t)))
        min_gap = max(6.0, max_gap * 0.45)

        for idx, uname in enumerate(targets, start=1):
            if self.stop_event.is_set():
                return False
            protected_hb = self._get_security_protected_pids()
            closed = self._close_single_account_gracefully(uname, "😴 พักเบรก", protected_hb)
            if closed:
                self.log(f"😴 [พักเบรกทีละตัว {idx}/{total_t}] ปิดเกม {uname} แล้ว", "info")
            if idx < total_t:
                gap_s = random.uniform(min_gap, max_gap)
                end_g = time.monotonic() + gap_s
                while not self.stop_event.is_set():
                    rem_g = end_g - time.monotonic()
                    if rem_g <= 0:
                        break
                    self._set_run_banner(
                        f"🥷 ทยอยพักเบรกทีละตัว ({idx}/{total_t})",
                        f"ปิด {uname} แล้ว — ทยอยปิดตัวถัดไปในอีก {rem_g:.0f} วิ (กด Esc เพื่อหยุด)",
                        ACCENT_AMBER,
                    )
                    self.stop_event.wait(min(0.5, rem_g))

        if self.stop_event.is_set():
            return False

        # Clean up any leftover non-protected stray/tray Roblox processes quietly
        protected_hb = self._get_security_protected_pids()
        self.monitor.close_all_games(
            include_tray=True,
            exclude_pids=protected_hb,
            stagger_range=(2.0, 4.5),
            stop_event=self.stop_event,
        )
        if not protected_hb:
            self._close_all_security_popups()

        elapsed_wd = time.monotonic() - break_start
        rem_rest = max(min(rest_sec, 60.0), rest_sec - elapsed_wd)
        rest_end = time.monotonic() + rem_rest
        while not self.stop_event.is_set():
            rem = rest_end - time.monotonic()
            if rem <= 0:
                break
            mins, secs = divmod(int(rem + 0.999), 60)
            self._set_run_banner(
                "😴 กำลังพักเบรกเสมือนคนเล่นจริง (Stealth Break)",
                f"ทยอยกลับมาฟาร์มทีละตัวในอีก {mins:02d}:{secs:02d} (กด Esc เพื่อหยุด)",
                ACCENT_AMBER,
            )
            self.stop_event.wait(min(1.0, rem))
        return not self.stop_event.is_set()

    def _stealth_interleaved_shift_rotation(
        self,
        cfg: AppConfig,
        cur_batch: List[str],
        next_batch: List[str],
        next_shift_num: int,
        total_shifts: int,
    ) -> bool:
        """
        Stealth mode Shift Rotation: interleave closing 1 old-shift account and launching 1
        new-shift account one-by-one with randomized human pauses (never bulk-closing or
        bulk-launching all accounts at once, and never exceeding shift_max_concurrent).
        """
        cur_set = {u.lower() for u in cur_batch}
        next_set = {u.lower() for u in next_batch}

        to_close = [
            u for u in cur_batch
            if u.lower() not in next_set and not self._is_account_banned_for_session(u)
        ]
        to_open_raw = [
            u for u in next_batch
            if u.lower() not in cur_set and not self._is_account_banned_for_session(u)
        ]
        random.shuffle(to_close)
        to_open = self._order_usernames_main_first(to_open_raw, cfg)

        total_close = len(to_close)
        total_open = len(to_open)
        done_close = 0
        done_open = 0
        jpct = max(0.05, min(0.40, float(cfg.anti_ban_jitter_pct) / 100.0))
        open_gap_base = max(25.0, float(cfg.delay_between_accounts))
        eff_main = self._get_effective_main_account(next_batch, cfg)

        self.log(
            f"🥷 ครบเวลากะ (โหมดเข้มงวดสุด) — สลับกะไปยังกะ {next_shift_num}/{total_shifts} แบบปิด–เปิดสลับทีละตัว (ปิด {total_close} | เปิด {total_open})",
            "info",
        )
        self.telegram.notify(
            "🥷",
            f"สลับกะแบบเข้มงวดทีละตัว → กะ {next_shift_num}/{total_shifts}",
            f"สลับปิดกะเก่า {total_close} ตัว และเปิดกะใหม่ {total_open} ตัวทีละไอดีแบบสุ่มเวลา",
        )

        while (to_close or to_open) and not self.stop_event.is_set():
            # Step 1: Close 1 old-shift account first (keeps concurrent count <= shift_max_concurrent)
            if to_close:
                u_old = to_close.pop(0)
                done_close += 1
                protected_sh = self._get_security_protected_pids()
                self._close_single_account_gracefully(u_old, "🔁 รอกะถัดไป", protected_sh)
                self.log(
                    f"🥷 [สลับกะทีละตัว] ปิดกะเก่า {done_close}/{total_close}: {u_old} (เหลือปิด {len(to_close)} | เหลือเปิด {len(to_open)})",
                    "info",
                )
                if to_open or to_close:
                    pause_s = random.uniform(8.0, 20.0)
                    if not self._sleep_interruptible(
                        pause_s,
                        title=f"🥷 สลับกะทีละตัว → กะ {next_shift_num}/{total_shifts}",
                        countdown_prefix=f"ปิด {u_old} แล้ว — พักก่อนทำรายการถัดไป",
                    ):
                        return False

            if self.stop_event.is_set():
                break

            # Step 2: Open 1 new-shift account
            if to_open:
                u_new = to_open.pop(0)
                done_open += 1
                if not self._wait_for_any_active_security():
                    return False
                self.log(
                    f"🥷 [สลับกะทีละตัว] เปิดกะใหม่ {done_open}/{total_open}: {u_new} (เหลือปิด {len(to_close)} | เหลือเปิด {len(to_open)})",
                    "info",
                )
                single_cfg = AppConfig(
                    **{
                        **cfg.__dict__,
                        "selected_usernames": [u_new],
                        "close_old_scope": "per_account",
                        "main_account_username": (
                            eff_main if cfg.action == "MainJoinOthersFollow" else cfg.main_account_username
                        ),
                    }
                )
                if not self._execute_one_round(single_cfg):
                    return False

                if to_close or to_open:
                    next_wait = self._jittered_seconds(open_gap_base, jpct, True)
                    if not self._sleep_interruptible(
                        next_wait,
                        title=f"🥷 สลับกะทีละตัว → กะ {next_shift_num}/{total_shifts}",
                        countdown_prefix=f"เปิด {u_new} แล้ว — หน่วงก่อนสลับตัวถัดไป",
                    ):
                        return False

        return not self.stop_event.is_set()

    def _run_watchdog_session(
        self,
        cfg: AppConfig,
        usernames: List[str],
        shift_deadline: Optional[float] = None,
        break_deadline: Optional[float] = None,
        shift_label: str = "",
        skip_initial_launch: bool = False,
    ) -> str:
        usernames = [
            u
            for u in self._order_usernames_main_first(usernames, cfg)
            if not self._is_account_banned_for_session(u)
        ]
        if not usernames:
            return "stopped"
        self.log(
            f"🛡 เริ่มโหมดเฝ้าระวังหลุดอัตโนมัติ{shift_label} ({len(usernames)} ไอดี | เช็คทุก {int(cfg.watchdog_check_interval)} วิ | เช็คหลุด {int(cfg.watchdog_teleport_grace)} วิ)",
            "info",
        )
        self.telegram.notify(
            "🛡",
            f"เริ่มโหมดเฝ้าระวังหลุดอัตโนมัติ{shift_label} ({len(usernames)} ไอดี)",
            f"เช็คทุก {int(cfg.watchdog_check_interval)} วิ | รายชื่อ: {', '.join(usernames)}",
        )

        # Phase 1: Initial launch or smart UserID-based attach to existing Roblox windows
        if not skip_initial_launch and cfg.watchdog_launch_initial and not (
            cfg.close_old_before_rejoin and cfg.close_old_scope == "all_before_round"
        ):
            # First attach any accounts that are ALREADY online with matching UserID so we never open duplicates
            live_games = self.monitor.list_game_processes_with_userids(refresh_metadata=True)
            already_online: List[str] = []
            need_launch: List[str] = []
            used_pids = set()

            for u in usernames:
                st = self.tracked_states.setdefault(u, AccountMonitorState(username=u))
                known_uid = st.userid or self.config.username_userids.get(u)
                matched_proc = None
                if st.pid and self.monitor.is_pid_alive(st.pid):
                    matched_proc = next((p for p in live_games if p.pid == st.pid), None)
                if matched_proc is None and known_uid:
                    matched_proc = next(
                        (p for p in live_games if p.userid == known_uid and p.pid not in used_pids),
                        None,
                    )
                if matched_proc:
                    is_already_disc, disc_snip = self.monitor.is_log_disconnected(matched_proc.log_path)
                    is_sec = self.monitor.is_log_awaiting_security(matched_proc.log_path)
                    if not is_already_disc and not is_sec and not self.monitor.has_active_game_udp(matched_proc.pid):
                        started = self.monitor._get_process_start_time(matched_proc.pid)
                        if started is None or (time.time() - started) >= 25.0:
                            is_already_disc = True
                            disc_snip = "ไม่พบการเชื่อมต่อ UDP (เช่น Error 267/273/277/278)"
                    if is_already_disc:
                        st.pid = matched_proc.pid
                        st.log_path = matched_proc.log_path
                        if matched_proc.userid:
                            self._remember_userid(u, matched_proc.userid)
                        st.status = "disconnected"
                        st.status_detail = f"หลุดจากเกม (PID {matched_proc.pid})"
                        self._update_account_badge(u, "disconnected", st.status_detail)
                        self.log(f"[{u}] พบหน้าต่างเดิมหลุดค้างอยู่ (PID {matched_proc.pid}: {disc_snip}) — จะปิดและ Rejoin ใหม่", "warn")
                        need_launch.append(u)
                    else:
                        used_pids.add(matched_proc.pid)
                        st.pid = matched_proc.pid
                        st.log_path = matched_proc.log_path
                        if matched_proc.userid:
                            self._remember_userid(u, matched_proc.userid)
                        st.log_offset = (
                            matched_proc.log_path.stat().st_size
                            if (matched_proc.log_path and matched_proc.log_path.is_file())
                            else 0
                        )
                        st.launched_at = time.monotonic() - 30.0
                        st.pending_disconnect_at = None
                        st.hung_since = None
                        if self.monitor.is_log_awaiting_security(matched_proc.log_path):
                            st.awaiting_verification = True
                            st.status = "verify"
                            st.status_detail = "รอกดยืนยัน Security"
                            self._update_account_badge(u, "verify", st.status_detail)
                        else:
                            st.awaiting_verification = False
                            st.status = "online"
                            st.status_detail = f"ออนไลน์ (PID {matched_proc.pid})"
                            self._update_account_badge(u, "online", st.status_detail)
                        already_online.append(u)
                        self.log(f"[{u}] พบหน้าต่างออนไลน์อยู่แล้ว (PID {matched_proc.pid}) — ผูกเฝ้าระวังทันทีโดยไม่เปิดซ้ำ", "info")
                else:
                    need_launch.append(u)

            if need_launch:
                eff_main = self._get_effective_main_account(usernames, cfg)
                sub_cfg = AppConfig(
                    **{
                        **cfg.__dict__,
                        "selected_usernames": need_launch,
                        "main_account_username": eff_main if cfg.action == "MainJoinOthersFollow" else cfg.main_account_username,
                    }
                )
                if not self._execute_one_round(sub_cfg):
                    self._set_run_banner("สถานะ: หยุดเฝ้าระวังแล้ว", "ยกเลิกก่อนเริ่มเฝ้าระวัง", ACCENT_AMBER)
                    return "stopped"
        elif not skip_initial_launch and cfg.watchdog_launch_initial:
            eff_main = self._get_effective_main_account(usernames, cfg)
            shift_cfg = AppConfig(
                **{
                    **cfg.__dict__,
                    "selected_usernames": list(usernames),
                    "main_account_username": eff_main if cfg.action == "MainJoinOthersFollow" else cfg.main_account_username,
                }
            )
            if not self._execute_one_round(shift_cfg):
                self._set_run_banner("สถานะ: หยุดเฝ้าระวังแล้ว", "ยกเลิกก่อนเริ่มเฝ้าระวัง", ACCENT_AMBER)
                return "stopped"
        else:
            # Attach already-open Roblox game PIDs (matching exact UserID first, then remaining free windows)
            live_games = self.monitor.list_game_processes_with_userids(refresh_metadata=True)
            used_pids = {
                st.pid
                for u, st in self.tracked_states.items()
                if u in usernames and st.pid and self.monitor.is_pid_alive(st.pid)
            }

            # Pass 1: Match by exact UserID
            for u in usernames:
                if self._is_account_banned_for_session(u):
                    continue
                st = self.tracked_states.setdefault(u, AccountMonitorState(username=u))
                if st.pid and self.monitor.is_pid_alive(st.pid):
                    self._update_account_badge(u, "online", f"ออนไลน์ (PID {st.pid})")
                    continue
                known_uid = st.userid or self.config.username_userids.get(u)
                if known_uid:
                    for proc in live_games:
                        if proc.userid == known_uid and proc.pid not in used_pids:
                            used_pids.add(proc.pid)
                            st.pid = proc.pid
                            st.log_path = proc.log_path
                            st.userid = known_uid
                            st.log_offset = proc.log_path.stat().st_size if (proc.log_path and proc.log_path.is_file()) else 0
                            st.launched_at = time.monotonic() - 30.0
                            st.status = "online"
                            st.status_detail = f"ออนไลน์ (PID {proc.pid})"
                            self._update_account_badge(u, "online", st.status_detail)
                            self.log(f"[{u}] ผูกเข้ากับหน้าต่างที่เปิดอยู่แล้วตรง UserID {known_uid} (PID {proc.pid})", "info")
                            break

            # Pass 2: Launch any selected accounts that do NOT have a matching live window
            for u in usernames:
                if self._is_account_banned_for_session(u):
                    continue
                st = self.tracked_states.setdefault(u, AccountMonitorState(username=u))
                if st.pid and self.monitor.is_pid_alive(st.pid):
                    continue
                if self.stop_event.is_set():
                    return "stopped"
                self.log(f"[{u}] ยังไม่ได้เปิดเกม -> กำลังเปิดให้...", "warn")
                try:
                    self._launch_and_track_account(u, cfg, capture_timeout=15.0, close_own_old=False)
                except _SingleInstanceCrashError as exc:
                    self.log(f"⛔ [{u}] {exc}", "error")
                    if self._auto_reset_multi_roblox_blocking(str(exc)):
                        break
                except _RAMBannedError as exc:
                    self._mark_account_banned_for_session(u, exc.raw_message)
                except _RAMAuthExpiredError as exc:
                    choice = self._handle_ram_auth_expired(
                        u, st, wait_for_user=True, raw_message=exc.raw_message
                    )
                    if choice == "rejoin":
                        st.auth_expired = False
                        try:
                            self._launch_and_track_account(u, cfg, capture_timeout=15.0, close_own_old=False)
                        except RAMError as retry_exc:
                            self._mark_account_banned_for_session(
                                u,
                                f"หลัง Login แล้วยังเปิดเกมไม่สำเร็จ ({retry_exc}) — ถือว่าโดนแบน/ระงับ",
                            )
                except RAMError as exc:
                    self.log(f"[{u}] เปิดเกมไม่สำเร็จ: {exc}", "error")

        # Phase 2: Continuous Watchdog Monitoring Loop
        total_rejoins = 0
        singleton_conflict_detected = False
        while not self.stop_event.is_set():
            if self._manual_rejoin_event.is_set():
                total_rejoins += self._process_manual_rejoin_queue(cfg)
                if self.stop_event.is_set():
                    break
            # Always reconcile live windows to their true UserID owner before checking disconnects
            self._sync_all_states_by_userid()
            online_count = 0
            verify_count = 0
            just_reset_multi = False
            for username in usernames:
                if self.stop_event.is_set():
                    break
                if self._manual_rejoin_event.is_set():
                    total_rejoins += self._process_manual_rejoin_queue(cfg)
                    if self.stop_event.is_set():
                        break
                st = self.tracked_states.setdefault(username, AccountMonitorState(username=username))
                if self._is_account_banned_for_session(username) or st.banned_in_session:
                    if not self._is_account_banned_for_session(username):
                        self._mark_account_banned_for_session(username, st.status_detail)
                    else:
                        st.status = "banned"
                        st.status_detail = "⛔ โดนแบน (ข้ามจนเปิดใหม่)"
                        self._update_account_badge(username, "banned", st.status_detail)
                    continue
                if st.auth_expired:
                    st.status = "disconnected"
                    st.status_detail = "หลุดล็อกอิน — Login ใหม่ใน RAM"
                    self._update_account_badge(username, "disconnected", st.status_detail)
                    continue

                # Before judging missing/dead PID as disconnected, try to adopt an existing matching PID
                if (st.pid is None or not self.monitor.is_pid_alive(st.pid)) and (
                    time.monotonic() - st.launched_at >= 12.0
                ):
                    if self._try_adopt_existing_pid(username, st):
                        online_count += 1
                        continue

                disconnected, reason = self.monitor.inspect_account(
                    st,
                    startup_grace=min(45.0, float(cfg.pid_wait_timeout)),
                    teleport_grace=cfg.watchdog_teleport_grace,
                    detect_hung=cfg.watchdog_detect_hung,
                    hung_grace=20.0,
                    pid_wait_timeout=cfg.pid_wait_timeout,
                    check_interval=cfg.watchdog_check_interval,
                )
                if st.banned_in_session:
                    self._mark_account_banned_for_session(username, reason)
                    continue
                if st.userid:
                    owner = self._find_owner_username_for_userid(st.userid)
                    if owner and owner != username:
                        # Window actually belongs to another account — return it safely without closing!
                        owner_st = self.tracked_states.setdefault(
                            owner, AccountMonitorState(username=owner, userid=st.userid)
                        )
                        if not owner_st.pid or not self.monitor.is_pid_alive(owner_st.pid):
                            owner_st.pid = st.pid
                            owner_st.log_path = st.log_path
                        st.pid = None
                        st.log_path = None
                        st.userid = self.config.username_userids.get(username)
                        disconnected = True
                        reason = f"PID ซ้อนเป็นของไอดี {owner} — คืนให้เจ้าของจริงแล้วเตรียม Rejoin ใหม่"
                    else:
                        # Avoid O(N^2) per-account rescan: _sync_all_states_by_userid() already deduplicated all live PIDs
                        # at the top of this watchdog tick; only deduplicate here if a brand-new UserID was just learned.
                        if self._remember_userid(username, st.userid):
                            self._deduplicate_same_userid(username, st, cfg)
                self._update_account_badge(username, st.status, st.status_detail)

                # If kicked with Error 276 / 273 (same account launched on another device):
                # 1) Close that Error 276 PID immediately,
                # 2) Recheck ALL accounts against all live PIDs so every ID <-> PID mapping is right,
                # 3) Skip relaunch if already online on another PID; otherwise continue to Rejoin cleanly.
                if disconnected and self._is_error_276_or_273(reason, st.log_path):
                    if self._handle_error_276_recovery(username, st, reason):
                        online_count += 1
                        continue
                    reason = "ติด Error 276/273 — ปิด PID เก่าและ Recheck ทุกไอดีแล้ว เตรียม Rejoin ใหม่"

                if st.awaiting_verification and not disconnected and st.pid and self.monitor.is_pid_alive(st.pid):
                    verify_count += 1
                    if not st.verification_notified:
                        st.verification_notified = True
                        self.root.after(0, lambda p=st.pid, u=username: self._show_security_popup(p, u))
                        self.log(
                            f"🔔 [{username}] พบหน้าต่างยืนยัน Security (PID {st.pid}) — เปิดค้างไว้รอให้กดยืนยัน และยังเฝ้าระวังไอดีอื่นต่อให้อัตโนมัติ",
                            "warn",
                        )
                    continue

                if disconnected:
                    st.awaiting_verification = False
                    st.verification_notified = False

                if not disconnected:
                    if st.status == "online":
                        online_count += 1
                    continue

                # Stop auto-rejoining in a loop if Roblox closed due to Multi-Roblox singleton conflict!
                if st.closed_by_singleton_conflict:
                    self.log(f"⛔ [{username}] {reason}", "error")
                    if self._auto_reset_multi_roblox_blocking(reason):
                        just_reset_multi = True
                        break
                    singleton_conflict_detected = True
                    self.telegram.notify("⛔", "หยุดชั่วคราว: Multi-Roblox ชนกัน", reason, username=username, category="error")
                    self._set_run_banner(
                        "⛔ หยุดชั่วคราว: Multi-Roblox ชนกัน",
                        "ปิด 'Auto Close Last Process' ใน RAM -> กด 'ปิด Roblox ทั้งหมด' -> รีสตาร์ท RAM แล้วลองใหม่",
                        ACCENT_RED_HOVER,
                    )
                    self.stop_event.set()
                    break

                # Night Mode: never auto-rejoin accounts awaiting Human Verification,
                # and reduce rejoin frequency automatically while sleeping.
                night_active = self._is_night_mode_active(username=username)
                if night_active and (st.status == "verify" or st.awaiting_verification):
                    if username not in self._night_paused_verify_users:
                        self._night_paused_verify_users.add(username)
                        self.root.after(
                            0,
                            lambda u=username: self.log(
                                f"🌙 [Night Mode] พักไอดี [{u}] ที่ติด Verification จนกว่าจะกดยืนยันเอง",
                                "warn",
                            ),
                        )
                    st.status = "verify"
                    st.status_detail = "🌙 พักรอ Verify (ตอนนอน)"
                    self._update_account_badge(username, "verify", st.status_detail)
                    continue
                if username in self._night_paused_verify_users and st.status == "online":
                    self._night_paused_verify_users.discard(username)

                # Cooldown guard (avoid rapid spam if internet/Roblox is down; configurable in safe mode)
                per_acc_cd = float(cfg.anti_ban_rejoin_cooldown_sec) if cfg.safe_anti_ban_mode else 15.0
                if night_active:
                    per_acc_cd = max(120.0, per_acc_cd * 2.5)
                now_rj = time.monotonic()
                if now_rj - st.last_rejoin_at < per_acc_cd:
                    continue

                # Circuit breaker: if one account rejoins >= burst_max times within 15 min, pause it burst_pause_min
                # to prevent Roblox HTTP 429/529 rate-limit flags and chain-ban enforcement
                if cfg.safe_anti_ban_mode or night_active:
                    if st.burst_cooldown_until > now_rj:
                        rem_min = max(1, int((st.burst_cooldown_until - now_rj) / 60.0 + 0.9))
                        st.status = "disconnected"
                        st.status_detail = f"🛡 พักกันแบน (~{rem_min} นาที)"
                        self._update_account_badge(username, "disconnected", st.status_detail)
                        continue
                    burst_limit = max(2, int(cfg.anti_ban_burst_max))
                    burst_pause_m = max(2, int(cfg.anti_ban_burst_pause_min))
                    if night_active:
                        burst_limit = max(2, burst_limit - 1)
                        burst_pause_m = max(burst_pause_m, 15)
                    st.rejoin_timestamps = [t for t in st.rejoin_timestamps if now_rj - t <= 900.0]
                    if len(st.rejoin_timestamps) >= burst_limit:
                        st.burst_cooldown_until = now_rj + (burst_pause_m * 60.0)
                        self.log(
                            f"🛡 [{username}] Rejoin ซ้ำ {len(st.rejoin_timestamps)} ครั้งใน 15 นาที — พักคูลดาวน์ {burst_pause_m} นาทีอัตโนมัติ (กัน Roblox Flag / โดนแบน)",
                            "warn",
                        )
                        st.status_detail = f"🛡 พักกันแบน ({burst_pause_m} นาที)"
                        self._update_account_badge(username, "disconnected", st.status_detail)
                        continue
                    if "529" in reason or "429" in reason:
                        self._recent_529_events = [t for t in self._recent_529_events if now_rj - t <= 600.0]
                        self._recent_529_events.append(now_rj)
                        if cfg.panic_brake_enabled and len(self._recent_529_events) >= max(2, int(cfg.panic_error529_threshold)):
                            storm_pause = self._jittered_seconds(600.0, 0.20, True)
                            self.log(
                                f"🚨 PANIC BRAKE (529/429 Storm): พบ Error 529/429 รวม {len(self._recent_529_events)} ครั้งใน 10 นาที — พัก Rejoin ทั้งระบบ {int(storm_pause // 60)} นาที",
                                "error",
                            )
                            self.telegram.notify(
                                "🚨",
                                "PANIC BRAKE: พัก Rejoin ทั้งระบบชั่วคราว",
                                f"พบ Error 529/429 รวม {len(self._recent_529_events)} ครั้งใน 10 นาที — พัก ~{int(storm_pause // 60)} นาที",
                                category="error",
                            )
                            self._recent_529_events.clear()
                            if self.stop_event.wait(storm_pause):
                                break
                            continue
                        backoff_s = random.uniform(30.0, 45.0)
                        self.log(
                            f"⏳ [{username}] พบ Error 529/429 — หน่วงรออีก {backoff_s:.0f} วิ ก่อน Rejoin (กันบล็อก IP)",
                            "warn",
                        )
                        if self.stop_event.wait(backoff_s):
                            break

                # Sequential single-account rejoin guard: never fire multiple rejoins at once
                if cfg.safe_anti_ban_mode and self._last_global_rejoin_at > 0:
                    jpct_rj = max(0.05, min(0.40, float(cfg.anti_ban_jitter_pct) / 100.0))
                    global_gap = self._jittered_seconds(max(12.0, cfg.delay_between_accounts), jpct_rj, True)
                    since_last = time.monotonic() - self._last_global_rejoin_at
                    if since_last < global_gap:
                        wait_rem = global_gap - since_last
                        self.log(
                            f"🛡 [{username}] หลุด — หน่วงคิว Rejoin ทีละ 1 ไอดีอีก {wait_rem:.1f} วิ (กันตรวจจับเป็นบอท)",
                            "info",
                        )
                        if self.stop_event.wait(wait_rem):
                            break

                self.log(f"⚠ [{username}] ตรวจพบอาการหลุด: {reason}", "error")
                self.telegram.notify(
                    "⚠️",
                    "ตรวจพบอาการหลุด — กำลังปิดจอเก่าและ Rejoin อัตโนมัติ",
                    reason,
                    username=username,
                    category="error",
                )
                self._set_run_banner(
                    f"⚠ ตรวจพบ {username} หลุด!",
                    "กำลังปิดหน้าต่างเก่าแล้ว Rejoin อัตโนมัติ...",
                    ACCENT_RED_HOVER,
                )

                try:
                    if not self._wait_for_any_active_security():
                        break
                    self._close_old_for_account(username, cfg, force_pid=cfg.close_old_before_rejoin)
                    st.rejoin_timestamps.append(time.monotonic())
                    before_rj_pids = self.monitor.get_all_roblox_pids()
                    self._launch_and_track_account(
                        username=username,
                        cfg=cfg,
                        capture_timeout=14.0,
                        close_own_old=False,
                    )
                    # Wait up to pid_wait_timeout until the rejoined account enters the game, completes Security, or closes if stuck
                    rj_wait = max(10.0, float(cfg.pid_wait_timeout))
                    rj_deadline = time.monotonic() + rj_wait
                    rejoin_succeeded = False
                    while not self.stop_event.is_set() and time.monotonic() < rj_deadline:
                        if st.pid is None:
                            self._try_bind_late_pid(username, st, before_rj_pids, cfg)
                        if st.pid:
                            if not st.userid and st.log_path:
                                uid = self.monitor.extract_userid_from_log(st.log_path)
                                if uid:
                                    owner = self._find_owner_username_for_userid(uid)
                                    if owner and owner != username:
                                        owner_st = self.tracked_states.setdefault(
                                            owner, AccountMonitorState(username=owner, userid=uid)
                                        )
                                        if not owner_st.pid or not self.monitor.is_pid_alive(owner_st.pid):
                                            owner_st.pid = st.pid
                                            owner_st.log_path = st.log_path
                                        st.pid = None
                                        st.log_path = None
                                        self.log(f"⚠ [{username}] คืน PID ที่เปิดช้าให้ '{owner}' (UserID {uid}) — ไม่แย่ง/ไม่ปิดจออื่น", "warn")
                                        continue
                                    self._remember_userid(username, uid)
                                    self.monitor.cache_pid_userid(st.pid, uid)
                            poll = self.monitor.poll_verification_state(st)
                            if poll == "banned":
                                self._mark_account_banned_for_session(username, st.status_detail)
                                rejoin_succeeded = False
                                break
                            if poll == "verify":
                                if not self._wait_for_human_verification(username, st, max_wait_seconds=rj_wait):
                                    break
                                if st.awaiting_verification and st.pid and self.monitor.is_pid_alive(st.pid):
                                    # User clicked 'ทำต่อเลย' — leave Human Verification open without closing or relogging
                                    rejoin_succeeded = False
                                    break
                                if st.needs_security_rejoin:
                                    self._sync_all_states_by_userid()
                                    if st.pid and self.monitor.is_pid_alive(st.pid) and (
                                        self.monitor.is_log_connected(st.log_path) or self.monitor.has_active_game_udp(st.pid)
                                    ):
                                        st.needs_security_rejoin = False
                                        self._update_account_badge(username, "online", f"ออนไลน์ (PID {st.pid})")
                                        rejoin_succeeded = True
                                        break
                                    self._close_old_for_account(username, cfg, force_pid=True)
                                    self._sleep_interruptible(random.uniform(3.0, 5.5))
                                    before_rj_pids = self.monitor.get_all_roblox_pids()
                                    self._launch_and_track_account(username, cfg, capture_timeout=14.0, close_own_old=False)
                                rj_deadline = time.monotonic() + 25.0
                                continue
                            if poll == "online":
                                self._clear_account_banned(username)
                                self._update_account_badge(username, "online", f"ออนไลน์ (PID {st.pid})")
                                rejoin_succeeded = True
                                break
                            if poll in ("failed", "dead"):
                                if (
                                    poll == "failed"
                                    and st.pid
                                    and self.monitor.is_pid_alive(st.pid)
                                    and (st.awaiting_verification or self.monitor.is_log_awaiting_security(st.log_path))
                                ):
                                    st.awaiting_verification = True
                                    st.status = "verify"
                                    st.status_detail = "รอตรวจสอบ Security (เปิดค้างไว้)"
                                    self._update_account_badge(username, "verify", st.status_detail)
                                    rejoin_succeeded = False
                                    break
                                if poll == "dead" and (
                                    self.monitor.did_log_handoff_to_installer(st.log_path)
                                    or self.monitor.is_roblox_installer_running()
                                ):
                                    st.pid = None
                                    st.log_path = None
                                    st.status = "joining"
                                    st.status_detail = "รอ Roblox สลับเวอร์ชัน/เปิดจอใหม่..."
                                    self._update_account_badge(username, "joining", st.status_detail)
                                    self.log(
                                        f"🔄 [{username}] Roblox กำลังสลับเวอร์ชัน/Channel ผ่าน RobloxPlayerInstaller — รอจับ PID ใหม่โดยไม่กด Join ซ้ำ (กัน Error 276)...",
                                        "info",
                                    )
                                    rj_deadline = max(rj_deadline, time.monotonic() + 35.0)
                                    self.stop_event.wait(0.8)
                                    continue
                                if self._is_error_276_or_273(st.status_detail, st.log_path):
                                    if self._handle_error_276_recovery(username, st, st.status_detail):
                                        rejoin_succeeded = True
                                        break
                                else:
                                    if st.pid and self.monitor.is_pid_alive(st.pid):
                                        self.monitor.close_pid(st.pid)
                                        self._sleep_interruptible(random.uniform(2.5, 5.0))
                                    st.pid = None
                                break
                        self.stop_event.wait(0.4)
                    else:
                        if (
                            st.pid
                            and self.monitor.is_pid_alive(st.pid)
                            and (st.awaiting_verification or self.monitor.is_log_awaiting_security(st.log_path))
                        ):
                            st.awaiting_verification = True
                            st.status = "verify"
                            st.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                            self._update_account_badge(username, "verify", st.status_detail)
                            self.log(
                                f"🛡 [{username}] หน้าต่างยืนยัน Security (PID {st.pid}) ยังเปิดอยู่ — เปิดทิ้งไว้ให้ (ไม่ปิดและไม่ล็อกอินซ้ำ)",
                                "warn",
                            )
                        elif st.status != "online":
                            if st.pid and self.monitor.is_pid_alive(st.pid):
                                self.monitor.close_pid(st.pid)
                            else:
                                self._cleanup_unowned_stray_pids(before_rj_pids, username)
                            st.pid = None
                            st.log_path = None
                            st.status = "disconnected"
                            st.status_detail = f"ค้างเกิน {int(rj_wait)} วิ — เปิดใหม่รอบถัดไป"
                            self._update_account_badge(username, "disconnected", st.status_detail)
                            self.log(f"⏰ [{username}] Auto-Rejoin ค้าง/รอดึง PID เกิน {int(rj_wait)} วินาที — ปิดตัวค้างให้แล้ว (รอเปิดใหม่รอบถัดไป)", "warn")
                            self._sleep_interruptible(random.uniform(2.5, 5.0))

                    if self.stop_event.is_set():
                        break
                    if not rejoin_succeeded:
                        st.last_rejoin_at = time.monotonic()
                        self._last_global_rejoin_at = time.monotonic()
                        continue
                    st.rejoin_count += 1
                    total_rejoins += 1
                    self._last_global_rejoin_at = time.monotonic()
                    self.log(
                        f"✅ [{username}] Auto-Rejoin สำเร็จ! (ไอดีนี้ Rejoin แล้ว {st.rejoin_count} ครั้ง)",
                        "success",
                    )
                    if cfg.auto_mute_audio and st.pid:
                        self.monitor.set_all_roblox_mute(True, {st.pid})
                    self.telegram.notify(
                        "🔄",
                        f"Auto-Rejoin สำเร็จ (สะสม {st.rejoin_count} ครั้ง)",
                        f"PID ใหม่: {st.pid or '-'}",
                        username=username,
                    )
                except _SingleInstanceCrashError as exc:
                    self.log(f"⛔ [{username}] {exc}", "error")
                    if self._auto_reset_multi_roblox_blocking(str(exc)):
                        just_reset_multi = True
                        break
                    st.last_rejoin_at = time.monotonic()
                except _RAMBannedError as exc:
                    self._mark_account_banned_for_session(username, exc.raw_message)
                    st.last_rejoin_at = time.monotonic()
                except _RAMAuthExpiredError as exc:
                    choice = self._handle_ram_auth_expired(
                        username, st, wait_for_user=True, raw_message=exc.raw_message
                    )
                    if choice == "rejoin":
                        st.auth_expired = False
                        try:
                            self._launch_and_track_account(
                                username=username, cfg=cfg, capture_timeout=14.0, close_own_old=False
                            )
                            st.last_rejoin_at = time.monotonic()
                        except RAMError as retry_exc:
                            st.last_rejoin_at = time.monotonic()
                            self._mark_account_banned_for_session(
                                username,
                                f"หลัง Login แล้วยัง Rejoin ไม่สำเร็จ ({retry_exc}) — ถือว่าโดนแบน/ระงับ",
                            )
                    else:
                        st.last_rejoin_at = time.monotonic()
                except RAMError as exc:
                    st.last_rejoin_at = time.monotonic()
                    self.log(f"[{username}] Auto-Rejoin ไม่สำเร็จ: {exc}", "error")
                    self.telegram.notify("❌", "Auto-Rejoin ไม่สำเร็จ", str(exc).splitlines()[0], username=username, category="error")

            if self.stop_event.is_set():
                break

            if just_reset_multi:
                continue

            now_loop = time.monotonic()
            if break_deadline is not None and now_loop >= break_deadline:
                return "human_break"
            if shift_deadline is not None and now_loop >= shift_deadline:
                return "rotate_shift"

            verify_note = f" | รอยืนยัน Security: {verify_count}" if verify_count else ""
            if cfg.auto_mute_audio:
                self.monitor.set_all_roblox_mute(True)
            wait_iv = self._jittered_seconds(cfg.watchdog_check_interval, 0.12, cfg.safe_anti_ban_mode)
            self._set_run_banner(
                f"🛡 กำลังเฝ้าระวัง{shift_label}: ออนไลน์ {online_count}/{len(usernames)} ไอดี{verify_note}",
                f"เช็คทุก ~{int(wait_iv)} วิ | Auto-Rejoin ไปแล้ว {total_rejoins} ครั้ง (กด Esc เพื่อหยุด)",
                ACCENT_AMBER if verify_count else ACCENT_TEAL_HOVER,
            )
            wait_end = time.monotonic() + wait_iv
            while not self.stop_event.is_set():
                if self._manual_rejoin_event.is_set():
                    total_rejoins += self._process_manual_rejoin_queue(cfg)
                    break
                rem = wait_end - time.monotonic()
                if rem <= 0:
                    break
                self.stop_event.wait(min(0.25, rem))

        if not singleton_conflict_detected:
            self._set_run_banner(
                "สถานะ: หยุดเฝ้าระวังแล้ว",
                f"Auto-Rejoin รวมทั้งหมด {total_rejoins} ครั้ง",
                ACCENT_AMBER,
            )
        self.log(f"หยุดโหมดเฝ้าระวังหลุดอัตโนมัติเรียบร้อยแล้ว (Auto-Rejoin รวม {total_rejoins} ครั้ง)", "warn")
        self.telegram.notify("⏹", "หยุดโหมดเฝ้าระวังหลุดแล้ว", f"Auto-Rejoin รวมทั้งหมด {total_rejoins} ครั้ง")
        return "stopped"

    def _run_worker(self, cfg: AppConfig, mode: str, interval_sec: int) -> None:
        try:
            if not self._preflight_multi_roblox():
                return
            active_names = self._preflight_check_banned_accounts(cfg.selected_usernames)
            if not active_names:
                self._set_run_banner(
                    "⛔ ข้ามทุกไอดีที่โดนแบนแล้ว",
                    "ทุกไอดีที่เลือกโดนแบนในเซสชันนี้ — ปิดเปิดโปรแกรมใหม่เพื่อรีเซ็ต",
                    ACCENT_RED_HOVER,
                )
                return
            if mode == "once":
                completed = self._execute_one_round(cfg)
                if completed:
                    self._set_run_banner(
                        "สถานะ: รันครบทุกไอดีแล้ว",
                        f"เสร็จสิ้น {len(active_names)} ไอดี ({cfg.action})",
                        ACCENT_GREEN_HOVER,
                    )
                else:
                    self._set_run_banner("สถานะ: หยุดการทำงานแล้ว", "ผู้ใช้สั่งหยุดกลางคัน", ACCENT_AMBER)
                return

            if mode == "watchdog":
                self._run_watchdog(cfg)
                return

            # Timed auto-loop mode
            jpct_loop = max(0.05, min(0.40, float(cfg.anti_ban_jitter_pct) / 100.0))
            jitter_note = f" | สุ่มเวลา ±{int(jpct_loop * 100)}%" if cfg.safe_anti_ban_mode else ""
            self.log(
                f"เริ่มโหมดวนลูปตั้งเวลา (ทุกๆ {cfg.loop_minutes} นาที {cfg.loop_seconds} วินาที{jitter_note})",
                "info",
            )
            if not cfg.run_immediately_on_loop:
                first_wait = int(round(self._jittered_seconds(float(interval_sec), jpct_loop, cfg.safe_anti_ban_mode)))
                if not self._sleep_interruptible(
                    max(1, first_wait),
                    title="สถานะ: รอเริ่มรอบแรก (Auto Loop)",
                    countdown_prefix="เริ่มรอบแรกในอีก:",
                    manual_rejoin_cfg=cfg,
                ):
                    self._set_run_banner("สถานะ: หยุดการทำงานแล้ว", "ยกเลิกโหมดวนลูปแล้ว", ACCENT_AMBER)
                    return

            while not self.stop_event.is_set():
                if not self._execute_one_round(cfg):
                    break
                loop_wait = int(round(self._jittered_seconds(float(interval_sec), jpct_loop, cfg.safe_anti_ban_mode)))
                if not self._sleep_interruptible(
                    max(1, loop_wait),
                    title=f"สถานะ: รอเริ่มรอบถัดไป (เสร็จแล้ว {self.round_count} รอบ)",
                    countdown_prefix="รอบถัดไปในอีก:",
                    manual_rejoin_cfg=cfg,
                ):
                    break

            self._set_run_banner(
                "สถานะ: หยุดโหมดวนลูปแล้ว",
                f"รันทั้งหมด {self.round_count} รอบ",
                ACCENT_AMBER,
            )
            self.log("หยุดโหมดวนลูปเรียบร้อยแล้ว", "warn")
        finally:
            self._current_run_mode = "idle"
            self._set_controls_running(False)

    def _get_security_protected_pids(self) -> Set[int]:
        """Return PIDs currently awaiting Human Verification so they are never hidden, minimized, or auto-closed."""
        pids: Set[int] = set(self._security_popups.keys()) | set(self._dismissed_security_pids)
        try:
            for st in list(self.tracked_states.values()):
                if st.pid and (st.awaiting_verification or st.status == "verify"):
                    pids.add(int(st.pid))
        except Exception:
            pass
        try:
            for sec_pid, _lp in self.monitor.scan_active_security_prompts():
                pids.add(int(sec_pid))
        except Exception:
            pass
        return pids

    def hide_windows_now(self) -> None:
        def _worker() -> None:
            skip = self._get_security_protected_pids()
            n = self.monitor.cloak_all_roblox_windows(exclude_pids=skip, force=True)
            self.log(f"🫥 ซ่อนจอ Roblox แล้ว {n} จอ (ซ่อนจากหน้าจอและ Taskbar แล้ว)", "info")

        threading.Thread(target=_worker, daemon=True).start()

    def show_windows_now(self) -> None:
        if self.var_stealth_hide.get():
            self.var_stealth_hide.set(False)
            self._save_current_config()

        def _worker() -> None:
            n = self.monitor.uncloak_all_roblox_windows()
            self.log(f"👁 แสดงจอ Roblox กลับมาแล้ว {n} จอ (ปิดโหมดซ่อนจออัตโนมัติแล้ว)", "info")

        threading.Thread(target=_worker, daemon=True).start()

    def _stealth_sweep(self) -> None:
        """Every 6s keep stealth mode consistent: re-hide leftover windows (e.g. after Human Verification)."""
        try:
            if self.var_stealth_hide.get():
                def _w() -> None:
                    try:
                        skip = self._get_security_protected_pids()
                        self.monitor.cloak_all_roblox_windows(exclude_pids=skip)
                    except Exception:
                        pass

                threading.Thread(target=_w, daemon=True).start()
        finally:
            self.root.after(6000, self._stealth_sweep)

    def _on_stealth_toggle(self) -> None:
        should_hide = bool(self.var_stealth_hide.get())
        self._save_current_config()

        def _worker() -> None:
            if should_hide:
                skip = self._get_security_protected_pids()
                n = self.monitor.cloak_all_roblox_windows(exclude_pids=skip)
                self.log(f"🫥 ซ่อนจอ Roblox แล้ว {n} จอ", "info")
            else:
                n = self.monitor.uncloak_all_roblox_windows()
                self.log(f"👁 แสดงจอ Roblox กลับมาแล้ว {n} จอ", "info")

        threading.Thread(target=_worker, daemon=True).start()

    def _require_saas_login(self, feature_name: str) -> bool:
        if self.account_client.is_logged_in:
            return True
        self.log(f"⚠️ โหมด '{feature_name}' ต้องเข้าสู่ระบบบัญชี SAAS ก่อนใช้งาน", "warn")
        open_now = messagebox.askyesno(
            "ต้องเข้าสู่ระบบก่อน",
            f"โหมด {feature_name} ต้องเข้าสู่ระบบบัญชี SAAS ก่อนใช้งานครับ\n\nต้องการเปิดหน้าต่างเข้าสู่ระบบเลยไหม?",
        )
        if open_now:
            self.open_account_hub_dialog("account")
        return False

    def _copy_mini_app_url(self) -> None:
        url = f"{self.account_client.site_url}/verify"
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(url)
            self.root.update()
        except Exception:
            pass
        self.log(f"📋 คัดลอก URL สำหรับ Telegram Mini App แล้ว: {url}", "success")
        messagebox.showinfo(
            "คัดลอก URL สำเร็จ",
            f"คัดลอกลิงก์ไว้ในคลิปบอร์ดแล้วครับ:\n{url}\n\n"
            "นำไปวางในขั้นตอน Web App URL ของ @BotFather (/newapp) ได้เลยครับ",
        )

    def _show_mini_app_guide(self) -> None:
        url = f"{self.account_client.site_url}/verify"
        messagebox.showinfo(
            "วิธีตั้งค่า Telegram Mini App (VIP) และวิธีเลือกบอท",
            "⚡ หากแจ้งเตือนเข้า [แชทส่วนตัวกับบอท]:\n"
            "• ใช้ได้ทันทีอัตโนมัติ (ไม่ต้องตั้งค่าเพิ่มใน @BotFather)\n\n"
            "👥 หากแจ้งเตือนเข้า [กลุ่ม / Channel]:\n"
            "1. กดปุ่ม '📋 คัดลอก URL' ในโปรแกรมนี้ก่อน\n"
            "2. เปิด Telegram ค้นหา @BotFather แล้วพิมพ์ /newapp\n"
            "3. วิธีเลือกบอท (Select Bot): @BotFather จะขึ้นปุ่มชื่อบอทของคุณมาให้กด\n"
            "   (หรือพิมพ์ @ชื่อบอทของคุณ) → ให้กดเลือกบอทตัวเดียวกับที่ใช้ Bot Token ในโปรแกรมนี้\n"
            "4. ตั้ง Title (เช่น SAAS Verify) และ Description สั้นๆ\n"
            f"5. เมื่อถาม Web App URL ให้วาง: {url}\n"
            "6. ขั้นตอนอัปโหลดรูป/GIF ให้พิมพ์ /empty เพื่อข้าม\n"
            "7. ตั้ง Short Name (เช่น verify) แล้วนำคำนั้นมาวางในช่อง 'Mini App (VIP)' ในโปรแกรมนี้ครับ",
        )

    def _on_remote_verify_toggle(self) -> None:
        if self.var_remote_verify_enabled.get() and not self._require_saas_login("📲 ส่งปุ่ม Remote Verify ไป Telegram"):
            self.var_remote_verify_enabled.set(False)
            self._save_current_config()
            return
        self._save_current_config()
        state_lbl = "เปิด" if self.var_remote_verify_enabled.get() else "ปิด"
        self.log(f"📲 {state_lbl}การส่งปุ่ม Remote Verify ไป Telegram แล้ว", "info")

    def _on_live_monitor_toggle(self) -> None:
        if self.var_live_monitor.get() and not self._require_saas_login("📡 ส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard"):
            self.var_live_monitor.set(False)
            self._save_current_config()
            return
        self._save_current_config()
        if self.var_live_monitor.get():
            self._farm_table_missing = False
            self._last_farm_push_at = 0.0
            self._last_farm_sig = ""
            self.log(
                "📡 เปิดส่งสถานะฟาร์มขึ้นหน้าเว็บ Dashboard แล้ว (อัปเดตเมื่อสถานะเปลี่ยน + เช็กทุก 30 นาที)",
                "info",
            )
        else:
            if (
                self.account_client.is_logged_in
                and self._last_farm_push_at > 0.0
                and not self._farm_table_missing
            ):
                try:
                    accounts_snap = [a.username for a in self.accounts]
                    payload, _ = self._build_farm_telemetry_snapshot(
                        accounts_snap,
                        self.config.selected_game_name or "",
                        self.var_ram_place_id.get().strip() or self.config.ram_place_id or "",
                        run_mode_override="offline",
                    )
                    threading.Thread(
                        target=lambda p=payload: self.account_client.push_farm_heartbeat(p),
                        daemon=True,
                    ).start()
                except Exception:
                    pass
            self._last_farm_push_at = 0.0
            self._last_farm_sig = ""
            self.log("📡 ปิดการส่งสถานะฟาร์มขึ้นหน้าเว็บแล้ว", "info")

    def _build_farm_telemetry_snapshot(
        self,
        accounts_snap: List[str],
        game_name: str,
        place_id: str,
        run_mode_override: Optional[str] = None,
    ) -> tuple[Dict[str, object], str]:
        dev_raw = f"{self.license_client.hwid}|farm"
        dev_id = hashlib.sha256(dev_raw.encode("utf-8")).hexdigest()[:24]
        dev_label = (platform.node() or "Windows PC").strip()[:48]
        used_gb, total_gb, _pct = self.monitor.get_system_ram_gb()

        rows: List[Dict[str, object]] = []
        sig_parts: List[str] = []
        online_c = verify_c = disc_c = ban_c = total_rj = 0

        usernames = accounts_snap or list(self.tracked_states.keys())
        for u in usernames[:250]:
            st = self.tracked_states.get(u)
            if st is None:
                status = "banned" if self._is_account_banned_for_session(u) else "idle"
                detail = "โดนแบน" if status == "banned" else "พร้อม"
                pid = None
                rj = 0
                uid = self.config.username_userids.get(u, "")
            else:
                status = "banned" if (st.banned_in_session or self._is_account_banned_for_session(u)) else (st.status or "idle")
                detail = (st.status_detail or "")[:120]
                pid = st.pid if (st.pid and self.monitor.is_pid_alive(st.pid)) else None
                rj = int(st.rejoin_count or 0)
                uid = str(st.userid or self.config.username_userids.get(u, "") or "")

            total_rj += rj
            prev_st = self._per_account_last_status.get(u)
            if status == "verify" and prev_st != "verify":
                new_vc = self._per_account_verify_counts.get(u, 0) + 1
                self._per_account_verify_counts[u] = new_vc
                self.root.after(
                    0,
                    lambda usr=u, c=new_vc: self.log(
                        f"⚠ [{usr}] ติด Verification (ครั้งที่ {c})",
                        "warn",
                    ),
                )
                self._play_pc_verify_alert()
                if pid:
                    self._start_remote_verify_session_async(
                        u,
                        pid,
                        send_telegram=True,
                        tg_detail=(
                            f"PID {pid} — แตะยืนยันด้วยตัวเอง โปรแกรมหยุดรอให้แล้ว\n"
                            "💡 แนะนำกดค้างรอบแรก ~2.5–4.0 วิ (ถ้าไม่ผ่าน รอบถัดไปลอง ~4.5–6.5 วิ)"
                        ),
                    )
            elif prev_st == "verify" and status == "online":
                self._stop_remote_verify_session(u, status="resolved")
            self._per_account_last_status[u] = status
            acct_vc = int(self._per_account_verify_counts.get(u, 0))

            if status == "online":
                online_c += 1
            elif status == "verify":
                verify_c += 1
            elif status == "banned":
                ban_c += 1
            elif status == "disconnected":
                disc_c += 1

            online_since_ts: Optional[int] = None
            mem_mb = 0.0
            if pid:
                mem_mb = self.monitor.get_pid_memory_mb(pid)
                if status == "online":
                    if pid not in self._pid_start_wall_cache:
                        st_ts = self.monitor._get_process_start_time(pid)
                        self._pid_start_wall_cache[pid] = st_ts if st_ts else time.time()
                    online_since_ts = int(self._pid_start_wall_cache[pid])

            gem_info = self._gem_readings.get(u) or {}
            row_item: Dict[str, object] = {
                "username": u[:64],
                "userid": uid[:32],
                "status": status,
                "detail": detail[:80],
                "pid": pid,
                "rejoin_count": rj,
                "verify_count": acct_vc,
                "online_since_ts": online_since_ts,
                "mem_mb": int(round(mem_mb)) if mem_mb else 0,
            }
            if gem_info.get("value") is not None:
                row_item["gem_value"] = int(gem_info["value"])
                row_item["gem_text"] = str(gem_info.get("text") or "")
                row_item["gem_updated_at"] = int(gem_info.get("updated_at") or 0)
            rows.append(row_item)
            sig_parts.append(f"{u}:{status}:{pid or 0}:{rj}:{acct_vc}")

        eff_mode = run_mode_override or self._current_run_mode or ("watchdog" if self.is_running else "idle")
        started_iso = datetime.fromtimestamp(self._session_started_at_wall, tz=timezone.utc).isoformat()
        payload: Dict[str, object] = {
            "device_id": dev_id,
            "device_label": dev_label,
            "app_version": APP_VERSION,
            "run_mode": eff_mode,
            "game_name": (game_name or "")[:80],
            "place_id": (place_id or "")[:32],
            "ram_used_gb": round(float(used_gb), 2),
            "ram_total_gb": round(float(total_gb), 2),
            "total_accounts": len(rows),
            "online_count": online_c,
            "verify_count": verify_c,
            "disconnected_count": disc_c,
            "banned_count": ban_c,
            "total_rejoins": total_rj,
            "session_started_at": started_iso,
            "accounts": rows,
        }
        sig = f"{eff_mode}|{place_id}|{game_name}|" + ";".join(sig_parts)
        return payload, sig

    def _is_night_mode_active(self, username: str = "") -> bool:
        """Return True when Night Mode is enabled and local hour is inside [start, end).

        VIP / Admin Phase 2: supports per-account Night Mode window overrides via
        `config.vip_shift_groups` (mapping username -> 'HH-HH').
        """
        if not self.config.night_mode_enabled:
            if self._night_mode_was_active and not username:
                self._night_mode_was_active = False
                self._night_paused_verify_users.clear()
                self.root.after(0, lambda: self.log("☀️ ปิดโหมดตอนนอนแล้ว — กลับสู่โหมดปกติ", "info"))
            return False
        start_h = max(0, min(23, int(self.config.night_mode_start_hour)))
        end_h = max(0, min(23, int(self.config.night_mode_end_hour)))
        if username and self.account_client.is_vip:
            spec = str((self.config.vip_shift_groups or {}).get(username) or "").strip()
            if "-" in spec:
                try:
                    ps, pe = spec.split("-", 1)
                    start_h = max(0, min(23, int(ps.strip())))
                    end_h = max(0, min(23, int(pe.strip())))
                except Exception:
                    pass
        cur_h = datetime.now().hour
        if start_h == end_h:
            active = True
        elif start_h < end_h:
            active = start_h <= cur_h < end_h
        else:
            # Wraps past midnight (e.g. 23:00 -> 07:00)
            active = cur_h >= start_h or cur_h < end_h

        if active != self._night_mode_was_active:
            self._night_mode_was_active = active
            if active:
                self.root.after(
                    0,
                    lambda s=start_h, e=end_h: self.log(
                        f"🌙 เข้าสู่โหมดตอนนอน ({s:02d}:00–{e:02d}:00): พักไอดีที่ติด Verify + ลดความถี่ Rejoin",
                        "info",
                    ),
                )
            else:
                self._night_paused_verify_users.clear()
                self.root.after(0, lambda: self.log("☀️ สิ้นสุดช่วงโหมดตอนนอนแล้ว — กลับสู่ความถี่ Rejoin ปกติ", "info"))
        return active

    def _play_pc_verify_alert(self, force: bool = False) -> None:
        """Play a distinct 3-tone Windows alert chime when an account hits Verification."""
        if not force and not self.config.pc_alert_sound_enabled:
            return
        if not force and self.config.night_mode_mute_pc_alert and self._is_night_mode_active():
            return
        now = time.monotonic()
        if not force and (now - self._last_pc_alert_at) < 30.0:
            return
        self._last_pc_alert_at = now

        def _beep() -> None:
            try:
                import winsound
                for freq, dur in ((880, 140), (1175, 140), (1568, 220)):
                    winsound.Beep(freq, dur)
                    time.sleep(0.05)
            except Exception:
                try:
                    self.root.after(0, self.root.bell)
                except Exception:
                    pass

        threading.Thread(target=_beep, daemon=True).start()

    def _schedule_live_telemetry(self) -> None:
        """
        Event-driven + 15-minute steady heartbeat directly to Supabase RLS (0 Cloudflare Worker requests).
        Pushes within ~15s on status/PID/rejoin changes, or once every 15m (±30s jitter) while steady
        so 1,000+ active PCs fit comfortably within Supabase Free Egress & compute quotas.
        """
        try:
            # Keep the top-bar account button in sync if a background API call cleared an expired session.
            prev_ui_logged = self._ui_btn_logged_in
            cur_logged = self.account_client.is_logged_in
            if prev_ui_logged is not None and prev_ui_logged != cur_logged:
                self._update_account_buttons()
                if prev_ui_logged and not cur_logged:
                    self.log(
                        "⚠️ เซสชันบัญชี SAAS หมดอายุ กรุณากด '👤 เข้าสู่ระบบ' ใหม่เพื่อส่งสถานะฟาร์มขึ้นหน้าเว็บ",
                        "warn",
                    )

            if (
                not self._farm_push_busy
                and not self._farm_table_missing
                and cur_logged
                and self.var_live_monitor.get()
            ):
                accounts_snap = [a.username for a in self.accounts]
                game_name = self.config.selected_game_name or ""
                place_id = self.var_ram_place_id.get().strip() or self.config.ram_place_id
                now = time.monotonic()
                if self._last_farm_push_at == 0.0 or (now - self._last_farm_push_at) >= 60.0:
                    self._farm_push_busy = True

                    def _bg() -> None:
                        try:
                            payload, sig = self._build_farm_telemetry_snapshot(
                                accounts_snap, game_name, place_id
                            )
                            now_bg = time.monotonic()
                            changed = sig != self._last_farm_sig
                            steady_interval = 1800.0 + self._farm_heartbeat_jitter_sec
                            due_periodic = (now_bg - self._last_farm_push_at) >= steady_interval
                            if changed or due_periodic or self._last_farm_push_at == 0.0:
                                ok, reason = self.account_client.push_farm_heartbeat(payload)
                                if ok:
                                    self._last_farm_push_at = time.monotonic()
                                    self._last_farm_sig = sig
                                    self._farm_heartbeat_jitter_sec = random.uniform(-90.0, 90.0)
                                    self._farm_last_err_log_at = 0.0
                                elif reason == "session_expired":
                                    def _handle_expired() -> None:
                                        self._update_account_buttons()
                                        self.log(
                                            "⚠️ เซสชันบัญชี SAAS หมดอายุ กรุณากด '👤 เข้าสู่ระบบ' ใหม่เพื่อส่งสถานะฟาร์มขึ้นหน้าเว็บ",
                                            "warn",
                                        )
                                    self.root.after(0, _handle_expired)
                                elif reason == "migration_required":
                                    self._farm_table_missing = True
                                    self.root.after(
                                        0,
                                        lambda: self.log(
                                            "⚠️ ไม่พบตาราง farm_nodes บน Supabase (หยุดส่งสถานะฟาร์มชั่วคราว)",
                                            "warn",
                                        ),
                                    )
                                else:
                                    now_err = time.monotonic()
                                    if (now_err - self._farm_last_err_log_at) >= 300.0:
                                        self._farm_last_err_log_at = now_err
                                        msg = str(reason or "unknown")[:160]
                                        self.root.after(
                                            0,
                                            lambda m=msg: self.log(
                                                f"⚠️ ส่งสถานะฟาร์มขึ้นหน้าเว็บไม่สำเร็จ: {m}",
                                                "warn",
                                            ),
                                        )
                        except Exception:
                            pass
                        finally:
                            self._farm_push_busy = False

                    threading.Thread(target=_bg, daemon=True).start()
        except Exception:
            pass
        def _refresh_vip_once() -> None:
            if self.account_client.is_logged_in:
                self.account_client.refresh_vip_status()
                try:
                    self.root.after(0, self._update_account_buttons)
                except Exception:
                    pass
        if not getattr(self, "_vip_checked_on_start", False):
            self._vip_checked_on_start = True
            threading.Thread(target=_refresh_vip_once, daemon=True).start()

        def _poll_device_cmds_bg() -> None:
            if not self.account_client.is_logged_in or self.stop_event.is_set():
                return
            try:
                dev_id, _ = self._get_farm_device_identity()
                cmds = self.account_client.poll_device_commands(dev_id)
                for cmd in cmds:
                    cid = str(cmd.get("id") or "")
                    cname = str(cmd.get("command") or "")
                    if cname == "start_farm":
                        self.root.after(0, lambda: self.start_work("watchdog"))
                    elif cname == "stop_farm":
                        self.root.after(0, self.stop_work)
                    elif cname == "scan_gems":
                        self.root.after(0, self.scan_gems_now)
                    self.account_client.ack_device_command(cid, "done")
            except Exception:
                pass

        if self.account_client.is_logged_in:
            threading.Thread(target=_poll_device_cmds_bg, daemon=True).start()
        self.root.after(10000, self._schedule_live_telemetry)

    def _get_farm_device_identity(self) -> Tuple[str, str]:
        dev_raw = f"{self.license_client.hwid}|farm"
        dev_id = hashlib.sha256(dev_raw.encode("utf-8")).hexdigest()[:24]
        dev_label = (platform.node() or "Windows PC").strip()[:48]
        return dev_id, dev_label

    def _find_hwnd_for_pid(self, pid: Optional[int]) -> Optional[int]:
        if not pid or not self.monitor.is_pid_alive(pid):
            return None
        try:
            procs = self.monitor.list_game_processes(refresh_metadata=False, include_tray=True)
            for p in procs:
                if p.pid == pid and p.hwnd:
                    return int(p.hwnd)
        except Exception:
            pass
        try:
            hwnds = self.monitor.find_windows_for_pid(pid, visible_only=False)
            if hwnds:
                return int(hwnds[0])
        except Exception:
            pass
        return None

    def _on_telegram_send_error(self, detail: str) -> None:
        now = time.monotonic()
        if (now - self._last_tg_err_log_at) < 60.0:
            return
        self._last_tg_err_log_at = now
        msg = str(detail or "unknown")[:160]
        try:
            self.root.after(
                0,
                lambda m=msg: self.log(f"⚠️ ส่งข้อความ Telegram ไม่สำเร็จ: {m}", "warn"),
            )
        except Exception:
            pass

    def _trigger_remote_verify_alert(self, username: str, pid: Optional[int], title: str, detail: str) -> None:
        """Create an ephemeral Remote Verify session (if enabled & logged in) and send a single Telegram alert with link & button."""
        if not (
            self.config.remote_verify_enabled
            and self.account_client.is_logged_in
            and not self._remote_verify_table_missing
            and pid
        ):
            extra_note = ""
            if not self.account_client.is_logged_in:
                extra_note = "\n⚠️ เครื่องนี้ยังไม่ได้ Login บัญชี SAAS ในโปรแกรม (เข้าสู่ระบบเพื่อรับภาพหน้าจอ Remote Verify)"
            elif not self.config.remote_verify_enabled:
                extra_note = "\nℹ️ Remote Verify ถูกปิดไว้ในการตั้งค่า"
            fallback_url = f"{self.account_client.site_url}/verify"
            self.telegram.notify(
                "🔔",
                title,
                f"{detail}{extra_note}".strip(),
                username=username,
                category="verify",
                button_text=f"🔓 เปิดหน้า Verify: {username}",
                button_url=fallback_url,
                use_mini_app=self.account_client.is_vip,
            )
            return
        self._start_remote_verify_session_async(
            username,
            pid,
            send_telegram=True,
            tg_title=title,
            tg_detail=detail,
        )

    def _stop_remote_verify_session(self, username: str, status: str = "resolved") -> None:
        with self._remote_verify_lock:
            entry = self._remote_verify_sessions.pop(username, None)
        if not entry:
            return
        stop_ev = entry.get("stop")
        if isinstance(stop_ev, threading.Event):
            stop_ev.set()
        sid = str(entry.get("session_id") or "")
        if sid and self.account_client.is_logged_in:
            threading.Thread(
                target=lambda s=sid, st=status: self.account_client.close_verify_session(s, status=st),
                daemon=True,
            ).start()

    def _stop_all_remote_verify_sessions(self, status: str = "closed") -> None:
        with self._remote_verify_lock:
            items = list(self._remote_verify_sessions.items())
            self._remote_verify_sessions.clear()
        for _u, entry in items:
            stop_ev = entry.get("stop")
            if isinstance(stop_ev, threading.Event):
                stop_ev.set()
            sid = str(entry.get("session_id") or "")
            if sid and self.account_client.is_logged_in:
                try:
                    self.account_client.close_verify_session(sid, status=status)
                except Exception:
                    pass

    def _start_remote_verify_session_async(
        self,
        username: str,
        pid: int,
        send_telegram: bool = True,
        tg_title: str = "ขึ้นหน้ายืนยันความเป็นมนุษย์ (Security)",
        tg_detail: str = "",
    ) -> None:
        if not (
            self.config.remote_verify_enabled
            and self.account_client.is_logged_in
            and not self._remote_verify_table_missing
        ):
            if send_telegram:
                extra_note = (
                    "\n⚠️ เครื่องนี้ยังไม่ได้ Login บัญชี SAAS ในโปรแกรม"
                    if not self.account_client.is_logged_in
                    else ""
                )
                fallback_url = f"{self.account_client.site_url}/verify"
                self.telegram.notify(
                    "🔔",
                    tg_title,
                    f"{tg_detail}{extra_note}".strip(),
                    username=username,
                    category="verify",
                    button_text=f"🔓 เปิดหน้า Verify: {username}",
                    button_url=fallback_url,
                    use_mini_app=self.account_client.is_vip,
                )
            return

        with self._remote_verify_lock:
            existing = self._remote_verify_sessions.get(username)
            if existing and isinstance(existing.get("stop"), threading.Event) and not existing["stop"].is_set():
                sid_ex = str(existing.get("session_id") or "")
                last_sent_at = float(existing.get("tg_sent_at") or 0.0)
                already_sent = bool(existing.get("tg_sent")) and (time.monotonic() - last_sent_at) < 300.0
                if send_telegram and not already_sent:
                    if sid_ex:
                        existing["tg_sent"] = True
                        existing["tg_sent_at"] = time.monotonic()
                        url = f"{self.account_client.site_url}/verify?session={sid_ex}"
                        self.telegram.notify(
                            "🔔",
                            tg_title,
                            tg_detail,
                            username=username,
                            category="verify",
                            button_text=f"🔓 เปิดหน้า Verify: {username}",
                            button_url=url,
                            use_mini_app=self.account_client.is_vip,
                        )
                    else:
                        # Worker is still creating the session: mark pending so it ALWAYS sends once ready (fixes silent drop race!)
                        existing["tg_pending"] = True
                        existing["tg_title"] = tg_title
                        existing["tg_detail"] = tg_detail
                return

        stop_ev = threading.Event()
        with self._remote_verify_lock:
            self._remote_verify_sessions[username] = {
                "session_id": "",
                "stop": stop_ev,
                "pid": pid,
                "tg_sent": False,
                "tg_sent_at": 0.0,
                "tg_pending": bool(send_telegram),
                "tg_title": tg_title,
                "tg_detail": tg_detail,
            }

        def _send_verify_tg_once(btn_url: str = "") -> None:
            with self._remote_verify_lock:
                cur = self._remote_verify_sessions.get(username)
                if cur and cur.get("stop") is stop_ev:
                    if cur.get("tg_sent"):
                        return
                    if not (send_telegram or cur.get("tg_pending")):
                        return
                    title_eff = str(cur.get("tg_title") or tg_title)
                    detail_eff = str(cur.get("tg_detail") or tg_detail)
                    cur["tg_sent"] = True
                    cur["tg_sent_at"] = time.monotonic()
                    cur["tg_pending"] = False
                else:
                    if not send_telegram:
                        return
                    title_eff = tg_title
                    detail_eff = tg_detail
            eff_url = (btn_url or "").strip() or f"{self.account_client.site_url}/verify"
            self.telegram.notify(
                "🔔",
                title_eff,
                detail_eff
                or (
                    f"PID {pid} — แตะปุ่มด้านล่างเพื่อกดยืนยันผ่านเว็บมือถือทันที\n"
                    "💡 แนะนำกดค้างรอบแรก ~2.5–4.0 วิ (ถ้าไม่ผ่าน รอบถัดไปลอง ~4.5–6.5 วิ)"
                ),
                username=username,
                category="verify",
                button_text=f"🔓 เปิดหน้า Verify: {username}",
                button_url=eff_url,
                use_mini_app=self.account_client.is_vip,
            )

        def _worker() -> None:
            session_id = ""
            final_status = "closed"
            seq = 1
            try:
                hwnd = self._find_hwnd_for_pid(pid)
                if not hwnd:
                    _send_verify_tg_once()
                    return

                b64, fw, fh, cap_err = capture_window_jpeg_b64(hwnd, max_width=560, quality=68)
                dev_id, dev_label = self._get_farm_device_identity()
                vip_on = self.account_client.is_vip
                eff_ttl = 1200 if vip_on else 600
                sid = None
                reason = ""
                for _up_try in range(2):
                    sid, reason = self.account_client.upsert_verify_session(
                        device_id=dev_id,
                        device_label=dev_label,
                        username=username,
                        pid=pid,
                        frame_b64=b64 if not cap_err else "",
                        frame_w=fw,
                        frame_h=fh,
                        ttl_seconds=eff_ttl,
                    )
                    if sid or reason in ("migration_required", "not_logged_in", "session_expired"):
                        break
                    time.sleep(1.0)
                if reason == "migration_required":
                    self._remote_verify_table_missing = True
                    self.root.after(
                        0,
                        lambda: self.log(
                            "⚠️ ไม่พบตาราง verify_sessions บน Supabase — ใช้การแจ้งเตือน Telegram แบบเดิมชั่วคราว",
                            "warn",
                        ),
                    )
                if not sid:
                    if reason and reason != "migration_required":
                        self.root.after(
                            0,
                            lambda u=username, r=reason: self.log(
                                f"⚠️ [{u}] สร้าง Remote Verify session ไม่สำเร็จ ({r}) — แนบลิงก์ /verify แทน",
                                "warn",
                            ),
                        )
                    _send_verify_tg_once()
                    return

                session_id = sid
                with self._remote_verify_lock:
                    cur = self._remote_verify_sessions.get(username)
                    if cur and cur.get("stop") is stop_ev:
                        cur["session_id"] = sid

                verify_url = f"{self.account_client.site_url}/verify?session={sid}"
                _send_verify_tg_once(btn_url=verify_url)
                if self.account_client.is_logged_in:
                    threading.Thread(
                        target=lambda u=username, s=sid, p=pid: self.account_client.send_discord_notify(
                            "verify",
                            "ขึ้นหน้ายืนยันความเป็นมนุษย์ (Security)",
                            f"PID {p} — แตะปุ่มด้านล่างเพื่อกดยืนยันผ่านเว็บมือถือทันที",
                            username=u,
                            session_id=s,
                        ),
                        daemon=True,
                    ).start()
                self.root.after(
                    0,
                    lambda u=username: self.log(
                        f"📲 [{u}] เปิด Remote Verify ชั่วคราวแล้ว (หมดอายุ 10 นาที / ลบภาพอัตโนมัติหลังปิด)",
                        "info",
                    ),
                )

                started_at = time.monotonic()
                last_cmd_at = started_at
                last_status_chk = started_at
                last_frame_at = started_at
                last_verify_done_chk = started_at
                max_life_sec = float(eff_ttl)

                while not stop_ev.is_set() and not self.stop_event.is_set():
                    now_m = time.monotonic()
                    if (now_m - started_at) >= max_life_sec:
                        final_status = "expired"
                        break
                    if not self.monitor.is_pid_alive(pid):
                        final_status = "resolved"
                        break
                    hwnd = self._find_hwnd_for_pid(pid)
                    if not hwnd:
                        final_status = "resolved"
                        break

                    # Auto-close session immediately once Roblox passes Security / joins the game
                    if (now_m - started_at) >= 3.0 and (now_m - last_verify_done_chk) >= 2.0:
                        last_verify_done_chk = now_m
                        cur_st_obj = self.tracked_states.get(username)
                        if (
                            cur_st_obj is not None
                            and cur_st_obj.status in ("online", "joining")
                            and not cur_st_obj.awaiting_verification
                        ):
                            final_status = "resolved"
                            break
                        try:
                            log_p = getattr(cur_st_obj, "log_path", None) if cur_st_obj else None
                            if not log_p:
                                log_p = self.monitor.resolve_log_for_pid(pid)
                            if log_p and not RobloxMonitor.is_log_awaiting_security_incremental(log_p):
                                final_status = "resolved"
                                break
                        except Exception:
                            pass

                    # Check if user closed session from web UI every ~4s
                    if (now_m - last_status_chk) >= 4.0:
                        last_status_chk = now_m
                        ok_st, cur_st, _ = self.account_client.get_verify_session_status(sid)
                        if ok_st and cur_st in ("resolved", "expired", "closed"):
                            final_status = cur_st
                            break

                    ok_cmd, cmds, _ = self.account_client.poll_verify_commands(sid)
                    need_refresh = False
                    if ok_cmd and cmds:
                        last_cmd_at = now_m
                        for cmd in cmds:
                            cid = str(cmd.get("id") or "")
                            act = str(cmd.get("action") or "").lower()
                            if act == "close":
                                self.account_client.ack_verify_command(cid, "done")
                                final_status = "closed"
                                stop_ev.set()
                                break
                            if act == "refresh":
                                self.account_client.ack_verify_command(cid, "done")
                                need_refresh = True
                                continue
                            if act in ("click", "drag", "hold"):
                                got_lock = self._physical_mouse_lock.acquire(timeout=3.0)
                                ok_in = False
                                if got_lock:
                                    try:
                                        ok_in, _err = send_window_input_norm(
                                            hwnd,
                                            act,
                                            float(cmd.get("x1") or 0.5),
                                            float(cmd.get("y1") or 0.5),
                                            float(cmd["x2"]) if cmd.get("x2") is not None else None,
                                            float(cmd["y2"]) if cmd.get("y2") is not None else None,
                                            int(cmd.get("duration_ms") or 0),
                                        )
                                    finally:
                                        self._physical_mouse_lock.release()
                                self.account_client.ack_verify_command(cid, "done" if ok_in else "error")
                                need_refresh = True
                            else:
                                self.account_client.ack_verify_command(cid, "error")

                    if stop_ev.is_set():
                        break

                    # Push fresh frame after user interaction or gently every 3.5s (2.2s for VIP) while active
                    vip_now = self.account_client.is_vip
                    frame_gap = 0.0 if need_refresh else ((2.2 if vip_now else 3.5) if (now_m - last_cmd_at) < 30.0 else 8.0)
                    if (now_m - last_frame_at) >= frame_gap:
                        b64_n, fw_n, fh_n, err_n = capture_window_jpeg_b64(hwnd, max_width=560, quality=68)
                        if not err_n and b64_n:
                            seq += 1
                            self.account_client.update_verify_frame(
                                sid, b64_n, fw_n, fh_n, seq, ttl_seconds=(1200 if vip_now else 600)
                            )
                            last_frame_at = time.monotonic()

                    # Adaptive polling: faster (0.6s) for VIP/Admin during active interaction, (0.9s) Standard
                    active_poll = 0.6 if vip_now else 0.9
                    poll_wait = active_poll if (time.monotonic() - last_cmd_at) < 25.0 else 2.5
                    stop_ev.wait(timeout=poll_wait)
            except Exception:
                try:
                    _send_verify_tg_once()
                except Exception:
                    pass
            finally:
                with self._remote_verify_lock:
                    cur = self._remote_verify_sessions.get(username)
                    if cur and cur.get("stop") is stop_ev:
                        self._remote_verify_sessions.pop(username, None)
                if session_id and self.account_client.is_logged_in:
                    try:
                        self.account_client.close_verify_session(session_id, status=final_status)
                    except Exception:
                        pass

        threading.Thread(target=_worker, daemon=True).start()

    def _ensure_gem_ocr_window_size(self) -> Tuple[int, int]:
        """Target size used temporarily for resize-on-scan Gem OCR (does not force-resize farm windows)."""
        self.var_gem_ocr_min_size.set("480x360")
        return 480, 360

    def _on_gem_ocr_toggle(self) -> None:
        enabled = self.var_gem_ocr_enabled.get()
        if enabled:
            w, h = self._ensure_gem_ocr_window_size()
            self._save_current_config()
            self.log(
                f"💎 เปิดโหมดอ่าน Gem (เพชรฟ้า) ทุก {self.config.gem_ocr_interval_min or 30} นาที — จอเล็กจะถูกขยายชั่วคราวเป็น {w}x{h} เฉพาะตอนสแกน แล้วคืนขนาดเดิมอัตโนมัติ",
                "success",
            )
            self._last_gem_scan_at = 0.0
        else:
            self._save_current_config()
            self.log("💎 ปิดโหมดอ่าน Gem (เพชรฟ้า) แล้ว", "info")

    def _collect_gem_scan_targets(self) -> List[Tuple[str, int, int]]:
        """Collect [(username, pid, hwnd), ...] for currently open Roblox windows."""
        procs = self.monitor.list_game_processes_with_userids(refresh_metadata=False)
        hwnd_by_pid: Dict[int, int] = {}
        for p in procs:
            if p.pid and p.hwnd:
                hwnd_by_pid[p.pid] = p.hwnd
        targets: List[Tuple[str, int, int]] = []
        seen_pids: set[int] = set()
        for username, st in list(self.tracked_states.items()):
            pid = st.pid if (st.pid and self.monitor.is_pid_alive(st.pid)) else None
            if not pid or pid in seen_pids:
                continue
            hwnd = hwnd_by_pid.get(pid)
            if not hwnd:
                continue
            seen_pids.add(pid)
            targets.append((username, pid, hwnd))
        return targets

    def _run_gem_ocr_cycle(self, manual: bool = False) -> None:
        if self._gem_scan_busy:
            if manual:
                self.log("💎 กำลังสแกน Gem รอบก่อนหน้าอยู่ กรุณารอสักครู่", "info")
            return
        self._gem_scan_busy = True
        self._last_gem_scan_at = time.monotonic()

        def _bg() -> None:
            try:
                targets = self._collect_gem_scan_targets()
                if not targets:
                    if manual:
                        self.root.after(0, lambda: self.log("💎 ยังไม่พบหน้าต่าง Roblox ที่เปิดอยู่สำหรับสแกน Gem", "info"))
                    return
                results = scan_windows_for_gems(targets, auto_close_popup=True, min_ocr_size=(480, 360))
                ok_rows = [r for r in results if r.ok and r.gem_value is not None]
                total_gems = sum(int(r.gem_value) for r in ok_rows if r.gem_value is not None)
                tg_lines: List[str] = []
                per_id_logs: List[Tuple[str, str]] = []
                err_labels = {
                    "minimized": "หน้าต่างถูกพับอยู่",
                    "blank_frame": "ภาพว่าง/ดำ",
                    "gem_not_found": "ไม่พบตัวเลข Gem",
                    "invalid_hwnd": "ไม่พบหน้าต่าง",
                    "print_window_failed": "จับภาพไม่สำเร็จ",
                }
                for r in results:
                    if r.ok and r.gem_value is not None:
                        disp = r.gem_text or format_gem_compact(r.gem_value)
                        self._gem_readings[r.username] = {
                            "value": int(r.gem_value),
                            "text": disp,
                            "updated_at": int(r.updated_at or time.time()),
                        }
                        tags = []
                        if r.popup_closed:
                            tags.append("ปิด Popup แล้ว")
                        if r.was_minimized:
                            tags.append("คืนจอจากพับชั่วคราว")
                        pop_note = f" ({' · '.join(tags)})" if tags else ""
                        tg_lines.append(f"• {r.username}: {disp} Gem{pop_note}")
                        per_id_logs.append((f"💎 [{r.username}] {disp} Gem{pop_note}", "info"))
                    else:
                        reason_th = err_labels.get(r.error, r.error or "ไม่พบเลข")
                        pop_note = " | ปิด Popup แล้ว" if r.popup_closed else ""
                        raw_hint = f" | raw='{r.raw_text}'" if r.raw_text else ""
                        tg_lines.append(f"• {r.username}: อ่านไม่สำเร็จ ({reason_th})")
                        per_id_logs.append((f"⚠️ [{r.username}] อ่าน Gem ไม่สำเร็จ ({reason_th}){pop_note}{raw_hint}", "warn"))

                summary_txt = f"อ่านได้ {len(ok_rows)}/{len(results)} จอ | รวม {total_gems:,} ({format_gem_compact(total_gems)}) Gem"

                def _emit_logs(s=summary_txt, rows=per_id_logs, has_ok=bool(ok_rows)) -> None:
                    self.log(f"💎 [Gem OCR] {s}", "success" if has_ok else "warn")
                    for line, lvl in rows:
                        self.log(line, lvl)

                self.root.after(0, _emit_logs)
                if self.config.telegram_enabled and tg_lines:
                    self.telegram.notify_gem_report(
                        f"สรุปยอด Gem (เพชรฟ้า) — {len(ok_rows)}/{len(results)} จอ",
                        tg_lines,
                        footer=f"รวมทั้งหมด: {total_gems:,} ({format_gem_compact(total_gems)})",
                    )
                if ok_rows and self.account_client.is_logged_in and self.account_client.is_vip:
                    try:
                        dev_id, dev_label = self._get_farm_device_identity()
                        v_sum = sum(int(v) for v in self._per_account_verify_counts.values())
                        self.account_client.push_gem_history(
                            device_id=dev_id,
                            device_label=dev_label,
                            total_gems=total_gems,
                            account_count=len(ok_rows),
                            verify_total=v_sum,
                        )
                    except Exception:
                        pass
            except Exception as exc:
                msg = str(exc)[:140]
                self.root.after(0, lambda m=msg: self.log(f"⚠️ [Gem OCR] สแกนไม่สำเร็จ: {m}", "warn"))
            finally:
                self._gem_scan_busy = False

        threading.Thread(target=_bg, daemon=True).start()

    def scan_gems_now(self) -> None:
        self._ensure_gem_ocr_window_size()
        self.log("💎 เริ่มสแกนเลข Gem (เพชรฟ้า) จากทุกหน้าต่าง Roblox ด้วย PrintWindow + OCR...", "info")
        self._run_gem_ocr_cycle(manual=True)

    def _on_gem_interval_change(self) -> None:
        raw = self.var_gem_ocr_interval.get().strip()
        if raw == "15":
            if not self._require_saas_login("💎 สแกน Gem OCR ทุก 15 นาที (VIP)"):
                self.var_gem_ocr_interval.set("30")
                return
            if not self.account_client.is_vip:
                self.var_gem_ocr_interval.set("30")
                messagebox.showinfo(
                    "ฟีเจอร์ VIP Add-on",
                    "การสแกน Gem OCR ทุก 15 นาทีเป็นฟีเจอร์สำหรับ VIP ใช้ได้ทุกฟีเจอร์ (+49 บาท/เดือน) ครับ\n"
                    "สามารถอัปเกรดแยกจาก Serial Key ได้ที่หน้า 'เติมวันใช้งาน' บนเว็บครับ",
                )
                return
        self._save_current_config()

    def open_vip_shift_groups_dialog(self) -> None:
        """Phase 2 VIP / Admin: Assign custom Night Mode hours per account (e.g. '23-7', '1-9')."""
        if not self._require_saas_login("👑 กลุ่มพัก Night Mode รายไอดี (VIP)"):
            return
        if not self.account_client.is_vip:
            self.account_client.refresh_vip_status()
        if not self.account_client.is_vip:
            messagebox.showinfo(
                "ฟีเจอร์ VIP Add-on",
                "การตั้ง Night Mode / Shift Rotation แยกกลุ่มไอดีเป็นฟีเจอร์สำหรับ VIP ใช้ได้ทุกฟีเจอร์ (+49 บาท/เดือน) ครับ\n"
                "สามารถเปิดใช้งานแยกจาก Serial Key ได้ที่หน้า 'เติมวันใช้งาน' บนเว็บครับ",
            )
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("👑 กลุ่มพัก Night Mode รายไอดี (VIP)")
        dlg.configure(bg=BG_CARD)
        dlg.geometry("460x420")
        dlg.transient(self.root)

        tk.Label(
            dlg,
            text="👑 ตั้งช่วงเวลาพัก Night Mode แยกตามไอดี (รูปแบบ เช่น 23-7 หรือ 1-9)\nเว้นว่าง = ใช้เวลาหลักของเครื่อง",
            font=(UI_FONT, 9, "bold"),
            fg="#FCD34D",
            bg=BG_CARD,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(12, 6))

        wrap = tk.Frame(dlg, bg=BG_CARD)
        wrap.pack(fill="both", expand=True, padx=14, pady=4)
        canvas = tk.Canvas(wrap, bg=BG_CARD, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
        inner_f = tk.Frame(canvas, bg=BG_CARD)
        inner_f.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner_f, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        vars_map: Dict[str, tk.StringVar] = {}
        names = [a.username for a in self.accounts] or list(self.tracked_states.keys())
        if not names:
            tk.Label(inner_f, text="ยังไม่มีรายการไอดี", fg=FG_MUTED, bg=BG_CARD, font=(UI_FONT, 9)).pack(pady=10)
        for u in names:
            r = tk.Frame(inner_f, bg=BG_CARD)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=u, width=22, anchor="w", fg=FG_TEXT, bg=BG_CARD, font=(UI_FONT, 9)).pack(side="left")
            v = tk.StringVar(value=str((self.config.vip_shift_groups or {}).get(u) or ""))
            vars_map[u] = v
            self._make_entry(r, v, width=10).pack(side="left", padx=6)

        def _save_groups() -> None:
            new_map: Dict[str, str] = {}
            for u, v in vars_map.items():
                txt = v.get().strip()
                if txt and "-" in txt:
                    try:
                        ps, pe = txt.split("-", 1)
                        sh = max(0, min(23, int(ps.strip())))
                        eh = max(0, min(23, int(pe.strip())))
                        new_map[u] = f"{sh}-{eh}"
                    except Exception:
                        continue
            self.config.vip_shift_groups = new_map
            self._save_current_config()
            self.log(f"👑 บันทึกกลุ่มพัก Night Mode รายไอดีแล้ว ({len(new_map)} ไอดี)", "success")
            dlg.destroy()

        btn_bar = tk.Frame(dlg, bg=BG_CARD)
        btn_bar.pack(fill="x", padx=14, pady=10)
        self._make_btn(btn_bar, "บันทึก", _save_groups, bg=ACCENT_GREEN, hover=ACCENT_GREEN_HOVER, padx=14, pady=5).pack(side="left")
        self._make_btn(btn_bar, "ปิด", dlg.destroy, bg=BG_INPUT, hover=BG_HOVER, padx=14, pady=5).pack(side="right")

    def _schedule_gem_ocr(self) -> None:
        try:
            if self.var_gem_ocr_enabled.get() and not self._gem_scan_busy:
                raw_min = int(self.config.gem_ocr_interval_min or 30)
                if raw_min < 30 and not self.account_client.is_vip:
                    raw_min = 30
                interval_sec = max(300.0, float(raw_min) * 60.0)
                now = time.monotonic()
                if self._last_gem_scan_at == 0.0:
                    # Wait 60s after app startup before first auto scan so windows finish loading
                    self._last_gem_scan_at = now - interval_sec + 60.0
                elif (now - self._last_gem_scan_at) >= interval_sec:
                    self._run_gem_ocr_cycle(manual=False)
        except Exception:
            pass
        self.root.after(15000, self._schedule_gem_ocr)

    def _on_close(self) -> None:
        try:
            self.monitor.uncloak_all_roblox_windows()
        except Exception:
            pass
        if (
            self.account_client.is_logged_in
            and self.var_live_monitor.get()
            and not self._farm_table_missing
        ):
            try:
                accounts_snap = [a.username for a in self.accounts]
                payload, _ = self._build_farm_telemetry_snapshot(
                    accounts_snap,
                    self.config.selected_game_name or "",
                    self.config.ram_place_id or "",
                    run_mode_override="offline",
                )
                threading.Thread(
                    target=lambda p=payload: self.account_client.push_farm_heartbeat(p),
                    daemon=True,
                ).start()
                time.sleep(0.15)
            except Exception:
                pass
        self.stop_event.set()
        self._stop_all_remote_verify_sessions(status="closed")
        self._save_current_config()
        self.telegram.close()
        self.root.destroy()


def _safe_clear_topmost(root: tk.Tk) -> None:
    try:
        if root.winfo_exists():
            root.attributes("-topmost", False)
    except Exception:
        pass


def _ensure_main_window_visible(root: tk.Tk, allow_topmost_pulse: bool = True) -> None:
    """Guarantee the main Tkinter window is mapped, un-minimized, on-screen, and visible."""
    import sys

    try:
        root.update_idletasks()
        root.deiconify()
        try:
            root.state("zoomed")
        except Exception:
            pass
        root.lift()
        if allow_topmost_pulse:
            try:
                root.attributes("-topmost", True)
                root.after(180, lambda: _safe_clear_topmost(root))
            except Exception:
                pass
        if sys.platform == "win32":
            import ctypes

            u32 = ctypes.windll.user32
            hwnd = u32.GetParent(root.winfo_id()) or root.winfo_id()
            if hwnd:
                if u32.IsIconic(hwnd):
                    u32.ShowWindow(hwnd, 9)   # SW_RESTORE
                u32.ShowWindow(hwnd, 3)       # SW_SHOWMAXIMIZED
                u32.BringWindowToTop(hwnd)
                u32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def main() -> None:
    import sys
    import traceback
    from pathlib import Path

    enable_dpi_awareness()
    if "--install-ram" in sys.argv:
        try:
            idx = sys.argv.index("--install-ram")
            target_dir = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else str(get_bundled_ram_dir())
            cfg = load_config()
            # Skip redundant GitHub download if user already has a valid RAM folder configured
            if cfg.ram_folder and (Path(cfg.ram_folder) / "Roblox Account Manager.exe").is_file():
                return
            target_path = Path(target_dir)
            if not (target_path / "Roblox Account Manager.exe").is_file():
                repo = normalize_github_repo(cfg.ram_github_repo)
                rel = fetch_latest_ram_release(repo)
                target_path = install_or_update_ram(str(target_path), rel)
            if (target_path / "Roblox Account Manager.exe").is_file():
                cfg.ram_folder = str(target_path)
                save_config(cfg)
        except Exception:
            pass
        return

    if "--check" in sys.argv:
        root = tk.Tk()
        root.withdraw()
        RobloxRejoinerApp(root)
        root.update()
        root.destroy()
        return

    try:
        root = tk.Tk()
        app_inst = RobloxRejoinerApp(root)
        _ensure_main_window_visible(root, allow_topmost_pulse=True)
        # Re-assert visibility after installer exits / Windows foreground lock settles
        root.after(450, lambda: _ensure_main_window_visible(root, allow_topmost_pulse=False))
        # Non-blocking startup License Key & expiry verification
        if app_inst.license_client.is_enforced:
            root.after(600, lambda: app_inst._verify_license_async(prompt_if_invalid=True))
        root.mainloop()
    except Exception:
        err_text = traceback.format_exc()
        try:
            log_file = get_config_dir() / "error.log"
            log_file.write_text(err_text, encoding="utf-8")
        except Exception:
            pass
        try:
            err_root = tk.Tk()
            err_root.withdraw()
            messagebox.showerror("SAAS - Roblox Smart Auto-rejoin & Account System Error", err_text)
            err_root.destroy()
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
