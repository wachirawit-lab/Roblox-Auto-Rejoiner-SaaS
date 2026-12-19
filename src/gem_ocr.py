"""Byfron/Hyperion-safe window capture (PrintWindow) + Blue Gem ROI detector + Windows built-in OCR.

Zero external pip dependencies beyond Pillow (already bundled).
Uses Windows.Media.Ocr.OcrEngine via a single batched PowerShell call per scan cycle
so scanning dozens of windows stays fast and keeps the installer binary small.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import io
import json
import math
import os
import random
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageFilter, ImageOps

# ── Win32 constants & signatures ──────────────────────────────────────────────
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

SW_SHOWNOACTIVATE = 4
SW_SHOWMINNOACTIVE = 7
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.GetWindowDC.argtypes = [wintypes.HWND]
user32.GetWindowDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.BitBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
gdi32.BitBlt.restype = wintypes.BOOL
gdi32.GetDIBits.argtypes = [
    wintypes.HDC,
    wintypes.HBITMAP,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    ctypes.POINTER(_BITMAPINFO),
    wintypes.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.DeleteDC.restype = wintypes.BOOL


@dataclass
class GemScanResult:
    username: str
    pid: int
    raw_text: str = ""
    gem_text: str = ""
    gem_value: Optional[int] = None
    ok: bool = False
    error: str = ""
    updated_at: float = 0.0
    popup_closed: bool = False
    was_minimized: bool = False


WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL


def find_popup_close_button(img: Image.Image) -> Optional[Tuple[int, int]]:
    """Detect the red square [X] popup close button inside the upper modal area.

    Checks:
      1) Compact vivid-red square fill (high R, much lower G/B)
      2) Dark X-outline pixels inside the button (6%..34%)
      3) Dark border around at least 3 edges (eliminates red roofs/lanterns/effects)
    Returns client-area (cx, cy) or None.
    """
    w, h = img.size
    x0, y0, x1, y1 = int(w * 0.45), int(h * 0.06), int(w * 0.98), int(h * 0.50)
    raw_sub = img.crop((x0, y0, x1, y1)).convert("RGB")
    rw, rh = raw_sub.size
    if rw < 30 or rh < 30:
        return None
    # Downscale large crops before pure-Python pixel scanning (4x-10x less CPU)
    down_scale = 1.0
    if rw > 280:
        down_scale = 280.0 / float(rw)
        sub = raw_sub.resize((max(30, int(round(rw * down_scale))), max(30, int(round(rh * down_scale)))), Image.Resampling.BILINEAR)
    else:
        sub = raw_sub
    sw, sh = sub.size
    if sw < 30 or sh < 30:
        return None
    px = sub.load()

    red = [[0] * sw for _ in range(sh)]
    dark = [[0] * sw for _ in range(sh)]
    for y in range(sh):
        ry = red[y]
        dy = dark[y]
        for x in range(sw):
            r, g, b = px[x, y]
            if r >= 165 and (r - g) >= 85 and (r - b) >= 75 and g <= 125 and b <= 130:
                ry[x] = 1
            if r <= 55 and g <= 45 and b <= 50:
                dy[x] = 1

    visited = [[False] * sw for _ in range(sh)]
    eff_min = min(w, h) * down_scale
    min_dim = max(10, int(eff_min * 0.032))
    max_dim = max(36, int(eff_min * 0.095))
    best: Optional[Tuple[int, int, float]] = None

    for sy in range(0, sh, 3):
        for sx in range(0, sw, 3):
            if not red[sy][sx] or visited[sy][sx]:
                continue
            stack = [(sx, sy)]
            visited[sy][sx] = True
            bx0 = bx1 = sx
            by0 = by1 = sy
            cnt = 0
            while stack:
                cx, cy = stack.pop()
                cnt += 1
                if cx < bx0:
                    bx0 = cx
                if cx > bx1:
                    bx1 = cx
                if cy < by0:
                    by0 = cy
                if cy > by1:
                    by1 = cy
                if cnt > 2200:
                    break
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < sw and 0 <= ny < sh and not visited[ny][nx] and red[ny][nx]:
                        visited[ny][nx] = True
                        stack.append((nx, ny))

            bw = bx1 - bx0 + 1
            bh = by1 - by0 + 1
            if bw < min_dim or bh < min_dim or bw > max_dim or bh > max_dim:
                continue
            aspect = bw / float(bh)
            if not (0.72 <= aspect <= 1.45):
                continue
            fill = cnt / float(bw * bh)
            if not (0.45 <= fill <= 0.88):
                continue

            inner_dark = 0
            inner_total = 0
            for y in range(by0 + 2, by1 - 1):
                for x in range(bx0 + 2, bx1 - 1):
                    inner_total += 1
                    r_in, g_in, b_in = px[x, y]
                    # Accept either pure-black X stroke or downscale-blended dark-red X outline
                    if dark[y][x] or (r_in <= 155 and g_in <= 75 and b_in <= 85):
                        inner_dark += 1
            if inner_total == 0:
                continue
            dark_ratio = inner_dark / float(inner_total)
            if not (0.05 <= dark_ratio <= 0.42):
                continue

            def _edge_dark(coords: List[Tuple[int, int]]) -> float:
                return sum(1 for xx, yy in coords if dark[yy][xx]) / float(max(1, len(coords)))

            e_top = max(_edge_dark([(x, max(0, by0 - d)) for x in range(bx0, bx1 + 1)]) for d in (1, 2, 3, 4))
            e_bot = max(_edge_dark([(x, min(sh - 1, by1 + d)) for x in range(bx0, bx1 + 1)]) for d in (1, 2, 3, 4, 5))
            e_lft = max(_edge_dark([(max(0, bx0 - d), y) for y in range(by0, by1 + 1)]) for d in (1, 2, 3, 4))
            e_rgt = max(_edge_dark([(min(sw - 1, bx1 + d), y) for y in range(by0, by1 + 1)]) for d in (1, 2, 3, 4))
            border_edges = sum(1 for v in (e_top, e_bot, e_lft, e_rgt) if v >= 0.40)
            if border_edges < 3:
                continue

            score = fill + (e_top + e_bot + e_lft + e_rgt) * 0.25 + dark_ratio
            if best is None or score > best[2]:
                inv = 1.0 / down_scale
                cx_orig = x0 + int(round(((bx0 + bx1) / 2.0) * inv))
                cy_orig = y0 + int(round(((by0 + by1) / 2.0) * inv))
                best = (cx_orig, cy_orig, score)

    if best is None:
        return None
    return (best[0], best[1])


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
user32.mouse_event.restype = None
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.keybd_event.restype = None

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002


def _force_foreground(hwnd: int) -> bool:
    """Reliably bring a window to foreground using AttachThreadInput + Alt tap fallback."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)
    attached_fg = False
    attached_tgt = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if tgt_tid and tgt_tid != cur_tid:
            attached_tgt = bool(user32.AttachThreadInput(cur_tid, tgt_tid, True))
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        if user32.GetForegroundWindow() != hwnd:
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            user32.SetForegroundWindow(hwnd)
        return user32.GetForegroundWindow() == hwnd
    finally:
        if attached_tgt:
            user32.AttachThreadInput(cur_tid, tgt_tid, False)
        if attached_fg:
            user32.AttachThreadInput(cur_tid, fg_tid, False)


