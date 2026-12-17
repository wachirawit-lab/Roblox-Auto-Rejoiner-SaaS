"""Managed Roblox Account Manager (RAM) installer, GitHub updater, INI settings, and WebServer helper."""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


DEFAULT_RAM_GITHUB_REPO = "ic3w0lf22/roblox-account-manager"
RAM_EXE_NAME = "Roblox Account Manager.exe"
RAM_RELEASE_META_FILE = ".ram_release.json"

# Files that store user accounts, encryption, settings, and theme — NEVER overwrite on update!
PROTECTED_RAM_FILENAMES = {
    "accountdata.json",
    "accountdata.json.backup",
    "accountcontroldata.json",
    "ramsettings.ini",
    "ramtheme.ini",
    "recentgames.json",
}

DEFAULT_RAM_SETTINGS_INI = """[General]
CheckForUpdates=false
AccountJoinDelayMS=2500
DisableAgingAlert=false
SavePasswords=true
ServerRegionFormat=<city>, <countryCode>
MaxRecentGames=5
ShuffleChoosesLowestServer=true
ShufflePageCount=5
AutoCookieRefresh=true
AutoCloseLastProcess=false
ShowPresence=true
PresenceUpdateRate=30
UnlockFPS=false
MaxFPSValue=120
UseCefSharpBrowser=false
EnableMultiRbx=true
HideRbxAlert=true
ShuffleJobId=false
HideUsernames=false

[Developer]
DevMode=false
EnableWebServer=false

[WebServer]
WebServerPort=7963
AllowGetCookie=false
AllowGetAccounts=true
AllowLaunchAccount=true
AllowAccountEditing=false
EveryRequestRequiresPassword=false
AllowExternalConnections=false
"""


def get_default_managed_ram_dir() -> Path:
    """Return default writable directory for Managed RAM (inside app install dir if writable, else %LOCALAPPDATA%)."""
    import sys

    app_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )
    bundled = app_dir / "Roblox Account Manager"
    try:
        bundled.mkdir(parents=True, exist_ok=True)
        probe = bundled / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return bundled
    except Exception:
        pass

    local = os.environ.get("LOCALAPPDATA", "")
    base = Path(local) if local else (Path.home() / "AppData" / "Local")
    return base / "RobloxAutoRejoiner" / "ram"


def normalize_github_repo(raw: str) -> str:
    """
    Convert user input into 'owner/repo' slug.
    Accepts 'ic3w0lf22/roblox-account-manager', full GitHub URLs, or release URLs.
    """
    txt = (raw or "").strip().strip("/")
    if not txt:
        return DEFAULT_RAM_GITHUB_REPO
    m = re.search(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", txt, re.IGNORECASE)
    if m:
        slug = m.group(1)
    elif re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", txt):
        slug = txt
    else:
        return DEFAULT_RAM_GITHUB_REPO
    if slug.lower().endswith(".git"):
        slug = slug[:-4]
    return slug


def normalize_ram_version(ver: str) -> str:
    v = (ver or "").strip().lstrip("vV")
    # Collapse trailing ".0" on 4-part Windows FileVersion like "3.7.2.0" -> "3.7.2"
    parts = v.split(".")
    if len(parts) == 4 and parts[3] == "0":
        v = ".".join(parts[:3])
    return v


def compare_ram_versions(a: str, b: str) -> int:
    """Return 1 if a > b, -1 if a < b, 0 if equal."""
    def _nums(s: str) -> Tuple[int, ...]:
        m = re.findall(r"\d+", normalize_ram_version(s))
        vals = [int(x) for x in m[:4]]
        while len(vals) < 4:
            vals.append(0)
        return tuple(vals)

    ta, tb = _nums(a), _nums(b)
    if ta > tb:
        return 1
    if ta < tb:
        return -1
    return 0


def get_pe_file_version(exe_path: Path) -> str:
    """Read Windows PE FileVersion via version.dll (pure ctypes, zero subprocess)."""
    if not exe_path.is_file():
        return ""
    try:
        version_dll = ctypes.WinDLL("version", use_last_error=True)
        version_dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        version_dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        version_dll.GetFileVersionInfoW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        version_dll.GetFileVersionInfoW.restype = wintypes.BOOL
        version_dll.VerQueryValueW.argtypes = [
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
        ]
        version_dll.VerQueryValueW.restype = wintypes.BOOL
        dummy = wintypes.DWORD(0)
        size = version_dll.GetFileVersionInfoSizeW(str(exe_path), ctypes.byref(dummy))
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not version_dll.GetFileVersionInfoW(str(exe_path), 0, size, buf):
            return ""

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", wintypes.DWORD),
                ("dwStrucVersion", wintypes.DWORD),
                ("dwFileVersionMS", wintypes.DWORD),
                ("dwFileVersionLS", wintypes.DWORD),
                ("dwProductVersionMS", wintypes.DWORD),
                ("dwProductVersionLS", wintypes.DWORD),
                ("dwFileFlagsMask", wintypes.DWORD),
                ("dwFileFlags", wintypes.DWORD),
                ("dwFileOS", wintypes.DWORD),
                ("dwFileType", wintypes.DWORD),
                ("dwFileSubtype", wintypes.DWORD),
                ("dwFileDateMS", wintypes.DWORD),
                ("dwFileDateLS", wintypes.DWORD),
            ]

        ptr = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if not version_dll.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return ""
        if not ptr.value or length.value < ctypes.sizeof(VS_FIXEDFILEINFO):
            return ""
        info = VS_FIXEDFILEINFO.from_address(ptr.value)
        ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
        ver = f"{(ms >> 16) & 0xFFFF}.{ms & 0xFFFF}.{(ls >> 16) & 0xFFFF}.{ls & 0xFFFF}"
        return normalize_ram_version(ver)
    except Exception:
        return ""


