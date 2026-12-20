"""Roblox process management, old-window closing, and automatic disconnect detection."""

from __future__ import annotations

import ctypes
import json
import os
import random
import re
import shutil
import string
import struct
import subprocess
import threading
import time
import urllib.request
import winreg
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


# Win32 Constants
PROCESS_TERMINATE = 0x0001
PROCESS_VM_READ = 0x0010
PROCESS_SET_QUOTA = 0x0100
PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
STILL_ACTIVE = 259
GWL_EXSTYLE_CLOAK = -20
WS_EX_LAYERED_CLOAK = 0x00080000
WS_EX_TRANSPARENT_CLOAK = 0x00000020
WS_EX_TOOLWINDOW_CLOAK = 0x00000080
WS_EX_APPWINDOW_CLOAK = 0x00040000
LWA_ALPHA_CLOAK = 0x00000002
SW_SHOW = 5
SW_SHOWMINNOACTIVE = 7
SW_RESTORE = 9
WM_CLOSE = 0x0010
SPI_GETWORKAREA = 0x0030
HWND_TOPMOST = ctypes.c_void_p(-1)
HWND_NOTOPMOST = ctypes.c_void_p(-2)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
CREATE_NO_WINDOW = 0x08000000

ROBLOX_GAME_EXES = {"robloxplayerbeta.exe", "windows10universal.exe"}
RAM_EXE_NAME = "roblox account manager.exe"


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class PROCESS_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Reserved1", ctypes.c_void_p),
        ("PebBaseAddress", ctypes.c_void_p),
        ("Reserved2", ctypes.c_void_p * 2),
        ("UniqueProcessId", ctypes.c_void_p),
        ("Reserved3", ctypes.c_void_p),
    ]


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", ctypes.c_uint16),
        ("MaximumLength", ctypes.c_uint16),
        ("_pad", ctypes.c_uint32),
        ("Buffer", ctypes.c_uint64),
    ]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class MIB_UDPROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("dwLocalAddr", ctypes.c_uint32),
        ("dwLocalPort", ctypes.c_uint32),
        ("dwOwningPid", ctypes.c_uint32),
    ]


class MIB_UDP6ROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("ucLocalAddr", ctypes.c_ubyte * 16),
        ("dwLocalScopeId", ctypes.c_uint32),
        ("dwLocalPort", ctypes.c_uint32),
        ("dwOwningPid", ctypes.c_uint32),
    ]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
psapi = ctypes.WinDLL("psapi", use_last_error=True)
iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)

ENUM_WND_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.EnumWindows.argtypes = [ENUM_WND_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL

user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND

user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL

user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL

user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL

user32.IsHungAppWindow.argtypes = [wintypes.HWND]
user32.IsHungAppWindow.restype = wintypes.BOOL

user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL

user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL

user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND

user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND

user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT

user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
user32.mouse_event.restype = None

kernel32.GetProcessTimes.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
    ctypes.POINTER(wintypes.FILETIME),
]
kernel32.GetProcessTimes.restype = wintypes.BOOL

psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

iphlpapi.GetExtendedUdpTable.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_uint32),
    wintypes.BOOL,
    wintypes.ULONG,
    ctypes.c_int,
    wintypes.ULONG,
]
iphlpapi.GetExtendedUdpTable.restype = wintypes.DWORD

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE

kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL

kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL

kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL

kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.restype = wintypes.BOOL

kernel32.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
kernel32.SetProcessWorkingSetSize.restype = wintypes.BOOL

kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.SetPriorityClass.restype = wintypes.BOOL

kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL

ntdll.NtQueryInformationProcess.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_ulong,
    ctypes.POINTER(ctypes.c_ulong),
]
ntdll.NtQueryInformationProcess.restype = ctypes.c_long


# Security / human verification prompt patterns (must wait for human, never auto-close or bypass)
SECURITY_CHALLENGE_PATTERNS = [
    re.compile(r'"feature"\s*:\s*"challengeDisplayed"', re.IGNORECASE),
    re.compile(r'"feature"\s*:\s*"challengePageLoaded"', re.IGNORECASE),
    re.compile(r'"feature"\s*:\s*"challengeInitialized"', re.IGNORECASE),
    re.compile(r'"feature"\s*:\s*"challengeParsed"', re.IGNORECASE),
]

CHALLENGE_COMPLETED_PATTERNS = [
    re.compile(r'"feature"\s*:\s*"challengeCompleted"', re.IGNORECASE),
]

CHALLENGE_FAILED_PATTERNS = [
    re.compile(r'"feature"\s*:\s*"(?:challengeInvalidated|challengeFailed)"', re.IGNORECASE),
    re.compile(r"CaptchaV2\s+verification\s+failed", re.IGNORECASE),
]

# Pattern proving Roblox closed itself because another Roblox instance launched without Multi-Roblox mutex
SINGLETON_KICK_PATTERN = re.compile(
    r"\[FLog::WndProcessCheck\]\s*WindowsAppReloadTelemetry\s+EventWaitResultUpdate",
    re.IGNORECASE,
)

# Log patterns indicating the Roblox account itself is banned / moderated / deleted
BANNED_ACCOUNT_PATTERNS = [
    re.compile(r"account\s+has\s+been\s+(?:deleted|banned|terminated|moderated|suspended)", re.IGNORECASE),
    re.compile(r"(?:you\s+have\s+been|permanently)\s+banned", re.IGNORECASE),
    re.compile(r'"isBanned"\s*:\s*true', re.IGNORECASE),
    re.compile(r"moderated\s+account|account\s+deleted", re.IGNORECASE),
    re.compile(r"(?:403|unauthorized).*(?:banned|terminated|moderated)", re.IGNORECASE),
]

# Pattern for SignalR / WebSocket 401 Unauthorized loops (logged-out zombie Roblox windows)
AUTH_401_LOOP_PATTERN = re.compile(
    r"(?:SignalRCoreError|WebSocketTraceError).*401\s+Unauthorized",
    re.IGNORECASE,
)

# Log patterns indicating immediate disconnect/error dialog (not a normal in-game teleport)
FATAL_DISCONNECT_PATTERNS = [
    re.compile(r"ErrorPrompt", re.IGNORECASE),
    re.compile(r"Client\s+has\s+been\s+disconnected\s+with\s+reason\s*:", re.IGNORECASE),
    re.compile(r"Lost\s+connection\s+with\s+reason\s*:", re.IGNORECASE),
    re.compile(r"GuiMessage.*(?:disconnect|error\s*code|kicked|lost connection|same account|idle)", re.IGNORECASE),
    re.compile(r"(?:Error\s*Code|รหัสข้อผิดพลาด)\s*[:：]?\s*(?:266|267|268|271|272|273|274|275|276|277|278|279|280|291|524|529|769|770|771|772|773)\b", re.IGNORECASE),
    re.compile(r"raiseTeleportInitFailedEvent:.*(?:Unauthorized|Restricted|Failure|GameEnded|GameFull|773)", re.IGNORECASE),
    re.compile(r"place\s+that\s+is\s+restricted", re.IGNORECASE),
    re.compile(r"User\s+does\s+not\s+have\s+access\s+to\s+this\s+reserved\s+server", re.IGNORECASE),
    re.compile(r"Not\s+authorized\s+to\s+join\s+this\s+experience", re.IGNORECASE),
    re.compile(r"You\s+(?:were|have been)\s+kicked", re.IGNORECASE),
    re.compile(r"Same\s+account\s+launched", re.IGNORECASE),
    re.compile(r"Your\s+save\s+was\s+updated\s+from\s+another\s+server", re.IGNORECASE),
    re.compile(r"Nothing\s+is\s+lost\s*-\s*please\s+rejoin", re.IGNORECASE),
    re.compile(r"Disconnected\s+from\s+(?:the\s+)?game", re.IGNORECASE),
    re.compile(r"Lost\s+connection\s+to\s+the\s+game\s+server", re.IGNORECASE),
    re.compile(r"idle\s+for\s+20\s+minutes", re.IGNORECASE),
    re.compile(r"Server\s+has\s+shut\s+down", re.IGNORECASE),
    re.compile(r"leaveUGCGameInternal", re.IGNORECASE),
    # reason: 285 occurs routinely during normal in-game teleports (doTeleport); treat only non-285 reasons as immediate fatal
    re.compile(r"Sending\s+disconnect\s+with\s+reason\s*:\s*(?!285\b)\d+", re.IGNORECASE),
]

# Soft disconnect patterns (can also occur briefly during in-game teleports)
SOFT_DISCONNECT_PATTERNS = [
    re.compile(r"\[DFLog::NetworkClient\]\s*Client:Disconnect", re.IGNORECASE),
    re.compile(r"Sending\s+disconnect\s+with\s+reason\s*:\s*285\b", re.IGNORECASE),
    re.compile(r"\[FLog::Network\]\s*NetworkClient:Remove", re.IGNORECASE),
    re.compile(r"\[FLog::Network\]\s*Replicator destroyed", re.IGNORECASE),
    re.compile(r"\[DFLog::MegaReplicatorLogDisconnectCleanUpLog\]\s*Destroying MegaReplicator", re.IGNORECASE),
]

# Pattern for extracting Roblox numeric UserID from game log
USERID_PATTERN = re.compile(r"userid:(\d+)", re.IGNORECASE)

# Reconnected / teleport succeeded patterns (cancels pending soft disconnect & clears security prompt)
CONNECTED_PATTERNS = [
    re.compile(r"\[DFLog::NetworkClient\]\s*Connection accepted", re.IGNORECASE),
    re.compile(r"\[FLog::Network\]\s*Replicator created", re.IGNORECASE),
]


@dataclass
class RobloxProcessInfo:
    pid: int
    name: str
    hwnd: Optional[int] = None
    is_tray: bool = False
    log_path: Optional[Path] = None
    crash_handler_pid: Optional[int] = None
    userid: Optional[str] = None


@dataclass
class AccountMonitorState:
    username: str
    userid: Optional[str] = None
    pid: Optional[int] = None
    log_path: Optional[Path] = None
    log_offset: int = 0
    launched_at: float = 0.0
    last_rejoin_at: float = 0.0
    pending_disconnect_at: Optional[float] = None
    pending_reason: str = ""
    hung_since: Optional[float] = None
    awaiting_verification: bool = False
    verification_notified: bool = False
    verify_started_at: Optional[float] = None
    challenge_completed_at: Optional[float] = None
    needs_security_rejoin: bool = False
    closed_by_singleton_conflict: bool = False
    auth_expired: bool = False
    banned_in_session: bool = False
    status: str = "idle"           # idle, joining, online, checking, verify, disconnected, banned
    status_detail: str = "พร้อม"
    rejoin_count: int = 0
    rejoin_timestamps: List[float] = field(default_factory=list)
    burst_cooldown_until: float = 0.0


