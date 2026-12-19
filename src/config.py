"""Persistent JSON configuration for standalone Roblox Auto Rejoiner."""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List


_CONFIG_LOCK = threading.Lock()


APP_NAME = "RobloxAutoRejoiner"
APP_VERSION = "1.4.31"


def sanitize_place_id(raw: str) -> str:
    """Keep digits only and collapse accidental double-paste (e.g. '1278...1278...')."""
    s = "".join(ch for ch in (raw or "").strip() if ch.isdigit())
    if len(s) >= 12 and len(s) % 2 == 0:
        half = len(s) // 2
        if s[:half] == s[half:]:
            s = s[:half]
    return s


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset path for both PyInstaller (.exe) and source runs."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


def get_app_install_dir() -> Path:
    """Return the directory where the application executable (or repo) is installed."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundled_ram_dir() -> Path:
    """Return the default RAM subfolder inside the application's installation directory."""
    return get_app_install_dir() / "Roblox Account Manager"


def get_config_dir() -> Path:
    """Return writable per-user AppData config folder (safe when installed in Program Files)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        cfg_dir = Path(appdata) / APP_NAME
    else:
        cfg_dir = Path.home() / f".{APP_NAME.lower()}"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    return cfg_dir


CONFIG_PATH = get_config_dir() / "config.json"


def auto_detect_ram_folder() -> str:
    """Search common locations on Windows for Roblox Account Manager.exe."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    managed_dir = (
        Path(local_app) / "RobloxAutoRejoiner" / "ram"
        if local_app
        else Path.home() / "AppData" / "Local" / "RobloxAutoRejoiner" / "ram"
    )
    user_home = Path.home()
    candidates = [
        get_bundled_ram_dir(),
        managed_dir,
        Path(r"D:\Roblox.Account.Manager"),
        Path(r"D:\Roblox Account Manager"),
        Path(r"C:\Roblox.Account.Manager"),
        Path(r"C:\Roblox Account Manager"),
        user_home / "Desktop" / "Roblox Account Manager",
        user_home / "Desktop" / "Roblox.Account.Manager",
        user_home / "Downloads" / "Roblox Account Manager",
        user_home / "Downloads" / "Roblox.Account.Manager",
    ]
    for folder in candidates:
        if (folder / "Roblox Account Manager.exe").is_file():
            return str(folder)
    return ""