def click_window_background(hwnd: int, client_x: int, client_y: int) -> bool:
    """Click a client coordinate reliably in Roblox, restoring cursor & previous window.

    Uses _force_foreground (AttachThreadInput) + slight mouse wiggle (triggers Roblox
    hover/MouseEnter) + real mouse_event left-click, then restores cursor & foreground.
    """
    if not hwnd or not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return False

    orig_fg = user32.GetForegroundWindow()
    orig_pt = wintypes.POINT()
    has_orig_pt = bool(user32.GetCursorPos(ctypes.byref(orig_pt)))

    tl = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(tl)):
        return False
    crc = wintypes.RECT()
    if user32.GetClientRect(hwnd, ctypes.byref(crc)):
        cw = int(crc.right - crc.left)
        ch = int(crc.bottom - crc.top)
        jx = random.randint(-3, 3)
        jy = random.randint(-3, 3)
        client_x = max(2, min(cw - 3, int(client_x) + jx))
        client_y = max(2, min(ch - 3, int(client_y) + jy))
    sx = int(tl.x + client_x)
    sy = int(tl.y + client_y)

    try:
        if not _force_foreground(hwnd):
            return False
        time.sleep(0.10)
        user32.SetCursorPos(sx - 1, sy)
        time.sleep(0.03)
        user32.SetCursorPos(sx, sy)
        user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        time.sleep(0.07)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.07)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.15)
        return True
    except Exception:
        return False
    finally:
        try:
            if has_orig_pt:
                user32.SetCursorPos(orig_pt.x, orig_pt.y)
            if orig_fg and orig_fg != hwnd and user32.IsWindow(orig_fg):
                _force_foreground(orig_fg)
        except Exception:
            pass


def close_popup_if_present(hwnd: int, img: Optional[Image.Image] = None) -> Tuple[bool, Optional[Tuple[int, int]]]:
    """Detect and close a red [X] popup modal inside a Roblox window, verifying it actually closed.

    Handles stacked popups (up to 2 clicks) and only returns closed=True when the red [X]
    button is genuinely gone after re-capturing the window.
    """
    if not hwnd or not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
        return False, None

    closed_any = False
    first_btn: Optional[Tuple[int, int]] = None
    frame = img
    for _attempt in range(2):
        if frame is None:
            frame, _err = capture_window_image(hwnd)
            if frame is None:
                break
        btn = find_popup_close_button(frame)
        if btn is None:
            break
        if first_btn is None:
            first_btn = btn
        clicked = click_window_background(hwnd, btn[0], btn[1])
        if not clicked:
            break
        time.sleep(0.30)
        verify_img, _verr = capture_window_image(hwnd)
        if verify_img is None:
            break
        if find_popup_close_button(verify_img) is None:
            closed_any = True
            break
        # Either stacked popup appeared or click missed slightly — loop once more on new frame
        frame = verify_img
    return closed_any, first_btn


def _is_mostly_black(img: Image.Image) -> bool:
    """Detect blank/black PrintWindow capture frames quickly."""
    small = img.convert("L").resize((32, 24))
    px = list(small.getdata())
    if not px:
        return True
    non_dark = sum(1 for v in px if v > 8)
    return non_dark < (len(px) * 0.02)


def capture_window_image(hwnd: int) -> Tuple[Optional[Image.Image], str]:
    """Capture a single Roblox window even when overlapped by other windows.

    Uses Win32 PrintWindow (PW_RENDERFULLCONTENT | PW_CLIENTONLY) first,
    then PrintWindow (PW_RENDERFULLCONTENT), avoiding full-screen capture.
    Returns (PIL.Image or None, error_reason).
    """
    if not hwnd or not user32.IsWindow(hwnd):
        return None, "invalid_hwnd"
    if user32.IsIconic(hwnd):
        return None, "minimized"

    rc = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
        return None, "get_client_rect_failed"
    w = int(rc.right - rc.left)
    h = int(rc.bottom - rc.top)
    if w < 160 or h < 120:
        # Fallback to window rect
        if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return None, "window_too_small"
        w = int(rc.right - rc.left)
        h = int(rc.bottom - rc.top)
    if w < 160 or h < 120:
        return None, f"window_too_small_{w}x{h}"

    hwnd_dc = user32.GetWindowDC(hwnd)
    if not hwnd_dc:
        return None, "get_dc_failed"
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    if not mem_dc:
        user32.ReleaseDC(hwnd, hwnd_dc)
        return None, "create_mem_dc_failed"
    bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
    if not bmp:
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(hwnd, hwnd_dc)
        return None, "create_bitmap_failed"

    old_obj = gdi32.SelectObject(mem_dc, bmp)
    try:
        captured = False
        # Try PW_RENDERFULLCONTENT | PW_CLIENTONLY first (best for DWM/DirectX Roblox),
        # then PW_RENDERFULLCONTENT, then default 0.
        for flags in (PW_RENDERFULLCONTENT | PW_CLIENTONLY, PW_RENDERFULLCONTENT, 0):
            ok = bool(user32.PrintWindow(hwnd, mem_dc, flags))
            if ok:
                captured = True
                break
        if not captured:
            # Last-resort BitBlt from window DC (still per-window, not full screen)
            if not gdi32.BitBlt(mem_dc, 0, 0, w, h, hwnd_dc, 0, 0, SRCCOPY):
                return None, "print_window_failed"

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        buf_size = w * h * 4
        buf = ctypes.create_string_buffer(buf_size)
        rows = gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        if rows == 0:
            return None, "get_dibits_failed"

        img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
        if _is_mostly_black(img):
            # Try one more PrintWindow without PW_CLIENTONLY using full window size
            return None, "blank_frame"
        return img, ""
    finally:
        gdi32.SelectObject(mem_dc, old_obj)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(hwnd, hwnd_dc)


