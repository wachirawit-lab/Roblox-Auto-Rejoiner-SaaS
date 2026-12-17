"""Pure Python Thai PromptPay EMVCo QR payload generator (CRC16-CCITT) + Tkinter image renderer."""

from __future__ import annotations

import re
from typing import Optional

import qrcode
from PIL import Image, ImageTk


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _crc16_ccitt(raw: str) -> str:
    crc = 0xFFFF
    for ch in raw:
        crc ^= ord(ch) << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def _format_target(promptpay_id: str) -> tuple[str, str]:
    digits = re.sub(r"\D", "", promptpay_id or "")
    if len(digits) >= 13:
        return "02", digits[:13]
    normalized = f"0066{digits[1:]}" if digits.startswith("0") else digits
    return "01", normalized.rjust(13, "0")


def generate_promptpay_payload(promptpay_id: str, amount_thb: Optional[float] = None) -> str:
    sub_tag, target_val = _format_target(promptpay_id)
    merchant_info = _tlv("00", "A000000677010111") + _tlv(sub_tag, target_val)

    parts = [
        _tlv("00", "01"),
        _tlv("01", "12" if (amount_thb and amount_thb > 0) else "11"),
        _tlv("29", merchant_info),
        _tlv("53", "764"),
        _tlv("58", "TH"),
    ]
    if amount_thb and amount_thb > 0:
        parts.insert(4, _tlv("54", f"{float(amount_thb):.2f}"))

    raw = "".join(parts) + "6304"
    return raw + _crc16_ccitt(raw)


def render_promptpay_tk_image(payload: str, size_px: int = 210) -> ImageTk.PhotoImage:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGB")
    img = img.resize((size_px, size_px), Image.Resampling.NEAREST)
    return ImageTk.PhotoImage(img)