@dataclass
class AppConfig:
    ram_folder: str = ""
    auto_launch_ram: bool = True
    ram_github_repo: str = "ic3w0lf22/roblox-account-manager"
    ram_hidden_mode: bool = False
    ram_use_webserver: bool = False
    selected_usernames: List[str] = field(default_factory=list)
    action: str = "Join Server"           # "Join Server", "Follow", or "MainJoinOthersFollow"
    main_account_username: str = ""       # Main account that joins first before alts Follow
    ram_place_id: str = ""                # Optional Place ID auto-filled into RAM
    ram_job_id: str = ""                  # Optional Job ID / Private Server Link auto-filled into RAM
    click_mode: str = "real_click"        # "real_click" or "background"
    delay_between_accounts: float = 30.0  # seconds between accounts (default 30s to prevent 403/Human Verification bursts)
    select_to_click_delay: float = 0.5   # seconds between clicking username and clicking button
    pid_wait_timeout: float = 60.0       # seconds to wait for PID / Security / game load before reopening
    loop_minutes: int = 30
    loop_seconds: int = 0
    run_immediately_on_loop: bool = True
    restore_cursor: bool = True

    # Close old Roblox window settings
    close_old_before_rejoin: bool = True
    close_old_scope: str = "per_account"  # "per_account" or "all_before_round"

    # Auto-disconnect detection (Watchdog) settings
    watchdog_check_interval: float = 60.0  # seconds between health checks
    watchdog_teleport_grace: float = 12.0  # seconds to allow in-game teleports
    watchdog_detect_hung: bool = True      # detect frozen / Not Responding window
    watchdog_launch_initial: bool = True   # launch all selected accounts when starting watchdog

    # Low-resolution / RAM saver settings
    auto_resize_windows: bool = True
    window_width: int = 480
    window_height: int = 360
    windows_per_row: int = 5
    auto_trim_ram: bool = True
    ram_trim_min_pct: int = 75  # Only trim working set when system RAM >= this % (reduces SSD stutter)
    auto_minimize_windows: bool = False
    stealth_hide_windows: bool = False
    auto_mute_audio: bool = False

    # Telegram notifications
    telegram_enabled: bool = False
    telegram_notify_mode: str = "all"  # "all", "error_and_verify", "verify_only"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_silent_normal: bool = True  # Send non-verify/non-error messages silently
    telegram_mini_app_name: str = ""     # Optional BotFather /newapp short name for Group/Channel Mini App link
    pc_alert_sound_enabled: bool = True  # Play Windows alert chime on Verification

    # Anti-AFK & Macro / Auto-Click settings
    safe_anti_ban_mode: bool = True
    night_mode_enabled: bool = False
    night_mode_start_hour: int = 23        # 0..23 local hour
    night_mode_end_hour: int = 7           # 0..23 local hour
    night_mode_mute_pc_alert: bool = True  # Mute Windows Beep during Night Mode
    anti_ban_preset: str = "safe"          # "normal", "safe" (default), "stealth", or "custom"
    anti_ban_jitter_pct: int = 20          # ±% random time jitter (5..40)
    anti_ban_rejoin_cooldown_sec: int = 45 # per-account rejoin cooldown (15..300s)
    anti_ban_burst_max: int = 3            # max rejoins per account in 15 min (2..10)
    anti_ban_burst_pause_min: int = 10     # pause minutes when burst limit hit (2..60)
    panic_brake_enabled: bool = True       # Global Panic Brake on multi-ban / 529 storm
    panic_ban_threshold: int = 2           # stop all if >= N new bans within 1 hour
    panic_error529_threshold: int = 3      # pause all 10 min if >= N Error 529/429 in 10 min
    randomize_launch_order: bool = True    # shuffle launch order each round (keep main first in Follow mode)
    human_break_enabled: bool = False      # periodic break/sleep schedule like a real player
    human_break_work_hours: float = 6.0    # continuous farming hours before taking a break
    human_break_rest_minutes: int = 30     # break duration in minutes (±15% jitter)
    shift_rotation_enabled: bool = False   # rotate batches of accounts automatically (e.g. 20 IDs -> 10 per shift)
    shift_max_concurrent: int = 10         # max concurrent accounts per shift
    shift_duration_hours: float = 4.0      # hours per shift before rotating
    staggered_interleaved_rotation: bool = False  # Stealth: log off / rotate IDs one-by-one interleaved instead of all at once
    anti_afk_enabled: bool = False
    anti_afk_interval_sec: int = 600
    macro_enabled: bool = False
    macro_interval_sec: int = 30
    macro_click_mode: str = "real_click"   # "real_click" or "background"
    macro_curved_mouse: bool = True        # human-like Bezier curved mouse movement in Macro
    macro_points: List[dict] = field(default_factory=list)
    random_screen_click_enabled: bool = False
    random_screen_click_interval_sec: int = 120
    banned_usernames: Dict[str, str] = field(default_factory=dict)

    # Live Farm Monitor & Gem OCR settings
    gem_ocr_enabled: bool = False
    gem_ocr_interval_min: int = 30
    gem_ocr_min_size: str = "480x360"  # Used for temporary resize-on-scan when window is smaller
    auto_close_popup_enabled: bool = False  # Off by default to avoid PrintWindow lag in Macro/Random Click
    remote_verify_enabled: bool = True  # On-demand Supabase RLS snapshot + Telegram link (0 overhead when idle)
    vip_shift_groups: Dict[str, str] = field(default_factory=dict)  # Phase 2 VIP: username -> "HH-HH" Night Mode override

    # SaaS License / Auto-Updater / Web Live Farm Monitor
    license_key: str = ""
    license_api_url: str = "https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev"
    live_monitor_enabled: bool = False  # Opt-in: saves Supabase Free quota at 1,000+ users

    # Learned mapping of Roblox Username -> numeric UserID (prevents duplicate launches)
    username_userids: dict = field(default_factory=dict)

    # Recently picked / user-added Roblox games [{"name": "...", "place_id": "..."}]
    saved_games: List[dict] = field(default_factory=list)
    # Cached Top-20 most played Roblox games [{"name": "...", "place_id": "...", "player_count": ..., "rank": 1}]
    top_games_cache: List[dict] = field(default_factory=list)
    # Explicitly remembered selected game name paired with ram_place_id
    selected_game_name: str = ""