def find_top_right_blue_gem_roi(img: Image.Image) -> Optional[Tuple[int, int, int, int]]:
    """Detect the top-right blue gem currency box (works even behind dimmed modal overlays).

    Finds the blue diamond icon strictly inside the top-right HUD band and crops to its
    right up to the green '+' button (excluding borders and other screen elements).
    """
    w, h = img.size
    x0, y0, x1, y1 = int(w * 0.72), 0, int(w * 0.96), int(h * 0.085)
    region = img.crop((x0, y0, x1, y1))
    rw, rh = region.size
    if rw < 24 or rh < 12:
        return None
    px = region.load()
    col_hits = [0] * rw
    row_hits = [0] * rh
    for y in range(rh):
        for x in range(rw):
            r, g, b = px[x, y]
            # Relative blue dominance catches both bright HUD and dimmed modal overlays
            if b >= 75 and b >= r + 35 and g >= r + 15 and (b - g) <= 130:
                col_hits[x] += 1
                row_hits[y] += 1
    xs = [x for x, c in enumerate(col_hits) if c >= 3]
    ys = [y for y, c in enumerate(row_hits) if c >= 3]
    if not xs or not ys:
        return None

    # Use the FIRST contiguous blue cluster (the diamond icon itself),
    # stopping before any gap so anti-aliased digits don't pull gx1 rightward.
    gx0 = xs[0]
    gx1 = gx0
    for x in xs[1:]:
        if x - gx1 <= 4:
            gx1 = x
        else:
            break
    gy0, gy1 = min(ys), max(ys)
    top = max(0, y0 + gy0 - 2)
    bottom = min(h, y0 + gy1 + 2)
    left = min(w - 10, x0 + gx1 + 4)

    # Stop right before the green '+' button if present
    plus_x = int(rw * 0.995)
    start_x = max(0, left - x0 + 18)
    for x in range(start_x, rw):
        gh = 0
        for y in range(max(0, top - y0), min(rh, bottom - y0)):
            r, g, b = px[x, y]
            if g >= 60 and g > r + 18 and g > b + 10:
                gh += 1
        if gh >= max(3, (bottom - top) // 3):
            plus_x = x
            break
    right = min(w, x0 + plus_x - 3)
    if right - left < 30 or bottom - top < 10:
        return (int(w * 0.825), int(h * 0.015), int(w * 0.955), int(h * 0.068))
    return (left, top, right, bottom)


def find_blue_gem_rois(img: Image.Image) -> List[Tuple[int, int, int, int]]:
    """Locate candidate cyan/blue diamond gem icons and return text ROI boxes to their right.

    Prioritizes the top-right HUD currency bar (avoids blue skills/buttons/characters),
    then falls back to scanning the screen if no top-right blue gem icon is found.
    """
    top_right = find_top_right_blue_gem_roi(img)
    if top_right is not None:
        return [top_right]

    w, h = img.size
    # Work on a smaller copy for fast scanning while preserving ratios
    scale_w = min(w, 320)
    scale_h = max(1, int(round(h * (scale_w / w))))
    small = img.resize((scale_w, scale_h), Image.Resampling.BILINEAR)
    pixels = small.load()

    # Build a coarse grid (cell 6x6 px) counting vivid cyan/blue gem pixels
    cell = 6
    gw = max(1, scale_w // cell)
    gh = max(1, scale_h // cell)
    counts = [[0] * gw for _ in range(gh)]

    for y in range(scale_h):
        gy = min(gh - 1, y // cell)
        for x in range(scale_w):
            r, g, b = pixels[x, y]
            # Vivid cyan / sky-blue / diamond-blue signature (high B, medium-high G, low-medium R)
            if b >= 185 and g >= 115 and b >= r + 55 and g >= r + 15 and (b - r) >= 75:
                gx = min(gw - 1, x // cell)
                counts[gy][gx] += 1

    # Score 2x2 cell neighborhoods to catch small gem icons
    candidates: List[Tuple[int, int, int]] = []
    for gy in range(gh):
        for gx in range(gw):
            # Ignore very large background regions (sky/water) by checking local density
            c = counts[gy][gx]
            if c < 5:
                continue
            neigh = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = gy + dy, gx + dx
                    if 0 <= ny < gh and 0 <= nx < gw:
                        neigh += counts[ny][nx]
            # Prefer compact icon-like clusters rather than huge blue backgrounds
            if neigh > 260:
                continue
            # Slight preference for typical HUD bands (top bar, left/right sidebars, bottom bar)
            y_frac = gy / max(1, gh)
            x_frac = gx / max(1, gw)
            hud_bonus = 12 if (x_frac >= 0.65 or x_frac <= 0.30 or y_frac <= 0.25 or y_frac >= 0.72) else 0
            score = c * 2 + hud_bonus - abs(neigh - 28) // 8
            candidates.append((score, gx, gy))

    candidates.sort(reverse=True, key=lambda t: t[0])

    rois: List[Tuple[int, int, int, int]] = []
    used_centers: List[Tuple[int, int]] = []
    inv_x = w / scale_w
    inv_y = h / scale_h
    for _score, gx, gy in candidates:
        if any(abs(gx - ux) <= 4 and abs(gy - uy) <= 2 for ux, uy in used_centers):
            continue
        used_centers.append((gx, gy))
        cx = int(round((gx + 0.5) * cell * inv_x))
        cy = int(round((gy + 0.5) * cell * inv_y))
        # Crop from just right of the icon to capture the number text cleanly
        pad_y = max(14, int(round(h * 0.065)))
        roi_w = max(95, int(round(w * 0.30)))
        left = max(0, cx - int(round(w * 0.02)))
        right = min(w, cx + roi_w)
        top = max(0, cy - pad_y)
        bottom = min(h, cy + pad_y)
        if right - left >= 30 and bottom - top >= 16:
            rois.append((left, top, right, bottom))
        if len(rois) >= 3:
            break

    # Fallback HUD band (top-right / right side where most Roblox games put Gems)
    if not rois:
        rois.append((int(w * 0.62), 0, w, int(h * 0.25)))
        rois.append((int(w * 0.62), int(h * 0.20), w, int(h * 0.45)))
    return rois


def prepare_ocr_image(img: Image.Image, crop_box: Tuple[int, int, int, int]) -> Image.Image:
    """Auto-contrast, trim border bars, upscale, lightly smooth, and pad for Windows OCR.

    Handles both normal bright HUD bars, dimmed modal overlays, and pixel-art fonts.
    """
    crop = img.crop(crop_box)
    gray = ImageOps.grayscale(crop)
    # Adaptive contrast works on both full brightness and dimmed modal overlays
    gray = ImageOps.autocontrast(gray, cutoff=1)

    # Trim solid bright top/bottom border lines if present (e.g. gold HUD borders)
    gw, gh = gray.size
    if gw >= 12 and gh >= 12:
        px = gray.load()
        keep_top, keep_bot = 0, gh
        while keep_top < gh // 3:
            if (sum(px[x, keep_top] for x in range(gw)) / gw) > 140:
                keep_top += 1
            else:
                break
        while keep_bot > (gh * 2) // 3:
            if (sum(px[x, keep_bot - 1] for x in range(gw)) / gw) > 140:
                keep_bot -= 1
            else:
                break
        if keep_bot - keep_top >= 8:
            gray = gray.crop((0, keep_top, gw, keep_bot))

    cw, ch = gray.size
    # Upscale small crops cleanly; mild blur softens pixel-art staircases for OCR
    scale = max(3.5, min(6.0, 96.0 / max(1, ch)))
    up = gray.resize((int(round(cw * scale)), int(round(ch * scale))), Image.Resampling.BICUBIC)
    up = up.filter(ImageFilter.GaussianBlur(radius=0.6))

    # Ensure dark text on light background (invert if background is dark)
    hist = up.histogram()
    dark_px = sum(hist[:128])
    light_px = sum(hist[128:])
    if dark_px >= light_px:
        bw = up.point(lambda p: 0 if p >= 130 else 255)
    else:
        bw = up.point(lambda p: 0 if p < 120 else 255)

    # Generous white border helps Windows OCR recognize edge digits reliably
    bw = ImageOps.expand(bw, border=20, fill=255)
    return bw.convert("RGB")


_NUM_SUFFIX_RE = re.compile(
    r"(?<!\w)(\d{1,3}(?:\s*[,\.]\s*\d{3})+|\d+(?:\.\d+)?)\s*([kKmMbBtT])?(?!\w)"
)

_SUFFIX_MULT = {
    "": 1,
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
    "t": 1_000_000_000_000,
}


def format_gem_compact(value: int) -> str:
    """Format integer gem value compactly (e.g. 1250000 -> 1.25M)."""
    abs_v = abs(value)
    if abs_v >= 1_000_000_000_000:
        return f"{value / 1_000_000_000_000:.2f}T".rstrip("0").rstrip(".")
    if abs_v >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B".rstrip("0").rstrip(".")
    if abs_v >= 1_000_000:
        return f"{value / 1_000_000:.2f}M".rstrip("0").rstrip(".")
    if abs_v >= 10_000:
        return f"{value / 1_000:.1f}K".rstrip("0").rstrip(".")
    return f"{value:,}"


def parse_gem_number(raw_text: str) -> Tuple[Optional[int], str]:
    """Parse OCR text into (numeric_value, display_text).

    Handles commas/dots with optional spaces (e.g. '452, 540'), K/M/B/T suffixes,
    apostrophe noise, and common pixel-font OCR confusions.
    """
    if not raw_text:
        return None, ""
    cleaned = raw_text.strip()
    # Strip stray punctuation noise around pixel-art digits
    cleaned = cleaned.replace("'", "").replace("`", "").replace('"', "").replace("•", "")
    # Normalize common pixel-font OCR confusions
    cleaned = (
        cleaned.replace("O", "0")
        .replace("o", "0")
        .replace("l", "1")
        .replace("I", "1")
        .replace("|", "1")
        .replace("Z", "2")
        .replace("z", "2")
        .replace("S", "5")
        .replace("s", "5")
        .replace("G", "6")
        .replace("g", "9")
    )
    # Collapse OCR'd '452, 540' / '255 , 75.5' -> '452,540' / '255,755'
    cleaned = re.sub(r"\s*([,\.])\s*", r"\1", cleaned)
    # If text contains both ',' and '.' without a suffix (e.g. '255,75.5'), treat '.' as noise
    if "," in cleaned and "." in cleaned and not re.search(r"[kKmMbBtT]\b", cleaned):
        cleaned = cleaned.replace(".", "")

    matches = list(_NUM_SUFFIX_RE.finditer(cleaned))
    if not matches:
        return None, ""

    best_val: Optional[int] = None
    best_txt = ""
    best_score = -1
    for m in matches:
        num_str = m.group(1).strip()
        suf = (m.group(2) or "").lower()
        if suf:
            val_str = num_str.replace(",", "").replace(" ", "")
            try:
                val = int(round(float(val_str) * _SUFFIX_MULT[suf]))
            except ValueError:
                continue
            disp = f"{val_str}{suf.upper()}"
            score = len(num_str) + 4
        else:
            digits_only = re.sub(r"[,\.\s]", "", num_str)
            if not digits_only.isdigit():
                continue
            val = int(digits_only)
            disp = f"{val:,}"
            score = len(digits_only)
        if val < 0:
            continue
        if score > best_score:
            best_score = score
            best_val = val
            best_txt = disp
    return best_val, best_txt


_WINRT_WORD_BOXES_PS = r"""
param([string]$ManifestPath, [string]$OutputPath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $lang = New-Object Windows.Globalization.Language("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
$parsed = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($parsed -is [System.Array]) { $items = $parsed } else { $items = @($parsed) }
$out = @{}
foreach ($it in $items) {
    $itemId = [string]$it.id
    $boxes = New-Object System.Collections.ArrayList
    try {
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync([string]$it.path)) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $pw = [double]$bitmap.PixelWidth
        $ph = [double]$bitmap.PixelHeight
        $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        if ($pw -gt 0 -and $ph -gt 0 -and $null -ne $res -and $null -ne $res.Lines) {
            foreach ($ln in $res.Lines) {
                foreach ($wd in $ln.Words) {
                    $r = $wd.BoundingRect
                    $null = $boxes.Add(@(
                        [math]::Round($r.X / $pw, 4),
                        [math]::Round($r.Y / $ph, 4),
                        [math]::Round(($r.X + $r.Width) / $pw, 4),
                        [math]::Round(($r.Y + $r.Height) / $ph, 4),
                        [string]$wd.Text
                    ))
                }
            }
        }
        $stream.Dispose()
    } catch {
    }
    $out[$itemId] = $boxes
}
$json = $out | ConvertTo-Json -Compress -Depth 4
[System.IO.File]::WriteAllText($OutputPath, $json, (New-Object System.Text.UTF8Encoding($false)))
"""


def run_windows_ocr_word_boxes_batch(
    image_paths: Dict[str, str],
    timeout_sec: float = 25.0,
) -> Dict[str, List[Tuple[float, float, float, float, str]]]:
    """Run Windows OcrEngine on a batch of PNG paths and return normalized word bounding boxes."""
    if not image_paths:
        return {}
    tmp_dir = Path(tempfile.gettempdir()) / "rar_gem_ocr"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"box_{os.getpid()}_{int(time.time() * 1000)}"
    manifest = tmp_dir / f"manifest_{stamp}.json"
    out_file = tmp_dir / f"out_{stamp}.json"
    script_file = tmp_dir / "batch_ocr_boxes.ps1"
    try:
        items = [{"id": k, "path": str(Path(v).resolve())} for k, v in image_paths.items()]
        manifest.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        if not script_file.exists() or script_file.read_text(encoding="utf-8") != _WINRT_WORD_BOXES_PS:
            script_file.write_text(_WINRT_WORD_BOXES_PS, encoding="utf-8")

        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_file),
                "-ManifestPath",
                str(manifest),
                "-OutputPath",
                str(out_file),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=0x08000000,
        )
        if proc.returncode != 0 or not out_file.exists():
            return {}
        raw = out_file.read_text(encoding="utf-8-sig").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        out: Dict[str, List[Tuple[float, float, float, float, str]]] = {}
        for k, arr in data.items():
            boxes: List[Tuple[float, float, float, float, str]] = []
            if isinstance(arr, list):
                for b in arr:
                    if isinstance(b, list) and len(b) >= 4:
                        boxes.append((float(b[0]), float(b[1]), float(b[2]), float(b[3]), str(b[4] if len(b) > 4 else "")))
            out[str(k)] = boxes
        return out
    except Exception:
        return {}
    finally:
        for p in (manifest, out_file):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


_WINRT_BATCH_OCR_PS = r"""
param([string]$ManifestPath, [string]$OutputPath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $lang = New-Object Windows.Globalization.Language("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
$parsed = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($parsed -is [System.Array]) { $items = $parsed } else { $items = @($parsed) }
$out = @{}
foreach ($it in $items) {
    $itemId = [string]$it.id
    try {
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync([string]$it.path)) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $out[$itemId] = [string]$res.Text
        $stream.Dispose()
    } catch {
        $out[$itemId] = ""
    }
}
$json = $out | ConvertTo-Json -Compress
[System.IO.File]::WriteAllText($OutputPath, $json, (New-Object System.Text.UTF8Encoding($false)))
"""


def run_windows_ocr_batch(image_paths: Dict[str, str], timeout_sec: float = 25.0) -> Dict[str, str]:
    """Run Windows built-in OcrEngine on a batch of PNG paths in a single PowerShell call."""
    if not image_paths:
        return {}
    tmp_dir = Path(tempfile.gettempdir()) / "rar_gem_ocr"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"{os.getpid()}_{int(time.time() * 1000)}"
    manifest = tmp_dir / f"manifest_{stamp}.json"
    out_file = tmp_dir / f"out_{stamp}.json"
    script_file = tmp_dir / "batch_ocr.ps1"
    try:
        items = [{"id": k, "path": str(Path(v).resolve())} for k, v in image_paths.items()]
        manifest.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        if not script_file.exists() or script_file.read_text(encoding="utf-8") != _WINRT_BATCH_OCR_PS:
            script_file.write_text(_WINRT_BATCH_OCR_PS, encoding="utf-8")

        creationflags = 0x08000000  # CREATE_NO_WINDOW
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_file),
                "-ManifestPath",
                str(manifest),
                "-OutputPath",
                str(out_file),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not out_file.exists():
            return {}
        raw = out_file.read_text(encoding="utf-8-sig").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v or "") for k, v in data.items()}
        return {}
    except Exception:
        return {}
    finally:
        for p in (manifest, out_file):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass


