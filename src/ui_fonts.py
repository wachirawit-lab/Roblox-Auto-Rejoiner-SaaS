"""Consistent cross-machine Thai+English UI font loader for Windows Tkinter."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Optional

from config import get_resource_path


_FR_PRIVATE = 0x10
_LOADED_PRIVATE_FONTS = False
_PREFERRED_BUNDLED_FAMILY = "IBM Plex Sans Thai"
_UI_FALLBACK_ORDER = ("IBM Plex Sans Thai", "Leelawadee UI", "Tahoma", "Segoe UI")

# Resolved eagerly at import time (after loading bundled TTFs) so widget tuples use UI_FONT directly
UI_FONT = "Tahoma"
LOG_FONT = "Tahoma"
MONO_FONT = "Consolas"


def load_bundled_fonts() -> bool:
    """Register bundled TTF fonts privately for this process (zero admin rights, zero install)."""
    global _LOADED_PRIVATE_FONTS
    if _LOADED_PRIVATE_FONTS:
        return True
    if sys.platform != "win32":
        return False

    fonts_dir = get_resource_path("assets/fonts")
    if not fonts_dir.is_dir():
        return False

    try:
        gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        gdi32.AddFontResourceExW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
        gdi32.AddFontResourceExW.restype = ctypes.c_int

        loaded_any = False
        for fp in sorted(fonts_dir.iterdir()):
            if fp.is_file() and fp.suffix.lower() in (".ttf", ".otf"):
                if gdi32.AddFontResourceExW(str(fp), _FR_PRIVATE, None) > 0:
                    loaded_any = True
        _LOADED_PRIVATE_FONTS = loaded_any
        return loaded_any
    except Exception:
        return False


def _pick_ui_font_from_families(families: set[str]) -> str:
    for fam in _UI_FALLBACK_ORDER:
        if fam in families:
            return fam
    return "Tahoma"


def init_app_fonts(root: Optional[object] = None) -> str:
    """
    Ensure bundled Thai+English UI fonts are loaded and apply unified fonts to Tk & ttk defaults.
    Must be called after creating `tk.Tk()` (and `load_bundled_fonts()` runs before `tk.Tk()`).
    """
    global UI_FONT, LOG_FONT, MONO_FONT
    loaded = load_bundled_fonts()

    if root is not None:
        try:
            from tkinter import font as tkfont
            from tkinter import ttk

            families = set(tkfont.families(root))
            chosen = _pick_ui_font_from_families(families)
            UI_FONT = chosen
            # Use the unified Thai+English UI font in Logs too so Thai never falls back to broken Consolas
            LOG_FONT = chosen
            MONO_FONT = "Consolas" if "Consolas" in families else chosen

            root.option_add("*Font", (chosen, 9))
            root.option_add("*TCombobox*Listbox.font", (chosen, 9))

            for named in (
                "TkDefaultFont",
                "TkTextFont",
                "TkMenuFont",
                "TkHeadingFont",
                "TkCaptionFont",
                "TkSmallCaptionFont",
                "TkIconFont",
                "TkTooltipFont",
            ):
                try:
                    fobj = tkfont.nametofont(named)
                    fobj.configure(family=chosen)
                except Exception:
                    pass

            try:
                style = ttk.Style(root)
                style.configure("TCombobox", font=(chosen, 9))
                style.configure("Treeview", font=(chosen, 9))
                style.configure("Treeview.Heading", font=(chosen, 9, "bold"))
            except Exception:
                pass
            return chosen
        except Exception:
            pass

    UI_FONT = _PREFERRED_BUNDLED_FAMILY if loaded else "Leelawadee UI"
    LOG_FONT = UI_FONT
    return UI_FONT


# Register private fonts immediately on module import (before tk.Tk() initializes GDI font cache)
if load_bundled_fonts():
    UI_FONT = _PREFERRED_BUNDLED_FAMILY
    LOG_FONT = _PREFERRED_BUNDLED_FAMILY