def load_config() -> AppConfig:
    cfg = AppConfig()
    if not CONFIG_PATH.exists():
        cfg.ram_folder = auto_detect_ram_folder()
        return cfg

    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw.get("ram_folder"), str):
            cfg.ram_folder = raw["ram_folder"].strip()
        if not cfg.ram_folder:
            cfg.ram_folder = auto_detect_ram_folder()
        if isinstance(raw.get("auto_launch_ram"), bool):
            cfg.auto_launch_ram = raw["auto_launch_ram"]
        if isinstance(raw.get("selected_usernames"), list):
            cfg.selected_usernames = [str(u) for u in raw["selected_usernames"]]
        if raw.get("action") in ("Join Server", "Follow", "MainJoinOthersFollow"):
            cfg.action = raw["action"]
        if isinstance(raw.get("main_account_username"), str):
            cfg.main_account_username = raw["main_account_username"].strip()
        if isinstance(raw.get("ram_place_id"), str):
            cfg.ram_place_id = sanitize_place_id(raw["ram_place_id"])
        if isinstance(raw.get("ram_job_id"), str):
            cfg.ram_job_id = raw["ram_job_id"].strip()
        if raw.get("click_mode") in ("real_click", "background"):
            cfg.click_mode = raw["click_mode"]
        if isinstance(raw.get("delay_between_accounts"), (int, float)):
            cfg.delay_between_accounts = max(0.0, float(raw["delay_between_accounts"]))
        if isinstance(raw.get("select_to_click_delay"), (int, float)):
            cfg.select_to_click_delay = max(0.0, float(raw["select_to_click_delay"]))
        if isinstance(raw.get("pid_wait_timeout"), (int, float)):
            cfg.pid_wait_timeout = max(10.0, float(raw["pid_wait_timeout"]))
        if isinstance(raw.get("loop_minutes"), (int, float)):
            cfg.loop_minutes = max(0, int(raw["loop_minutes"]))
        if isinstance(raw.get("loop_seconds"), (int, float)):
            cfg.loop_seconds = max(0, min(59, int(raw["loop_seconds"])))
        if isinstance(raw.get("run_immediately_on_loop"), bool):
            cfg.run_immediately_on_loop = raw["run_immediately_on_loop"]
        if isinstance(raw.get("restore_cursor"), bool):
            cfg.restore_cursor = raw["restore_cursor"]
        if isinstance(raw.get("close_old_before_rejoin"), bool):
            cfg.close_old_before_rejoin = raw["close_old_before_rejoin"]
        if raw.get("close_old_scope") in ("per_account", "all_before_round"):
            cfg.close_old_scope = raw["close_old_scope"]
        if isinstance(raw.get("watchdog_check_interval"), (int, float)):
            cfg.watchdog_check_interval = max(2.0, float(raw["watchdog_check_interval"]))
        if isinstance(raw.get("watchdog_teleport_grace"), (int, float)):
            cfg.watchdog_teleport_grace = max(0.0, float(raw["watchdog_teleport_grace"]))
        if isinstance(raw.get("watchdog_detect_hung"), bool):
            cfg.watchdog_detect_hung = raw["watchdog_detect_hung"]
        if isinstance(raw.get("watchdog_launch_initial"), bool):
            cfg.watchdog_launch_initial = raw["watchdog_launch_initial"]
        if isinstance(raw.get("auto_resize_windows"), bool):
            cfg.auto_resize_windows = raw["auto_resize_windows"]
        if isinstance(raw.get("window_width"), (int, float)):
            cfg.window_width = max(200, int(raw["window_width"]))
        if isinstance(raw.get("window_height"), (int, float)):
            cfg.window_height = max(150, int(raw["window_height"]))
        if isinstance(raw.get("windows_per_row"), (int, float)):
            cfg.windows_per_row = max(1, min(20, int(raw["windows_per_row"])))
        if isinstance(raw.get("auto_trim_ram"), bool):
            cfg.auto_trim_ram = raw["auto_trim_ram"]
        if isinstance(raw.get("ram_trim_min_pct"), (int, float)):
            cfg.ram_trim_min_pct = max(0, min(98, int(raw["ram_trim_min_pct"])))
        if isinstance(raw.get("auto_minimize_windows"), bool):
            cfg.auto_minimize_windows = raw["auto_minimize_windows"]
        if isinstance(raw.get("stealth_hide_windows"), bool):
            cfg.stealth_hide_windows = raw["stealth_hide_windows"]
        if isinstance(raw.get("auto_mute_audio"), bool):
            cfg.auto_mute_audio = raw["auto_mute_audio"]
        if isinstance(raw.get("telegram_enabled"), bool):
            cfg.telegram_enabled = raw["telegram_enabled"]
        if raw.get("telegram_notify_mode") in ("all", "error_and_verify", "verify_only"):
            cfg.telegram_notify_mode = raw["telegram_notify_mode"]
        if isinstance(raw.get("telegram_bot_token"), str):
            cfg.telegram_bot_token = raw["telegram_bot_token"].strip()
        if isinstance(raw.get("telegram_chat_id"), str):
            cfg.telegram_chat_id = raw["telegram_chat_id"].strip()
        if isinstance(raw.get("telegram_silent_normal"), bool):
            cfg.telegram_silent_normal = raw["telegram_silent_normal"]
        if isinstance(raw.get("telegram_mini_app_name"), str):
            m_raw = raw["telegram_mini_app_name"].strip()
            if "t.me/" in m_raw.lower():
                m_raw = m_raw.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
            cfg.telegram_mini_app_name = m_raw.strip("/")[:64]
        if isinstance(raw.get("pc_alert_sound_enabled"), bool):
            cfg.pc_alert_sound_enabled = raw["pc_alert_sound_enabled"]
        if isinstance(raw.get("gem_ocr_enabled"), bool):
            cfg.gem_ocr_enabled = raw["gem_ocr_enabled"]
        if isinstance(raw.get("gem_ocr_interval_min"), (int, float)):
            cfg.gem_ocr_interval_min = max(5, min(120, int(raw["gem_ocr_interval_min"])))
        if raw.get("gem_ocr_min_size") in ("320x240", "480x360"):
            cfg.gem_ocr_min_size = raw["gem_ocr_min_size"]
        if isinstance(raw.get("auto_close_popup_enabled"), bool):
            cfg.auto_close_popup_enabled = raw["auto_close_popup_enabled"]
        if isinstance(raw.get("remote_verify_enabled"), bool):
            cfg.remote_verify_enabled = raw["remote_verify_enabled"]
        if isinstance(raw.get("vip_shift_groups"), dict):
            cleaned_shifts: Dict[str, str] = {}
            for k, v in raw["vip_shift_groups"].items():
                ks = str(k or "").strip()
                vs = str(v or "").strip()
                if ks and vs and "-" in vs:
                    cleaned_shifts[ks] = vs[:16]
            cfg.vip_shift_groups = cleaned_shifts
        if isinstance(raw.get("safe_anti_ban_mode"), bool):
            cfg.safe_anti_ban_mode = raw["safe_anti_ban_mode"]
        if isinstance(raw.get("night_mode_enabled"), bool):
            cfg.night_mode_enabled = raw["night_mode_enabled"]
        if isinstance(raw.get("night_mode_start_hour"), (int, float)):
            cfg.night_mode_start_hour = max(0, min(23, int(raw["night_mode_start_hour"])))
        if isinstance(raw.get("night_mode_end_hour"), (int, float)):
            cfg.night_mode_end_hour = max(0, min(23, int(raw["night_mode_end_hour"])))
        if isinstance(raw.get("night_mode_mute_pc_alert"), bool):
            cfg.night_mode_mute_pc_alert = raw["night_mode_mute_pc_alert"]
        if raw.get("anti_ban_preset") in ("normal", "safe", "stealth", "custom"):
            cfg.anti_ban_preset = raw["anti_ban_preset"]
        if isinstance(raw.get("anti_ban_jitter_pct"), (int, float)):
            cfg.anti_ban_jitter_pct = max(5, min(40, int(raw["anti_ban_jitter_pct"])))
        if isinstance(raw.get("anti_ban_rejoin_cooldown_sec"), (int, float)):
            cfg.anti_ban_rejoin_cooldown_sec = max(15, min(300, int(raw["anti_ban_rejoin_cooldown_sec"])))
        if isinstance(raw.get("anti_ban_burst_max"), (int, float)):
            cfg.anti_ban_burst_max = max(2, min(10, int(raw["anti_ban_burst_max"])))
        if isinstance(raw.get("anti_ban_burst_pause_min"), (int, float)):
            cfg.anti_ban_burst_pause_min = max(2, min(60, int(raw["anti_ban_burst_pause_min"])))
        if isinstance(raw.get("panic_brake_enabled"), bool):
            cfg.panic_brake_enabled = raw["panic_brake_enabled"]
        if isinstance(raw.get("panic_ban_threshold"), (int, float)):
            cfg.panic_ban_threshold = max(1, min(10, int(raw["panic_ban_threshold"])))
        if isinstance(raw.get("panic_error529_threshold"), (int, float)):
            cfg.panic_error529_threshold = max(2, min(20, int(raw["panic_error529_threshold"])))
        if isinstance(raw.get("randomize_launch_order"), bool):
            cfg.randomize_launch_order = raw["randomize_launch_order"]
        if isinstance(raw.get("human_break_enabled"), bool):
            cfg.human_break_enabled = raw["human_break_enabled"]
        if isinstance(raw.get("human_break_work_hours"), (int, float)):
            cfg.human_break_work_hours = max(0.5, min(24.0, float(raw["human_break_work_hours"])))
        if isinstance(raw.get("human_break_rest_minutes"), (int, float)):
            cfg.human_break_rest_minutes = max(5, min(240, int(raw["human_break_rest_minutes"])))
        if isinstance(raw.get("shift_rotation_enabled"), bool):
            cfg.shift_rotation_enabled = raw["shift_rotation_enabled"]
        if isinstance(raw.get("shift_max_concurrent"), (int, float)):
            cfg.shift_max_concurrent = max(1, min(50, int(raw["shift_max_concurrent"])))
        if isinstance(raw.get("shift_duration_hours"), (int, float)):
            cfg.shift_duration_hours = max(0.5, min(24.0, float(raw["shift_duration_hours"])))
        if isinstance(raw.get("staggered_interleaved_rotation"), bool):
            cfg.staggered_interleaved_rotation = raw["staggered_interleaved_rotation"]
        elif cfg.anti_ban_preset == "stealth":
            cfg.staggered_interleaved_rotation = True
        if isinstance(raw.get("macro_curved_mouse"), bool):
            cfg.macro_curved_mouse = raw["macro_curved_mouse"]
        if isinstance(raw.get("random_screen_click_enabled"), bool):
            cfg.random_screen_click_enabled = raw["random_screen_click_enabled"]
        if isinstance(raw.get("random_screen_click_interval_sec"), (int, float)):
            cfg.random_screen_click_interval_sec = max(15, min(3600, int(raw["random_screen_click_interval_sec"])))
        if isinstance(raw.get("banned_usernames"), dict):
            cfg.banned_usernames = {
                str(k): str(v)[:120] for k, v in raw["banned_usernames"].items() if k
            }
        if isinstance(raw.get("anti_afk_enabled"), bool):
            cfg.anti_afk_enabled = raw["anti_afk_enabled"]
        if isinstance(raw.get("anti_afk_interval_sec"), (int, float)):
            cfg.anti_afk_interval_sec = max(15, min(1140, int(raw["anti_afk_interval_sec"])))
        if isinstance(raw.get("macro_enabled"), bool):
            cfg.macro_enabled = raw["macro_enabled"]
        if isinstance(raw.get("macro_interval_sec"), (int, float)):
            cfg.macro_interval_sec = max(2, min(3600, int(raw["macro_interval_sec"])))
        if raw.get("macro_click_mode") in ("background", "real_click"):
            cfg.macro_click_mode = raw["macro_click_mode"]
        if isinstance(raw.get("macro_points"), list):
            valid_pts: List[dict] = []
            for pt in raw["macro_points"]:
                if not isinstance(pt, dict):
                    continue
                act = str(pt.get("action") or "click")
                if act == "key":
                    key_name = str(pt.get("key") or "Space").strip()
                    valid_pts.append({
                        "action": "key",
                        "key": key_name,
                        "label": str(pt.get("label") or f"Key: {key_name}").strip(),
                        "delay_ms": max(50, min(5000, int(pt.get("delay_ms") or 200))),
                    })
                else:
                    try:
                        rx = max(0.0, min(1.0, float(pt.get("rx", 0.5))))
                        ry = max(0.0, min(1.0, float(pt.get("ry", 0.5))))
                    except (TypeError, ValueError):
                        continue
                    valid_pts.append({
                        "action": "click",
                        "rx": round(rx, 4),
                        "ry": round(ry, 4),
                        "label": str(pt.get("label") or f"คลิก ({int(rx*100)}%, {int(ry*100)}%)").strip(),
                        "delay_ms": max(50, min(5000, int(pt.get("delay_ms") or 250))),
                    })
            cfg.macro_points = valid_pts[:30]
        if isinstance(raw.get("license_key"), str):
            cfg.license_key = raw["license_key"].strip().upper()
        if isinstance(raw.get("license_api_url"), str) and raw["license_api_url"].strip():
            cfg.license_api_url = raw["license_api_url"].strip().rstrip("/")
        if isinstance(raw.get("username_userids"), dict):
            uid_counts: dict = {}
            cleaned = {str(k): str(v) for k, v in raw["username_userids"].items() if k and v}
            for v in cleaned.values():
                uid_counts[v] = uid_counts.get(v, 0) + 1
            cfg.username_userids = {k: v for k, v in cleaned.items() if uid_counts.get(v, 0) == 1}
        if isinstance(raw.get("saved_games"), list):
            seen_g = set()
            valid_games: List[dict] = []
            for item in raw["saved_games"]:
                if not isinstance(item, dict):
                    continue
                g_name = str(item.get("name") or "").strip()
                g_pid = sanitize_place_id(str(item.get("place_id") or ""))
                if g_name and g_pid and g_pid not in seen_g:
                    seen_g.add(g_pid)
                    valid_games.append({"name": g_name, "place_id": g_pid})
            cfg.saved_games = valid_games[:50]
        if isinstance(raw.get("top_games_cache"), list):
            seen_t = set()
            valid_top: List[dict] = []
            for idx, item in enumerate(raw["top_games_cache"], start=1):
                if not isinstance(item, dict):
                    continue
                g_name = str(item.get("name") or "").strip()
                g_pid = sanitize_place_id(str(item.get("place_id") or ""))
                p_cnt = int(item.get("player_count") or 0)
                if g_name and g_pid and g_pid not in seen_t:
                    seen_t.add(g_pid)
                    valid_top.append(
                        {"name": g_name, "place_id": g_pid, "player_count": p_cnt, "rank": int(item.get("rank") or idx)}
                    )
            cfg.top_games_cache = valid_top[:20]
        if isinstance(raw.get("selected_game_name"), str):
            cfg.selected_game_name = raw["selected_game_name"].strip()
        if isinstance(raw.get("ram_github_repo"), str) and raw["ram_github_repo"].strip():
            cfg.ram_github_repo = raw["ram_github_repo"].strip()
        if isinstance(raw.get("ram_hidden_mode"), bool):
            cfg.ram_hidden_mode = raw["ram_hidden_mode"]
        if isinstance(raw.get("ram_use_webserver"), bool):
            cfg.ram_use_webserver = raw["ram_use_webserver"]
        return cfg
    except Exception:
        cfg.ram_folder = auto_detect_ram_folder()
        return cfg


def save_config(cfg: AppConfig) -> None:
    payload = json.dumps(asdict(cfg), ensure_ascii=False, indent=2)
    with _CONFIG_LOCK:
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.{threading.get_ident()}.tmp")
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(tmp_path, CONFIG_PATH)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)  # type: ignore[possibly-undefined]
            except Exception:
                pass