def read_pixel_digits(bw_img: Image.Image, min_score: float = 0.80) -> Tuple[Optional[int], str, float]:
    """Read pixel-art gem digits directly via 10x14 binary template matching.

    Returns (value, formatted_text, min_glyph_score). Fast (~2 ms) and exact on
    Anime Pixel Legends' font, including '8' vs 'S'/'5' and dimmed modal overlays.
    Falls back to (None, '', 0.0) if the font doesn't match confidently so Windows OCR runs.
    """
    g = bw_img.convert("L")
    w, h = g.size
    px = g.load()
    cols = [any(px[x, y] < 128 for y in range(h)) for x in range(w)]
    runs: List[Tuple[int, int]] = []
    in_r = False
    s = 0
    for x, v in enumerate(cols):
        if v and not in_r:
            in_r = True
            s = x
        elif not v and in_r:
            in_r = False
            if x - s >= 3:
                runs.append((s, x))
    if in_r and w - s >= 3:
        runs.append((s, w))
    if not runs:
        return None, "", 0.0

    boxes: List[Tuple[int, int, int, int]] = []
    for x0, x1 in runs:
        ys = [y for y in range(h) for x in range(x0, x1) if px[x, y] < 128]
        if ys:
            boxes.append((x0, min(ys), x1, max(ys) + 1))
    if not boxes:
        return None, "", 0.0

    # Filter out short punctuation glyphs (commas/dots) < 60% of digit height
    max_h = max(b[3] - b[1] for b in boxes)
    dig_boxes = [b for b in boxes if (b[3] - b[1]) >= max_h * 0.60]
    if not dig_boxes or len(dig_boxes) > 15:
        return None, "", 0.0

    digits: List[str] = []
    min_sc = 1.0
    for box in dig_boxes:
        glyph = bw_img.crop(box).convert("L").resize((10, 14), Image.Resampling.BILINEAR)
        bits = "".join("#" if v < 140 else "." for v in glyph.get_flattened_data())
        best_d = ""
        best_s = -1.0
        for d, tpl in _PIXEL_DIGIT_TEMPLATES.items():
            same = sum(1 for a, b in zip(bits, tpl) if a == b)
            sc = same / float(len(tpl))
            if sc > best_s:
                best_s = sc
                best_d = d
        if best_s < min_score:
            return None, "", best_s
        digits.append(best_d)
        if best_s < min_sc:
            min_sc = best_s

    raw_num = "".join(digits)
    if not raw_num.isdigit():
        return None, "", 0.0
    val = int(raw_num)
    return val, f"{val:,}", min_sc