class RobloxMonitor:
    """Tracks running Roblox game clients, closes old windows, and detects disconnects."""

    def __init__(self) -> None:
        self._tray_cache: Dict[int, bool] = {}
        self._cloaked_windows: Dict[int, Tuple[int, int, int, int, int]] = {}
        self._log_cache: Dict[int, Path] = {}
        self._crash_handler_cache: Dict[int, int] = {}
        self._pid_userid_cache: Dict[int, str] = {}
        self._last_meta_refresh: float = 0.0

    def cache_pid_userid(self, pid: Optional[int], userid: Optional[str]) -> None:
        if pid and userid:
            self._pid_userid_cache[int(pid)] = str(userid)

    @staticmethod
    def get_logs_dir() -> Path:
        local = os.environ.get("LOCALAPPDATA", "")
        return Path(local) / "Roblox" / "logs"

    @staticmethod
    def get_global_settings_path() -> Path:
        local = os.environ.get("LOCALAPPDATA", "")
        return Path(local) / "Roblox" / "GlobalBasicSettings_13.xml"

    @classmethod
    def apply_lowest_graphics_settings(
        cls, fps_cap: int = 5, mute_audio: bool = False
    ) -> Tuple[bool, str]:
        """
        Set Roblox official GlobalBasicSettings_13.xml to lowest graphics quality (level 1),
        windowed mode, and optional FPS cap / mute to minimize RAM and VRAM usage.
        Creates a one-time .backup file before modifying.
        """
        xml_path = cls.get_global_settings_path()
        if not xml_path.is_file():
            return False, f"ไม่พบไฟล์ {xml_path} (กรุณาเปิด Roblox อย่างน้อย 1 ครั้งก่อน)"

        backup_path = xml_path.with_suffix(".xml.backup")
        content = xml_path.read_text(encoding="utf-8", errors="ignore")
        if not backup_path.exists():
            backup_path.write_text(content, encoding="utf-8")

        replacements = [
            (r'(<token\s+name="SavedQualityLevel">)\s*-?\d+\s*(</token>)', r"\g<1>1\g<2>"),
            (r'(<int\s+name="GraphicsQualityLevel">)\s*-?\d+\s*(</int>)', r"\g<1>1\g<2>"),
            (r'(<bool\s+name="Fullscreen">)\s*(?:true|false)\s*(</bool>)', r"\g<1>false\g<2>"),
            (r'(<bool\s+name="StartMaximized">)\s*(?:true|false)\s*(</bool>)', r"\g<1>false\g<2>"),
            (r'(<int\s+name="FramerateCap">)\s*-?\d+\s*(</int>)', rf"\g<1>{int(fps_cap)}\g<2>"),
        ]
        if mute_audio:
            replacements.extend(
                [
                    (r'(<float\s+name="MasterVolume">)\s*[0-9.]+\s*(</float>)', r"\g<1>0\g<2>"),
                    (r'(<float\s+name="MasterVolumeStudio">)\s*[0-9.]+\s*(</float>)', r"\g<1>0\g<2>"),
                    (r'(<float\s+name="PartyVoiceVolume">)\s*[0-9.]+\s*(</float>)', r"\g<1>0\g<2>"),
                    (r'(<float\s+name="VoiceChatVolume">)\s*[0-9.]+\s*(</float>)', r"\g<1>0\g<2>"),
                ]
            )

        updated = content
        for pat, rep in replacements:
            updated = re.sub(pat, rep, updated, flags=re.IGNORECASE)

        xml_path.write_text(updated, encoding="utf-8")
        muted_live = cls.set_all_roblox_mute(True) if mute_audio else 0
        fps_note = f"FPS Cap={fps_cap}" if fps_cap > 0 else "FPS=ปกติ"
        mute_note = f", ปิดเสียง (XML + ปิดเสียงสด {muted_live} จอ)" if mute_audio else ""
        return (
            True,
            f"ปรับกราฟิก Roblox เป็นระดับต่ำสุด (Level 1, Windowed, {fps_note}{mute_note}) เรียบร้อยแล้ว",
        )

    @classmethod
    def set_all_roblox_mute(cls, mute: bool = True, target_pids: Optional[Set[int]] = None) -> int:
        """
        Mute or unmute ALL running Roblox client windows (both game music and sound effects)
        via Windows Core Audio WASAPI ISimpleAudioVolume across every active output device.
        Returns the number of audio sessions updated.
        """
        pids = target_pids if target_pids is not None else {pid for pid, _ in cls._snapshot_roblox_pids()}
        if not pids:
            return 0

        import uuid

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

            @classmethod
            def from_str(cls_g, s: str) -> "_GUID":
                u = uuid.UUID(s)
                return cls_g(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

        def _com_call(obj_ptr: ctypes.c_void_p, idx: int, restype, *arg_pairs):
            vtbl = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[t for t, _ in arg_pairs])
            return proto(vtbl[idx])(obj_ptr, *[v for _, v in arg_pairs])

        clsid_enum = _GUID.from_str("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
        iid_enum = _GUID.from_str("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        iid_mgr2 = _GUID.from_str("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        iid_ctl2 = _GUID.from_str("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        iid_vol = _GUID.from_str("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")

        ole32 = ctypes.windll.ole32
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoCreateInstance.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        ole32.CoCreateInstance.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
        hr_init = ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED
        did_init = hr_init in (0, 1)  # S_OK or S_FALSE

        updated_sessions = 0
        enum_ptr = ctypes.c_void_p()
        dev_coll = ctypes.c_void_p()
        try:
            hr = ole32.CoCreateInstance(
                ctypes.byref(clsid_enum),
                None,
                23,  # CLSCTX_ALL
                ctypes.byref(iid_enum),
                ctypes.byref(enum_ptr),
            )
            if hr != 0 or not enum_ptr.value:
                return 0

            # IMMDeviceEnumerator::EnumAudioEndpoints (vtbl[3]): eRender=0, DEVICE_STATE_ACTIVE=1
            hr = _com_call(
                enum_ptr,
                3,
                ctypes.c_long,
                (ctypes.c_int, 0),
                (wintypes.DWORD, 1),
                (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(dev_coll)),
            )
            if hr != 0 or not dev_coll.value:
                return 0

            dev_count = wintypes.UINT(0)
            _com_call(dev_coll, 3, ctypes.c_long, (ctypes.POINTER(wintypes.UINT), ctypes.byref(dev_count)))

            mute_flag = 1 if mute else 0
            vol_level = ctypes.c_float(0.0 if mute else 1.0)
            for d_idx in range(dev_count.value):
                dev_ptr = ctypes.c_void_p()
                mgr_ptr = ctypes.c_void_p()
                ses_enum = ctypes.c_void_p()
                try:
                    if _com_call(dev_coll, 4, ctypes.c_long, (wintypes.UINT, d_idx), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(dev_ptr))) != 0 or not dev_ptr.value:
                        continue
                    if _com_call(
                        dev_ptr,
                        3,
                        ctypes.c_long,
                        (ctypes.POINTER(_GUID), ctypes.byref(iid_mgr2)),
                        (wintypes.DWORD, 23),
                        (ctypes.c_void_p, None),
                        (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(mgr_ptr)),
                    ) != 0 or not mgr_ptr.value:
                        continue
                    if _com_call(mgr_ptr, 5, ctypes.c_long, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(ses_enum))) != 0 or not ses_enum.value:
                        continue
                    s_count = ctypes.c_int(0)
                    _com_call(ses_enum, 3, ctypes.c_long, (ctypes.POINTER(ctypes.c_int), ctypes.byref(s_count)))
                    for s_idx in range(s_count.value):
                        ctl = ctypes.c_void_p()
                        ctl2 = ctypes.c_void_p()
                        vol = ctypes.c_void_p()
                        try:
                            if _com_call(ses_enum, 4, ctypes.c_long, (ctypes.c_int, s_idx), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(ctl))) != 0 or not ctl.value:
                                continue
                            if _com_call(ctl, 0, ctypes.c_long, (ctypes.POINTER(_GUID), ctypes.byref(iid_ctl2)), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(ctl2))) != 0 or not ctl2.value:
                                continue
                            s_pid = wintypes.DWORD(0)
                            if _com_call(ctl2, 14, ctypes.c_long, (ctypes.POINTER(wintypes.DWORD), ctypes.byref(s_pid))) != 0:
                                continue
                            if int(s_pid.value) not in pids:
                                continue
                            if _com_call(ctl, 0, ctypes.c_long, (ctypes.POINTER(_GUID), ctypes.byref(iid_vol)), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(vol))) != 0 or not vol.value:
                                continue
                            hr_m = _com_call(vol, 5, ctypes.c_long, (wintypes.BOOL, mute_flag), (ctypes.c_void_p, None))
                            hr_v = _com_call(vol, 3, ctypes.c_long, (ctypes.c_float, vol_level), (ctypes.c_void_p, None))
                            if hr_m == 0 or hr_v == 0:
                                updated_sessions += 1
                        finally:
                            for p in (vol, ctl2, ctl):
                                if p.value:
                                    _com_call(p, 2, wintypes.ULONG)
                finally:
                    for p in (ses_enum, mgr_ptr, dev_ptr):
                        if p.value:
                            _com_call(p, 2, wintypes.ULONG)
            return updated_sessions
        except Exception:
            return updated_sessions
        finally:
            for p in (dev_coll, enum_ptr):
                if p.value:
                    try:
                        _com_call(p, 2, wintypes.ULONG)
                    except Exception:
                        pass
            if did_init:
                try:
                    ole32.CoUninitialize()
                except Exception:
                    pass

    @classmethod
    def restore_graphics_settings(cls) -> Tuple[bool, str]:
        cls.set_all_roblox_mute(False)
        xml_path = cls.get_global_settings_path()
        backup_path = xml_path.with_suffix(".xml.backup")
        if not backup_path.is_file():
            return False, "ไม่พบไฟล์สำรอง GlobalBasicSettings_13.xml.backup"
        xml_path.write_text(backup_path.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
        return True, "คืนค่าการตั้งค่ากราฟิกและเสียง Roblox กลับเป็นค่าเดิมเรียบร้อยแล้ว"

    @staticmethod
    def get_system_ram_gb() -> Tuple[float, float, int]:
        """Return (used_gb, total_gb, percent_load) via Win32 GlobalMemoryStatusEx."""
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return 0.0, 0.0, 0
        total = stat.ullTotalPhys / (1024 ** 3)
        avail = stat.ullAvailPhys / (1024 ** 3)
        return round(total - avail, 1), round(total, 1), int(stat.dwMemoryLoad)

    def trim_roblox_memory(self, set_low_priority: bool = True) -> int:
        """
        Trim unused working-set memory from all running Roblox processes via Windows
        SetProcessWorkingSetSize(-1, -1) and optionally lower CPU priority to Below Normal
        so Windows stays responsive when running many multi-window instances.
        """
        pids = self._snapshot_roblox_pids()
        trimmed = 0
        access = PROCESS_SET_QUOTA | PROCESS_QUERY_LIMITED_INFORMATION
        if set_low_priority:
            access |= PROCESS_SET_INFORMATION

        for pid, _exe in pids:
            hproc = kernel32.OpenProcess(access, False, pid)
            if not hproc:
                continue
            try:
                if kernel32.SetProcessWorkingSetSize(hproc, ctypes.c_size_t(-1), ctypes.c_size_t(-1)):
                    trimmed += 1
                if set_low_priority:
                    kernel32.SetPriorityClass(hproc, BELOW_NORMAL_PRIORITY_CLASS)
            finally:
                kernel32.CloseHandle(hproc)
        return trimmed

    def _cloak_hwnd(self, hwnd: int, force_refresh: bool = False) -> bool:
        """Hide window from screen, Taskbar, and Alt-Tab cleanly without WS_EX_LAYERED so DirectX/WebView2 never turns black."""
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long

        cur = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE_CLOAK)) & 0xFFFFFFFF
        rc = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return False

        # Already off-screen & toolwindow (unless caller explicitly requested Taskbar refresh)
        already_cloaked = (
            rc.left <= -16000
            and (cur & WS_EX_TOOLWINDOW_CLOAK)
            and not (cur & WS_EX_APPWINDOW_CLOAK)
            and hwnd in self._cloaked_windows
        )
        if already_cloaked and not force_refresh:
            return False

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            user32.GetWindowRect(hwnd, ctypes.byref(rc))

        ox = rc.left if rc.left > -16000 else 80
        oy = rc.top if rc.top > -16000 else 80
        ow = max(320, rc.right - rc.left)
        oh = max(240, rc.bottom - rc.top)

        if hwnd not in self._cloaked_windows:
            self._cloaked_windows[hwnd] = (cur & ~WS_EX_TOOLWINDOW_CLOAK, ox, oy, ow, oh)

        # Windows Explorer ONLY removes the Taskbar/Alt-Tab button when WS_EX_TOOLWINDOW
        # is applied while the window is temporarily SW_HIDE, then restored with SW_SHOWNA (8).
        new_ex = (cur & ~(WS_EX_APPWINDOW_CLOAK | WS_EX_LAYERED_CLOAK | WS_EX_TRANSPARENT_CLOAK)) | WS_EX_TOOLWINDOW_CLOAK
        signed_ex = new_ex - (1 << 32) if new_ex >= (1 << 31) else new_ex
        user32.ShowWindow(hwnd, 0)  # SW_HIDE
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE_CLOAK, ctypes.c_long(signed_ex).value)
        user32.SetWindowPos(
            hwnd,
            None,
            -32000,
            -32000,
            ow,
            oh,
            SWP_NOZORDER | SWP_NOACTIVATE | 0x0020,  # FRAMECHANGED
        )
        user32.ShowWindow(hwnd, 8)  # SW_SHOWNA (visible to monitors, invisible on screen & Taskbar)
        return True

    def _force_redraw_hwnd(self, hwnd: int) -> None:
        try:
            user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
            user32.RedrawWindow.restype = wintypes.BOOL
            # RDW_INVALIDATE (0x1) | RDW_ERASE (0x4) | RDW_ALLCHILDREN (0x80) | RDW_UPDATENOW (0x100)
            user32.RedrawWindow(hwnd, None, None, 0x0185)
        except Exception:
            pass

    def _is_roblox_hwnd(self, hwnd: int) -> bool:
        """Verify `hwnd` still exists and actually belongs to a live Roblox game process (guards HWND reuse)."""
        try:
            if not hwnd or not user32.IsWindow(hwnd):
                return False
            w_pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(w_pid))
            pid = int(w_pid.value or 0)
            if pid <= 0:
                return False
            exe_p = self._get_process_exe_path(pid)
            return bool(exe_p and exe_p.name.lower() in ROBLOX_GAME_EXES)
        except Exception:
            return False

    def _uncloak_hwnd(self, hwnd: int) -> bool:
        saved = self._cloaked_windows.pop(hwnd, None)
        if not self._is_roblox_hwnd(hwnd):
            return False
        try:
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = ctypes.c_long
            user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            user32.SetWindowLongW.restype = ctypes.c_long
            cur = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE_CLOAK)) & 0xFFFFFFFF
            rc = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rc))
            is_offscreen = rc.left <= -16000 or rc.top <= -16000
            has_cloak_flags = bool(cur & (WS_EX_LAYERED_CLOAK | WS_EX_TOOLWINDOW_CLOAK | WS_EX_TRANSPARENT_CLOAK))

            if saved is None and not is_offscreen and not has_cloak_flags:
                return False

            if saved is not None:
                saved_ex, ox, oy, ow, oh = saved
                target_ex = saved_ex & ~(WS_EX_LAYERED_CLOAK | WS_EX_TOOLWINDOW_CLOAK | WS_EX_TRANSPARENT_CLOAK)
            else:
                target_ex = (cur & ~(WS_EX_LAYERED_CLOAK | WS_EX_TOOLWINDOW_CLOAK | WS_EX_TRANSPARENT_CLOAK)) | WS_EX_APPWINDOW_CLOAK
                ox, oy, ow, oh = 100, 100, max(800, rc.right - rc.left), max(600, rc.bottom - rc.top)

            if cur & WS_EX_LAYERED_CLOAK:
                user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA_CLOAK)
            signed_ex = target_ex - (1 << 32) if target_ex >= (1 << 31) else target_ex
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE_CLOAK, ctypes.c_long(signed_ex).value)

            if is_offscreen or ox <= -16000 or oy <= -16000:
                wa = wintypes.RECT()
                if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(wa), 0):
                    wa_w = max(400, wa.right - wa.left)
                    wa_h = max(300, wa.bottom - wa.top)
                    ow = min(wa_w, max(ow, 800))
                    oh = min(wa_h, max(oh, 600))
                    ox = wa.left + (wa_w - ow) // 2
                    oy = wa.top + (wa_h - oh) // 2
                else:
                    ox, oy = 100, 100

            user32.SetWindowPos(
                hwnd,
                None,
                ox,
                oy,
                ow,
                oh,
                SWP_NOZORDER | SWP_NOACTIVATE | 0x0020 | SWP_SHOWWINDOW,
            )
            self._force_redraw_hwnd(hwnd)
        except Exception:
            return False
        return True

    def cloak_all_roblox_windows(self, exclude_pids: Optional[Set[int]] = None, force: bool = False) -> int:
        """Hide all Roblox game windows off-screen & out of Taskbar/Alt-Tab while they keep running."""
        exclude = exclude_pids or set()
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        count = 0
        for proc in procs:
            if not proc.hwnd:
                continue
            if proc.pid in exclude:
                self._uncloak_hwnd(proc.hwnd)
                continue
            if self._cloak_hwnd(proc.hwnd, force_refresh=force):
                count += 1
        return count

    def uncloak_all_roblox_windows(self) -> int:
        count = 0
        seen: Set[int] = set()
        for hwnd in list(self._cloaked_windows.keys()):
            if not self._is_roblox_hwnd(hwnd):
                self._cloaked_windows.pop(hwnd, None)
                continue
            seen.add(hwnd)
            if self._uncloak_hwnd(hwnd):
                count += 1
        for proc in self.list_game_processes(refresh_metadata=True, include_tray=False):
            if proc.hwnd and proc.hwnd not in seen:
                if self._uncloak_hwnd(proc.hwnd):
                    count += 1
        return count

    def minimize_all_roblox_windows(self, exclude_pids: Optional[Set[int]] = None) -> int:
        """Minimize Roblox game windows without stealing focus to slash GPU/VRAM load."""
        exclude = exclude_pids or set()
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        minimized = 0
        for proc in procs:
            if proc.pid in exclude or not proc.hwnd:
                continue
            if not user32.IsIconic(proc.hwnd):
                user32.ShowWindow(proc.hwnd, SW_SHOWMINNOACTIVE)
                minimized += 1
        return minimized

    def resize_and_tile_windows(
        self, width: int = 480, height: int = 360, per_row: int = 5
    ) -> Tuple[int, Tuple[int, int]]:
        """
        Shrink all open Roblox game windows to the target resolution (Roblox clamps to its
        minimum allowed size) and arrange them cleanly in overlapping rows of `per_row`
        windows (default: 5 per row) spanning the full monitor work area.
        Returns (count_resized, (actual_width, actual_height)).
        """
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        hwnds = [p.hwnd for p in procs if p.hwnd]
        if not hwnds:
            return 0, (width, height)

        work = wintypes.RECT()
        if not user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0):
            work = wintypes.RECT(0, 0, 1920, 1040)

        work_w = max(400, work.right - work.left)
        work_h = max(300, work.bottom - work.top)

        # Measure actual minimum window size Roblox permits after resizing window 0
        first_hwnd = hwnds[0]
        if user32.IsIconic(first_hwnd):
            user32.ShowWindow(first_hwnd, SW_RESTORE)
        user32.SetWindowPos(
            first_hwnd, None, work.left, work.top, int(width), int(height), SWP_NOZORDER | SWP_NOACTIVATE
        )
        rc = wintypes.RECT()
        if user32.GetWindowRect(first_hwnd, ctypes.byref(rc)):
            actual_w = max(160, rc.right - rc.left)
            actual_h = max(120, rc.bottom - rc.top)
        else:
            actual_w, actual_h = int(width), int(height)

        cols = max(1, int(per_row))
        total = len(hwnds)
        num_rows = max(1, (total + cols - 1) // cols)

        # Horizontal step: fit `cols` windows cleanly across work_w (overlapping evenly if needed)
        if cols == 1:
            step_x = 0.0
        elif actual_w * cols <= work_w:
            step_x = float(actual_w)
        else:
            step_x = max(16.0, (work_w - actual_w) / float(cols - 1))

        # Vertical step: fit `num_rows` cleanly across work_h (overlapping evenly if needed)
        if num_rows == 1:
            step_y = 0.0
        elif actual_h * num_rows <= work_h:
            step_y = float(actual_h)
        else:
            step_y = max(20.0, (work_h - actual_h) / float(num_rows - 1))

        # Position in clean reading order (left-to-right, top-to-bottom) with neat Z-order cascade
        prev_hwnd = None
        for idx, hwnd in enumerate(hwnds):
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            col = idx % cols
            row = idx // cols
            x = int(round(work.left + col * step_x))
            y = int(round(work.top + row * step_y))
            # Keep every window inside the work area bounds
            x = max(work.left, min(x, work.right - min(actual_w, work_w)))
            y = max(work.top, min(y, work.bottom - min(actual_h, work_h)))

            flags = SWP_NOACTIVATE | SWP_SHOWWINDOW
            if prev_hwnd is None:
                user32.SetWindowPos(hwnd, None, x, y, int(width), int(height), flags | SWP_NOZORDER)
            else:
                # Layer cleanly so window #1 -> #2 -> #3 -> #4 -> #5 cascade neatly
                user32.SetWindowPos(hwnd, ctypes.c_void_p(0), x, y, int(width), int(height), flags)
            prev_hwnd = hwnd

        return len(hwnds), (actual_w, actual_h)

    @staticmethod
    def check_ram_multi_warnings(ram_folder: str) -> List[str]:
        """Read RAMSettings.ini (read-only) to warn about settings that cause other accounts to close."""
        warnings: List[str] = []
        if not ram_folder or not ram_folder.strip():
            return warnings
        ini_path = Path(ram_folder) / "RAMSettings.ini"
        if ini_path.is_file():
            try:
                content = ini_path.read_text(encoding="utf-8", errors="ignore")
                if re.search(r"^\s*AutoCloseLastProcess\s*=\s*true\s*$", content, re.IGNORECASE | re.MULTILINE):
                    warnings.append(
                        "พบ RAMSettings.ini ตั้งค่า AutoCloseLastProcess=true (อาจทำให้เปิดไอดีใหม่แล้วปิดไอดีเก่า — แนะนำให้ปิด 'Auto Close Last Process' ในการตั้งค่าของ Roblox Account Manager)"
                    )
                if re.search(r"^\s*EnableMultiRbx\s*=\s*false\s*$", content, re.IGNORECASE | re.MULTILINE):
                    warnings.append(
                        "พบ RAMSettings.ini ปิด EnableMultiRbx อยู่ — กรุณาเปิด 'Multi Roblox' ในการตั้งค่าของ Roblox Account Manager เพื่อให้เปิดหลายจอพร้อมกันได้"
                    )
            except Exception:
                pass
        return warnings

    @staticmethod
    def fix_ram_multi_settings(ram_folder: str) -> Tuple[bool, List[str]]:
        """Update RAMSettings.ini so Multi-Roblox works cleanly without closing previous accounts."""
        ini_path = Path(ram_folder) / "RAMSettings.ini"
        if not ini_path.is_file():
            return False, [f"ไม่พบไฟล์ {ini_path}"]

        content = ini_path.read_text(encoding="utf-8", errors="ignore")
        new_content = content
        changes: List[str] = []

        if re.search(r"^\s*AutoCloseLastProcess\s*=\s*true\s*$", new_content, re.IGNORECASE | re.MULTILINE):
            new_content = re.sub(
                r"^(\s*AutoCloseLastProcess\s*=\s*)true(\s*)$",
                r"\g<1>false\g<2>",
                new_content,
                flags=re.IGNORECASE | re.MULTILINE,
            )
            changes.append("เปลี่ยน AutoCloseLastProcess=false")
        elif not re.search(r"^\s*AutoCloseLastProcess\s*=", new_content, re.IGNORECASE | re.MULTILINE):
            new_content = re.sub(
                r"(\[General\]\r?\n)",
                r"\1AutoCloseLastProcess=false\r\n",
                new_content,
                count=1,
            )
            changes.append("เพิ่ม AutoCloseLastProcess=false")

        if re.search(r"^\s*EnableMultiRbx\s*=\s*false\s*$", new_content, re.IGNORECASE | re.MULTILINE):
            new_content = re.sub(
                r"^(\s*EnableMultiRbx\s*=\s*)false(\s*)$",
                r"\g<1>true\g<2>",
                new_content,
                flags=re.IGNORECASE | re.MULTILINE,
            )
            changes.append("เปลี่ยน EnableMultiRbx=true")
        elif not re.search(r"^\s*EnableMultiRbx\s*=", new_content, re.IGNORECASE | re.MULTILINE):
            new_content = re.sub(
                r"(\[General\]\r?\n)",
                r"\1EnableMultiRbx=true\r\n",
                new_content,
                count=1,
            )
            changes.append("เพิ่ม EnableMultiRbx=true")

        if new_content != content:
            ini_path.write_text(new_content, encoding="utf-8")
            return True, changes
        return False, ["RAMSettings.ini ตั้งค่า Multi-Roblox ถูกต้องอยู่แล้ว"]

    @staticmethod
    def _snapshot_pids_by_names(target_names: Set[str]) -> List[Tuple[int, str]]:
        """Fast Win32 snapshot of matching executables."""
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == INVALID_HANDLE_VALUE or not snap:
            return []
        result: List[Tuple[int, str]] = []
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                while True:
                    exe = entry.szExeFile.lower()
                    if exe in target_names:
                        result.append((int(entry.th32ProcessID), entry.szExeFile))
                    if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                        break
        finally:
            kernel32.CloseHandle(snap)
        return result

    @classmethod
    def _snapshot_roblox_pids(cls) -> List[Tuple[int, str]]:
        return cls._snapshot_pids_by_names(ROBLOX_GAME_EXES)

    def bring_pid_window_to_front(self, pid: int) -> bool:
        """Bring a Roblox window for `pid` to the foreground so the user can see/verify it."""
        hwnds = self.find_windows_for_pid(pid, visible_only=True)
        if not hwnds:
            hwnds = self.find_windows_for_pid(pid, visible_only=False)
        if not hwnds:
            return False

        hwnd = hwnds[0]
        for h in hwnds:
            self._uncloak_hwnd(h)
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.15)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)

        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            # Center window in desktop work area (and ensure comfortable size for Security verification)
            wa = wintypes.RECT()
            rc = wintypes.RECT()
            has_wa = bool(user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(wa), 0))
            has_rc = bool(user32.GetWindowRect(hwnd, ctypes.byref(rc)))
            if has_wa and has_rc:
                wa_w = max(400, wa.right - wa.left)
                wa_h = max(300, wa.bottom - wa.top)
                cur_w = max(320, rc.right - rc.left)
                cur_h = max(240, rc.bottom - rc.top)
                nw = min(wa_w, max(cur_w, 800))
                nh = min(wa_h, max(cur_h, 600))
                cx = wa.left + (wa_w - nw) // 2
                cy = wa.top + (wa_h - nh) // 2
                user32.SetWindowPos(hwnd, HWND_TOPMOST, cx, cy, nw, nh, SWP_SHOWWINDOW)
                user32.SetWindowPos(hwnd, HWND_NOTOPMOST, cx, cy, nw, nh, SWP_SHOWWINDOW)
                self._force_redraw_hwnd(hwnd)
            else:
                # Briefly toggle TOPMOST -> NOTOPMOST to reliably surface window on Windows 11
                flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
                user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
                self._force_redraw_hwnd(hwnd)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True

    @staticmethod
    def is_singleton_mutex_present() -> bool:
        """
        True ONLY if the global ROBLOX_singletonMutex exists AND is genuinely locked
        (WaitForSingleObject == WAIT_TIMEOUT 0x102), rather than unowned or abandoned.
        """
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
            k32.OpenMutexW.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.WaitForSingleObject.restype = wintypes.DWORD
            k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
            k32.ReleaseMutex.restype = wintypes.BOOL
            # SYNCHRONIZE (0x00100000) | MUTEX_MODIFY_STATE (0x00000001)
            h = k32.OpenMutexW(0x00100001, False, "ROBLOX_singletonMutex")
            if h:
                try:
                    wait_res = k32.WaitForSingleObject(h, 0)
                    if wait_res == 0x102:  # WAIT_TIMEOUT -> held by another process (RAM)
                        return True
                    if wait_res in (0x0, 0x80):  # Acquired unowned/abandoned -> release immediately
                        k32.ReleaseMutex(h)
                finally:
                    kernel32.CloseHandle(h)
        except Exception:
            pass
        return False

    def is_ram_running(self) -> bool:
        return bool(self._snapshot_pids_by_names({RAM_EXE_NAME}))

    def close_ram_processes(self) -> int:
        """Cleanly close all running Roblox Account Manager processes."""
        ram_pids = [pid for pid, _ in self._snapshot_pids_by_names({RAM_EXE_NAME})]
        closed = 0
        for rpid in ram_pids:
            if self.close_pid(rpid, graceful_timeout=2.5):
                closed += 1
        return closed

    def multi_roblox_lock_ok(self) -> Optional[bool]:
        """
        Check whether RAM really owns the Multi-Roblox lock.
        Only decidable when NO Roblox process is running (returns None otherwise):
        RAM running + mutex exists  -> True (RAM holds it)
        RAM running + mutex missing -> False (RAM failed to grab it -> new windows will kick old ones)
        """
        if self._snapshot_roblox_pids():
            return None
        if not self.is_ram_running():
            return False
        return self.is_singleton_mutex_present()

    def detect_singleton_kicks(self, before: Dict[int, Optional[Path]]) -> List[int]:
        """
        Given {pid: log_path} of windows alive BEFORE a launch, return PIDs that have since
        been closed by Roblox's own singleton check (new window kicked the old one).
        """
        kicked: List[int] = []
        for pid, log_path in before.items():
            if self._log_tail_has_singleton_kick(log_path):
                kicked.append(pid)
        return kicked

    @staticmethod
    def _log_tail_has_singleton_kick(log_path: Optional[Path]) -> bool:
        if not log_path or not log_path.is_file():
            return False
        try:
            size = log_path.stat().st_size
            with open(log_path, "rb") as fh:
                fh.seek(max(0, size - 16384))
                text = fh.read().decode("utf-8", errors="ignore")
            return bool(SINGLETON_KICK_PATTERN.search(text))
        except Exception:
            return False

    def reset_multi_roblox(self, ram_folder: str) -> Tuple[int, int, List[str], Optional[Path]]:
        """
        Cleanly reset Multi-Roblox in the exact required order:
        1. Close Roblox Account Manager (so it doesn't overwrite RAMSettings.ini)
        2. Close all Roblox processes (including --launch-to-tray) to release singleton mutex
        3. Ensure AutoCloseLastProcess=false and EnableMultiRbx=true in RAMSettings.ini
        4. Relaunch Roblox Account Manager first so it owns the Multi-Roblox lock
        """
        ram_pids = [pid for pid, _ in self._snapshot_pids_by_names({RAM_EXE_NAME})]
        closed_ram = 0
        for rpid in ram_pids:
            if self.close_pid(rpid, graceful_timeout=2.5):
                closed_ram += 1

        closed_rbx = self.close_all_games(include_tray=True)
        # Make sure EVERY Roblox process (incl. hidden tray zombies) is gone so RAM can own the lock
        for _ in range(10):
            leftovers = self._snapshot_roblox_pids()
            if not leftovers:
                break
            for lpid, _n in leftovers:
                self.close_pid(lpid, graceful_timeout=0.5)
            time.sleep(0.3)
        time.sleep(0.6)

        _changed, changes = self.fix_ram_multi_settings(ram_folder)

        exe = Path(ram_folder) / "Roblox Account Manager.exe"
        if exe.is_file():
            subprocess.Popen([str(exe)], cwd=str(exe.parent))
            return closed_ram, closed_rbx, changes, exe
        return closed_ram, closed_rbx, changes, None

    @staticmethod
    def is_pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not hproc:
            return False
        try:
            code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(hproc, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(hproc)

    @staticmethod
    def _map_windows_by_pid(target_pids: Set[int], visible_only: bool = True) -> Dict[int, List[int]]:
        """Enumerate top-level windows in a SINGLE Win32 pass instead of O(N) EnumWindows calls."""
        mapping: Dict[int, List[int]] = {}
        if not target_pids:
            return mapping

        def callback(hwnd: int, _lp: int) -> bool:
            if visible_only and not user32.IsWindowVisible(hwnd):
                return True
            w_pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(w_pid))
            pid_val = int(w_pid.value)
            if pid_val in target_pids:
                mapping.setdefault(pid_val, []).append(int(hwnd))
            return True

        user32.EnumWindows(ENUM_WND_PROC(callback), 0)
        return mapping

    @staticmethod
    def find_windows_for_pid(pid: int, visible_only: bool = True) -> List[int]:
        return RobloxMonitor._map_windows_by_pid({int(pid)}, visible_only=visible_only).get(int(pid), [])

    @staticmethod
    def is_window_hung(hwnd: int) -> bool:
        try:
            return bool(user32.IsHungAppWindow(hwnd))
        except Exception:
            return False

    @staticmethod
    def _read_process_cmdline_native(pid: int) -> Optional[str]:
        """Fast native Win32 PEB CommandLine reader (<0.2ms, zero PowerShell overhead)."""
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            return None
        hproc = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not hproc:
            return None
        try:
            pbi = PROCESS_BASIC_INFORMATION()
            ret_len = ctypes.c_ulong(0)
            status = ntdll.NtQueryInformationProcess(
                hproc, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), ctypes.byref(ret_len)
            )
            if status != 0 or not pbi.PebBaseAddress:
                return None

            # 64-bit PEB -> ProcessParameters pointer at offset 0x20
            proc_params = ctypes.c_uint64(0)
            read = ctypes.c_size_t(0)
            if not kernel32.ReadProcessMemory(
                hproc, ctypes.c_void_p(pbi.PebBaseAddress + 0x20), ctypes.byref(proc_params), 8, ctypes.byref(read)
            ) or not proc_params.value:
                return None

            # 64-bit RTL_USER_PROCESS_PARAMETERS -> CommandLine UNICODE_STRING at offset 0x70
            us = UNICODE_STRING()
            if not kernel32.ReadProcessMemory(
                hproc, ctypes.c_void_p(proc_params.value + 0x70), ctypes.byref(us), ctypes.sizeof(us), ctypes.byref(read)
            ) or us.Length == 0 or not us.Buffer:
                return None

            byte_len = min(int(us.Length), 16384)
            buf = ctypes.create_string_buffer(byte_len)
            if not kernel32.ReadProcessMemory(
                hproc, ctypes.c_void_p(us.Buffer), buf, byte_len, ctypes.byref(read)
            ):
                return None
            return buf.raw[: read.value].decode("utf-16-le", errors="ignore")
        except Exception:
            return None
        finally:
            kernel32.CloseHandle(hproc)

    def _refresh_process_metadata(self, force: bool = False) -> None:
        """Read Player & CrashHandler command lines natively via PEB to map PID -> tray flag & exact log file."""
        now = time.monotonic()
        if not force and (now - self._last_meta_refresh) < 1.5:
            return
        self._last_meta_refresh = now

        targets = self._snapshot_pids_by_names({"robloxplayerbeta.exe", "robloxcrashhandler.exe"})
        live_pids: Set[int] = set()
        for pid, exe in targets:
            name = exe.lower()
            cmd = self._read_process_cmdline_native(pid)
            if not cmd:
                continue
            if name == "robloxplayerbeta.exe":
                live_pids.add(pid)
                self._tray_cache[pid] = "--launch-to-tray" in cmd.lower()
            elif name == "robloxcrashhandler.exe":
                m_pid = re.search(r"--annotation=PID=(\d+)", cmd)
                m_log = re.search(r'=([A-Za-z]:\\[^"\s]+_last\.log)', cmd)
                if m_pid:
                    target_pid = int(m_pid.group(1))
                    self._crash_handler_cache[target_pid] = pid
                    if m_log:
                        self._log_cache[target_pid] = Path(m_log.group(1))

        for stale in list(self._tray_cache.keys()):
            if stale not in live_pids and not self.is_pid_alive(stale):
                self._tray_cache.pop(stale, None)
                self._log_cache.pop(stale, None)
                self._crash_handler_cache.pop(stale, None)

    def list_game_processes(
        self, refresh_metadata: bool = False, include_tray: bool = False
    ) -> List[RobloxProcessInfo]:
        """Return active Roblox game processes (excluding --launch-to-tray helper unless include_tray=True)."""
        raw = self._snapshot_roblox_pids()
        if not raw:
            return []

        unknown_pids = [
            pid for pid, name in raw if name.lower() == "robloxplayerbeta.exe" and pid not in self._tray_cache
        ]
        if refresh_metadata or unknown_pids:
            self._refresh_process_metadata()

        target_pids = {pid for pid, _ in raw}
        hwnds_by_pid = self._map_windows_by_pid(target_pids, visible_only=True)

        games: List[RobloxProcessInfo] = []
        for pid, name in raw:
            is_tray = self._tray_cache.get(pid, False)
            hwnds = hwnds_by_pid.get(pid)
            hwnd = hwnds[0] if hwnds else None
            if not include_tray and is_tray and hwnd is None:
                continue
            games.append(
                RobloxProcessInfo(
                    pid=pid,
                    name=name,
                    hwnd=hwnd,
                    is_tray=is_tray,
                    log_path=self._log_cache.get(pid),
                    crash_handler_pid=self._crash_handler_cache.get(pid),
                )
            )
        return games

    def count_game_clients(self) -> int:
        """Count real Roblox game instances (ignoring --launch-to-tray)."""
        return len(self.list_game_processes(refresh_metadata=False, include_tray=False))

    def get_game_pids(self) -> Set[int]:
        return {p.pid for p in self.list_game_processes(refresh_metadata=False, include_tray=False)}

    def get_all_roblox_pids(self) -> Set[int]:
        """Return ALL RobloxPlayerBeta / UWP PIDs immediately (even before their window is visible)."""
        return {pid for pid, _ in self._snapshot_roblox_pids()}

    @staticmethod
    def extract_userid_from_log(log_path: Optional[Path]) -> Optional[str]:
        """Extract the logged-in Roblox numeric userid from a player's log file."""
        if not log_path or not log_path.is_file():
            return None
        try:
            # Read first 256 KB (GameJoinLoadTime with userid appears near the top) + tail if needed
            size = log_path.stat().st_size
            with log_path.open("rb") as fh:
                head = fh.read(min(size, 256 * 1024)).decode("utf-8", errors="ignore")
            m = USERID_PATTERN.search(head)
            if m:
                return m.group(1)
            if size > 256 * 1024:
                with log_path.open("rb") as fh:
                    fh.seek(max(0, size - 256 * 1024))
                    tail = fh.read(256 * 1024).decode("utf-8", errors="ignore")
                matches = USERID_PATTERN.findall(tail)
                if matches:
                    return matches[-1]
        except Exception:
            pass
        return None

    def list_game_processes_with_userids(self, refresh_metadata: bool = True) -> List[RobloxProcessInfo]:
        """Return active Roblox game processes with their resolved log_path and userid."""
        procs = self.list_game_processes(refresh_metadata=refresh_metadata, include_tray=False)
        live_pids = {p.pid for p in procs}
        for stale_pid in list(self._pid_userid_cache.keys()):
            if stale_pid not in live_pids and not self.is_pid_alive(stale_pid):
                self._pid_userid_cache.pop(stale_pid, None)
        for proc in procs:
            cached_uid = self._pid_userid_cache.get(proc.pid)
            if cached_uid:
                proc.userid = cached_uid
                continue
            uid = self.extract_userid_from_log(proc.log_path) if proc.log_path else None
            if uid:
                self._pid_userid_cache[proc.pid] = uid
                proc.userid = uid
            else:
                proc.userid = None
        return procs

    def find_pids_by_userid(self, userid: str) -> List[RobloxProcessInfo]:
        """Find ALL live Roblox game windows currently logged into the given numeric userid."""
        if not userid:
            return []
        return [
            p for p in self.list_game_processes_with_userids(refresh_metadata=True)
            if p.userid == str(userid)
        ]

    def close_pids_by_userid(
        self,
        userid: str,
        exclude_pid: Optional[int] = None,
        stagger_range: Tuple[float, float] = (1.0, 2.5),
        stop_event: Optional[threading.Event] = None,
    ) -> List[int]:
        """Close every live Roblox window logged into `userid` (except exclude_pid) with randomized stagger."""
        targets = [
            proc
            for proc in self.find_pids_by_userid(userid)
            if exclude_pid is None or proc.pid != exclude_pid
        ]
        if len(targets) > 1:
            random.shuffle(targets)
        closed_pids: List[int] = []
        lo, hi = stagger_range
        for idx, proc in enumerate(targets):
            if stop_event is not None and stop_event.is_set():
                break
            if self.close_pid(proc.pid):
                closed_pids.append(proc.pid)
                if idx < len(targets) - 1 and hi > 0:
                    delay = random.uniform(max(0.0, lo), max(lo, hi))
                    if stop_event is not None:
                        if stop_event.wait(delay):
                            break
                    else:
                        time.sleep(delay)
        return closed_pids

    def resolve_log_for_pid(self, pid: int) -> Optional[Path]:
        if pid in self._log_cache and self._log_cache[pid].is_file():
            return self._log_cache[pid]
        self._refresh_process_metadata()
        path = self._log_cache.get(pid)
        if path and path.is_file():
            return path
        return None

    def close_pid(self, pid: int, graceful_timeout: float = 1.5) -> bool:
        """Close a specific Roblox process gracefully, then force-terminate if needed."""
        if not self.is_pid_alive(pid):
            return False

        for hwnd in self.find_windows_for_pid(pid, visible_only=False):
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)

        deadline = time.monotonic() + graceful_timeout
        while time.monotonic() < deadline:
            if not self.is_pid_alive(pid):
                self._cleanup_pid_cache(pid)
                return True
            time.sleep(0.1)

        hproc = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if hproc:
            try:
                kernel32.TerminateProcess(hproc, 0)
            finally:
                kernel32.CloseHandle(hproc)

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not self.is_pid_alive(pid):
                break
            time.sleep(0.1)

        self._cleanup_pid_cache(pid)
        return True

    def _cleanup_pid_cache(self, pid: int) -> None:
        self._tray_cache.pop(pid, None)
        self._log_cache.pop(pid, None)
        self._crash_handler_cache.pop(pid, None)

    def close_all_games(
        self,
        exclude_pids: Optional[Set[int]] = None,
        include_tray: bool = False,
        stagger_range: Tuple[float, float] = (1.5, 4.5),
        stop_event: Optional[threading.Event] = None,
    ) -> int:
        """
        Close open Roblox game windows (optionally including --launch-to-tray) one by one
        in randomized order with a random delay between closes so Roblox does not flag bulk kills.
        """
        exclude = exclude_pids or set()
        games = [
            proc
            for proc in self.list_game_processes(refresh_metadata=True, include_tray=include_tray)
            if proc.pid not in exclude
        ]
        if len(games) > 1:
            random.shuffle(games)
        closed = 0
        lo, hi = stagger_range
        for idx, proc in enumerate(games):
            if stop_event is not None and stop_event.is_set():
                break
            if self.close_pid(proc.pid, graceful_timeout=1.2):
                closed += 1
                if idx < len(games) - 1 and hi > 0:
                    delay = random.uniform(max(0.0, lo), max(lo, hi))
                    if stop_event is not None:
                        if stop_event.wait(delay):
                            break
                    else:
                        time.sleep(delay)
        return closed

    def wait_for_new_game_pid(
        self,
        before_pids: Set[int],
        timeout: float = 22.0,
        stop_event: Optional[threading.Event] = None,
        abort_check: Optional[Callable[[], bool]] = None,
    ) -> Optional[RobloxProcessInfo]:
        """
        Wait for a newly launched REAL Roblox game process after clicking Join/Follow.
        Ignores short-lived launcher/bootstrapper processes by requiring the new PID to
        either have a visible window or a paired CrashHandler log file AND remain alive.
        """
        deadline = time.monotonic() + timeout
        captured_pid: Optional[int] = None
        captured_name: str = "RobloxPlayerBeta.exe"
        captured_log: Optional[Path] = None

        while time.monotonic() < deadline:
            if stop_event and stop_event.is_set():
                return None
            if abort_check and abort_check():
                return None

            raw = self._snapshot_roblox_pids()
            new_raw = [(pid, name) for pid, name in raw if pid not in before_pids]
            if new_raw:
                self._refresh_process_metadata(force=True)
                # Prefer a new process that is already a real game window (visible HWND or has CrashHandler log)
                ready_candidates = []
                for pid, name in new_raw:
                    if not self.is_pid_alive(pid):
                        continue
                    hwnds = self.find_windows_for_pid(pid, visible_only=True)
                    log_p = self._log_cache.get(pid)
                    is_tray = self._tray_cache.get(pid, False)
                    if hwnds or (log_p is not None and not is_tray):
                        ready_candidates.append((pid, name, log_p, bool(hwnds)))

                if ready_candidates:
                    # Prefer candidates with a visible window, newest last
                    ready_candidates.sort(key=lambda item: (item[3], item[2] is not None))
                    captured_pid, captured_name, captured_log, _ = ready_candidates[-1]
                    break

            if stop_event:
                stop_event.wait(0.4)
            else:
                time.sleep(0.4)

        if captured_pid is None:
            # Final fallback: if a non-tray new PID is still alive at timeout, adopt it
            raw = self._snapshot_roblox_pids()
            alive_new = [
                (pid, name) for pid, name in raw if pid not in before_pids and self.is_pid_alive(pid)
            ]
            if not alive_new:
                return None
            self._refresh_process_metadata(force=True)
            captured_pid, captured_name = alive_new[-1]
            captured_log = self._log_cache.get(captured_pid)

        # Wait briefly (up to 6s) for CrashHandler to attach the log file if not attached yet
        log_deadline = min(deadline + 4.0, time.monotonic() + 6.0)
        log_path = captured_log or self.resolve_log_for_pid(captured_pid)
        while log_path is None and time.monotonic() < log_deadline:
            if stop_event and stop_event.is_set():
                break
            if not self.is_pid_alive(captured_pid):
                return None
            time.sleep(0.5)
            log_path = self.resolve_log_for_pid(captured_pid)

        if not self.is_pid_alive(captured_pid):
            return None

        hwnds = self.find_windows_for_pid(captured_pid, visible_only=True)
        uid = self.extract_userid_from_log(log_path)
        return RobloxProcessInfo(
            pid=captured_pid,
            name=captured_name,
            hwnd=hwnds[0] if hwnds else None,
            is_tray=self._tray_cache.get(captured_pid, False),
            log_path=log_path,
            crash_handler_pid=self._crash_handler_cache.get(captured_pid),
            userid=uid,
        )

    def try_capture_new_game_pid(self, before_pids: Set[int]) -> Optional[RobloxProcessInfo]:
        """Non-blocking single-tick check for a newly spawned Roblox game window."""
        raw = self._snapshot_roblox_pids()
        new_raw = [(pid, name) for pid, name in raw if pid not in before_pids]
        if not new_raw:
            return None
        self._refresh_process_metadata(force=True)
        candidates = []
        for pid, name in new_raw:
            if not self.is_pid_alive(pid):
                continue
            hwnds = self.find_windows_for_pid(pid, visible_only=True)
            log_p = self._log_cache.get(pid)
            is_tray = self._tray_cache.get(pid, False)
            if hwnds or (log_p is not None and not is_tray):
                candidates.append((pid, name, log_p, hwnds))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (bool(item[3]), item[2] is not None))
        pid, name, log_p, hwnds = candidates[-1]
        log_path = log_p or self.resolve_log_for_pid(pid)
        uid = self.extract_userid_from_log(log_path)
        return RobloxProcessInfo(
            pid=pid,
            name=name,
            hwnd=hwnds[0] if hwnds else None,
            is_tray=self._tray_cache.get(pid, False),
            log_path=log_path,
            crash_handler_pid=self._crash_handler_cache.get(pid),
            userid=uid,
        )

    def _read_new_log_lines(self, state: AccountMonitorState) -> List[str]:
        if state.log_path is None and state.pid:
            state.log_path = self.resolve_log_for_pid(state.pid)
        if not state.log_path or not state.log_path.is_file():
            return []
        try:
            size = state.log_path.stat().st_size
            if size < state.log_offset:
                state.log_offset = 0
            if size == state.log_offset:
                return []
            with state.log_path.open("rb") as fh:
                fh.seek(state.log_offset)
                chunk = fh.read(min(size - state.log_offset, 2 * 1024 * 1024))
                state.log_offset += len(chunk)
            return chunk.decode("utf-8", errors="ignore").splitlines()
        except Exception:
            return []

    _NOISE_MARKERS = (
        "MutexWaitResultLoopUpdate",
        "waitForNewPlayerProcess",
        "memoryPrioritizationCallback",
    )
    _TAIL_CACHE: Dict[Tuple[str, int, int, int], str] = {}
    _SEC_SCAN_STATE: Dict[str, Tuple[int, bool]] = {}  # log_path -> (byte_offset, awaiting_security)

    @staticmethod
    def _read_filtered_log_tail(log_path: Optional[Path], max_bytes: int = 524_288) -> str:
        """
        Read up to `max_bytes` (default 512 KB, 8x lighter than 4 MB) from the tail of a Roblox log
        while stripping high-frequency keepalive/telemetry noise lines so regex scans stay <1ms.
        """
        if not log_path or not log_path.is_file():
            return ""
        try:
            st = log_path.stat()
            size = st.st_size
            key = (str(log_path), size, st.st_mtime_ns, max_bytes)
            cached = RobloxMonitor._TAIL_CACHE.get(key)
            if cached is not None:
                return cached
            read_from = max(0, size - max_bytes)
            with log_path.open("rb") as fh:
                if read_from > 0:
                    fh.seek(read_from)
                raw = fh.read().decode("utf-8", errors="ignore")
            markers = RobloxMonitor._NOISE_MARKERS
            kept = "\n".join(ln for ln in raw.splitlines() if not any(m in ln for m in markers))
            if len(RobloxMonitor._TAIL_CACHE) >= 64:
                RobloxMonitor._TAIL_CACHE.clear()
            RobloxMonitor._TAIL_CACHE[key] = kept
            return kept
        except Exception:
            return ""

    @staticmethod
    def is_log_awaiting_security(log_path: Optional[Path]) -> bool:
        """
        Check whether a Roblox log currently has an unresolved Security / Human Verification prompt.
        Clears once the challenge completes, fails/invalidates (Error 529), or enters a game.
        """
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False

        last_challenge = max(
            (m.start() for pat in SECURITY_CHALLENGE_PATTERNS for m in pat.finditer(text)),
            default=-1,
        )
        if last_challenge < 0:
            return False
        done_patterns = CONNECTED_PATTERNS + CHALLENGE_COMPLETED_PATTERNS + CHALLENGE_FAILED_PATTERNS
        last_done = max(
            (m.start() for pat in done_patterns for m in pat.finditer(text)),
            default=-1,
        )
        return last_challenge > last_done

    @staticmethod
    def is_log_challenge_failed(log_path: Optional[Path]) -> Tuple[bool, str]:
        """Detect challenge invalidation/expiration or Error 529/fatal error after a challenge."""
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False, ""

        last_connected = max(
            (m.start() for pat in CONNECTED_PATTERNS for m in pat.finditer(text)),
            default=-1,
        )
        last_challenge = max(
            (m.start() for pat in SECURITY_CHALLENGE_PATTERNS for m in pat.finditer(text)),
            default=-1,
        )
        last_fail = -1
        fail_msg = ""
        for pat in CHALLENGE_FAILED_PATTERNS + FATAL_DISCONNECT_PATTERNS:
            for m in pat.finditer(text):
                if m.start() > last_fail:
                    last_fail = m.start()
                    fail_msg = m.group(0)
        if last_fail > max(last_connected, last_challenge):
            return True, fail_msg
        return False, ""

    @staticmethod
    def is_log_awaiting_security_incremental(log_path: Optional[Path]) -> bool:
        """
        Ultra-lightweight incremental Security prompt detector for the periodic scanner.
        Reads ONLY newly appended bytes since the last check (usually 0-4 KB instead of 4 MB/file),
        reducing continuous disk & CPU overhead by >95% when running 10-30+ Roblox windows.
        """
        if not log_path or not log_path.is_file():
            return False
        key = str(log_path)
        try:
            size = log_path.stat().st_size
        except Exception:
            return False

        prev = RobloxMonitor._SEC_SCAN_STATE.get(key)
        if prev is None or size < prev[0]:
            # First time seeing this log (or rotated): scan 2 MB once (~1h of keepalive spam)
            # so already-open Verify prompts are never missed on app startup; subsequent scans stay incremental (<0.5ms).
            text_init = RobloxMonitor._read_filtered_log_tail(log_path, max_bytes=2_097_152)
            awaiting = False
            if text_init:
                last_ch = max(
                    (m.start() for pat in SECURITY_CHALLENGE_PATTERNS for m in pat.finditer(text_init)),
                    default=-1,
                )
                if last_ch >= 0:
                    done_p = CONNECTED_PATTERNS + CHALLENGE_COMPLETED_PATTERNS
                    last_dn = max((m.start() for pat in done_p for m in pat.finditer(text_init)), default=-1)
                    awaiting = last_ch > last_dn
            if len(RobloxMonitor._SEC_SCAN_STATE) >= 128:
                RobloxMonitor._SEC_SCAN_STATE.clear()
            RobloxMonitor._SEC_SCAN_STATE[key] = (size, awaiting)
            return awaiting

        offset, awaiting = prev
        if size == offset:
            return awaiting

        # Read only newly written bytes (cap at 512 KB if a huge burst occurred)
        read_start = max(offset, size - 524_288)
        try:
            with log_path.open("rb") as fh:
                fh.seek(read_start)
                chunk = fh.read(size - read_start).decode("utf-8", errors="ignore")
        except Exception:
            return awaiting

        markers = RobloxMonitor._NOISE_MARKERS
        done_patterns = CONNECTED_PATTERNS + CHALLENGE_COMPLETED_PATTERNS
        for ln in chunk.splitlines():
            if any(m in ln for m in markers):
                continue
            if any(p.search(ln) for p in SECURITY_CHALLENGE_PATTERNS):
                awaiting = True
            elif awaiting and any(p.search(ln) for p in done_patterns):
                awaiting = False

        RobloxMonitor._SEC_SCAN_STATE[key] = (size, awaiting)
        return awaiting

    def scan_active_security_prompts(self) -> List[Tuple[int, Path]]:
        """
        Scan ALL currently running Roblox processes (including reused --launch-to-tray windows)
        and return (pid, log_path) for any window currently displaying a Security challenge
        that has NOT yet connected to a game afterward.
        """
        procs = self.list_game_processes(refresh_metadata=False, include_tray=True)
        active: List[Tuple[int, Path]] = []
        for proc in procs:
            log_path = proc.log_path or self.resolve_log_for_pid(proc.pid)
            if self.is_log_awaiting_security_incremental(log_path):
                active.append((proc.pid, log_path))
        return active

    @staticmethod
    def is_log_connected(log_path: Optional[Path]) -> bool:
        """Return True when the Roblox log shows an active game server connection (after any Security prompt)."""
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False

        last_connected = max(
            (m.start() for pat in CONNECTED_PATTERNS for m in pat.finditer(text)),
            default=-1,
        )
        if last_connected < 0:
            return False
        last_challenge = max(
            (m.start() for pat in SECURITY_CHALLENGE_PATTERNS for m in pat.finditer(text)),
            default=-1,
        )
        return last_connected > last_challenge

    def poll_verification_state(self, state: AccountMonitorState) -> str:
        """
        Check a running account's log during launch/pause:
        returns 'verify' if Security prompt is active, 'online' ONLY when actually
        connected to a game server, 'failed' if challenge expired / Error 529 / stuck
        post-challenge without connecting, 'dead' if process exited, or 'joining' while still loading.
        """
        if not state.pid or not self.is_pid_alive(state.pid):
            state.awaiting_verification = False
            state.verify_started_at = None
            state.challenge_completed_at = None
            return "dead"

        if state.log_path is None:
            state.log_path = self.resolve_log_for_pid(state.pid)

        lines = self._read_new_log_lines(state)
        saw_connected = False
        saw_failed = False
        saw_banned = False
        failed_reason_line = ""
        for line in lines:
            if any(p.search(line) for p in CONNECTED_PATTERNS):
                state.awaiting_verification = False
                state.verification_notified = False
                state.verify_started_at = None
                state.challenge_completed_at = None
                state.pending_disconnect_at = None
                state.status = "online"
                state.status_detail = f"ออนไลน์ (PID {state.pid})"
                saw_connected = True
                saw_failed = False
                saw_banned = False
                failed_reason_line = ""
            elif any(p.search(line) for p in SECURITY_CHALLENGE_PATTERNS):
                state.awaiting_verification = True
                if state.verify_started_at is None:
                    state.verify_started_at = time.monotonic()
                state.challenge_completed_at = None
                state.pending_disconnect_at = None
                state.status = "verify"
                state.status_detail = "รอกดยืนยัน Security"
                saw_connected = False
                saw_failed = False
                saw_banned = False
                failed_reason_line = ""
            elif any(p.search(line) for p in CHALLENGE_COMPLETED_PATTERNS):
                state.awaiting_verification = False
                if state.challenge_completed_at is None:
                    state.challenge_completed_at = time.monotonic()
                state.status = "joining"
                state.status_detail = "กำลังเข้าเกมหลังยืนยัน..."
            elif any(p.search(line) for p in BANNED_ACCOUNT_PATTERNS):
                saw_banned = True
                saw_connected = False
                saw_failed = False
            elif any(p.search(line) for p in CHALLENGE_FAILED_PATTERNS + FATAL_DISCONNECT_PATTERNS):
                # Never treat leaveUGCGameInternal / challengeInvalidated as fatal while Human Verification is open!
                if not state.awaiting_verification:
                    saw_failed = True
                    failed_reason_line = line

        if saw_banned:
            state.awaiting_verification = False
            state.verification_notified = False
            state.banned_in_session = True
            state.status = "banned"
            state.status_detail = "⛔ โดนแบน (ข้ามอัตโนมัติ)"
            return "banned"

        if saw_connected:
            return "online"

        if saw_failed and not state.awaiting_verification:
            # Double-check log tail: if Human Verification is still unresolved, keep it open!
            if state.log_path and self.is_log_awaiting_security(state.log_path):
                state.awaiting_verification = True
                if state.verify_started_at is None:
                    state.verify_started_at = time.monotonic()
                state.status = "verify"
                state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                return "verify"
            state.awaiting_verification = False
            state.verification_notified = False
            state.status = "disconnected"
            low_ln = failed_reason_line.lower()
            if "276" in low_ln or "273" in low_ln or "another device" in low_ln or "same account" in low_ln:
                state.status_detail = "ติด Error 276/273 (เปิดซ้ำ/หลุด)"
            else:
                state.status_detail = "เข้าเกมไม่สำเร็จ/ติด Error"
            return "failed"

        # Cross-check against full log tail so nothing is ever missed even if log_offset moved
        if state.log_path:
            is_ban, _ban_why = self.is_log_banned(state.log_path)
            if is_ban:
                state.awaiting_verification = False
                state.verification_notified = False
                state.banned_in_session = True
                state.status = "banned"
                state.status_detail = "⛔ โดนแบน (ข้ามอัตโนมัติ)"
                return "banned"
            if self.is_log_connected(state.log_path):
                state.awaiting_verification = False
                state.verification_notified = False
                state.verify_started_at = None
                state.challenge_completed_at = None
                state.status = "online"
                state.status_detail = f"ออนไลน์ (PID {state.pid})"
                return "online"
            if self.is_log_awaiting_security(state.log_path):
                state.awaiting_verification = True
                if state.verify_started_at is None:
                    state.verify_started_at = time.monotonic()
                state.status = "verify"
                state.status_detail = "รอกดยืนยัน Security (เปิดค้างไว้)"
                return "verify"
            elif state.awaiting_verification:
                # Security challenge is no longer active (e.g. challengeCompleted) -> wait briefly for game connect
                state.awaiting_verification = False
                if state.challenge_completed_at is None:
                    state.challenge_completed_at = time.monotonic()
            else:
                failed, _why = self.is_log_challenge_failed(state.log_path)
                if failed:
                    state.status = "disconnected"
                    state.status_detail = "เข้าเกมไม่สำเร็จ/ติด Error"
                    return "failed"

        # Fallback when Roblox pruned/omitted the log file on disk or already opened UDP
        if self.has_active_game_udp(state.pid) and (
            not state.log_path or not state.log_path.is_file() or state.challenge_completed_at is not None
        ):
            state.awaiting_verification = False
            state.verify_started_at = None
            state.challenge_completed_at = None
            state.status = "online"
            state.status_detail = f"ออนไลน์ (PID {state.pid})"
            return "online"

        # If challenge completed/cleared, but still no game connection after 18s -> keep window open for user inspection
        # rather than force-closing & causing duplicate logins.
        if state.challenge_completed_at is not None and (time.monotonic() - state.challenge_completed_at) >= 18.0:
            state.awaiting_verification = True
            state.challenge_completed_at = None
            state.status = "verify"
            state.status_detail = "รอตรวจสอบหน้าต่าง Security (เปิดค้างไว้)"
            return "verify"

        if state.awaiting_verification:
            return "verify"
        return "joining"

    @staticmethod
    def get_pids_with_active_game_udp() -> Optional[Set[int]]:
        """
        Return set of PIDs holding at least one non-loopback UDP socket (0.0.0.0 / :: / LAN IP)
        via fast Win32 iphlpapi.GetExtendedUdpTable (<1.5ms).
        Every connected Roblox client holds an external RakNet UDP socket; kicked/disconnected
        windows (Error 267/273/277/278/279) immediately drop it and keep only 127.0.0.1 sockets.
        Returns None if the Win32 call fails (caller treats as unknown/safe).
        """
        UDP_TABLE_OWNER_PID = 1
        AF_INET = 2
        AF_INET6 = 23
        game_pids: Set[int] = set()
        queried_any = False

        # IPv4
        try:
            size = ctypes.c_uint32(0)
            iphlpapi.GetExtendedUdpTable(None, ctypes.byref(size), False, AF_INET, UDP_TABLE_OWNER_PID, 0)
            if size.value > 4:
                buf = (ctypes.c_byte * (size.value + 512))()
                buf_size = ctypes.c_uint32(len(buf))
                if iphlpapi.GetExtendedUdpTable(buf, ctypes.byref(buf_size), False, AF_INET, UDP_TABLE_OWNER_PID, 0) == 0:
                    queried_any = True
                    count = struct.unpack_from("<I", buf, 0)[0]
                    row_sz = ctypes.sizeof(MIB_UDPROW_OWNER_PID)
                    for i in range(count):
                        offset = 4 + i * row_sz
                        if offset + row_sz > len(buf):
                            break
                        row = MIB_UDPROW_OWNER_PID.from_buffer(buf, offset)
                        # 127.0.0.1 in little-endian DWORD is 0x0100007F
                        if row.dwLocalAddr != 0x0100007F:
                            game_pids.add(int(row.dwOwningPid))
        except Exception:
            pass

        # IPv6
        try:
            size6 = ctypes.c_uint32(0)
            iphlpapi.GetExtendedUdpTable(None, ctypes.byref(size6), False, AF_INET6, UDP_TABLE_OWNER_PID, 0)
            if size6.value > 4:
                buf6 = (ctypes.c_byte * (size6.value + 512))()
                buf6_size = ctypes.c_uint32(len(buf6))
                if iphlpapi.GetExtendedUdpTable(buf6, ctypes.byref(buf6_size), False, AF_INET6, UDP_TABLE_OWNER_PID, 0) == 0:
                    queried_any = True
                    count6 = struct.unpack_from("<I", buf6, 0)[0]
                    row6_sz = ctypes.sizeof(MIB_UDP6ROW_OWNER_PID)
                    loop6 = b"\x00" * 15 + b"\x01"
                    for i in range(count6):
                        offset = 4 + i * row6_sz
                        if offset + row6_sz > len(buf6):
                            break
                        row6 = MIB_UDP6ROW_OWNER_PID.from_buffer(buf6, offset)
                        if bytes(row6.ucLocalAddr) != loop6:
                            game_pids.add(int(row6.dwOwningPid))
        except Exception:
            pass

        return game_pids if queried_any else None

    @classmethod
    def has_active_game_udp(cls, pid: Optional[int]) -> bool:
        if not pid:
            return False
        active = cls.get_pids_with_active_game_udp()
        if active is None:
            return True  # fail-safe: don't false-trigger disconnect if OS API failed
        return pid in active

    def get_active_shm_owner_pids(self) -> set[int]:
        """
        Inspect live Roblox SingleInstanceGuard shared memory sections (*RobloxPlayerBeta.exe.shm)
        and return any active PIDs currently registered there so we never kill their Tray owner.
        """
        pids: set[int] = set()
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            nt = ctypes.WinDLL("ntdll")
            k32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
            k32.OpenFileMappingW.restype = wintypes.HANDLE
            k32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
            k32.MapViewOfFile.restype = ctypes.c_void_p
            k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            k32.UnmapViewOfFile.restype = wintypes.BOOL
            k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
            k32.ProcessIdToSessionId.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle.restype = wintypes.BOOL
            nt.NtOpenDirectoryObject.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, ctypes.c_void_p]
            nt.NtOpenDirectoryObject.restype = ctypes.c_long
            nt.NtQueryDirectoryObject.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.ULONG,
                wintypes.BOOL,
                wintypes.BOOL,
                ctypes.POINTER(wintypes.ULONG),
                ctypes.POINTER(wintypes.ULONG),
            ]
            nt.NtQueryDirectoryObject.restype = ctypes.c_long

            sid = wintypes.DWORD(0)
            k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))

            class _UNICODE_STRING(ctypes.Structure):
                _fields_ = [
                    ("Length", wintypes.USHORT),
                    ("MaximumLength", wintypes.USHORT),
                    ("Buffer", wintypes.LPWSTR),
                ]

            class _OBJECT_ATTRIBUTES(ctypes.Structure):
                _fields_ = [
                    ("Length", wintypes.ULONG),
                    ("RootDirectory", wintypes.HANDLE),
                    ("ObjectName", ctypes.POINTER(_UNICODE_STRING)),
                    ("Attributes", wintypes.ULONG),
                    ("SecurityDescriptor", ctypes.c_void_p),
                    ("SecurityQualityOfService", ctypes.c_void_p),
                ]

            class _OBJECT_DIRECTORY_INFORMATION(ctypes.Structure):
                _fields_ = [("Name", _UNICODE_STRING), ("TypeName", _UNICODE_STRING)]

            dir_path = f"\\Sessions\\{sid.value}\\BaseNamedObjects"
            us = _UNICODE_STRING(len(dir_path) * 2, (len(dir_path) + 1) * 2, dir_path)
            oa = _OBJECT_ATTRIBUTES(ctypes.sizeof(_OBJECT_ATTRIBUTES), None, ctypes.pointer(us), 0, None, None)
            hdir = wintypes.HANDLE()
            if nt.NtOpenDirectoryObject(ctypes.byref(hdir), 0x0001, ctypes.byref(oa)) != 0:
                return pids

            shm_names: List[str] = []
            try:
                buf = ctypes.create_string_buffer(65536)
                ctx = wintypes.ULONG(0)
                ret_len = wintypes.ULONG(0)
                restart = True
                while True:
                    st2 = nt.NtQueryDirectoryObject(
                        hdir, buf, len(buf), False, restart, ctypes.byref(ctx), ctypes.byref(ret_len)
                    )
                    restart = False
                    if st2 not in (0, 0x00000105):
                        break
                    arr = ctypes.cast(buf, ctypes.POINTER(_OBJECT_DIRECTORY_INFORMATION))
                    idx = 0
                    while arr[idx].Name.Buffer:
                        nm = arr[idx].Name.Buffer
                        if "robloxplayerbeta.exe.shm" in nm.lower():
                            shm_names.append(nm)
                        idx += 1
                    if st2 == 0:
                        break
            finally:
                k32.CloseHandle(hdir)

            import struct

            for nm in shm_names:
                hf = k32.OpenFileMappingW(0x0004, False, nm)
                if not hf:
                    continue
                try:
                    ptr = k32.MapViewOfFile(hf, 0x0004, 0, 0, 16)
                    if ptr:
                        try:
                            raw16 = ctypes.string_at(ptr, 16)
                            _hwnd, owner_pid, _flag = struct.unpack("<QII", raw16)
                            if owner_pid and self.is_pid_alive(owner_pid):
                                pids.add(int(owner_pid))
                        finally:
                            k32.UnmapViewOfFile(ptr)
                finally:
                    k32.CloseHandle(hf)
        except Exception:
            pass
        return pids

    @staticmethod
    def detect_recent_single_instance_crash(since_epoch: float) -> Optional[str]:
        """
        Detect Roblox's `SingleInstanceGuard.cpp(146) Invalid window handle / error: 1400`
        instant startup crash (~1.3 KB log) caused by a stale `ROBLOX_singletonEvent` + `.shm`.
        """
        log_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "logs"
        if not log_dir.is_dir():
            return None
        try:
            small_recent: List[Tuple[float, Path]] = []
            for p in log_dir.glob("*_last.log"):
                try:
                    st = p.stat()
                    if st.st_mtime >= since_epoch - 2.0 and 0 < st.st_size <= 32_768:
                        small_recent.append((st.st_mtime, p))
                except Exception:
                    continue
            small_recent.sort(key=lambda x: x[0], reverse=True)
            candidates = [p for _, p in small_recent[:12]]
        except Exception:
            return None

        for p in candidates:
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if (
                    "SingleInstanceGuard.cpp" in txt
                    and (
                        "Invalid window handle" in txt
                        or "Failed to send message ID" in txt
                        or "error: 1400" in txt
                    )
                ) or (
                    "RBXCRASH: UnhandledException" in txt
                    and "ReadyForFlagFetch completed" in txt
                ):
                    return f"Roblox แครชทันทีตอนเปิด (SingleInstanceGuard / ROBLOX_singletonEvent ค้าง ใน {p.name})"
            except Exception:
                continue
        return None

    def cleanup_hidden_tray_zombies(self, min_age_seconds: float = 30.0) -> int:
        """
        Close hidden zombie `--launch-to-tray` RobloxPlayerBeta processes (no visible window
        and no active game UDP socket), NEVER killing any active SingleInstanceGuard `.shm` owner
        while other Roblox clients are running (which would break future launches with error 1400).
        """
        self._refresh_process_metadata(force=True)
        raw = self._snapshot_roblox_pids()
        active_udp = self.get_pids_with_active_game_udp()
        if active_udp is None:
            return 0
        shm_owners = self.get_active_shm_owner_pids()

        now_ft = time.time()
        closed = 0
        for pid, _exe in raw:
            if not self._tray_cache.get(pid, False):
                continue
            if pid in shm_owners:
                continue
            if pid in active_udp:
                continue
            if self.find_windows_for_pid(pid, visible_only=True):
                continue
            # Ensure we never touch a freshly spawned process (< min_age_seconds)
            created_ts = self._get_process_start_time(pid)
            if created_ts is not None and (now_ft - created_ts) < min_age_seconds:
                continue
            if self.close_pid(pid, graceful_timeout=0.4):
                closed += 1
        return closed

    @staticmethod
    def _get_process_start_time(pid: int) -> Optional[float]:
        """Return process creation time as Unix timestamp (seconds), or None."""
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not hproc:
            return None
        try:
            creation = wintypes.FILETIME()
            exit_t = wintypes.FILETIME()
            kernel_t = wintypes.FILETIME()
            user_t = wintypes.FILETIME()
            if not kernel32.GetProcessTimes(
                hproc, ctypes.byref(creation), ctypes.byref(exit_t), ctypes.byref(kernel_t), ctypes.byref(user_t)
            ):
                return None
            ft = (creation.dwHighDateTime << 32) | creation.dwLowDateTime
            # Windows FILETIME (100ns since 1601-01-01) -> Unix epoch seconds
            return (ft / 10_000_000.0) - 11644473600.0
        except Exception:
            return None
        finally:
            kernel32.CloseHandle(hproc)

    @staticmethod
    def get_pid_memory_mb(pid: Optional[int]) -> float:
        """Return working-set memory usage in MB for a live PID, or 0.0."""
        if not pid:
            return 0.0
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, int(pid))
        if not hproc:
            return 0.0
        try:
            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024 * 1024), 1)
            return 0.0
        except Exception:
            return 0.0
        finally:
            kernel32.CloseHandle(hproc)

    def inspect_account(
        self,
        state: AccountMonitorState,
        startup_grace: float = 25.0,
        teleport_grace: float = 12.0,
        detect_hung: bool = True,
        hung_grace: float = 20.0,
        pid_wait_timeout: float = 60.0,
        check_interval: float = 5.0,
    ) -> Tuple[bool, str]:
        """
        Inspect a tracked account's live status.
        Returns (is_disconnected, reason).
        """
        now = time.monotonic()
        wait_limit = max(10.0, float(pid_wait_timeout))
        state.closed_by_singleton_conflict = False

        # 1. No PID captured
        if state.pid is None:
            state.awaiting_verification = False
            state.verification_notified = False
            state.verify_started_at = None
            state.challenge_completed_at = None
            pid_limit = max(startup_grace, wait_limit)
            if now - state.launched_at >= pid_limit:
                state.status = "disconnected"
                state.status_detail = f"รอดึง PID เกิน {int(pid_limit)} วิ"
                return True, f"รอดึง PID / ไม่พบหน้าต่างเกมเกิน {int(pid_limit)} วินาที — จะปิดและเปิดใหม่"
            state.status = "joining"
            state.status_detail = "รอดึง PID..."
            return False, ""

        # 2. Process exited / crashed (read final log lines first to check for Multi-Roblox conflict / Ban!)
        if not self.is_pid_alive(state.pid):
            state.awaiting_verification = False
            state.verification_notified = False
            final_lines = self._read_new_log_lines(state)
            for ln in final_lines:
                if any(p.search(ln) for p in BANNED_ACCOUNT_PATTERNS):
                    state.banned_in_session = True
                    state.status = "banned"
                    state.status_detail = "⛔ โดนแบน (ข้ามอัตโนมัติ)"
                    return True, f"ตรวจพบบัญชีโดนแบนใน Log ก่อนปิด ({ln.strip()[-100:]})"
            if any(SINGLETON_KICK_PATTERN.search(ln) for ln in final_lines):
                state.closed_by_singleton_conflict = True
                state.status = "disconnected"
                state.status_detail = "เด้งออก (Multi-Roblox ชน)"
                return (
                    True,
                    "Roblox ปิดจอเองเพราะเปิดหลายจอชนกัน (Multi-Roblox ไม่ทำงาน — ให้ปิด 'Auto Close Last Process' ใน RAM, กด 'ปิด Roblox ทั้งหมด' แล้วรีสตาร์ท RAM 1 ครั้ง)",
                )
            state.status = "disconnected"
            state.status_detail = "ปิด/แครช"
            return True, f"หน้าต่าง Roblox ปิดหรือแครช (PID {state.pid} หายไป)"

        # 3. Inspect paired Roblox log file incrementally
        lines = self._read_new_log_lines(state)
        fatal_reason = ""
        banned_reason = ""
        for line in lines:
            # Learn numeric userid as soon as it appears in the log
            if not state.userid:
                m_uid = USERID_PATTERN.search(line)
                if m_uid:
                    state.userid = m_uid.group(1)

            # Entered game / Reconnected / Teleport succeeded -> clears any prior disconnect/fatal trace in same batch
            if any(p.search(line) for p in CONNECTED_PATTERNS):
                state.pending_disconnect_at = None
                state.pending_reason = ""
                state.awaiting_verification = False
                state.verification_notified = False
                fatal_reason = ""
                continue

            # Human verification / Security challenge prompt -> pause monitoring for this account!
            if any(p.search(line) for p in SECURITY_CHALLENGE_PATTERNS):
                state.awaiting_verification = True
                state.pending_disconnect_at = None
                state.hung_since = None
                fatal_reason = ""
                continue

            # While waiting for human to complete Security verification, keep the window open,
            # EXCEPT if the challenge expired/failed (challengeInvalidated -> Error 529) or account is banned.
            if state.awaiting_verification:
                if any(p.search(line) for p in BANNED_ACCOUNT_PATTERNS):
                    banned_reason = f"ตรวจพบบัญชีโดนแบนใน Log ({line.strip()[-100:]})"
                elif any(p.search(line) for p in CHALLENGE_COMPLETED_PATTERNS):
                    state.awaiting_verification = False
                    if state.challenge_completed_at is None:
                        state.challenge_completed_at = now
                elif any(p.search(line) for p in CHALLENGE_FAILED_PATTERNS):
                    state.awaiting_verification = False
                    state.verification_notified = False
                    state.verify_started_at = None
                    state.challenge_completed_at = None
                    fatal_reason = f"Verify หมดเวลา/ไม่ผ่าน (Error 529: {line.strip()[-90:]}) — จะปิดและ Rejoin ใหม่"
                continue

            # Ban / termination trace takes highest priority
            if any(p.search(line) for p in BANNED_ACCOUNT_PATTERNS):
                banned_reason = f"ตรวจพบบัญชีโดนแบนใน Log ({line.strip()[-100:]})"
                continue

            # Immediate fatal disconnect / kick / error prompt (deferred until end of chunk so post-teleport reconnects aren't killed)
            matched_fatal = False
            for pat in FATAL_DISCONNECT_PATTERNS:
                if pat.search(line):
                    if now - state.launched_at < 8.0 and "leaveUGCGameInternal" not in line:
                        continue
                    snippet = line.strip()[-110:]
                    fatal_reason = f"ตรวจพบอาการหลุดใน Log ({snippet})"
                    matched_fatal = True
                    break
            if matched_fatal:
                continue

            # Soft disconnect (could be an in-game teleport)
            if any(p.search(line) for p in SOFT_DISCONNECT_PATTERNS):
                if state.pending_disconnect_at is None and (now - state.launched_at >= 10.0):
                    state.pending_disconnect_at = now
                    state.pending_reason = "Client:Disconnect / NetworkClient:Remove"

        if banned_reason:
            state.banned_in_session = True
            state.awaiting_verification = False
            state.verification_notified = False
            state.status = "banned"
            state.status_detail = "⛔ โดนแบน (ข้ามอัตโนมัติ)"
            return True, banned_reason

        # Protect any live Human Verification window BEFORE checking fatal_reason or timeouts!
        # NEVER close or auto-relogin a Human Verification window even if it stays stuck for a long time.
        if not state.awaiting_verification and state.log_path and self.is_log_awaiting_security(state.log_path):
            state.awaiting_verification = True
            if state.verify_started_at is None:
                state.verify_started_at = now

        if state.awaiting_verification:
            if (state.log_path and self.is_log_connected(state.log_path)) or self.has_active_game_udp(state.pid):
                state.awaiting_verification = False
                state.verification_notified = False
                state.verify_started_at = None
                state.challenge_completed_at = None
                state.status = "online"
                state.status_detail = f"ออนไลน์ (PID {state.pid})"
                return False, ""
            if state.log_path and not self.is_log_awaiting_security(state.log_path):
                # User completed verification; give Roblox a moment to connect
                state.awaiting_verification = False
                state.verification_notified = False
                if state.challenge_completed_at is None:
                    state.challenge_completed_at = now
            else:
                if state.verify_started_at is None:
                    state.verify_started_at = now
                mins_w = int(max(0.0, now - state.verify_started_at) // 60)
                state.status = "verify"
                state.status_detail = (
                    f"รอกดยืนยัน Security ({mins_w} นาที • เปิดค้างไว้)"
                    if mins_w >= 1
                    else "รอกดยืนยัน Security (เปิดค้างไว้)"
                )
                return False, ""

        if fatal_reason:
            state.status = "disconnected"
            state.status_detail = "หลุด/โดนเตะ"
            return True, fatal_reason

        # Post-Security connect failure (silent Error 529 after challengeCompleted)
        if state.challenge_completed_at is not None:
            if self.is_log_connected(state.log_path) or self.has_active_game_udp(state.pid):
                state.challenge_completed_at = None
                state.verify_started_at = None
            elif (now - state.challenge_completed_at) >= 25.0:
                state.awaiting_verification = False
                state.verification_notified = False
                state.challenge_completed_at = None
                state.verify_started_at = None
                state.status = "disconnected"
                state.status_detail = "Error 529 หลัง Verify"
                return True, f"ผ่าน Security แล้วแต่เข้าเกมไม่ได้ (Error 529, PID {state.pid}) — จะปิดและ Rejoin ใหม่"

        # Stuck loading > pid_wait_timeout without Connection accepted and without UDP (never got into game)
        if (
            now - state.launched_at >= wait_limit
            and state.status == "joining"
            and not state.awaiting_verification
            and not (state.log_path and self.is_log_awaiting_security(state.log_path))
            and not self.is_log_connected(state.log_path)
            and not self.has_active_game_udp(state.pid)
        ):
            state.status = "disconnected"
            state.status_detail = f"โหลดเข้าเกมค้างเกิน {int(wait_limit)} วิ"
            return True, f"รอเข้าเกมค้างเกิน {int(wait_limit)} วินาที (PID {state.pid}) — จะปิดและเปิดใหม่"

        # 3.5. Live RakNet Game UDP socket check (catches Error 267/273/277/278/279 even if log file was pruned!)
        if now - state.launched_at >= startup_grace:
            has_udp = self.has_active_game_udp(state.pid)
            if not has_udp:
                if state.pending_disconnect_at is None:
                    state.pending_disconnect_at = now
                    state.pending_reason = "หลุดจากเซิร์ฟเวอร์เกม (Error 267/273/277/278 — ไม่พบการเชื่อมต่อ UDP)"
            elif state.pending_disconnect_at is not None and "UDP" in state.pending_reason:
                # Reconnected to game server after normal teleport
                state.pending_disconnect_at = None
                state.pending_reason = ""

        if state.pending_disconnect_at is not None:
            elapsed = now - state.pending_disconnect_at
            # Guard against long Watchdog check_interval (e.g. 60s) making a brief blip look continuous
            if elapsed > max(teleport_grace + 20.0, 35.0):
                state.pending_disconnect_at = now
                elapsed = 0.0
            if elapsed >= teleport_grace:
                # Re-verify briefly before killing so an in-game 1-2s teleport isn't misread as disconnect
                recovered = False
                if teleport_grace <= 2.0 or check_interval >= 15.0:
                    for _ in range(3):
                        time.sleep(0.5)
                        if self.has_active_game_udp(state.pid):
                            recovered = True
                            break
                if recovered:
                    state.pending_disconnect_at = None
                    state.pending_reason = ""
                else:
                    state.status = "disconnected"
                    state.status_detail = "หลุดจากเซิร์ฟ"
                    return (
                        True,
                        f"หลุดจากเซิร์ฟเวอร์ ({state.pending_reason} และไม่เชื่อมต่อใหม่ใน {int(teleport_grace)}s)",
                    )
            else:
                state.status = "checking"
                state.status_detail = f"เช็คการเชื่อมต่อ ({int(max(0.0, teleport_grace - elapsed))}s)"
                return False, ""

        # 4. Check for frozen / Not Responding Roblox window (skip minimized AFK windows)
        if detect_hung and (now - state.launched_at >= startup_grace):
            hwnds = self.find_windows_for_pid(state.pid, visible_only=True)
            if hwnds and not user32.IsIconic(hwnds[0]) and self.is_window_hung(hwnds[0]):
                if state.hung_since is None or (now - state.hung_since) > max(hung_grace + 20.0, 40.0):
                    state.hung_since = now
                elif now - state.hung_since >= hung_grace:
                    still_hung = True
                    for _ in range(3):
                        time.sleep(0.5)
                        if not self.is_window_hung(hwnds[0]):
                            still_hung = False
                            break
                    if still_hung:
                        state.status = "disconnected"
                        state.status_detail = "เกมค้าง"
                        return True, f"หน้าต่าง Roblox ค้าง (Not Responding เกิน {int(hung_grace)}s)"
                    state.hung_since = None
                state.status = "checking"
                state.status_detail = "กำลังเช็คอาการค้าง..."
                return False, ""
            else:
                state.hung_since = None

        state.status = "online"
        state.status_detail = f"ออนไลน์ (PID {state.pid})"
        return False, ""

    @staticmethod
    def resolve_usernames_to_userids(usernames: List[str], timeout: float = 5.0) -> Dict[str, str]:
        """
        Resolve Roblox usernames -> numeric UserIDs via Roblox public batch API.
        Allows immediate detection of already-running Roblox windows on startup
        even before Auto Rejoiner has ever launched those accounts.
        """
        cleaned = [u.strip() for u in usernames if u and u.strip()]
        if not cleaned:
            return {}

        result: Dict[str, str] = {}
        # Map lowercase -> original username to preserve exact casing from RAM
        lower_map = {u.lower(): u for u in cleaned}

        for i in range(0, len(cleaned), 100):
            batch = cleaned[i : i + 100]
            payload = json.dumps(
                {"usernames": batch, "excludeBannedUsers": False}
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://users.roblox.com/v1/usernames/users",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "Mozilla/5.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                for item in data.get("data") or []:
                    req_name = str(item.get("requestedUsername") or "").strip().lower()
                    uid = item.get("id")
                    if req_name in lower_map and uid is not None:
                        result[lower_map[req_name]] = str(uid)
            except Exception:
                continue
        return result

    @staticmethod
    def is_log_banned(log_path: Optional[Path]) -> Tuple[bool, str]:
        """Check if a live Roblox log indicates the account itself is banned or terminated."""
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False, ""
        for line in reversed(text.splitlines()):
            for pat in BANNED_ACCOUNT_PATTERNS:
                if pat.search(line):
                    return True, line.strip()[-90:]
        return False, ""

    @staticmethod
    def detect_banned_usernames(
        usernames: List[str],
        known_userids: Optional[Dict[str, str]] = None,
        timeout: float = 6.0,
    ) -> Dict[str, str]:
        """
        Detect banned Roblox accounts via Roblox's official Users API:
        1) Compare POST /v1/usernames/users with excludeBannedUsers=false vs true
           (fast batch check up to 100 usernames per request).
        2) Check GET /v1/users/{id} ('isBanned': true) for any known_userids still unresolved.
        Returns {username: reason_text} for genuinely banned accounts only.
        """
        cleaned = [u.strip() for u in usernames if u and u.strip()]
        if not cleaned:
            return {}

        banned: Dict[str, str] = {}
        lower_map = {u.lower(): u for u in cleaned}

        def _post_usernames(batch: List[str], exclude_banned: bool) -> Dict[str, str]:
            payload = json.dumps(
                {"usernames": batch, "excludeBannedUsers": exclude_banned}
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://users.roblox.com/v1/usernames/users",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "Mozilla/5.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            found: Dict[str, str] = {}
            for item in data.get("data") or []:
                req_name = str(item.get("requestedUsername") or "").strip().lower()
                uid = item.get("id")
                if req_name and uid is not None:
                    found[req_name] = str(uid)
            return found

        for i in range(0, len(cleaned), 100):
            batch = cleaned[i : i + 100]
            try:
                all_found = _post_usernames(batch, exclude_banned=False)
                active_found = _post_usernames(batch, exclude_banned=True)
            except Exception:
                continue

            for low_u, uid in all_found.items():
                if low_u not in active_found and low_u in lower_map:
                    banned[lower_map[low_u]] = f"Roblox API แจ้งบัญชีโดนแบน (UserID {uid})"

        # Double-check any account whose UserID is cached locally if not caught by batch
        if known_userids:
            for uname in cleaned:
                if uname in banned:
                    continue
                uid = (known_userids.get(uname) or "").strip()
                if not uid or not uid.isdigit():
                    continue
                try:
                    req = urllib.request.Request(
                        f"https://users.roblox.com/v1/users/{uid}",
                        headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0"},
                    )
                    with urllib.request.urlopen(req, timeout=timeout) as resp:
                        uinfo = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if uinfo.get("isBanned") is True:
                        banned[uname] = f"Roblox API แจ้งบัญชีโดนแบน (UserID {uid})"
                except Exception:
                    continue

        return banned

    @staticmethod
    def is_log_disconnected(log_path: Optional[Path]) -> Tuple[bool, str]:
        """Check if a live Roblox log currently sits on a fatal disconnect error."""
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False, ""

        disconnected = False
        reason = ""
        for line in text.splitlines():
            if any(p.search(line) for p in CONNECTED_PATTERNS):
                disconnected = False
                reason = ""
                continue
            if any(p.search(line) for p in SECURITY_CHALLENGE_PATTERNS):
                disconnected = False
                reason = ""
                continue
            for pat in FATAL_DISCONNECT_PATTERNS:
                if pat.search(line):
                    disconnected = True
                    reason = line.strip()[-90:]
                    break
        return disconnected, reason

    def get_hardware_capacity_report(self) -> Dict[str, Any]:
        """
        Inspect real Windows hardware (RAM, Pagefile/Commit, CPU threads, GPU VRAM,
        and live Roblox memory footprint) to estimate maximum concurrent Roblox windows.
        """
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            total_ram_gb = stat.ullTotalPhys / (1024 ** 3)
            avail_ram_gb = stat.ullAvailPhys / (1024 ** 3)
            used_ram_gb = max(0.0, total_ram_gb - avail_ram_gb)
            ram_pct = int(stat.dwMemoryLoad)
            total_commit_gb = stat.ullTotalPageFile / (1024 ** 3)
            avail_commit_gb = stat.ullAvailPageFile / (1024 ** 3)
            pagefile_gb = max(0.0, total_commit_gb - total_ram_gb)
        else:
            total_ram_gb = avail_ram_gb = used_ram_gb = total_commit_gb = avail_commit_gb = pagefile_gb = 0.0
            ram_pct = 0

        # CPU info
        cpu_threads = os.cpu_count() or 4
        cpu_name = "Unknown CPU"
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "ProcessorNameString")
                if val:
                    cpu_name = str(val).strip()
        except Exception:
            pass

        # GPU & VRAM info from Windows display class registry (pick largest dedicated VRAM)
        gpu_name = "ไม่ทราบ (Integrated / Generic)"
        gpu_vram_gb = 0.0
        try:
            base_key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_key) as root_k:
                for idx in range(16):
                    sub = f"{idx:04d}"
                    try:
                        with winreg.OpenKey(root_k, sub) as sk:
                            desc = ""
                            try:
                                desc = str(winreg.QueryValueEx(sk, "DriverDesc")[0]).strip()
                            except Exception:
                                continue
                            vram_bytes = 0
                            for vname in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                                try:
                                    raw_v, _ = winreg.QueryValueEx(sk, vname)
                                    if isinstance(raw_v, int) and raw_v > 0:
                                        vram_bytes = raw_v
                                        break
                                    if isinstance(raw_v, bytes) and len(raw_v) >= 4:
                                        vram_bytes = int.from_bytes(raw_v[:8], "little", signed=False)
                                        break
                                except Exception:
                                    pass
                            vram_gb = vram_bytes / (1024 ** 3)
                            if vram_gb > gpu_vram_gb or (gpu_vram_gb == 0.0 and desc):
                                gpu_vram_gb = vram_gb
                                gpu_name = desc
                    except OSError:
                        continue
        except Exception:
            pass

        # Live Roblox per-process working set measurement (if any running)
        live_procs = self.list_game_processes(refresh_metadata=False, include_tray=False)
        live_count = len(live_procs)
        live_ws_mb_list: List[float] = []
        for p in live_procs:
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, p.pid)
            if not hproc:
                continue
            try:
                pmc = PROCESS_MEMORY_COUNTERS()
                pmc.cb = ctypes.sizeof(pmc)
                if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                    live_ws_mb_list.append(pmc.WorkingSetSize / (1024 * 1024))
            finally:
                kernel32.CloseHandle(hproc)
        avg_roblox_mb = round(sum(live_ws_mb_list) / len(live_ws_mb_list), 0) if live_ws_mb_list else 0.0

        # Usable memory headroom (reserve ~3.5 GB physical + ~4.5 GB commit for Windows/RAM Manager)
        usable_phys = max(0.0, total_ram_gb - 3.5)
        usable_commit = max(0.0, total_commit_gb - 4.5)
        usable_vram = max(0.5, gpu_vram_gb - 0.5) if gpu_vram_gb > 0 else 2.0

        # Mode 1: Normal (default graphics, windows open)
        n_ram = int(usable_phys / 1.25)
        n_commit = int(usable_commit / 1.50)
        n_vram = int(usable_vram / 0.28)
        n_cpu = int(cpu_threads * 0.8)
        normal_max = max(1, min(100, n_ram, n_commit, n_vram, n_cpu))

        # Mode 2: 100-Window Mode (Lv1 + 15 FPS + Mute + Auto Trim RAM, windows visible)
        l_ram = int(usable_phys / 0.78)
        l_commit = int(usable_commit / 1.30)
        l_vram = int(usable_vram / 0.16)
        l_cpu = int(cpu_threads * 1.25)
        low_mode_max = max(normal_max, min(100, l_ram, l_commit, l_vram, l_cpu))

        # Mode 3: Ultra Max (100-Window Mode + Minimize to Taskbar + Pagefile)
        u_ram = int(usable_phys / 0.58)
        u_commit = int(usable_commit / 1.15)
        u_vram = int(usable_vram / 0.08) if gpu_vram_gb > 0 else 100
        u_cpu = int(cpu_threads * 1.60)
        ultra_max = max(low_mode_max, min(100, u_ram, u_commit, u_vram, u_cpu))

        # Determine primary bottleneck for Ultra Max mode
        limits = [
            ("RAM จริง (Physical RAM)", u_ram),
            ("Pagefile / Virtual Memory", u_commit),
            ("การ์ดจอ (VRAM)", u_vram),
            ("ซีพียู (CPU Threads)", u_cpu),
        ]
        bottleneck_name, _ = min(limits, key=lambda kv: kv[1])

        recs: List[str] = [
            "เปิด 'โหมด 100 จอ (Lv1 + 15FPS + ปิดเสียง)' และติ๊ก 'ล้าง RAM ส่วนเกินอัตโนมัติ' + 'พับจอ Roblox ลง Taskbar'",
        ]
        if pagefile_gb < 24.0:
            recs.append(
                f"Pagefile ปัจจุบันอยู่ที่ {pagefile_gb:.1f} GB — แนะนำขยาย Pagefile เป็น 32–64 GB บน SSD จะช่วยเปิดเพิ่มได้อีกหลายจอ"
            )
        if total_ram_gb <= 16.5:
            recs.append("RAM 16 GB เปิดได้เสถียรราว 12–16 จอ (ถ้าอัปเกรดเป็น 32 GB จะขยับไปได้ 25–35+ จอ)")
        elif total_ram_gb <= 32.5:
            recs.append("RAM 32 GB เปิดได้เสถียรราว 25–35 จอ (ถ้าอัปเกรดเป็น 64 GB + Pagefile 64 GB จะเปิดได้ 50–80+ จอ)")
        else:
            recs.append("สเปค RAM สูงมาก! สามารถเปิด 50–100 จอได้สบาย แนะนำตั้งหน่วงระหว่างไอดี 10–15 วิ เพื่อลดโหลด CPU ตอนเปิดพร้อมกัน")

        return {
            "total_ram_gb": round(total_ram_gb, 1),
            "used_ram_gb": round(used_ram_gb, 1),
            "avail_ram_gb": round(avail_ram_gb, 1),
            "ram_pct": ram_pct,
            "total_commit_gb": round(total_commit_gb, 1),
            "avail_commit_gb": round(avail_commit_gb, 1),
            "pagefile_gb": round(pagefile_gb, 1),
            "cpu_name": cpu_name,
            "cpu_threads": cpu_threads,
            "gpu_name": gpu_name,
            "gpu_vram_gb": round(gpu_vram_gb, 1),
            "live_roblox_count": live_count,
            "avg_roblox_mb": avg_roblox_mb,
            "normal_max": normal_max,
            "low_mode_max": low_mode_max,
            "ultra_max": ultra_max,
            "bottleneck": bottleneck_name,
            "recommendations": recs,
            "limits_detail": {
                "ram": min(100, u_ram),
                "commit": min(100, u_commit),
                "vram": min(100, u_vram),
                "cpu": min(100, u_cpu),
            },
        }

    @staticmethod
    def list_fixed_drives_gb() -> List[Tuple[str, float, float]]:
        """Return list of (drive_letter like 'C:', free_gb, total_gb) for local fixed drives."""
        DRIVE_FIXED = 3
        kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetDriveTypeW.restype = wintypes.UINT
        drives: List[Tuple[str, float, float]] = []
        for ch in string.ascii_uppercase:
            root = f"{ch}:\\"
            try:
                if kernel32.GetDriveTypeW(root) == DRIVE_FIXED:
                    usage = shutil.disk_usage(root)
                    free_gb = round(usage.free / (1024 ** 3), 1)
                    total_gb = round(usage.total / (1024 ** 3), 1)
                    drives.append((f"{ch}:", free_gb, total_gb))
            except Exception:
                continue
        return drives

    @staticmethod
    def get_configured_pagefile_summary() -> str:
        """Read configured Windows PagingFiles from Registry (shows pending size even before reboot)."""
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "PagingFiles")
            if isinstance(val, (list, tuple)):
                entries = [str(x).strip() for x in val if str(x).strip()]
            else:
                entries = [str(val).strip()] if val else []
            parts = []
            for ent in entries:
                toks = ent.split()
                if len(toks) >= 3 and toks[1].isdigit() and toks[2].isdigit():
                    init_gb = round(int(toks[1]) / 1024.0, 1)
                    max_gb = round(int(toks[2]) / 1024.0, 1)
                    if init_gb == 0 and max_gb == 0:
                        parts.append(f"{toks[0]} (อัตโนมัติ)")
                    elif init_gb == max_gb:
                        parts.append(f"{toks[0]} ({int(init_gb) if init_gb.is_integer() else init_gb} GB)")
                    else:
                        parts.append(f"{toks[0]} ({init_gb}–{max_gb} GB)")
                elif len(toks) >= 1:
                    parts.append(f"{toks[0]} (อัตโนมัติ)")
            return ", ".join(parts) if parts else "อัตโนมัติ (System Managed)"
        except Exception:
            return ""

    @staticmethod
    def apply_pagefile_setting(
        work_dir: Path,
        size_gb: int,
        drive: str = "C:",
    ) -> Tuple[bool, str]:
        """
        Configure Windows Pagefile (Virtual RAM) via elevated PowerShell (UAC prompt).
        Pass size_gb=0 to restore Windows Automatic Managed Pagefile.
        Returns (ok, message).
        """
        drive_clean = drive.strip().rstrip("\\").upper()
        if not re.match(r"^[A-Z]:$", drive_clean):
            return False, f"ชื่อไดรฟ์ไม่ถูกต้อง: {drive}"

        if size_gb > 0:
            try:
                free_gb = shutil.disk_usage(f"{drive_clean}\\").free / (1024 ** 3)
            except Exception as exc:
                return False, f"ไม่สามารถตรวจสอบพื้นที่ว่างไดรฟ์ {drive_clean}: {exc}"
            required_free = size_gb + 10
            if free_gb < required_free:
                return (
                    False,
                    f"พื้นที่ว่างบนไดรฟ์ {drive_clean} ไม่เพียงพอ (ว่าง {free_gb:.1f} GB — ควรมีว่างอย่างน้อย {required_free} GB สำหรับ Pagefile {size_gb} GB)",
                )

        work_dir.mkdir(parents=True, exist_ok=True)
        script_path = work_dir / "setup_pagefile.ps1"
        result_path = work_dir / "pagefile_result.txt"
        if result_path.exists():
            try:
                result_path.unlink()
            except Exception:
                pass

        res_escaped = str(result_path).replace("'", "''")
        if size_gb <= 0:
            ps_code = (
                "$ErrorActionPreference = 'Stop'\n"
                "try {\n"
                "    $cs = Get-CimInstance -ClassName Win32_ComputerSystem\n"
                "    Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $true }\n"
                f"    Set-Content -Path '{res_escaped}' -Value 'OK|AUTO' -Encoding UTF8\n"
                "} catch {\n"
                f"    Set-Content -Path '{res_escaped}' -Value ('ERR|' + $_.Exception.Message) -Encoding UTF8\n"
                "    exit 1\n"
                "}\n"
            )
        else:
            size_mb = int(size_gb) * 1024
            pf_name = f"{drive_clean}\\pagefile.sys"
            ps_code = (
                "$ErrorActionPreference = 'Stop'\n"
                "try {\n"
                "    $cs = Get-CimInstance -ClassName Win32_ComputerSystem\n"
                "    if ($cs.AutomaticManagedPagefile) {\n"
                "        Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $false }\n"
                "    }\n"
                "    $existing = Get-CimInstance -ClassName Win32_PageFileSetting -ErrorAction SilentlyContinue\n"
                "    $matched = $false\n"
                "    foreach ($pf in $existing) {\n"
                f"        if ($pf.Name -ieq '{pf_name}') {{\n"
                f"            Set-CimInstance -InputObject $pf -Property @{{ InitialSize = {size_mb}; MaximumSize = {size_mb} }}\n"
                "            $matched = $true\n"
                "        } else {\n"
                "            Remove-CimInstance -InputObject $pf -ErrorAction SilentlyContinue\n"
                "        }\n"
                "    }\n"
                "    if (-not $matched) {\n"
                f"        New-CimInstance -ClassName Win32_PageFileSetting -Property @{{ Name = '{pf_name}'; InitialSize = {size_mb}; MaximumSize = {size_mb} }} | Out-Null\n"
                "    }\n"
                f"    Set-Content -Path '{res_escaped}' -Value 'OK|{size_gb}GB|{drive_clean}' -Encoding UTF8\n"
                "} catch {\n"
                f"    Set-Content -Path '{res_escaped}' -Value ('ERR|' + $_.Exception.Message) -Encoding UTF8\n"
                "    exit 1\n"
                "}\n"
            )

        script_path.write_text(ps_code, encoding="utf-8")

        # Launch elevated PowerShell via ShellExecuteW ("runas")
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        ]
        shell32.ShellExecuteW.restype = wintypes.HINSTANCE

        params = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script_path}"'
        ret = shell32.ShellExecuteW(None, "runas", "powershell.exe", params, str(work_dir), 0)
        if ret <= 32:
            return False, "ยกเลิกการขอสิทธิ์ผู้ดูแลระบบ (UAC) หรือไม่สามารถเปิด PowerShell แบบ Admin ได้"

        # Wait up to 45 seconds for UAC confirmation + elevated PowerShell CIM execution
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            if result_path.is_file():
                # Strip UTF-8 BOM written by Windows PowerShell 5.1 (`-Encoding UTF8`)
                text = result_path.read_text(encoding="utf-8-sig", errors="ignore").lstrip("\ufeff").strip()
                if text.startswith("OK|"):
                    if size_gb <= 0:
                        return True, "คืนค่า Pagefile เป็นแบบอัตโนมัติ (Windows Managed) เรียบร้อยแล้ว"
                    return True, f"ตั้งค่า Pagefile (Virtual RAM) เป็น {size_gb} GB บนไดรฟ์ {drive_clean} เรียบร้อยแล้ว"
                if text.startswith("ERR|"):
                    return False, f"ตั้งค่า Pagefile ไม่สำเร็จ: {text[4:]}"
            time.sleep(0.3)

        return False, "หมดเวลารอผลลัพธ์จาก PowerShell (กรุณากด Yes ที่หน้าต่างขอสิทธิ์ผู้ดูแลระบบแล้วลองใหม่)"

    @staticmethod
    def _get_process_exe_path(pid: int) -> Optional[Path]:
        """Return full executable path for a running PID via QueryFullProcessImageNameW."""
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not hproc:
            return None
        try:
            kernel32.QueryFullProcessImageNameW.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD),
            ]
            kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                p = Path(buf.value)
                if p.is_file():
                    return p
            return None
        except Exception:
            return None
        finally:
            kernel32.CloseHandle(hproc)

    def sync_roblox_registry_to_running_version(self) -> Optional[str]:
        """
        Prevent Roblox's background A/B channel updater (e.g. -channel zallocationratezero)
        from hijacking HKCU roblox-player: to another Versions folder while game windows are
        already open — which would cause the next launch to invoke RobloxPlayerInstaller and
        kill all running RobloxPlayerBeta.exe processes!
        Returns the restored version folder name if a mismatch was repaired, else None.
        """
        procs = self.list_game_processes(refresh_metadata=False, include_tray=False)
        if not procs:
            return None
        exe_counts: Dict[str, int] = {}
        exe_by_key: Dict[str, Path] = {}
        for p in procs:
            exe_p = self._get_process_exe_path(p.pid)
            if exe_p and exe_p.name.lower() == "robloxplayerbeta.exe":
                key = str(exe_p).lower()
                exe_counts[key] = exe_counts.get(key, 0) + 1
                exe_by_key[key] = exe_p
        if not exe_counts:
            return None
        best_key = max(exe_counts.items(), key=lambda kv: kv[1])[0]
        active_exe = exe_by_key[best_key]

        # Inspect current HKCU roblox-player command
        cur_cmd = ""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command") as k:
                val, _ = winreg.QueryValueEx(k, None)
                cur_cmd = str(val or "").strip()
        except OSError:
            pass

        if str(active_exe).lower() in cur_cmd.lower():
            return None

        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, "URL: Roblox Protocol")
                winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\DefaultIcon") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, f'"{active_exe}",0')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, f'"{active_exe}" %1')
            return active_exe.parent.name
        except OSError:
            return None

    def is_roblox_installer_running(self) -> bool:
        """Return True if RobloxPlayerInstaller / Launcher is currently updating or handing off a launch."""
        try:
            return bool(
                self._snapshot_pids_by_names({"robloxplayerinstaller.exe", "robloxplayerlauncher.exe"})
            )
        except Exception:
            return False

    @staticmethod
    def did_log_handoff_to_installer(log_path: Optional[Path]) -> bool:
        """Return True if a short-lived RobloxPlayerBeta log handed off launch to RobloxPlayerInstaller."""
        if not log_path or not log_path.is_file():
            return False
        try:
            text = log_path.read_text(encoding="utf-8", errors="ignore")[:16384].lower()
            return ("update thread: start" in text and "robloxplayerinstaller.exe" in text) or (
                "[flog::updatecontroller] update thread: start" in text
            )
        except OSError:
            return False

    @staticmethod
    def _find_roblox_player_exe_on_disk() -> Optional[Path]:
        """Locate the newest installed RobloxPlayerBeta.exe on disk."""
        candidates: List[Path] = []
        for base_env in ("LOCALAPPDATA", "PROGRAMFILES(X86)", "PROGRAMFILES"):
            base = os.environ.get(base_env, "")
            if not base:
                continue
            ver_dir = Path(base) / "Roblox" / "Versions"
            if ver_dir.is_dir():
                for child in ver_dir.iterdir():
                    if child.is_dir():
                        beta = child / "RobloxPlayerBeta.exe"
                        if beta.is_file():
                            candidates.append(beta)
        if not candidates:
            return None
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0]

    @classmethod
    def repair_roblox_player_registry(cls) -> bool:
        """If RobloxPlayerBeta.exe exists on disk but roblox-player: protocol is broken, repair HKCU registration."""
        exe = cls._find_roblox_player_exe_on_disk()
        if not exe:
            return False
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, "URL: Roblox Protocol")
                winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\DefaultIcon") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, f'"{exe}",0')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command") as k:
                winreg.SetValueEx(k, None, 0, winreg.REG_SZ, f'"{exe}" %1')
            return True
        except OSError:
            return False

    @classmethod
    def is_roblox_player_installed(cls) -> bool:
        """Verify roblox-player: protocol points to a valid .exe, auto-repairing from disk if broken."""
        for root_hive, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command"),
            (winreg.HKEY_CLASSES_ROOT, r"roblox-player\shell\open\command"),
        ):
            try:
                with winreg.OpenKey(root_hive, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, None)
                    cmd = str(val or "").strip()
                    m = re.search(r'"([^"]+\.exe)"|([^\s]+\.exe)', cmd, re.IGNORECASE)
                    if m:
                        exe_p = Path(m.group(1) or m.group(2))
                        if exe_p.is_file():
                            return True
            except OSError:
                pass

        return cls.repair_roblox_player_registry()

    @staticmethod
    def download_and_launch_roblox_installer() -> Tuple[bool, str]:
        """Download official RobloxPlayerInstaller.exe and launch it."""
        import tempfile

        url = "https://www.roblox.com/download/client"
        dest = Path(tempfile.gettempdir()) / "RobloxPlayerInstaller.exe"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RobloxAutoRejoiner/1.2"})
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                data = resp.read()
            if len(data) < 200_000:
                return False, "ไฟล์ติดตั้ง Roblox ที่ดาวน์โหลดได้มีขนาดผิดปกติ กรุณาโหลดจาก https://www.roblox.com/download"
            dest.write_bytes(data)
            os.startfile(str(dest))  # type: ignore[attr-defined]
            return True, f"เปิดติดตั้ง Roblox Player แล้ว ({dest})"
        except Exception as exc:
            return False, f"ดาวน์โหลดตัวติดตั้ง Roblox ไม่สำเร็จ: {exc}"

    # ── Anti-AFK & Macro / Auto-Click helpers ──────────────────────────────────
    _MACRO_VK_MAP = {
        "SPACE": 0x20,
        "W": 0x57,
        "A": 0x41,
        "S": 0x53,
        "D": 0x44,
        "E": 0x45,
        "F": 0x46,
        "R": 0x52,
        "Q": 0x51,
        "1": 0x31,
        "2": 0x32,
        "3": 0x33,
        "4": 0x34,
        "ENTER": 0x0D,
    }

    @staticmethod
    def _post_key_tap(hwnd: int, vk_code: int, hold_sec: float = 0.08) -> None:
        WM_KEYDOWN = 0x0100
        WM_KEYUP = 0x0101
        scan = user32.MapVirtualKeyW(vk_code, 0) if hasattr(user32, "MapVirtualKeyW") else 0
        lparam_down = 1 | (scan << 16)
        lparam_up = 1 | (scan << 16) | (1 << 30) | (1 << 31)
        user32.PostMessageW(hwnd, WM_KEYDOWN, vk_code, lparam_down)
        time.sleep(hold_sec)
        user32.PostMessageW(hwnd, WM_KEYUP, vk_code, lparam_up)

    def send_anti_afk_to_pid(self, pid: int, human_jitter: bool = True) -> bool:
        """Send a gentle human-like key tap to a single Roblox PID."""
        hwnds = self.find_windows_for_pid(pid, visible_only=False)
        if not hwnds:
            return False
        hwnd = hwnds[0]
        afk_vks = (0x20, 0x20, 0x57, 0x41, 0x53, 0x44)
        try:
            vk = random.choice(afk_vks) if human_jitter else 0x20
            hold = random.uniform(0.05, 0.13) if human_jitter else 0.07
            self._post_key_tap(hwnd, vk, hold_sec=hold)
            if human_jitter and random.random() < 0.30:
                time.sleep(random.uniform(0.18, 0.50))
                self._post_key_tap(hwnd, 0x20, hold_sec=random.uniform(0.05, 0.11))
            return True
        except Exception:
            return False

    def send_anti_afk_to_windows(self, exclude_pids: Optional[Set[int]] = None, human_jitter: bool = True) -> int:
        """Send a gentle key tap via PostMessageW to every active Roblox window (with optional human-like jitter)."""
        exclude = exclude_pids or set()
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        sent = 0
        afk_vks = (0x20, 0x20, 0x57, 0x41, 0x53, 0x44)  # Space (weighted), W, A, S, D
        for proc in procs:
            if proc.pid in exclude or not proc.hwnd:
                continue
            try:
                vk = random.choice(afk_vks) if human_jitter else 0x20
                hold = random.uniform(0.05, 0.13) if human_jitter else 0.07
                self._post_key_tap(proc.hwnd, vk, hold_sec=hold)
                if human_jitter and random.random() < 0.30:
                    time.sleep(random.uniform(0.18, 0.50))
                    self._post_key_tap(proc.hwnd, 0x20, hold_sec=random.uniform(0.05, 0.11))
                sent += 1
                if human_jitter and sent < len(procs):
                    time.sleep(random.uniform(0.15, 0.45))
            except Exception:
                pass
        return sent

    def capture_roblox_cursor_ratio(self) -> Tuple[bool, str, float, float]:
        """Capture current mouse position relative to the Roblox window under cursor (0.0..1.0)."""
        pt = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(pt)):
            return False, "ไม่สามารถอ่านตำแหน่งเมาส์ได้", 0.5, 0.5
        raw_hwnd = user32.WindowFromPoint(pt)
        if not raw_hwnd:
            return False, "ไม่พบหน้าต่างใต้ตำแหน่งเมาส์", 0.5, 0.5
        root_hwnd = user32.GetAncestor(raw_hwnd, 2) or raw_hwnd  # GA_ROOT = 2
        w_pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(root_hwnd, ctypes.byref(w_pid))
        pid = int(w_pid.value)
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        matched = next((p for p in procs if p.pid == pid), None)
        if not matched:
            return False, "ตำแหน่งที่วางเมาส์ไม่ได้อยู่บนหน้าต่างเกม Roblox", 0.5, 0.5
        crc = wintypes.RECT()
        if not user32.GetClientRect(root_hwnd, ctypes.byref(crc)):
            return False, "อ่านขนาดพื้นที่หน้าต่าง Roblox ไม่สำเร็จ", 0.5, 0.5
        tl = wintypes.POINT(0, 0)
        user32.ClientToScreen(root_hwnd, ctypes.byref(tl))
        cw = max(1, crc.right - crc.left)
        ch = max(1, crc.bottom - crc.top)
        rx = max(0.0, min(1.0, (pt.x - tl.x) / float(cw)))
        ry = max(0.0, min(1.0, (pt.y - tl.y) / float(ch)))
        return True, f"จับตำแหน่งสำเร็จบน PID {pid} ({int(rx*100)}%, {int(ry*100)}%)", rx, ry

    @staticmethod
    def _bring_hwnd_to_front_in_place(hwnd: int) -> None:
        """Bring a visible window to foreground without moving or resizing it."""
        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)
        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)

    @staticmethod
    def _move_cursor_human_curve(target_x: int, target_y: int) -> None:
        """Move cursor along a subtle quadratic Bezier curve with ease-in-out timing like a human hand."""
        cur = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(cur)):
            user32.SetCursorPos(target_x, target_y)
            return
        x0, y0 = cur.x, cur.y
        dx, dy = target_x - x0, target_y - y0
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 8.0:
            user32.SetCursorPos(target_x, target_y)
            return
        # Control point slightly offset perpendicular to path
        mid_x = (x0 + target_x) / 2.0
        mid_y = (y0 + target_y) / 2.0
        arc = min(65.0, max(12.0, dist * random.uniform(0.08, 0.22))) * random.choice((-1.0, 1.0))
        nx, ny = -dy / dist, dx / dist
        ctrl_x = mid_x + nx * arc
        ctrl_y = mid_y + ny * arc

        steps = random.randint(10, 16)
        total_dur = random.uniform(0.10, 0.22)
        step_sleep = total_dur / steps
        for i in range(1, steps + 1):
            raw_t = i / float(steps)
            # Smoothstep ease-in-out
            t = raw_t * raw_t * (3.0 - 2.0 * raw_t)
            inv = 1.0 - t
            px = int(inv * inv * x0 + 2.0 * inv * t * ctrl_x + t * t * target_x)
            py = int(inv * inv * y0 + 2.0 * inv * t * ctrl_y + t * t * target_y)
            user32.SetCursorPos(px, py)
            time.sleep(step_sleep * random.uniform(0.75, 1.25))
        user32.SetCursorPos(target_x, target_y)

    def run_macro_points_on_windows(
        self,
        points: List[dict],
        exclude_pids: Optional[Set[int]] = None,
        click_mode: str = "real_click",
        human_jitter: bool = True,
        curved_mouse: bool = True,
    ) -> int:
        """Execute configured click/key macro points across all active Roblox windows."""
        if not points:
            return 0
        exclude = exclude_pids or set()
        procs = self.list_game_processes(refresh_metadata=True, include_tray=False)
        active = [p for p in procs if p.pid not in exclude and p.hwnd]
        if not active:
            return 0

        WM_MOUSEMOVE = 0x0200
        WM_LBUTTONDOWN = 0x0201
        WM_LBUTTONUP = 0x0202
        MK_LBUTTON = 0x0001
        MOUSEEVENTF_LEFTDOWN = 0x0002
        MOUSEEVENTF_LEFTUP = 0x0004

        orig_pt = wintypes.POINT()
        has_orig = bool(user32.GetCursorPos(ctypes.byref(orig_pt))) if click_mode == "real_click" else False

        executed_windows = 0
        try:
            for proc in active:
                hwnd = proc.hwnd
                crc = wintypes.RECT()
                if not user32.GetClientRect(hwnd, ctypes.byref(crc)):
                    continue
                cw = max(1, crc.right - crc.left)
                ch = max(1, crc.bottom - crc.top)
                rc = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(rc))
                is_onscreen = (not user32.IsIconic(hwnd)) and rc.left > -16000 and rc.top > -16000

                if click_mode == "real_click":
                    if not is_onscreen:
                        continue
                    self._bring_hwnd_to_front_in_place(hwnd)
                    time.sleep(0.08)

                did_any = False
                for pt in points:
                    act = str(pt.get("action") or "click")
                    delay_s = max(0.05, min(5.0, float(pt.get("delay_ms") or 200) / 1000.0))
                    if act == "key":
                        kname = str(pt.get("key") or "Space").strip().upper()
                        vk = self._MACRO_VK_MAP.get(kname, 0x20)
                        self._post_key_tap(hwnd, vk, hold_sec=0.07)
                        did_any = True
                    else:
                        rx = max(0.0, min(1.0, float(pt.get("rx", 0.5))))
                        ry = max(0.0, min(1.0, float(pt.get("ry", 0.5))))
                        # Scale human jitter gently with window size (±1.2%, clamped 4..10 px)
                        j_lim_x = max(4, min(10, int(round(cw * 0.012))))
                        j_lim_y = max(4, min(10, int(round(ch * 0.012))))
                        jx = random.randint(-j_lim_x, j_lim_x) if human_jitter else 0
                        jy = random.randint(-j_lim_y, j_lim_y) if human_jitter else 0
                        cx = max(1, min(cw - 1, int(rx * cw) + jx))
                        cy = max(1, min(ch - 1, int(ry * ch) + jy))
                        if click_mode == "real_click":
                            tl = wintypes.POINT(0, 0)
                            user32.ClientToScreen(hwnd, ctypes.byref(tl))
                            sx, sy = tl.x + cx, tl.y + cy
                            if curved_mouse and human_jitter:
                                self._move_cursor_human_curve(sx, sy)
                                time.sleep(random.uniform(0.04, 0.09))
                            else:
                                user32.SetCursorPos(sx, sy)
                                time.sleep(0.08)
                            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                            time.sleep(random.uniform(0.045, 0.085) if human_jitter else 0.06)
                            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                            did_any = True
                        else:
                            lparam = (cy << 16) | (cx & 0xFFFF)
                            user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lparam)
                            user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
                            time.sleep(0.04)
                            user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lparam)
                            did_any = True
                    if human_jitter:
                        time.sleep(delay_s * random.uniform(0.8, 1.25))
                    else:
                        time.sleep(delay_s)
                if did_any:
                    executed_windows += 1
        finally:
            if click_mode == "real_click" and has_orig:
                user32.SetCursorPos(orig_pt.x, orig_pt.y)
        return executed_windows

    def is_window_clickable_onscreen(self, pid: int) -> bool:
        """Return True only if PID owns a visible, non-minimized, on-screen Roblox window (>=120x120)."""
        hwnds = self.find_windows_for_pid(pid, visible_only=True)
        if not hwnds:
            return False
        hwnd = hwnds[0]
        if user32.IsIconic(hwnd):
            return False
        rc = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return False
        if rc.left <= -16000 or rc.top <= -16000:
            return False
        crc = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(crc)):
            return False
        return (crc.right - crc.left) >= 120 and (crc.bottom - crc.top) >= 120

    def send_random_human_click_to_pid(self, pid: int, restore_cursor: bool = True) -> Tuple[bool, str]:
        """
        Click a random safe spot (18%-82% X, 22%-78% Y — avoiding close X / topbar menu)
        on a visible Roblox window using a curved Bezier cursor path, then restore cursor.
        """
        hwnds = self.find_windows_for_pid(pid, visible_only=True)
        if not hwnds:
            return False, "ไม่พบหน้าต่างที่แสดงอยู่"
        hwnd = hwnds[0]
        if user32.IsIconic(hwnd):
            return False, "หน้าต่างพับลง Taskbar อยู่"
        rc = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return False, "อ่านขอบหน้าต่างไม่ได้"
        if rc.left <= -16000 or rc.top <= -16000:
            return False, "หน้าต่างถูกซ่อนอยู่นอกหน้าจอ"
        crc = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(crc)):
            return False, "อ่านพื้นที่ Client ไม่ได้"
        cw = crc.right - crc.left
        ch = crc.bottom - crc.top
        if cw < 120 or ch < 120:
            return False, "หน้าต่างเล็กเกินไป"

        # Choose a button-free empty spot strictly inside the safe playfield area
        # (avoids left sidebar, top HUD/controls, bottom HUD/hero bar, and open popup/shop modals).
        try:
            from gem_ocr import find_safe_empty_click_point
            picked_pt = find_safe_empty_click_point(hwnd)
            if picked_pt is None:
                return False, "พบหน้าต่าง Popup/ร้านค้าเปิดอยู่ — ข้ามการคลิกเพื่อกันโดนปุ่ม"
            rx, ry = picked_pt
        except Exception:
            corridors = (
                (0.18, 0.68, 0.25, 0.44),
                (0.36, 0.66, 0.44, 0.54),
                (0.28, 0.80, 0.70, 0.76),
            )
            x_lo, x_hi, y_lo, y_hi = random.choice(corridors)
            rx = random.uniform(x_lo, x_hi)
            ry = random.uniform(y_lo, y_hi)
        tl = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(tl))
        sx = tl.x + int(rx * cw)
        sy = tl.y + int(ry * ch)

        MOUSEEVENTF_LEFTDOWN = 0x0002
        MOUSEEVENTF_LEFTUP = 0x0004
        orig_pt = wintypes.POINT()
        has_orig = bool(user32.GetCursorPos(ctypes.byref(orig_pt))) if restore_cursor else False
        try:
            self._bring_hwnd_to_front_in_place(hwnd)
            time.sleep(random.uniform(0.06, 0.12))
            self._move_cursor_human_curve(sx, sy)
            time.sleep(random.uniform(0.05, 0.11))
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(random.uniform(0.045, 0.095))
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            if random.random() < 0.30:
                time.sleep(random.uniform(0.06, 0.14))
                user32.SetCursorPos(sx + random.randint(-12, 12), sy + random.randint(-8, 8))
            return True, f"({int(rx * 100)}%, {int(ry * 100)}%)"
        except Exception as exc:
            return False, str(exc)
        finally:
            if restore_cursor and has_orig:
                user32.SetCursorPos(orig_pt.x, orig_pt.y)

    @staticmethod
    def is_log_auth_401_zombie(log_path: Optional[Path], min_hits: int = 4) -> bool:
        """
        Return True ONLY when a Roblox log shows repeated 401 Unauthorized SignalR/WebSocket
        loops with NO userid, NO active game connection, and NO Human Verification prompt.
        Catches logged-out zombie windows that otherwise sit in RAM spamming 401 every 30s.
        """
        if not log_path or not log_path.is_file():
            return False
        if RobloxMonitor.is_log_awaiting_security(log_path):
            return False
        if RobloxMonitor.is_log_connected(log_path):
            return False
        if RobloxMonitor.extract_userid_from_log(log_path):
            return False
        text = RobloxMonitor._read_filtered_log_tail(log_path)
        if not text:
            return False
        hits = 0
        for _m in AUTH_401_LOOP_PATTERN.finditer(text):
            hits += 1
            if hits >= min_hits:
                return True
        return False

    def cleanup_auth_401_zombies(
        self,
        exclude_pids: Optional[Set[int]] = None,
        min_age_seconds: float = 90.0,
        stop_event: Optional[object] = None,
    ) -> List[int]:
        """
        Close idle logged-out Roblox processes stuck in a 401 Unauthorized SignalR loop
        (never touches connected games, Human Verification windows, or excluded PIDs).
        """
        skip = set(exclude_pids or ())
        now_ts = time.time()
        procs = self.list_game_processes(refresh_metadata=True, include_tray=True)
        zombies: List[int] = []
        for proc in procs:
            if proc.pid in skip:
                continue
            if self.has_active_game_udp(proc.pid):
                continue
            started = self._get_process_start_time(proc.pid)
            if started is not None and (now_ts - started) < min_age_seconds:
                continue
            log_p = proc.log_path or self.resolve_log_for_pid(proc.pid)
            if log_p and self.is_log_auth_401_zombie(log_p):
                zombies.append(proc.pid)
        if len(zombies) > 1:
            random.shuffle(zombies)
        closed: List[int] = []
        for idx, pid in enumerate(zombies):
            if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
                break
            if self.close_pid(pid, graceful_timeout=1.2):
                closed.append(pid)
                if idx < len(zombies) - 1:
                    delay_s = random.uniform(1.0, 2.5)
                    if stop_event is not None and hasattr(stop_event, "wait"):
                        if stop_event.wait(delay_s):
                            break
                    else:
                        time.sleep(delay_s)
        return closed

    def prune_old_roblox_logs(
        self,
        max_age_hours: float = 36.0,
        max_total_mb: float = 250.0,
    ) -> Tuple[int, float]:
        """
        Delete stale closed Roblox log files in %LOCALAPPDATA%\\Roblox\\logs to prevent
        multi-GB disk bloat during 24/7 Multi-Roblox runs. Never deletes logs owned by live PIDs.
        Returns (deleted_count, freed_mb).
        """
        log_dir = self.logs_dir
        if not log_dir or not log_dir.is_dir():
            return 0, 0.0

        active_paths: Set[str] = set()
        try:
            for proc in self.list_game_processes(refresh_metadata=True, include_tray=True):
                lp = proc.log_path or self.resolve_log_for_pid(proc.pid)
                if lp:
                    active_paths.add(str(lp).lower())
        except Exception:
            pass

        now_ts = time.time()
        cutoff_ts = now_ts - max(1.0, float(max_age_hours)) * 3600.0
        deleted = 0
        freed_bytes = 0
        survivors: List[Tuple[float, int, Path]] = []

        try:
            entries = list(log_dir.glob("*.log"))
        except Exception:
            return 0, 0.0

        for path in entries:
            if str(path).lower() in active_paths:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            if st.st_mtime < cutoff_ts:
                try:
                    path.unlink(missing_ok=True)
                    deleted += 1
                    freed_bytes += st.st_size
                except OSError:
                    pass
            else:
                survivors.append((st.st_mtime, st.st_size, path))

        # Enforce total size cap for inactive logs (oldest first)
        budget_bytes = int(max(20.0, float(max_total_mb)) * 1024 * 1024)
        total_bytes = sum(sz for _, sz, _ in survivors)
        if total_bytes > budget_bytes:
            survivors.sort(key=lambda item: item[0])
            for mtime, sz, path in survivors:
                if total_bytes <= budget_bytes:
                    break
                # Keep very recent logs (<10 min) untouched
                if (now_ts - mtime) < 600.0:
                    continue
                try:
                    path.unlink(missing_ok=True)
                    deleted += 1
                    freed_bytes += sz
                    total_bytes -= sz
                except OSError:
                    pass

        return deleted, round(freed_bytes / (1024.0 * 1024.0), 2)