def get_installed_ram_info(ram_folder: str) -> Dict[str, str]:
    """Return {'installed': '1'|'', 'version': '3.7.2', 'exe': '...', 'repo': '...'}."""
    folder = Path(ram_folder) if ram_folder and ram_folder.strip() else None
    if folder and folder.is_file():
        folder = folder.parent
    exe = (folder / RAM_EXE_NAME) if folder else None
    if not exe or not exe.is_file():
        return {"installed": "", "version": "", "exe": "", "repo": ""}

    ver = get_pe_file_version(exe)
    repo = ""
    meta_path = folder / RAM_RELEASE_META_FILE
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8", errors="ignore"))
            if not ver and meta.get("version"):
                ver = normalize_ram_version(str(meta["version"]))
            repo = str(meta.get("repo") or "")
        except Exception:
            pass
    return {"installed": "1", "version": ver, "exe": str(exe), "repo": repo}


@dataclass
class RAMReleaseInfo:
    repo: str
    version: str
    tag_name: str
    asset_name: str
    download_url: str
    asset_size: int = 0
    release_notes: str = ""
    html_url: str = ""


def fetch_latest_ram_release(repo_input: str = DEFAULT_RAM_GITHUB_REPO, timeout: float = 12.0) -> RAMReleaseInfo:
    """Query GitHub Releases API for the latest Roblox Account Manager release."""
    repo = normalize_github_repo(repo_input)
    headers = {
        "User-Agent": "RobloxAutoRejoiner/1.1",
        "Accept": "application/vnd.github+json",
    }

    data = None
    for endpoint in (
        f"https://api.github.com/repos/{repo}/releases/latest",
        f"https://api.github.com/repos/{repo}/releases?per_page=1",
    ):
        try:
            req = urllib.request.Request(endpoint, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                parsed = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if isinstance(parsed, list):
                if parsed:
                    data = parsed[0]
                    break
            elif isinstance(parsed, dict) and parsed.get("tag_name"):
                data = parsed
                break
        except Exception as exc:
            last_err = exc
    else:
        raise RuntimeError(f"ไม่สามารถเช็ก Release จาก GitHub ({repo}): {last_err}")

    if not data:
        raise RuntimeError(f"ไม่พบข้อมูล Release บน GitHub ({repo})")

    assets = data.get("assets") or []
    picked = None
    for asset in assets:
        name = (asset.get("name") or "").lower()
        if name.endswith(".zip"):
            picked = asset
            break
    if not picked:
        for asset in assets:
            name = (asset.get("name") or "").lower()
            if name.endswith(".exe"):
                picked = asset
                break
    if not picked or not picked.get("browser_download_url"):
        raise RuntimeError(f"Release {data.get('tag_name')} ไม่มีไฟล์ .zip หรือ .exe ให้ดาวน์โหลด")

    tag = str(data.get("tag_name") or "").strip()
    return RAMReleaseInfo(
        repo=repo,
        version=normalize_ram_version(tag),
        tag_name=tag,
        asset_name=str(picked.get("name") or "ram.zip"),
        download_url=str(picked["browser_download_url"]),
        asset_size=int(picked.get("size") or 0),
        release_notes=str(data.get("body") or "").strip(),
        html_url=str(data.get("html_url") or f"https://github.com/{repo}/releases"),
    )


def install_or_update_ram(
    target_folder: str,
    release: RAMReleaseInfo,
    stop_ram_cb: Optional[Callable[[], None]] = None,
    progress_cb: Optional[Callable[[str, int, int], None]] = None,
) -> Path:
    """
    Download and install/update Roblox Account Manager into `target_folder`,
    safely backing up and preserving all AccountData.json / RAMSettings.ini user files.
    """
    dest_dir = Path(target_folder) if (target_folder and target_folder.strip()) else get_default_managed_ram_dir()
    if dest_dir.is_file():
        dest_dir = dest_dir.parent
    dest_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="ram_upd_") as tmp_str:
        tmp_dir = Path(tmp_str)
        archive_path = tmp_dir / release.asset_name

        # 1. Download asset with progress callback
        req = urllib.request.Request(
            release.download_url,
            headers={"User-Agent": "RobloxAutoRejoiner/1.1"},
        )
        with urllib.request.urlopen(req, timeout=45.0) as resp:
            total = int(resp.headers.get("Content-Length") or release.asset_size or 0)
            downloaded = 0
            with archive_path.open("wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb("downloading", downloaded, total)

        if progress_cb:
            progress_cb("extracting", 0, 0)

        # 2. Stop running RAM process before replacing files
        if stop_ram_cb:
            stop_ram_cb()
            time.sleep(0.8)

        # 3. Backup existing protected user files
        backup_dir = tmp_dir / "user_backup"
        backup_dir.mkdir(exist_ok=True)
        if dest_dir.is_dir():
            for child in dest_dir.iterdir():
                if child.is_file() and child.name.lower() in PROTECTED_RAM_FILENAMES:
                    shutil.copy2(child, backup_dir / child.name)

        # 4. Extract zip or copy single exe into dest_dir (never overwriting protected user files)
        if archive_path.suffix.lower() == ".zip":
            stage_dir = tmp_dir / "stage"
            stage_dir.mkdir(exist_ok=True)
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(stage_dir)

            entries = [p for p in stage_dir.iterdir()]
            src_root = entries[0] if (len(entries) == 1 and entries[0].is_dir()) else stage_dir

            for root_p, dirs, files in os.walk(src_root):
                rel = Path(root_p).relative_to(src_root)
                out_sub = dest_dir / rel
                out_sub.mkdir(parents=True, exist_ok=True)
                for fn in files:
                    src_f = Path(root_p) / fn
                    dst_f = out_sub / fn
                    if rel == Path(".") and fn.lower() in PROTECTED_RAM_FILENAMES and dst_f.exists():
                        continue
                    shutil.copy2(src_f, dst_f)
        else:
            shutil.copy2(archive_path, dest_dir / RAM_EXE_NAME)

        # 5. Restore backups if any were missing + ensure default RAMSettings.ini for fresh installs
        for bk in backup_dir.iterdir():
            dst_bk = dest_dir / bk.name
            if not dst_bk.exists():
                shutil.copy2(bk, dst_bk)

        ini_path = dest_dir / "RAMSettings.ini"
        if not ini_path.is_file():
            ini_path.write_text(DEFAULT_RAM_SETTINGS_INI, encoding="utf-8")

        meta_path = dest_dir / RAM_RELEASE_META_FILE
        meta_path.write_text(
            json.dumps(
                {
                    "version": release.version,
                    "tag_name": release.tag_name,
                    "repo": release.repo,
                    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    exe_out = dest_dir / RAM_EXE_NAME
    if not exe_out.is_file():
        raise RuntimeError(f"ติดตั้งเสร็จแล้วแต่ไม่พบไฟล์ {RAM_EXE_NAME} ใน {dest_dir}")
    return dest_dir


@dataclass
class RAMSettingsData:
    enable_multi_rbx: bool = True
    auto_close_last_process: bool = False
    auto_cookie_refresh: bool = True
    save_passwords: bool = True
    hide_usernames: bool = False
    hide_rbx_alert: bool = True
    check_for_updates: bool = False
    unlock_fps: bool = False
    max_fps_value: int = 120
    account_join_delay_ms: int = 2500
    shuffle_job_id: bool = False
    use_cefsharp_browser: bool = False
    enable_webserver: bool = False
    webserver_port: int = 7963
    allow_launch_account: bool = True
    allow_get_accounts: bool = True
    every_request_requires_password: bool = False
    allow_external_connections: bool = False


def _parse_ini_sections(text: str) -> List[Tuple[str, List[str]]]:
    sections: List[Tuple[str, List[str]]] = []
    current_sec = ""
    current_lines: List[str] = []
    for ln in text.splitlines():
        m = re.match(r"^\s*\[([^\]]+)\]\s*$", ln)
        if m:
            sections.append((current_sec, current_lines))
            current_sec = m.group(1).strip()
            current_lines = []
        else:
            current_lines.append(ln)
    sections.append((current_sec, current_lines))
    return sections


def _read_ini_kv(text: str) -> Dict[Tuple[str, str], str]:
    kv: Dict[Tuple[str, str], str] = {}
    sec = ""
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith(";") or s.startswith("#"):
            continue
        m = re.match(r"^\[([^\]]+)\]$", s)
        if m:
            sec = m.group(1).strip().lower()
            continue
        if "=" in s:
            k, v = s.split("=", 1)
            kv[(sec, k.strip().lower())] = v.strip()
    return kv


def load_ram_settings(ram_folder: str) -> RAMSettingsData:
    cfg = RAMSettingsData()
    folder = Path(ram_folder) if ram_folder and ram_folder.strip() else None
    if not folder or not (folder / "RAMSettings.ini").is_file():
        return cfg

    try:
        kv = _read_ini_kv((folder / "RAMSettings.ini").read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return cfg

    def _b(sec: str, key: str, default: bool) -> bool:
        val = kv.get((sec.lower(), key.lower()))
        if val is None:
            return default
        return val.lower() in ("true", "1", "yes")

    def _i(sec: str, key: str, default: int) -> int:
        val = kv.get((sec.lower(), key.lower()))
        if val is None:
            return default
        try:
            return int(float(val))
        except Exception:
            return default

    cfg.enable_multi_rbx = _b("General", "EnableMultiRbx", True)
    cfg.auto_close_last_process = _b("General", "AutoCloseLastProcess", False)
    cfg.auto_cookie_refresh = _b("General", "AutoCookieRefresh", True)
    cfg.save_passwords = _b("General", "SavePasswords", True)
    cfg.hide_usernames = _b("General", "HideUsernames", False)
    cfg.hide_rbx_alert = _b("General", "HideRbxAlert", True)
    cfg.check_for_updates = _b("General", "CheckForUpdates", False)
    cfg.unlock_fps = _b("General", "UnlockFPS", False)
    cfg.max_fps_value = max(15, min(999, _i("General", "MaxFPSValue", 120)))
    cfg.account_join_delay_ms = max(0, min(30000, _i("General", "AccountJoinDelayMS", 2500)))
    cfg.shuffle_job_id = _b("General", "ShuffleJobId", False)
    cfg.use_cefsharp_browser = _b("General", "UseCefSharpBrowser", False)

    cfg.enable_webserver = _b("Developer", "EnableWebServer", False)
    cfg.webserver_port = max(1024, min(65535, _i("WebServer", "WebServerPort", 7963)))
    cfg.allow_launch_account = _b("WebServer", "AllowLaunchAccount", True)
    cfg.allow_get_accounts = _b("WebServer", "AllowGetAccounts", True)
    cfg.every_request_requires_password = _b("WebServer", "EveryRequestRequiresPassword", False)
    cfg.allow_external_connections = _b("WebServer", "AllowExternalConnections", False)
    return cfg


def save_ram_settings_ini(ram_folder: str, data: RAMSettingsData) -> Path:
    """Safely update known keys in RAMSettings.ini while preserving all existing sections/keys."""
    folder = Path(ram_folder)
    if folder.is_file():
        folder = folder.parent
    folder.mkdir(parents=True, exist_ok=True)
    ini_path = folder / "RAMSettings.ini"
    raw = ini_path.read_text(encoding="utf-8", errors="ignore") if ini_path.is_file() else DEFAULT_RAM_SETTINGS_INI

    updates: Dict[str, Dict[str, str]] = {
        "General": {
            "EnableMultiRbx": "true" if data.enable_multi_rbx else "false",
            "AutoCloseLastProcess": "true" if data.auto_close_last_process else "false",
            "AutoCookieRefresh": "true" if data.auto_cookie_refresh else "false",
            "SavePasswords": "true" if data.save_passwords else "false",
            "HideUsernames": "true" if data.hide_usernames else "false",
            "HideRbxAlert": "true" if data.hide_rbx_alert else "false",
            "CheckForUpdates": "true" if data.check_for_updates else "false",
            "UnlockFPS": "true" if data.unlock_fps else "false",
            "MaxFPSValue": str(max(15, min(999, int(data.max_fps_value)))),
            "AccountJoinDelayMS": str(max(0, min(30000, int(data.account_join_delay_ms)))),
            "ShuffleJobId": "true" if data.shuffle_job_id else "false",
            "UseCefSharpBrowser": "true" if data.use_cefsharp_browser else "false",
        },
        "Developer": {
            "EnableWebServer": "true" if data.enable_webserver else "false",
        },
        "WebServer": {
            "WebServerPort": str(max(1024, min(65535, int(data.webserver_port)))),
            "AllowLaunchAccount": "true" if data.allow_launch_account else "false",
            "AllowGetAccounts": "true" if data.allow_get_accounts else "false",
            "EveryRequestRequiresPassword": "true" if data.every_request_requires_password else "false",
            "AllowExternalConnections": "true" if data.allow_external_connections else "false",
        },
    }

    parsed = _parse_ini_sections(raw)
    sec_order: List[str] = []
    sec_lines: Dict[str, List[str]] = {}
    for sec_name, lines in parsed:
        if not sec_name and not lines:
            continue
        if sec_name not in sec_lines:
            sec_order.append(sec_name)
            sec_lines[sec_name] = list(lines)
        else:
            sec_lines[sec_name].extend(lines)

    for sec_name, kv_map in updates.items():
        if sec_name not in sec_lines:
            sec_order.append(sec_name)
            sec_lines[sec_name] = []

        lines = sec_lines[sec_name]
        lower_to_canonical = {k.lower(): k for k in kv_map}
        seen = set()
        new_lines: List[str] = []
        for ln in lines:
            stripped = ln.strip()
            if "=" in stripped and not stripped.startswith(";") and not stripped.startswith("#"):
                k_part = stripped.split("=", 1)[0].strip()
                canon = lower_to_canonical.get(k_part.lower())
                if canon:
                    new_lines.append(f"{canon}={kv_map[canon]}")
                    seen.add(canon)
                    continue
            new_lines.append(ln)

        missing = [f"{k}={v}" for k, v in kv_map.items() if k not in seen]
        if missing:
            # Insert before trailing blank lines
            while new_lines and not new_lines[-1].strip():
                new_lines.pop()
            new_lines.extend(missing)
            new_lines.append("")
        sec_lines[sec_name] = new_lines

    out_chunks: List[str] = []
    for sec_name in sec_order:
        if sec_name:
            out_chunks.append(f"[{sec_name}]")
        out_chunks.extend(sec_lines[sec_name])
        if out_chunks and out_chunks[-1].strip():
            out_chunks.append("")

    ini_path.write_text("\r\n".join(out_chunks).rstrip() + "\r\n", encoding="utf-8")
    return ini_path


def ping_ram_webserver(port: int = 7963, timeout: float = 1.5) -> bool:
    """Check whether RAM's local HTTP WebServer is alive on localhost."""
    try:
        url = f"http://127.0.0.1:{int(port)}/GetAccountsJson"
        req = urllib.request.Request(url, headers={"User-Agent": "RobloxAutoRejoiner/1.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except Exception:
        return False


def launch_via_ram_webserver(
    username: str,
    place_id: str = "",
    job_id: str = "",
    follow_userid: str = "",
    port: int = 7963,
    timeout: float = 6.0,
) -> Tuple[bool, str]:
    """
    Launch a Roblox account through RAM's localhost WebServer API (zero GUI focus/mouse needed).
    Note: Private Server share links (?code=...) should still use Win32 Join Server or resolved JobId.
    """
    if follow_userid:
        params = {
            "Account": username,
            "PlaceId": follow_userid,
            "FollowUser": "true",
        }
    else:
        if not place_id:
            return False, "ไม่มี Place ID สำหรับส่งคำสั่งผ่าน RAM WebServer"
        params = {
            "Account": username,
            "PlaceId": place_id,
        }
        if job_id:
            params["JobId"] = job_id

    qs = urllib.parse.urlencode(params)
    url = f"http://127.0.0.1:{int(port)}/LaunchAccount?{qs}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "RobloxAutoRejoiner/1.1"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="ignore").strip()
            low = body.lower()
            if resp.status == 200 and "invalid" not in low and "not allowed" not in low and "error" not in low:
                return True, body or "OK"
            return False, body or f"HTTP {resp.status}"
    except Exception as exc:
        return False, str(exc)