_PIXEL_DIGIT_TEMPLATES: Dict[str, str] = {
    "0": "...####......####.........#....##...###.###....######....######....######....######....######....###.###...##...###..#....#####......####...",
    "1": "...####......####......####.....#####......####......####......####......####......####......####......####......####....########.##########",
    "2": ".########..########..##....##.###....###......####......####.....#####...######...######...######...#####.....####......####################",
    "3": "..########..########......###.......###......###......###.......###.......#####........###.......######....###.##....###.########...#######.",
    "4": "....####......#####.....#####....######...##.####..###..###.###...###.###...###.#########.##########.....####.......###.......###.......##..",
    "5": "########..########..###.......###.......########..#########........###.......###.......###.......######....######....##..########..#######..",
    "6": "...######...######....###......###......###.......###.......###.......#########.###...#######....######....###.##....##..########..########.",
    "7": "#######################....######....###......###......####......###......###.......##.......###.......###.......###.......###.......###....",
    "8": ".######....######....##.......###....##.####...##.####...##.#####......######.......#####.#...#######....######......###.########..########.",
    "9": ".########..########..##....##.###....######....######....######....###.#########..########......####......###......###....######...######...",
}


def scan_windows_for_gems(
    targets: List[Tuple[str, int, int]],
    auto_close_popup: bool = True,
    min_ocr_size: Tuple[int, int] = (480, 360),
) -> List[GemScanResult]:
    """Capture and OCR blue-gem counts for [(username, pid, hwnd), ...].

    - Temporarily restores minimized windows (SW_SHOWNOACTIVATE) without stealing focus,
      captures via PrintWindow, then re-minimizes them (SW_SHOWMINNOACTIVE).
    - Resize-on-scan: if a window is smaller than min_ocr_size (e.g. farming at 240x180
      or 320x240), temporarily enlarges it to min_ocr_size for accurate 10x14 template OCR
      and restores its original size/position right afterward.
    - Auto-closes red [X] popup modals before reading so Gem bar is bright and clean.
    - Uses fast exact 10x14 pixel-font digit matching first, falling back to Windows OCR.
    """
    now = time.time()
    results: List[GemScanResult] = []
    if not targets:
        return results

    tmp_dir = Path(tempfile.mkdtemp(prefix="rar_gem_"))
    ocr_inputs: Dict[str, str] = {}
    meta_by_id: Dict[str, Tuple[int, int]] = {}  # ocr_id -> (result_idx, roi_idx)
    req_cw, req_ch = max(320, int(min_ocr_size[0])), max(240, int(min_ocr_size[1]))

    try:
        for username, pid, hwnd in targets:
            res = GemScanResult(username=username, pid=pid, updated_at=now)
            was_iconic = bool(hwnd and user32.IsWindow(hwnd) and user32.IsIconic(hwnd))
            if was_iconic:
                res.was_minimized = True
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                time.sleep(0.35)

            orig_win_rect: Optional[Tuple[int, int, int, int]] = None
            resized_temp = False
            try:
                if hwnd and user32.IsWindow(hwnd) and not user32.IsIconic(hwnd):
                    c_rc = wintypes.RECT()
                    w_rc = wintypes.RECT()
                    if user32.GetClientRect(hwnd, ctypes.byref(c_rc)) and user32.GetWindowRect(hwnd, ctypes.byref(w_rc)):
                        cw = int(c_rc.right - c_rc.left)
                        ch = int(c_rc.bottom - c_rc.top)
                        ww = int(w_rc.right - w_rc.left)
                        wh = int(w_rc.bottom - w_rc.top)
                        if cw < req_cw - 8 or ch < req_ch - 8:
                            orig_win_rect = (int(w_rc.left), int(w_rc.top), ww, wh)
                            chrome_w = max(0, ww - cw)
                            chrome_h = max(0, wh - ch)
                            new_w = max(ww, req_cw + chrome_w)
                            new_h = max(wh, req_ch + chrome_h)
                            if user32.SetWindowPos(
                                hwnd, 0, int(w_rc.left), int(w_rc.top), new_w, new_h, SWP_NOZORDER | SWP_NOACTIVATE
                            ):
                                resized_temp = True
                                time.sleep(0.30)

                img, err = capture_window_image(hwnd)
                if img is None:
                    res.error = err or "capture_failed"
                    results.append(res)
                    continue
                if auto_close_popup:
                    closed, _btn = close_popup_if_present(hwnd, img=img)
                    if closed:
                        res.popup_closed = True
                        img2, err2 = capture_window_image(hwnd)
                        if img2 is not None:
                            img = img2
                        elif err2:
                            res.error = err2
                            results.append(res)
                            continue
                rois = find_blue_gem_rois(img)
                idx = len(results)
                results.append(res)

                matched_fast = False
                for r_i, roi in enumerate(rois):
                    try:
                        prepped = prepare_ocr_image(img, roi)
                        if r_i == 0:
                            f_val, f_disp, _f_sc = read_pixel_digits(prepped, min_score=0.80)
                            if f_val is not None:
                                res.ok = True
                                res.gem_value = f_val
                                res.gem_text = f_disp
                                res.raw_text = f_disp
                                res.error = ""
                                matched_fast = True
                                break
                        out_path = tmp_dir / f"w_{idx}_{r_i}.png"
                        prepped.save(out_path, format="PNG")
                        oid = f"{idx}_{r_i}"
                        ocr_inputs[oid] = str(out_path)
                        meta_by_id[oid] = (idx, r_i)
                    except Exception:
                        continue
                if matched_fast:
                    continue
            finally:
                if resized_temp and orig_win_rect and hwnd and user32.IsWindow(hwnd):
                    ox, oy, ow, oh = orig_win_rect
                    user32.SetWindowPos(hwnd, 0, ox, oy, ow, oh, SWP_NOZORDER | SWP_NOACTIVATE)
                if was_iconic and hwnd and user32.IsWindow(hwnd):
                    user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)

        if ocr_inputs:
            # Chunk into batches of 45 crops (~15 windows) to stay well within timeouts
            keys = list(ocr_inputs.keys())
            ocr_texts: Dict[str, str] = {}
            for start in range(0, len(keys), 45):
                batch_keys = keys[start : start + 45]
                batch_map = {k: ocr_inputs[k] for k in batch_keys}
                ocr_texts.update(run_windows_ocr_batch(batch_map, timeout_sec=30.0))

            for oid, text in ocr_texts.items():
                idx, _r_i = meta_by_id[oid]
                res = results[idx]
                val, disp = parse_gem_number(text)
                if val is not None:
                    # Prefer first valid match with the largest/most confident numeric string
                    if not res.ok or (res.gem_value is None) or (val > res.gem_value and res.raw_text == ""):
                        res.ok = True
                        res.gem_value = val
                        res.gem_text = disp or format_gem_compact(val)
                        res.raw_text = text.strip()
                        res.error = ""
                elif not res.raw_text and text.strip():
                    res.raw_text = text.strip()

        for res in results:
            if not res.ok and not res.error:
                res.error = "gem_not_found"
    finally:
        for p in tmp_dir.glob("*"):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            tmp_dir.rmdir()
        except Exception:
            pass

    return results


