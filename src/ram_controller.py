"""Win32 controller for Roblox Account Manager (pure Python stdlib, zero pip dependencies)."""

from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple


DEFAULT_RAM_DIR = Path(r"D:\Roblox.Account.Manager")
DEFAULT_RAM_EXE = DEFAULT_RAM_DIR / "Roblox Account Manager.exe"

# Win32 Constants
PROCESS_VM_OPERATION = 0x0008
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04

# ListView Messages & Flags
LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4       # 0x1004
LVM_GETITEMRECT = LVM_FIRST + 14       # 0x100E
LVM_ENSUREVISIBLE = LVM_FIRST + 19     # 0x1013
LVM_SCROLL = LVM_FIRST + 20            # 0x1014
LVM_SETITEMSTATE = LVM_FIRST + 43      # 0x102B
LVM_GETITEMSTATE = LVM_FIRST + 44      # 0x102C
LVM_GETITEMTEXTW = LVM_FIRST + 115     # 0x1073

LVIF_TEXT = 0x0001
LVIF_STATE = 0x0008
LVIS_FOCUSED = 0x0001
LVIS_SELECTED = 0x0002

LVIR_BOUNDS = 0
LVIR_LABEL = 2

# Window & Button Messages
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SW_SHOW = 5
SW_RESTORE = 9
HWND_TOPMOST = ctypes.c_void_p(-1)
HWND_NOTOPMOST = ctypes.c_void_p(-2)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
LWA_ALPHA = 0x00000002
WM_CLOSE = 0x0010
WM_SETTEXT = 0x000C
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
BM_CLICK = 0x00F5

# SendInput Mouse Constants
INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# Toolhelp32 Snapshot
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class LVITEMW32(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint32),
        ("iItem", ctypes.c_int32),
        ("iSubItem", ctypes.c_int32),
        ("state", ctypes.c_uint32),
        ("stateMask", ctypes.c_uint32),
        ("pszText", ctypes.c_uint32),
        ("cchTextMax", ctypes.c_int32),
        ("iImage", ctypes.c_int32),
        ("lParam", ctypes.c_uint32),
        ("iIndent", ctypes.c_int32),
        ("iGroupId", ctypes.c_int32),
        ("cColumns", ctypes.c_uint32),
        ("puColumns", ctypes.c_uint32),
        ("piColFmt", ctypes.c_uint32),
        ("iGroup", ctypes.c_int32),
    ]


class LVITEMW64(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint32),
        ("iItem", ctypes.c_int32),
        ("iSubItem", ctypes.c_int32),
        ("state", ctypes.c_uint32),
        ("stateMask", ctypes.c_uint32),
        ("_pad0", ctypes.c_uint32),
        ("pszText", ctypes.c_uint64),
        ("cchTextMax", ctypes.c_int32),
        ("iImage", ctypes.c_int32),
        ("lParam", ctypes.c_uint64),
        ("iIndent", ctypes.c_int32),
        ("iGroupId", ctypes.c_int32),
        ("cColumns", ctypes.c_uint32),
        ("_pad1", ctypes.c_uint32),
        ("puColumns", ctypes.c_uint64),
        ("piColFmt", ctypes.c_uint64),
        ("iGroup", ctypes.c_int32),
        ("_pad2", ctypes.c_uint32),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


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


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ENUM_WND_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND

user32.EnumWindows.argtypes = [ENUM_WND_PROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.EnumChildWindows.argtypes = [wintypes.HWND, ENUM_WND_PROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL

user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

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

user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL

user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL

user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t

SMTO_ABORTIFHUNG = 0x0002
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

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

GA_ROOT = 2
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND

user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG

user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG

user32.SetLayeredWindowAttributes.argtypes = [
    wintypes.HWND,
    wintypes.COLORREF,
    ctypes.c_ubyte,
    wintypes.DWORD,
]
user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

user32.GetLayeredWindowAttributes.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.COLORREF),
    ctypes.POINTER(ctypes.c_ubyte),
    ctypes.POINTER(wintypes.DWORD),
]
user32.GetLayeredWindowAttributes.restype = wintypes.BOOL

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.IsWow64Process.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
kernel32.IsWow64Process.restype = wintypes.BOOL

kernel32.VirtualAllocEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_size_t,
    wintypes.DWORD,
    wintypes.DWORD,
]
kernel32.VirtualAllocEx.restype = ctypes.c_void_p

kernel32.VirtualFreeEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_size_t,
    wintypes.DWORD,
]
kernel32.VirtualFreeEx.restype = wintypes.BOOL

kernel32.WriteProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.WriteProcessMemory.restype = wintypes.BOOL

kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.restype = wintypes.BOOL

kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL

kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL


def enable_dpi_awareness() -> None:
    """Ensure accurate screen coordinates on scaled Windows displays (125%, 150%, etc.)."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def resolve_ram_exe(custom_path: str = "") -> Optional[Path]:
    """Locate Roblox Account Manager.exe from configured folder/file path."""
    if not custom_path or not custom_path.strip():
        return None
    p = Path(custom_path.strip())
    if p.is_file() and p.name.lower().endswith(".exe"):
        return p
    if p.is_dir():
        exe = p / "Roblox Account Manager.exe"
        if exe.is_file():
            return exe
    return None


@dataclass
class AccountItem:
    index: int
    username: str
    alias: str = ""
    description: str = ""
    selected: bool = False


@dataclass
class RAMStatus:
    connected: bool
    main_hwnd: Optional[int] = None
    listview_hwnd: Optional[int] = None
    pid: Optional[int] = None
    is_minimized: bool = False
    account_count: int = 0
    has_join_button: bool = False
    has_follow_button: bool = False
    error: str = ""


class RAMError(RuntimeError):
    """Raised when Roblox Account Manager cannot be accessed or controlled."""


class RAMController:
    """Controls Roblox Account Manager via Win32 APIs."""

    WINDOW_TITLE = "Roblox Account Manager"

    def __init__(self) -> None:
        self._saved_exstyle_by_hwnd: dict[int, int] = {}
        self._pending_launch_errors: List[str] = []

    def pop_launch_error_dialogs(self) -> List[str]:
        errs = list(self._pending_launch_errors)
        self._pending_launch_errors.clear()
        return errs

    @staticmethod
    def _is_window_layered_hidden(hwnd: int) -> bool:
        ex = int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE) or 0)
        if not (ex & WS_EX_LAYERED):
            return False
        alpha = ctypes.c_ubyte(255)
        flags = wintypes.DWORD(0)
        if user32.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha), ctypes.byref(flags)):
            if (int(flags.value) & LWA_ALPHA) and int(alpha.value) == 0:
                return True
        return False

    def _restore_cloaked_window(self, main_hwnd: int) -> None:
        """Restore window opacity and extended styles if previously hidden invisibly."""
        cur_ex = int(user32.GetWindowLongW(main_hwnd, GWL_EXSTYLE) or 0)
        was_cloaked = self._is_window_layered_hidden(main_hwnd)
        saved_ex = self._saved_exstyle_by_hwnd.pop(main_hwnd, None)
        if not was_cloaked and saved_ex is None:
            return
        if cur_ex & WS_EX_LAYERED:
            user32.SetLayeredWindowAttributes(main_hwnd, 0, 255, LWA_ALPHA)
        if saved_ex is not None:
            target_ex = saved_ex
        else:
            target_ex = cur_ex & ~(WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT)
        if target_ex != cur_ex:
            user32.SetWindowLongW(main_hwnd, GWL_EXSTYLE, target_ex)
        user32.SetWindowPos(
            main_hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
        )

    @staticmethod
    def _get_class_name(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, buf, 256)
        return buf.value

    @staticmethod
    def _get_window_text(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        return buf.value

    @staticmethod
    def _make_lparam(x: int, y: int) -> int:
        return ((y & 0xFFFF) << 16) | (x & 0xFFFF)

    def launch_ram(self, ram_folder: str = "") -> Path:
        """Start Roblox Account Manager.exe from the configured folder."""
        exe = resolve_ram_exe(ram_folder)
        if not exe:
            raise RAMError(
                "ยังไม่ได้ตั้งค่าตำแหน่งหรือหาไม่พบไฟล์ Roblox Account Manager.exe\n"
                "กรุณากดปุ่ม 'Browse...' เพื่อเลือกโฟลเดอร์ของ Roblox Account Manager ก่อนครับ"
            )
        subprocess.Popen([str(exe)], cwd=str(exe.parent))
        return exe

    def find_main_window(self) -> Optional[int]:
        """Locate the main Roblox Account Manager window."""
        hwnd = user32.FindWindowW(None, self.WINDOW_TITLE)
        if hwnd and self._find_listview(hwnd):
            return int(hwnd)

        found: List[int] = []

        def callback(h: int, _lp: int) -> bool:
            title = self._get_window_text(h)
            if self.WINDOW_TITLE.lower() in title.lower():
                if self._find_listview(h):
                    found.append(int(h))
                    return False
            return True

        user32.EnumWindows(ENUM_WND_PROC(callback), 0)
        return found[0] if found else None

    def _enum_children(self, parent_hwnd: int) -> List[Tuple[int, str, str]]:
        children: List[Tuple[int, str, str]] = []

        def callback(h: int, _lp: int) -> bool:
            children.append((int(h), self._get_class_name(h), self._get_window_text(h)))
            return True

        user32.EnumChildWindows(parent_hwnd, ENUM_WND_PROC(callback), 0)
        return children

    def _find_listview(self, main_hwnd: int) -> Optional[int]:
        for hwnd, cls, _txt in self._enum_children(main_hwnd):
            if "SysListView32" in cls:
                return hwnd
        return None

    def _find_button(self, main_hwnd: int, label: str) -> Optional[int]:
        target = label.strip().lower()
        for hwnd, cls, txt in self._enum_children(main_hwnd):
            if "BUTTON" in cls.upper() and txt.strip().lower() == target:
                return hwnd
        return None

    def _find_button_prefix(self, parent_hwnd: int, prefixes: Tuple[str, ...]) -> Optional[int]:
        exact = self._find_button(parent_hwnd, prefixes[0])
        if exact:
            return exact
        norm_prefixes = tuple(p.strip().lower() for p in prefixes if p.strip())
        for hwnd, cls, txt in self._enum_children(parent_hwnd):
            if "BUTTON" not in cls.upper():
                continue
            low = txt.strip().lower()
            if any(low.startswith(p) for p in norm_prefixes):
                return hwnd
        return None

    def dismiss_ram_error_dialogs(self) -> Tuple[List[str], List[str]]:
        """
        Detect and click OK on stacked Roblox Account Manager error popups:
        1) Auth-expired dialogs ('Invalid Authentication Ticket / signed you out')
        2) Banned / Deleted / Moderated account dialogs.
        Returns (auth_expired_msgs, banned_msgs).
        """
        ram_pid = 0
        main_hwnd = self.find_main_window()
        if main_hwnd:
            pid_w = wintypes.DWORD()
            user32.GetWindowThreadProcessId(main_hwnd, ctypes.byref(pid_w))
            ram_pid = int(pid_w.value or 0)

        auth_keywords = (
            "invalid authentication ticket",
            "failed to get authentication ticket",
            "re-add the account",
            "signed you out",
        )
        ban_keywords = (
            "account has been deleted",
            "account deleted",
            "account has been banned",
            "has been banned",
            "is banned",
            "permanently banned",
            "temporarily banned",
            "banned for ",
            "account terminated",
            "has been terminated",
            "account moderated",
            "has been moderated",
            "account suspended",
            "reactivate my account",
            "reactivate account",
            "moderator note",
            "account warning",
        )
        launch_keywords = (
            "failed to launch roblox",
            "try re-installing roblox",
            "application not found",
            "cannot find the file specified",
        )
        auth_msgs: List[str] = []
        ban_msgs: List[str] = []

        for _pass in range(6):
            matches: List[Tuple[int, str, Optional[int], bool, bool, bool]] = []

            def callback(h: int, _lp: int) -> bool:
                if not user32.IsWindowVisible(h):
                    return True
                cls = self._get_class_name(h)
                pid_w = wintypes.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid_w))
                win_pid = int(pid_w.value or 0)

                if cls != "#32770" and (ram_pid == 0 or win_pid != ram_pid):
                    return True
                if main_hwnd and h == main_hwnd:
                    return True
                if ram_pid and win_pid != ram_pid and cls != "#32770":
                    return True

                texts: List[str] = []
                ok_btn: Optional[int] = None
                fallback_btn: Optional[int] = None
                for ch_hwnd, ch_cls, ch_txt in self._enum_children(h):
                    clean = ch_txt.strip()
                    if "STATIC" in ch_cls.upper() and clean:
                        texts.append(clean)
                    elif "BUTTON" in ch_cls.upper():
                        if fallback_btn is None:
                            fallback_btn = ch_hwnd
                        if clean.lower() in ("ok", "ตกลง", "yes", "close", "ปิด"):
                            ok_btn = ch_hwnd

                joined = " | ".join(texts).strip()
                low = joined.lower()
                is_ban = any(k in low for k in ban_keywords)
                is_auth = any(k in low for k in auth_keywords)
                is_launch_err = any(k in low for k in launch_keywords)
                if is_ban or is_auth or is_launch_err:
                    matches.append((int(h), joined, ok_btn or fallback_btn, is_ban, is_auth, is_launch_err))
                return True

            user32.EnumWindows(ENUM_WND_PROC(callback), 0)
            if not matches:
                break

            for dlg_hwnd, msg_text, btn_hwnd, is_ban, _is_auth, is_launch_err in matches:
                if is_launch_err:
                    self._pending_launch_errors.append(msg_text)
                elif is_ban:
                    ban_msgs.append(msg_text)
                else:
                    auth_msgs.append(msg_text)
                if btn_hwnd:
                    self._click_button_msg(btn_hwnd)
                else:
                    user32.PostMessageW(dlg_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.10)

        return auth_msgs, ban_msgs

    def dismiss_auth_ticket_dialogs(self) -> List[str]:
        auth_msgs, _ban_msgs = self.dismiss_ram_error_dialogs()
        return auth_msgs

    def open_ram_relogin_prompt(
        self, username: str = "", click_add_account: bool = True
    ) -> Tuple[bool, str]:
        """
        Clear blocking RAM error dialogs, bring RAM to front, select the expired account,
        and click 'Add Account' so the user can sign back in immediately.
        """
        self.dismiss_auth_ticket_dialogs()
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            raise RAMError("ไม่พบหน้าต่าง Roblox Account Manager")

        self._bring_to_front(main_hwnd)
        if username.strip():
            try:
                self.select_username(username.strip(), click_mode="background")
            except Exception:
                pass

        if not click_add_account:
            return True, "ดึงหน้าต่าง RAM ขึ้นมาแล้ว"

        btn_hwnd = self._find_button_prefix(main_hwnd, ("add account",))
        if not btn_hwnd:
            return False, "ดึงหน้าต่าง RAM ขึ้นมาแล้ว (กรุณากดปุ่ม 'Add Account' ด้วยตัวเอง)"

        self._click_button_msg(btn_hwnd)
        time.sleep(0.15)
        return True, "ดึง RAM และกด 'Add Account' เพื่อเปิดหน้า Login ใหม่แล้ว"

    def is_main_window_visible(self) -> Optional[bool]:
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            return None
        if not user32.IsWindowVisible(main_hwnd):
            return False
        if self._is_window_layered_hidden(main_hwnd):
            return False
        return True

    def set_main_window_visible(self, visible: bool) -> bool:
        """
        Hide/show the RAM window.
        When hiding (visible=False), keep WinForms Visible=True via alpha=0 + WS_EX_TOOLWINDOW +
        WS_EX_TRANSPARENT + SW_SHOWNOACTIVATE instead of SW_HIDE, because .NET WinForms blocks
        BM_CLICK / button events whenever IsWindowVisible is False!
        """
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            return False
        if visible:
            self._bring_to_front(main_hwnd)
            return True

        # Already invisibly shown at alpha=0 -> do not flicker
        if user32.IsWindowVisible(main_hwnd) and self._is_window_layered_hidden(main_hwnd):
            return True

        cur_ex = int(user32.GetWindowLongW(main_hwnd, GWL_EXSTYLE) or 0)
        if main_hwnd not in self._saved_exstyle_by_hwnd:
            self._saved_exstyle_by_hwnd[main_hwnd] = cur_ex

        if user32.IsWindowVisible(main_hwnd):
            user32.ShowWindow(main_hwnd, SW_HIDE)

        hidden_ex = (cur_ex & ~WS_EX_APPWINDOW) | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT
        if hidden_ex != cur_ex:
            user32.SetWindowLongW(main_hwnd, GWL_EXSTYLE, hidden_ex)
        user32.SetLayeredWindowAttributes(main_hwnd, 0, 0, LWA_ALPHA)
        user32.SetWindowPos(
            main_hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        user32.ShowWindow(main_hwnd, SW_SHOWNOACTIVATE)
        return True

    def trigger_ram_account_action(
        self,
        button_prefixes: Tuple[str, ...],
        username: str = "",
        show_window: bool = True,
    ) -> Tuple[bool, str]:
        """
        Optionally show RAM window, select `username`, and click a button inside RAM
        (e.g. 'Add Account', 'Open Browser', 'Remove').
        """
        self.dismiss_auth_ticket_dialogs()
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            raise RAMError("ไม่พบหน้าต่าง Roblox Account Manager (กรุณาเปิดหรือติดตั้ง RAM ก่อน)")

        if show_window:
            self._bring_to_front(main_hwnd)
        elif not user32.IsWindowVisible(main_hwnd):
            self.set_main_window_visible(False)
            time.sleep(0.05)

        if username.strip():
            self.select_username(username.strip(), click_mode="background")
            time.sleep(0.10)

        btn_hwnd = self._find_button_prefix(main_hwnd, button_prefixes)
        if not btn_hwnd:
            return False, f"ไม่พบปุ่ม '{button_prefixes[0]}' ในหน้าต่าง RAM"

        self._click_button_msg(btn_hwnd)
        time.sleep(0.15)
        return True, f"ส่งคำสั่ง '{button_prefixes[0]}' ใน RAM สำเร็จ"

    def _open_target_process(self, hwnd: int) -> Tuple[int, int, bool]:
        """Open target process with VM permissions and detect whether it is 32-bit."""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            raise RAMError("ไม่พบ Process ID ของ Roblox Account Manager")

        access = (
            PROCESS_VM_OPERATION
            | PROCESS_VM_READ
            | PROCESS_VM_WRITE
            | PROCESS_QUERY_LIMITED_INFORMATION
        )
        hproc = kernel32.OpenProcess(access, False, pid.value)
        if not hproc:
            err = ctypes.get_last_error()
            if err == 5:
                raise RAMError(
                    "ไม่สามารถเข้าถึง Roblox Account Manager ได้ (Access Denied)\n"
                    "เนื่องจาก Roblox Account Manager กำลังรันแบบ Administrator — "
                    "กรุณาคลิกขวาที่ไฟล์ AutoRejoiner.bat แล้วเลือก Run as administrator"
                )
            raise RAMError(f"เปิดการเชื่อมต่อ Process ไม่สำเร็จ (Win32 Error {err})")

        is_wow64 = wintypes.BOOL(False)
        kernel32.IsWow64Process(hproc, ctypes.byref(is_wow64))
        is_32bit = bool(is_wow64.value) or (ctypes.sizeof(ctypes.c_void_p) == 4)
        return int(hproc), int(pid.value), is_32bit

    @staticmethod
    def _send_msg(
        hwnd: int,
        msg: int,
        wparam: int = 0,
        lparam: int = 0,
        timeout_ms: int = 1500,
    ) -> int:
        """Non-hanging SendMessageTimeoutW helper (never stalls if target window UI is busy)."""
        res = ctypes.c_size_t(0)
        ok = user32.SendMessageTimeoutW(
            hwnd, msg, wparam, lparam, SMTO_ABORTIFHUNG, timeout_ms, ctypes.byref(res)
        )
        return int(res.value) if ok else 0

    def get_status(self) -> RAMStatus:
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            return RAMStatus(
                connected=False,
                error="ไม่พบหน้าต่าง Roblox Account Manager (กดปุ่ม 'เปิด RAM' หรือเปิดโปรแกรมก่อน)",
            )

        lv_hwnd = self._find_listview(main_hwnd)
        if not lv_hwnd:
            return RAMStatus(
                connected=False,
                main_hwnd=main_hwnd,
                error="พบหน้าต่าง Roblox Account Manager แต่ไม่พบตารางรายชื่อบัญชี",
            )

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(main_hwnd, ctypes.byref(pid))
        count = int(self._send_msg(lv_hwnd, LVM_GETITEMCOUNT, 0, 0))
        join_btn = self._find_button(main_hwnd, "Join Server")
        follow_btn = self._find_button(main_hwnd, "Follow")

        return RAMStatus(
            connected=True,
            main_hwnd=main_hwnd,
            listview_hwnd=lv_hwnd,
            pid=int(pid.value),
            is_minimized=bool(user32.IsIconic(main_hwnd)),
            account_count=count,
            has_join_button=join_btn is not None,
            has_follow_button=follow_btn is not None,
        )

    def get_accounts(self) -> List[AccountItem]:
        """Read live Username / Alias / Description rows from Roblox Account Manager."""
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            raise RAMError("ไม่พบหน้าต่าง Roblox Account Manager")

        lv_hwnd = self._find_listview(main_hwnd)
        if not lv_hwnd:
            raise RAMError("ไม่พบตารางรายชื่อบัญชีใน Roblox Account Manager")

        count = int(self._send_msg(lv_hwnd, LVM_GETITEMCOUNT, 0, 0))
        if count <= 0:
            return []

        hproc, _pid, is_32bit = self._open_target_process(lv_hwnd)
        remote_mem = None
        try:
            remote_mem = kernel32.VirtualAllocEx(
                hproc, None, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
            )
            if not remote_mem:
                raise RAMError("จองหน่วยความจำสำหรับอ่านรายชื่อบัญชีไม่สำเร็จ")

            text_addr = remote_mem + 256
            struct_cls = LVITEMW32 if is_32bit else LVITEMW64
            accounts: List[AccountItem] = []

            for i in range(count):
                cols: List[str] = []
                for sub in range(3):
                    lvi = struct_cls()
                    lvi.mask = LVIF_TEXT
                    lvi.iItem = i
                    lvi.iSubItem = sub
                    lvi.pszText = text_addr
                    lvi.cchTextMax = 256

                    written = ctypes.c_size_t(0)
                    kernel32.WriteProcessMemory(
                        hproc,
                        remote_mem,
                        ctypes.byref(lvi),
                        ctypes.sizeof(lvi),
                        ctypes.byref(written),
                    )
                    self._send_msg(lv_hwnd, LVM_GETITEMTEXTW, i, remote_mem)

                    buf = ctypes.create_unicode_buffer(256)
                    read = ctypes.c_size_t(0)
                    kernel32.ReadProcessMemory(
                        hproc, text_addr, buf, 512, ctypes.byref(read)
                    )
                    cols.append(buf.value.strip())

                selected = bool(
                    self._send_msg(lv_hwnd, LVM_GETITEMSTATE, i, LVIS_SELECTED)
                )
                accounts.append(
                    AccountItem(
                        index=i,
                        username=cols[0],
                        alias=cols[1],
                        description=cols[2],
                        selected=selected,
                    )
                )

            return accounts
        finally:
            if remote_mem:
                kernel32.VirtualFreeEx(hproc, remote_mem, 0, MEM_RELEASE)
            kernel32.CloseHandle(hproc)

    def _bring_to_front(self, main_hwnd: int) -> None:
        self._restore_cloaked_window(main_hwnd)
        if user32.IsIconic(main_hwnd):
            user32.ShowWindow(main_hwnd, SW_RESTORE)
            time.sleep(0.20)
        else:
            user32.ShowWindow(main_hwnd, SW_SHOW)

        # Avoid AttachThreadInput onto a busy foreground thread (e.g. a loading Roblox window),
        # which can stall the worker thread. Toggle TOPMOST -> NOTOPMOST + SetForegroundWindow directly.
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        user32.SetWindowPos(main_hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
        user32.SetWindowPos(main_hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        user32.BringWindowToTop(main_hwnd)
        user32.SetForegroundWindow(main_hwnd)
        time.sleep(0.10)

    @staticmethod
    def _send_real_click(screen_x: int, screen_y: int, restore_cursor: bool = True) -> None:
        prev = wintypes.POINT()
        has_prev = bool(user32.GetCursorPos(ctypes.byref(prev))) if restore_cursor else False

        user32.SetCursorPos(int(screen_x), int(screen_y))
        time.sleep(0.045)

        down = INPUT()
        down.type = INPUT_MOUSE
        down.union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0)

        up = INPUT()
        up.type = INPUT_MOUSE
        up.union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0)

        user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
        time.sleep(0.045)
        user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
        time.sleep(0.03)

        if has_prev:
            user32.SetCursorPos(prev.x, prev.y)

    def _set_listview_selection(
        self, lv_hwnd: int, index: int
    ) -> Optional[Tuple[int, int]]:
        """Select a row in SysListView32 and return its client-space click point."""
        hproc, _pid, is_32bit = self._open_target_process(lv_hwnd)
        remote_mem = None
        try:
            remote_mem = kernel32.VirtualAllocEx(
                hproc, None, 1024, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
            )
            if not remote_mem:
                raise RAMError("จองหน่วยความจำสำหรับเลือกบัญชีไม่สำเร็จ")

            struct_cls = LVITEMW32 if is_32bit else LVITEMW64
            written = ctypes.c_size_t(0)

            # 1. Clear previous selection on all items (wParam = -1)
            clear_lvi = struct_cls()
            clear_lvi.mask = LVIF_STATE
            clear_lvi.state = 0
            clear_lvi.stateMask = LVIS_SELECTED | LVIS_FOCUSED
            kernel32.WriteProcessMemory(
                hproc,
                remote_mem,
                ctypes.byref(clear_lvi),
                ctypes.sizeof(clear_lvi),
                ctypes.byref(written),
            )
            self._send_msg(lv_hwnd, LVM_SETITEMSTATE, wintypes.WPARAM(-1), remote_mem)

            # 2. Ensure target row is scrolled into view
            self._send_msg(lv_hwnd, LVM_ENSUREVISIBLE, index, 0)

            # 3. Select & focus target row
            sel_lvi = struct_cls()
            sel_lvi.mask = LVIF_STATE
            sel_lvi.state = LVIS_SELECTED | LVIS_FOCUSED
            sel_lvi.stateMask = LVIS_SELECTED | LVIS_FOCUSED
            kernel32.WriteProcessMemory(
                hproc,
                remote_mem,
                ctypes.byref(sel_lvi),
                ctypes.sizeof(sel_lvi),
                ctypes.byref(written),
            )
            self._send_msg(lv_hwnd, LVM_SETITEMSTATE, index, remote_mem)

            # 4. Query row bounding rect & scroll via LVM_SCROLL if row is outside visible client area
            rect_addr = remote_mem + 256
            lv_client = wintypes.RECT()
            user32.GetClientRect(lv_hwnd, ctypes.byref(lv_client))

            def _read_item_rect() -> Optional[wintypes.RECT]:
                for code in (LVIR_LABEL, LVIR_BOUNDS):
                    rc = wintypes.RECT(code, 0, 0, 0)
                    kernel32.WriteProcessMemory(
                        hproc, rect_addr, ctypes.byref(rc), ctypes.sizeof(rc), ctypes.byref(written)
                    )
                    if self._send_msg(lv_hwnd, LVM_GETITEMRECT, index, rect_addr):
                        out_rc = wintypes.RECT()
                        read = ctypes.c_size_t(0)
                        kernel32.ReadProcessMemory(
                            hproc, rect_addr, ctypes.byref(out_rc), ctypes.sizeof(out_rc), ctypes.byref(read)
                        )
                        if out_rc.right > out_rc.left and out_rc.bottom > out_rc.top:
                            return out_rc
                return None

            out_rc = _read_item_rect()
            if out_rc is not None and lv_client.bottom > 40:
                if out_rc.bottom > lv_client.bottom - 2:
                    dy = (out_rc.bottom - lv_client.bottom) + 28
                    self._send_msg(lv_hwnd, LVM_SCROLL, 0, dy)
                    out_rc = _read_item_rect()
                elif out_rc.top < 24:
                    dy = out_rc.top - 32
                    self._send_msg(lv_hwnd, LVM_SCROLL, 0, dy)
                    out_rc = _read_item_rect()

            if out_rc is not None:
                cx = (out_rc.left + out_rc.right) // 2
                cy = (out_rc.top + out_rc.bottom) // 2
                # Only return a click point if it is genuinely inside the ListView viewport
                if 0 <= cx <= lv_client.right and 20 <= cy <= lv_client.bottom:
                    return cx, cy
            return None
        finally:
            if remote_mem:
                kernel32.VirtualFreeEx(hproc, remote_mem, 0, MEM_RELEASE)
            kernel32.CloseHandle(hproc)

    def _is_only_index_selected(self, lv_hwnd: int, target_index: int, total_count: int) -> bool:
        """Verify that ONLY target_index is selected in RAM's SysListView32."""
        for i in range(total_count):
            sel = bool(self._send_msg(lv_hwnd, LVM_GETITEMSTATE, i, LVIS_SELECTED))
            if i == target_index and not sel:
                return False
            if i != target_index and sel:
                return False
        return True

    def get_selected_usernames(self) -> List[str]:
        """Read live selected row username texts directly from RAM's ListView."""
        try:
            return [acc.username for acc in self.get_accounts() if acc.selected]
        except Exception:
            return []

    def _is_only_username_selected(self, username: str) -> bool:
        """Verify by ACTUAL username text (not just index) that ONLY this user is selected in RAM."""
        want = username.strip().lower()
        selected = self.get_selected_usernames()
        return len(selected) == 1 and selected[0].strip().lower() == want

    def select_username(
        self, username: str, click_mode: str = "real_click", restore_cursor: bool = True
    ) -> int:
        """
        Find username in RAM ListView, select it via safe window messages (no physical drag-click
        that could accidentally reorder RAM's rows), and verify by actual Username text.
        """
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            raise RAMError("ไม่พบหน้าต่าง Roblox Account Manager")

        lv_hwnd = self._find_listview(main_hwnd)
        if not lv_hwnd:
            raise RAMError("ไม่พบตารางรายชื่อบัญชีใน Roblox Account Manager")

        want = username.strip().lower()
        for _attempt in range(4):
            accounts = self.get_accounts()
            target_index: Optional[int] = None
            for acc in accounts:
                if acc.username.strip().lower() == want:
                    target_index = acc.index
                    break

            if target_index is None:
                raise RAMError(f"ไม่พบ Username '{username}' ใน Roblox Account Manager")

            total_count = len(accounts)
            if click_mode == "real_click":
                self._bring_to_front(main_hwnd)

            # Use LVM_SETITEMSTATE + direct WM_LBUTTONDOWN/UP on lv_hwnd (never physical SendInput
            # on the ListView, which can trigger RAM's drag-and-drop row reordering if the mouse moves).
            client_pt = self._set_listview_selection(lv_hwnd, target_index)
            if client_pt is not None:
                lp = self._make_lparam(client_pt[0], client_pt[1])
                self._send_msg(lv_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp, timeout_ms=800)
                time.sleep(0.025)
                self._send_msg(lv_hwnd, WM_LBUTTONUP, 0, lp, timeout_ms=800)
                time.sleep(0.04)

            # Re-verify BOTH exact index state AND actual selected Username text
            if (
                self._is_only_index_selected(lv_hwnd, target_index, total_count)
                and self._is_only_username_selected(username)
            ):
                return target_index

            # Fallback: force exact LVM_SETITEMSTATE and re-verify text
            self._set_listview_selection(lv_hwnd, target_index)
            time.sleep(0.08)
            if (
                self._is_only_index_selected(lv_hwnd, target_index, total_count)
                and self._is_only_username_selected(username)
            ):
                return target_index
            time.sleep(0.15)

        raise RAMError(
            f"ยืนยันการเลือก Username '{username}' ใน RAM ไม่สำเร็จ — ยกเลิกการกดปุ่มเพื่อป้องกันเปิดไอดีซ้ำ"
        )

    def _find_follow_username_edit(self, main_hwnd: int) -> Optional[int]:
        """Locate the Username textbox directly to the left of the 'Follow' button in RAM."""
        follow_btn = self._find_button(main_hwnd, "Follow")
        if not follow_btn:
            return None
        btn_rc = wintypes.RECT()
        if not user32.GetWindowRect(follow_btn, ctypes.byref(btn_rc)):
            return None
        btn_cy = (btn_rc.top + btn_rc.bottom) / 2.0

        best_hwnd: Optional[int] = None
        best_dist = 10_000.0
        for child in self._enum_children(main_hwnd):
            ch_hwnd = child[0] if isinstance(child, tuple) else child
            cls = self._get_class_name(ch_hwnd).lower()
            if "edit" not in cls or "richedit" in cls:
                continue
            rc = wintypes.RECT()
            if not user32.GetWindowRect(ch_hwnd, ctypes.byref(rc)):
                continue
            cy = (rc.top + rc.bottom) / 2.0
            # Same horizontal row as Follow button and immediately to its left
            if abs(cy - btn_cy) <= 14.0 and rc.right <= btn_rc.left + 8:
                dist = abs(btn_rc.left - rc.right)
                if dist < best_dist:
                    best_dist = dist
                    best_hwnd = ch_hwnd
        return best_hwnd

    def _find_edit_below_label(self, main_hwnd: int, label_text: str) -> Optional[int]:
        """Locate the EDIT control directly below a STATIC label (e.g. 'Place ID' or 'Job ID') in RAM."""
        label_rc: Optional[wintypes.RECT] = None
        target_low = label_text.strip().lower()
        for child in self._enum_children(main_hwnd):
            ch_hwnd = child[0] if isinstance(child, tuple) else child
            cls = self._get_class_name(ch_hwnd).lower()
            txt = self._get_window_text(ch_hwnd).strip().lower()
            if "static" in cls and txt == target_low:
                rc = wintypes.RECT()
                if user32.GetWindowRect(ch_hwnd, ctypes.byref(rc)):
                    label_rc = rc
                    break
        if label_rc is None:
            return None

        best_hwnd: Optional[int] = None
        best_score = 10_000.0
        for child in self._enum_children(main_hwnd):
            ch_hwnd = child[0] if isinstance(child, tuple) else child
            cls = self._get_class_name(ch_hwnd).lower()
            if "edit" not in cls or "richedit" in cls:
                continue
            rc = wintypes.RECT()
            if not user32.GetWindowRect(ch_hwnd, ctypes.byref(rc)):
                continue
            dy = rc.top - label_rc.bottom
            dx = abs(rc.left - label_rc.left)
            # Directly beneath the label (0..32 px below, aligned horizontally)
            if -4 <= dy <= 32 and dx <= 40:
                score = abs(dy) + dx
                if score < best_score:
                    best_score = score
                    best_hwnd = ch_hwnd
        return best_hwnd

    @staticmethod
    def _clean_place_id(raw: str) -> str:
        s = "".join(ch for ch in (raw or "").strip() if ch.isdigit())
        if len(s) >= 12 and len(s) % 2 == 0:
            half = len(s) // 2
            if s[:half] == s[half:]:
                s = s[:half]
        return s

    def set_place_and_job_id(self, place_id: str = "", job_id: str = "") -> Tuple[bool, bool]:
        """Auto-fill RAM's Place ID and/or Job ID (Private Server Link) textboxes."""
        p_val = self._clean_place_id(place_id)
        j_val = (job_id or "").strip()
        if not p_val and not j_val:
            return False, False
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            return False, False

        p_ok = False
        j_ok = False
        if p_val:
            ed_p = self._find_edit_below_label(main_hwnd, "Place ID")
            if ed_p:
                if self._get_window_text(ed_p).strip() != p_val:
                    buf = ctypes.create_unicode_buffer(p_val)
                    self._send_msg(ed_p, WM_SETTEXT, 0, ctypes.addressof(buf))
                    time.sleep(0.05)
                p_ok = self._get_window_text(ed_p).strip() == p_val
        if j_val:
            ed_j = self._find_edit_below_label(main_hwnd, "Job ID")
            if ed_j:
                if self._get_window_text(ed_j).strip() != j_val:
                    buf = ctypes.create_unicode_buffer(j_val)
                    self._send_msg(ed_j, WM_SETTEXT, 0, ctypes.addressof(buf))
                    time.sleep(0.05)
                j_ok = self._get_window_text(ed_j).strip() == j_val
        return p_ok, j_ok

    @staticmethod
    def sync_ram_settings_ini(
        ram_folder: str = "",
        place_id: str = "",
        follow_user: str = "",
        disable_shuffle: bool = False,
    ) -> bool:
        """Persist SavedPlaceId, SavedFollowUser, and ShuffleJobId=false directly into RAMSettings.ini."""
        exe = resolve_ram_exe(ram_folder)
        folder = exe.parent if exe else (Path(ram_folder) if ram_folder else None)
        if not folder or not folder.is_dir():
            return False
        ini_path = folder / "RAMSettings.ini"
        if not ini_path.is_file():
            return False

        updates: dict[str, str] = {}
        clean_pid = RAMController._clean_place_id(place_id)
        if clean_pid:
            updates["SavedPlaceId"] = clean_pid
        if follow_user.strip():
            updates["SavedFollowUser"] = follow_user.strip()
        if disable_shuffle:
            updates["ShuffleJobId"] = "false"
        if not updates:
            return False

        try:
            lines = ini_path.read_text(encoding="utf-8", errors="ignore").splitlines()
            seen = set()
            new_lines = []
            for ln in lines:
                stripped = ln.strip()
                matched_key = None
                for k in updates:
                    if stripped.lower().startswith(k.lower() + "="):
                        matched_key = k
                        break
                if matched_key:
                    new_lines.append(f"{matched_key}={updates[matched_key]}")
                    seen.add(matched_key)
                else:
                    new_lines.append(ln)

            # Insert any missing keys inside [General]
            missing = [f"{k}={v}" for k, v in updates.items() if k not in seen]
            if missing:
                inserted = False
                final_lines = []
                for ln in new_lines:
                    final_lines.append(ln)
                    if not inserted and ln.strip().lower() == "[general]":
                        final_lines.extend(missing)
                        inserted = True
                if not inserted:
                    final_lines.append("[General]")
                    final_lines.extend(missing)
                new_lines = final_lines

            ini_path.write_text("\r\n".join(new_lines) + "\r\n", encoding="utf-8")
            return True
        except Exception:
            return False

    def set_follow_username(self, target_username: str) -> bool:
        """Populate RAM's 'Username' textbox next to the Follow button."""
        target = (target_username or "").strip()
        if not target:
            return False
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            return False
        edit_hwnd = self._find_follow_username_edit(main_hwnd)
        if not edit_hwnd:
            return False
        buf = ctypes.create_unicode_buffer(target)
        self._send_msg(edit_hwnd, WM_SETTEXT, 0, ctypes.addressof(buf))
        time.sleep(0.05)
        return self._get_window_text(edit_hwnd).strip().lower() == target.lower()

    def _click_button_msg(self, btn_hwnd: int) -> None:
        # BM_CLICK via non-blocking PostMessageW reliably triggers .NET WinForms FlatStyle.Flat
        # buttons even when RAM is unfocused/occluded (unlike raw WM_LBUTTONDOWN/UP via PostMessageW).
        user32.PostMessageW(btn_hwnd, BM_CLICK, 0, 0)

    def click_action_button(
        self,
        action: str = "Join Server",
        click_mode: str = "real_click",
        restore_cursor: bool = True,
    ) -> None:
        """Click 'Join Server' or 'Follow' button in Roblox Account Manager."""
        main_hwnd = self.find_main_window()
        if not main_hwnd:
            raise RAMError("ไม่พบหน้าต่าง Roblox Account Manager")

        btn_hwnd = self._find_button(main_hwnd, action)
        if not btn_hwnd:
            raise RAMError(f"ไม่พบปุ่ม '{action}' ใน Roblox Account Manager")

        if click_mode == "real_click":
            for _fg_try in range(2):
                self._bring_to_front(main_hwnd)
                rc = wintypes.RECT()
                if not user32.GetWindowRect(btn_hwnd, ctypes.byref(rc)):
                    raise RAMError(f"อ่านตำแหน่งปุ่ม '{action}' ไม่สำเร็จ")
                cx = (rc.left + rc.right) // 2
                cy = (rc.top + rc.bottom) // 2
                fg = user32.GetForegroundWindow()
                hit = user32.WindowFromPoint(wintypes.POINT(cx, cy))
                hit_root = user32.GetAncestor(hit, GA_ROOT) if hit else 0
                if fg == main_hwnd and (hit == btn_hwnd or hit_root == main_hwnd):
                    self._send_real_click(cx, cy, restore_cursor=restore_cursor)
                    return
                time.sleep(0.1)
            self._click_button_msg(btn_hwnd)
        else:
            # Ensure RAM is not SW_HIDE (alpha=0 WS_EX_LAYERED is fine; WinForms drops BM_CLICK on SW_HIDE)
            if not user32.IsWindowVisible(main_hwnd):
                self.set_main_window_visible(False)
                time.sleep(0.05)
            self._click_button_msg(btn_hwnd)

    def rejoin_account(
        self,
        username: str,
        action: str = "Join Server",
        click_mode: str = "real_click",
        select_to_click_delay: float = 0.3,
        restore_cursor: bool = True,
        follow_target: str = "",
        place_id: str = "",
        job_id: str = "",
    ) -> None:
        """Select a username, verify by EXACT text that ONLY it is selected, and press Join/Follow."""
        if action == "Join Server" and (place_id.strip() or job_id.strip()):
            self.set_place_and_job_id(place_id=place_id, job_id=job_id)
        if action == "Follow" and follow_target.strip():
            self.set_follow_username(follow_target.strip())

        self.select_username(
            username, click_mode=click_mode, restore_cursor=restore_cursor
        )
        if select_to_click_delay > 0:
            time.sleep(select_to_click_delay)

        # Double-check by ACTUAL username text right before clicking Join/Follow
        # (protects against row-index drift/reordering and prevents Error 276 duplicate launches!)
        if not self._is_only_username_selected(username):
            self.select_username(username, click_mode=click_mode, restore_cursor=restore_cursor)
            time.sleep(0.12)
            if not self._is_only_username_selected(username):
                actual = self.get_selected_usernames()
                raise RAMError(
                    f"แถวที่เลือกใน RAM ไม่ตรงกับ '{username}' (กำลังเลือก: {actual}) — ยกเลิกการกดปุ่มเพื่อกัน Error 276"
                )

        self.click_action_button(
            action=action, click_mode=click_mode, restore_cursor=restore_cursor
        )

    @staticmethod
    def count_roblox_clients() -> int:
        """Count currently running Roblox client processes without spawning subprocesses."""
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == INVALID_HANDLE_VALUE or not snap:
            return 0
        count = 0
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                while True:
                    exe = entry.szExeFile.lower()
                    if exe in ("robloxplayerbeta.exe", "windows10universal.exe"):
                        count += 1
                    if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                        break
        finally:
            kernel32.CloseHandle(snap)
        return count
