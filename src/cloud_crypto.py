"""Zero-Knowledge End-to-End Encryption (AES-256-GCM + PBKDF2-HMAC-SHA256) and Windows DPAPI Session Vault."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import zlib
from ctypes import wintypes
from pathlib import Path
from typing import Any, Dict, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from config import get_config_dir


KDF_ALG = "PBKDF2-HMAC-SHA256"
KDF_ITERATIONS = 600_000
MIN_KDF_ITERATIONS = 310_000
MIN_PASSPHRASE_LEN = 8
MAX_DECOMPRESSED_BYTES = 2 * 1024 * 1024  # 2 MB anti-decompression-bomb ceiling
CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_crypt32.CryptProtectData.argtypes = [
    ctypes.POINTER(_DATA_BLOB),
    wintypes.LPCWSTR,
    ctypes.POINTER(_DATA_BLOB),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DATA_BLOB),
]
_crypt32.CryptProtectData.restype = wintypes.BOOL

_crypt32.CryptUnprotectData.argtypes = [
    ctypes.POINTER(_DATA_BLOB),
    ctypes.POINTER(wintypes.LPWSTR),
    ctypes.POINTER(_DATA_BLOB),
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(_DATA_BLOB),
]
_crypt32.CryptUnprotectData.restype = wintypes.BOOL

_kernel32.LocalFree.argtypes = [ctypes.c_void_p]
_kernel32.LocalFree.restype = ctypes.c_void_p


class CloudCryptoError(ValueError):
    """Raised on validation, authentication-tag, or passphrase errors."""


def dpapi_protect(plain_bytes: bytes, entropy: bytes = b"RobloxAutoRejoinerVaultV1") -> bytes:
    """Encrypt bytes using Windows DPAPI bound to the current Windows user account."""
    if not plain_bytes:
        return b""
    in_buf = (ctypes.c_ubyte * len(plain_bytes))(*plain_bytes)
    in_blob = _DATA_BLOB(len(plain_bytes), in_buf)

    ent_buf = (ctypes.c_ubyte * len(entropy))(*entropy)
    ent_blob = _DATA_BLOB(len(entropy), ent_buf)
    out_blob = _DATA_BLOB()

    ok = _crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "RobloxAutoRejoinerSession",
        ctypes.byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise CloudCryptoError(f"Windows DPAPI CryptProtectData failed ({ctypes.get_last_error()})")

    try:
        raw = bytes(ctypes.cast(out_blob.pbData, ctypes.POINTER(ctypes.c_ubyte * out_blob.cbData)).contents)
        return raw
    finally:
        if out_blob.pbData:
            _kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(cipher_bytes: bytes, entropy: bytes = b"RobloxAutoRejoinerVaultV1") -> bytes:
    """Decrypt bytes previously protected by dpapi_protect on this Windows user."""
    if not cipher_bytes:
        return b""
    in_buf = (ctypes.c_ubyte * len(cipher_bytes))(*cipher_bytes)
    in_blob = _DATA_BLOB(len(cipher_bytes), in_buf)

    ent_buf = (ctypes.c_ubyte * len(entropy))(*entropy)
    ent_blob = _DATA_BLOB(len(entropy), ent_buf)
    out_blob = _DATA_BLOB()

    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise CloudCryptoError(f"Windows DPAPI CryptUnprotectData failed ({ctypes.get_last_error()})")

    try:
        raw = bytes(ctypes.cast(out_blob.pbData, ctypes.POINTER(ctypes.c_ubyte * out_blob.cbData)).contents)
        return raw
    finally:
        if out_blob.pbData:
            _kernel32.LocalFree(out_blob.pbData)


SESSION_VAULT_PATH = get_config_dir() / "session.vault"


def save_dpapi_session(session_dict: Dict[str, Any], path: Path = SESSION_VAULT_PATH) -> None:
    """Persist auth tokens strictly inside DPAPI-encrypted session.vault (never plaintext)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(session_dict, ensure_ascii=False).encode("utf-8")
    protected = dpapi_protect(raw)
    path.write_bytes(protected)


def load_dpapi_session(path: Path = SESSION_VAULT_PATH) -> Optional[Dict[str, Any]]:
    """Load auth tokens from DPAPI-encrypted session.vault; return None if missing or unreadable."""
    if not path.is_file():
        return None
    try:
        protected = path.read_bytes()
        if not protected:
            return None
        raw = dpapi_unprotect(protected)
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def clear_dpapi_session(path: Path = SESSION_VAULT_PATH) -> None:
    try:
        path.unlink(missing_ok=True)
    except Exception:
        pass


def validate_passphrase(passphrase: str) -> str:
    pw = passphrase or ""
    if len(pw) < MIN_PASSPHRASE_LEN:
        raise CloudCryptoError(
            f"รหัส Cloud Sync Passphrase ต้องยาวอย่างน้อย {MIN_PASSPHRASE_LEN} ตัวอักษร เพื่อป้องกันการถอดรหัส"
        )
    return pw