def capture_window_jpeg_b64(
    hwnd: int,
    max_width: int = 560,
    quality: int = 68,
) -> Tuple[str, int, int, str]:
    """Capture a single Roblox window as a compact base64 JPEG (ephemeral on-demand Remote Verify).

    Temporarily restores minimized windows without stealing focus, then re-minimizes.
    Returns (base64_str, client_w, client_h, error_reason).
    """
    if not hwnd or not user32.IsWindow(hwnd):
        return "", 0, 0, "invalid_hwnd"
    was_iconic = bool(user32.IsIconic(hwnd))
    if was_iconic:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        time.sleep(0.30)
    try:
        img, err = capture_window_image(hwnd)
        if img is None:
            return "", 0, 0, err or "capture_failed"
        orig_w, orig_h = img.size
        send_img = img
        if max_width > 0 and orig_w > max_width:
            nh = max(120, int(round(orig_h * (float(max_width) / float(orig_w)))))
            send_img = img.resize((int(max_width), nh), Image.Resampling.BILINEAR)
        q = max(35, min(88, int(quality)))
        buf = io.BytesIO()
        send_img.save(buf, format="JPEG", quality=q, optimize=True)
        # Keep well under Supabase RLS 256 KB row cap even on complex CAPTCHAs
        if buf.tell() > 180_000:
            buf = io.BytesIO()
            send_img.save(buf, format="JPEG", quality=48, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return b64, orig_w, orig_h, ""
    except Exception as exc:
        return "", 0, 0, str(exc)[:120]
    finally:
        if was_iconic and hwnd and user32.IsWindow(hwnd):
            user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)


def send_window_input_norm(
    hwnd: int,
    action: str,
    x1: float,
    y1: float,
    x2: Optional[float] = None,
    y2: Optional[float] = None,
    duration_ms: int = 0,
) -> Tuple[bool, str]:
    """Execute a human-initiated pointer action strictly clamped inside the target Roblox window.

    Coordinates (x1, y1, x2, y2) are normalized 0.0..1.0 relative to the window's client area,
    making it impossible to click outside the Roblox window onto the Desktop or other apps.
    """
    act = (action or "").strip().lower()
    if act not in ("click", "drag", "hold"):
        return False, f"unsupported_action:{act}"
    if not hwnd or not user32.IsWindow(hwnd):
        return False, "invalid_hwnd"

    was_iconic = bool(user32.IsIconic(hwnd))
    if was_iconic:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        time.sleep(0.25)

    rc = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
        return False, "get_client_rect_failed"
    cw = int(rc.right - rc.left)
    ch = int(rc.bottom - rc.top)
    if cw < 60 or ch < 60:
        return False, "window_too_small"

    tl = wintypes.POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(tl)):
        return False, "client_to_screen_failed"

    def _clamp_pt(nx: float, ny: float, jitter: bool = True) -> Tuple[int, int]:
        cx = max(0.01, min(0.99, float(nx)))
        cy = max(0.01, min(0.99, float(ny)))
        px = int(round(cx * cw))
        py = int(round(cy * ch))
        if jitter:
            # Small natural variance (±3..5 px) so repeated actions across IDs never hit the exact same pixel
            j_lim = max(3, min(5, int(round(min(cw, ch) * 0.010))))
            px += random.randint(-j_lim, j_lim)
            py += random.randint(-j_lim, j_lim)
        px = max(2, min(cw - 3, px))
        py = max(2, min(ch - 3, py))
        return int(tl.x + px), int(tl.y + py)

    sx1, sy1 = _clamp_pt(x1, y1, jitter=True)
    sx2, sy2 = _clamp_pt(x2 if x2 is not None else x1, y2 if y2 is not None else y1, jitter=True)

    orig_fg = user32.GetForegroundWindow()
    orig_pt = wintypes.POINT()
    has_orig_pt = bool(user32.GetCursorPos(ctypes.byref(orig_pt)))

    try:
        if not _force_foreground(hwnd):
            return False, "foreground_failed"
        time.sleep(0.08)
        user32.SetCursorPos(sx1, sy1)
        time.sleep(0.05)

        if act == "click":
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.06)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.18)
        elif act == "hold":
            hold_sec = max(0.25, min(12.0, float(duration_ms or 1500) / 1000.0))
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            # Keep cursor completely still while holding; only the initial landing point (sx1, sy1) is randomized.
            time.sleep(hold_sec)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.18)
        elif act == "drag":
            steps = 12
            drag_sec = max(0.22, min(1.5, float(duration_ms or 360) / 1000.0))
            step_sleep = drag_sec / float(steps)
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.05)
            for i in range(1, steps + 1):
                t = i / float(steps)
                mx = int(round(sx1 + (sx2 - sx1) * t))
                my = int(round(sy1 + (sy2 - sy1) * t))
                user32.SetCursorPos(mx, my)
                time.sleep(step_sleep)
            time.sleep(0.06)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.20)
        return True, "ok"
    except Exception as exc:
        try:
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        except Exception:
            pass
        return False, str(exc)[:120]
    finally:
        try:
            if has_orig_pt:
                user32.SetCursorPos(orig_pt.x, orig_pt.y)
            if orig_fg and orig_fg != hwnd and user32.IsWindow(orig_fg):
                _force_foreground(orig_fg)
        except Exception:
            pass


_SAFE_EMPTY_CORRIDORS: Tuple[Tuple[float, float, float, float], ...] = (
    # Strictly inside the open playfield background (avoids left sidebar 0..18%, top HUD/controls 0..25%,
    # right HUD/toast banners 70..100% upper, and bottom HUD/hero portraits/summon 77..100%).
    (0.18, 0.68, 0.25, 0.44),  # Upper-middle arena background
    (0.36, 0.66, 0.44, 0.54),  # Center open backdrop above fighters
    (0.28, 0.80, 0.70, 0.76),  # Lower-middle empty floor above bottom HUD
)


_SAFE_CLICK_MAP_CACHE: Dict[Tuple[int, int, int], Tuple[float, List[Tuple[float, float]]]] = {}
_SAFE_CLICK_MAP_LOCK = threading.Lock()
_SAFE_CLICK_MAP_TTL_SEC = 600.0


def _score_live_cell(px, tw: int, th: int, rx: float, ry: float) -> Tuple[float, float, float]:
    """Evaluate local edge energy, vivid-saturation ratio, and bright-text ratio at (rx, ry)."""
    cx = max(5, min(tw - 6, int(round(rx * tw))))
    cy = max(5, min(th - 6, int(round(ry * th))))
    edge_sum = 0.0
    sat_hits = 0
    bright_hits = 0
    cnt = 0
    for yy in range(cy - 4, cy + 5):
        for xx in range(cx - 4, cx + 5):
            r, g, b = px[xx, yy]
            r2, g2, b2 = px[xx + 1, yy]
            r3, g3, b3 = px[xx, yy + 1]
            edge_sum += (
                abs(r - r2) + abs(g - g2) + abs(b - b2)
                + abs(r - r3) + abs(g - g3) + abs(b - b3)
            )
            mx = max(r, g, b)
            mn = min(r, g, b)
            if (mx - mn) >= 110 and mx >= 150:
                sat_hits += 1
            if r >= 210 and g >= 210 and b >= 200:
                bright_hits += 1
            cnt += 1
    d = float(max(1, cnt))
    return edge_sum / d, sat_hits / d, bright_hits / d