def _derive_aes_key(passphrase: str, salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def compute_envelope_sha256(aad_context: str, kdf_salt_b64: str, nonce_b64: str, ciphertext_b64: str) -> str:
    msg = f"{aad_context}|{kdf_salt_b64}|{nonce_b64}|{ciphertext_b64}".encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def encrypt_cloud_bundle(
    bundle: Dict[str, Any],
    passphrase: str,
    user_id: str,
    slot_name: str = "default",
    iterations: int = KDF_ITERATIONS,
) -> Dict[str, Any]:
    """
    Encrypt a backup dictionary client-side with AES-256-GCM + PBKDF2-HMAC-SHA256.
    Server only receives ciphertext, nonce, salt, and user-bound AAD.
    """
    pw = validate_passphrase(passphrase)
    uid = (user_id or "").strip()
    slot = (slot_name or "default").strip()
    if not uid:
        raise CloudCryptoError("ไม่พบ User ID สำหรับผูกสิทธิ์การเข้ารหัส")
    if iterations < MIN_KDF_ITERATIONS:
        raise CloudCryptoError("จำนวนรอบ PBKDF2 ต่ำกว่ามาตรฐานความปลอดภัย")

    plaintext = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(plaintext, level=9)

    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_aes_key(pw, salt, iterations)
    aad_context = f"rbx-autojoin-e2ee:v2:{uid}:{slot}"

    ciphertext = AESGCM(key).encrypt(nonce, compressed, aad_context.encode("utf-8"))

    salt_b64 = base64.b64encode(salt).decode("ascii")
    nonce_b64 = base64.b64encode(nonce).decode("ascii")
    ct_b64 = base64.b64encode(ciphertext).decode("ascii")
    sha256_hex = compute_envelope_sha256(aad_context, salt_b64, nonce_b64, ct_b64)

    return {
        "slot_name": slot,
        "ciphertext_b64": ct_b64,
        "nonce_b64": nonce_b64,
        "kdf_salt_b64": salt_b64,
        "kdf_alg": KDF_ALG,
        "kdf_iterations": iterations,
        "aad_context": aad_context,
        "payload_sha256": sha256_hex,
    }


def decrypt_cloud_bundle(
    envelope: Dict[str, Any],
    passphrase: str,
    user_id: str,
) -> Dict[str, Any]:
    """
    Verify integrity + AAD ownership binding and decrypt AES-256-GCM payload client-side.
    Raises CloudCryptoError if passphrase is wrong or data was tampered with.
    """
    if not passphrase:
        raise CloudCryptoError("กรุณากรอก Cloud Sync Passphrase เพื่อถอดรหัส")
    uid = (user_id or "").strip()
    if not uid:
        raise CloudCryptoError("ไม่พบ User ID ที่เข้าสู่ระบบ")

    slot = str(envelope.get("slot_name") or "default").strip()
    aad_context = str(envelope.get("aad_context") or "").strip()
    expected_aad = f"rbx-autojoin-e2ee:v2:{uid}:{slot}"
    if aad_context != expected_aad:
        raise CloudCryptoError("ตรวจพบ AAD Context ไม่ตรงกับบัญชีของคุณ — ปฏิเสธการถอดรหัสเพื่อความปลอดภัย")

    kdf_alg = str(envelope.get("kdf_alg") or "").strip()
    kdf_iterations = int(envelope.get("kdf_iterations") or 0)
    if kdf_alg != KDF_ALG or kdf_iterations < MIN_KDF_ITERATIONS:
        raise CloudCryptoError("รูปแบบการเข้ารหัสไม่รองรับหรือต่ำกว่ามาตรฐานความปลอดภัย")

    salt_b64 = str(envelope.get("kdf_salt_b64") or "").strip()
    nonce_b64 = str(envelope.get("nonce_b64") or "").strip()
    ct_b64 = str(envelope.get("ciphertext_b64") or "").strip()
    declared_hash = str(envelope.get("payload_sha256") or "").strip().lower()

    actual_hash = compute_envelope_sha256(aad_context, salt_b64, nonce_b64, ct_b64)
    if not declared_hash or declared_hash != actual_hash:
        raise CloudCryptoError("Checksum (SHA-256) ไม่ตรง — ข้อมูลอาจเสียหายหรือถูกแก้ไข")

    try:
        salt = base64.b64decode(salt_b64, validate=True)
        nonce = base64.b64decode(nonce_b64, validate=True)
        ciphertext = base64.b64decode(ct_b64, validate=True)
    except Exception as exc:
        raise CloudCryptoError(f"ข้อมูล Base64 ไม่ถูกต้อง: {exc}") from exc

    if len(nonce) != 12 or len(salt) < 16:
        raise CloudCryptoError("ขนาด Salt หรือ Nonce ไม่ถูกต้อง")

    key = _derive_aes_key(passphrase, salt, kdf_iterations)
    try:
        compressed = AESGCM(key).decrypt(nonce, ciphertext, aad_context.encode("utf-8"))
    except InvalidTag as exc:
        raise CloudCryptoError("รหัส Cloud Sync Passphrase ไม่ถูกต้อง หรือข้อมูลถูกแก้ไขปลอมแปลง") from exc

    try:
        decomp = zlib.decompressobj()
        plain_bytes = decomp.decompress(compressed, MAX_DECOMPRESSED_BYTES)
        if decomp.unconsumed_tail:
            raise CloudCryptoError("ขนาดข้อมูลหลังถอดรหัสเกินขีดจำกัดความปลอดภัย (2 MB)")
        parsed = json.loads(plain_bytes.decode("utf-8"))
    except CloudCryptoError:
        raise
    except Exception as exc:
        raise CloudCryptoError(f"ข้อมูลที่ถอดรหัสไม่สมบูรณ์: {exc}") from exc

    if not isinstance(parsed, dict):
        raise CloudCryptoError("โครงสร้างข้อมูล Cloud Backup ไม่ถูกต้อง")
    return parsed