def _ocr_boxes_for_single_image(img: Image.Image) -> List[Tuple[float, float, float, float, str]]:
    """Run Windows OCR word-box scan on a single window image (upscaled if small)."""
    tmp_dir = Path(tempfile.gettempdir()) / "rar_gem_ocr"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_png = tmp_dir / f"safemap_{os.getpid()}_{int(time.time() * 1000)}.png"
    try:
        w, h = img.size
        scan_im = img.convert("RGB")
        if w < 860:
            scale = 860.0 / float(max(1, w))
            scan_im = scan_im.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.BICUBIC)
        scan_im.save(tmp_png, format="PNG")
        res = run_windows_ocr_word_boxes_batch({"w": str(tmp_png)}, timeout_sec=15.0)
        return res.get("w") or []
    except Exception:
        return []
    finally:
        try:
            tmp_png.unlink(missing_ok=True)
        except Exception:
            pass


def build_ocr_safe_click_map_from_image(
    img: Image.Image,
    ocr_boxes: Optional[List[Tuple[float, float, float, float, str]]] = None,
    grid_w: int = 24,
    grid_h: int = 18,
) -> List[Tuple[float, float]]:
    """Build a 2D safe-click map of normalized (rx, ry) cells free of OCR text and UI HUD/buttons."""
    if ocr_boxes is None:
        ocr_boxes = _ocr_boxes_for_single_image(img)

    blocked = [[False] * grid_w for _ in range(grid_h)]

    # 1) Block known outer HUD / menu / hero bar / toast perimeter zones
    for gy in range(grid_h):
        cy = (gy + 0.5) / float(grid_h)
        for gx in range(grid_w):
            cx = (gx + 0.5) / float(grid_w)
            if cx < 0.17 or cy < 0.25 or cy > 0.76:
                blocked[gy][gx] = True
            elif cx > 0.68 and cy < 0.47:
                blocked[gy][gx] = True
            elif cx > 0.84 and cy > 0.68:
                blocked[gy][gx] = True

    # 2) Block every OCR text word bounding box + generous button-frame padding (±4.8%)
    pad_x, pad_y = 0.048, 0.048
    for bx0, by0, bx1, by1, _txt in ocr_boxes:
        x_lo = max(0, int(math.floor((bx0 - pad_x) * grid_w)))
        x_hi = min(grid_w - 1, int(math.floor((bx1 + pad_x) * grid_w)))
        y_lo = max(0, int(math.floor((by0 - pad_y) * grid_h)))
        y_hi = min(grid_h - 1, int(math.floor((by1 + pad_y) * grid_h)))
        for gy in range(y_lo, y_hi + 1):
            for gx in range(x_lo, x_hi + 1):
                blocked[gy][gx] = True

    # 3) Also check pixel UI energy on 160x120 thumbnail and block busy/saturated cells
    tw, th = 160, 120
    thumb = img.convert("RGB").resize((tw, th), Image.Resampling.BILINEAR)
    px = thumb.load()
    safe_cells: List[Tuple[float, float]] = []
    for gy in range(grid_h):
        cy = (gy + 0.5) / float(grid_h)
        for gx in range(grid_w):
            if blocked[gy][gx]:
                continue
            cx = (gx + 0.5) / float(grid_w)
            avg_edge, sat_ratio, bright_ratio = _score_live_cell(px, tw, th, cx, cy)
            if sat_ratio > 0.12 or bright_ratio > 0.12 or avg_edge > 45.0:
                continue
            safe_cells.append((cx, cy))
    return safe_cells


def pick_safe_empty_point_from_image(
    img: Image.Image,
    safe_map: Optional[List[Tuple[float, float]]] = None,
) -> Optional[Tuple[float, float]]:
    """Pick a random normalized (rx, ry) strictly on calm, button-free playfield background.

    Uses the OCR + UI-exclusion Safe Map (when provided or built) AND verifies against the live
    frame so dynamic popups/modals/menus are never clicked. Returns None if no safe spot exists.
    """
    try:
        if find_popup_close_button(img) is not None:
            return None
    except Exception:
        pass

    candidates = safe_map if safe_map is not None else build_ocr_safe_click_map_from_image(img)
    if not candidates:
        return None

    tw, th = 160, 120
    thumb = img.convert("RGB").resize((tw, th), Image.Resampling.BILINEAR)
    px = thumb.load()

    sample_pool = candidates if len(candidates) <= 24 else random.sample(candidates, 24)
    scored: List[Tuple[float, float, float]] = []
    for rx, ry in sample_pool:
        avg_edge, sat_ratio, bright_ratio = _score_live_cell(px, tw, th, rx, ry)
        if sat_ratio > 0.14 or bright_ratio > 0.14 or avg_edge > 52.0:
            continue
        score = avg_edge + (sat_ratio * 200.0) + (bright_ratio * 160.0)
        scored.append((score, rx, ry))

    if not scored:
        return None
    scored.sort(key=lambda t: t[0])
    top_pool = scored[: min(5, len(scored))]
    _, best_rx, best_ry = random.choice(top_pool)
    # Tiny micro-jitter inside the verified safe cell (±1.2%)
    jx = random.uniform(-0.012, 0.012)
    jy = random.uniform(-0.012, 0.012)
    return max(0.18, min(0.84, best_rx + jx)), max(0.26, min(0.75, best_ry + jy))


def find_safe_empty_click_point(hwnd: int) -> Optional[Tuple[float, float]]:
    """Capture window once, use/build its cached OCR Safe-Click Map, and return a button-free (rx, ry).

    Returns None when a popup/modal/menu covers the playfield so the caller safely skips clicking.
    """
    try:
        if hwnd and user32.IsWindow(hwnd) and not user32.IsIconic(hwnd):
            img, _err = capture_window_image(hwnd)
            if img is not None:
                if find_popup_close_button(img) is not None:
                    return None
                key = (int(hwnd), int(img.width), int(img.height))
                now = time.monotonic()
                cached_map: Optional[List[Tuple[float, float]]] = None
                with _SAFE_CLICK_MAP_LOCK:
                    entry = _SAFE_CLICK_MAP_CACHE.get(key)
                    if entry and (now - entry[0]) < _SAFE_CLICK_MAP_TTL_SEC:
                        cached_map = entry[1]
                if cached_map is None:
                    cached_map = build_ocr_safe_click_map_from_image(img)
                    with _SAFE_CLICK_MAP_LOCK:
                        if len(_SAFE_CLICK_MAP_CACHE) > 96:
                            _SAFE_CLICK_MAP_CACHE.clear()
                        _SAFE_CLICK_MAP_CACHE[key] = (now, cached_map)
                return pick_safe_empty_point_from_image(img, safe_map=cached_map)
    except Exception:
        pass
    x_lo, x_hi, y_lo, y_hi = random.choice(_SAFE_EMPTY_CORRIDORS)
    return random.uniform(x_lo, x_hi), random.uniform(y_lo, y_hi)
