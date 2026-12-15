"""Desktop License Key verification, HWID binding, HMAC verification, and GitHub Releases updater."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import urllib.error
import urllib.request
import webbrowser
import winreg
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Tuple

from config import APP_VERSION


PRODUCTION_LICENSE_API_URL = "https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev"

# Injected automatically during production GitHub Actions / build.py release builds
try:
    from build_config import DEFAULT_LICENSE_API_URL, EMBEDDED_HMAC_SECRET  # type: ignore
except Exception:
    DEFAULT_LICENSE_API_URL = PRODUCTION_LICENSE_API_URL
    EMBEDDED_HMAC_SECRET = ""

if not DEFAULT_LICENSE_API_URL:
    DEFAULT_LICENSE_API_URL = PRODUCTION_LICENSE_API_URL


def get_machine_hwid() -> str:
    """Compute a stable SHA-256 Hardware ID (Windows MachineGuid + CPU + Architecture)."""
    parts = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            guid, _ = winreg.QueryValueEx(key, "MachineGuid")
            parts.append(str(guid))
    except Exception:
        parts.append(platform.node())

    parts.append(os.environ.get("PROCESSOR_IDENTIFIER", ""))
    parts.append(platform.machine())
    raw = "|".join(parts).encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:32].upper()


def parse_semver(ver: str) -> Tuple[int, ...]:
    cleaned = ver.strip().lstrip("vV")
    nums = []
    for part in cleaned.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums or [0])


def is_newer_version(remote_ver: str, local_ver: str = APP_VERSION) -> bool:
    return parse_semver(remote_ver) > parse_semver(local_ver)


@dataclass
class ReleaseInfo:
    version: str
    download_url: str
    sha256: str = ""
    changelog: str = ""
    is_mandatory: bool = False


@dataclass
class LicenseVerifyResult:
    ok: bool
    message: str = ""
    license_key: str = ""
    expires_at: str = ""
    days_left: int = 0
    latest_release: Optional[ReleaseInfo] = None

    def is_expired_now(self) -> bool:
        if not self.expires_at:
            return False
        try:
            iso = self.expires_at.replace("Z", "+00:00")
            exp = datetime.fromisoformat(iso)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            return exp <= datetime.now(timezone.utc)
        except Exception:
            return False

    def format_expiry_local(self) -> str:
        if not self.expires_at:
            return "-"
        try:
            iso = self.expires_at.replace("Z", "+00:00")
            exp = datetime.fromisoformat(iso)
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            local_dt = exp.astimezone()
            thai_year = local_dt.year + 543
            return f"{local_dt.day:02d}/{local_dt.month:02d}/{thai_year} {local_dt.hour:02d}:{local_dt.minute:02d}"
        except Exception:
            return self.expires_at


class LicenseClient:
    """Communicates with Cloudflare Workers /api/license/verify and /api/releases/latest."""

    def __init__(self, api_base_url: str = "") -> None:
        base = (api_base_url or DEFAULT_LICENSE_API_URL).strip().rstrip("/")
        self.api_base_url = base
        self.hwid = get_machine_hwid()

    @property
    def is_enforced(self) -> bool:
        return bool(self.api_base_url)

    def verify(self, license_key: str, timeout: float = 10.0) -> LicenseVerifyResult:
        if not self.api_base_url:
            return LicenseVerifyResult(ok=True, message="Local Dev Mode (ยังไม่เปิดเช็ค License Server)")

        key = license_key.strip().upper()
        if not key:
            return LicenseVerifyResult(ok=False, message="กรุณากรอก License Key")

        url = f"{self.api_base_url}/api/license/verify"
        payload = json.dumps(
            {
                "license_key": key,
                "hwid": self.hwid,
                "app_version": APP_VERSION,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": f"RobloxAutoRejoiner/{APP_VERSION}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        except urllib.error.HTTPError as exc:
            try:
                err_json = json.loads(exc.read().decode("utf-8", errors="ignore"))
                msg = err_json.get("error") or f"HTTP {exc.code}"
            except Exception:
                msg = f"HTTP {exc.code}"
            return LicenseVerifyResult(ok=False, message=msg)
        except Exception as exc:
            return LicenseVerifyResult(ok=False, message=f"เชื่อมต่อเซิร์ฟเวอร์ License ไม่สำเร็จ: {exc}")

        if not data.get("ok"):
            return LicenseVerifyResult(ok=False, message=data.get("error") or "License ไม่ถูกต้อง")

        # Verify HMAC-SHA256 response signature if embedded secret is present
        if EMBEDDED_HMAC_SECRET:
            sig = str(data.get("signature") or "")
            sig_payload = f"{data.get('license_key')}|{self.hwid}|{data.get('expires_at')}|{data.get('server_time')}"
            expected = hmac.new(
                EMBEDDED_HMAC_SECRET.encode("utf-8"),
                sig_payload.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return LicenseVerifyResult(ok=False, message="ลายเซ็นข้อมูลจากเซิร์ฟเวอร์ไม่ถูกต้อง")

        rel_raw = data.get("latest_release")
        rel = None
        if isinstance(rel_raw, dict) and rel_raw.get("version") and rel_raw.get("download_url"):
            rel = ReleaseInfo(
                version=str(rel_raw["version"]),
                download_url=str(rel_raw["download_url"]),
                sha256=str(rel_raw.get("sha256") or ""),
                changelog=str(rel_raw.get("changelog") or ""),
                is_mandatory=bool(rel_raw.get("is_mandatory")),
            )

        return LicenseVerifyResult(
            ok=True,
            message="ตรวจสอบสิทธิ์สำเร็จ",
            license_key=str(data.get("license_key") or key),
            expires_at=str(data.get("expires_at") or ""),
            days_left=int(data.get("days_left") or 0),
            latest_release=rel,
        )

    def open_portal(self, path: str = "/dashboard") -> None:
        if self.api_base_url:
            webbrowser.open(f"{self.api_base_url}{path}")

    def fetch_latest_release(self, timeout: float = 10.0) -> Tuple[Optional[ReleaseInfo], str]:
        """Fetch latest Desktop release metadata from /api/releases/latest."""
        if not self.api_base_url:
            return None, "ยังไม่ได้ตั้งค่า Server URL"
        url = f"{self.api_base_url}/api/releases/latest"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"RobloxAutoRejoiner/{APP_VERSION}", "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        except Exception as exc:
            return None, f"เชื่อมต่อเซิร์ฟเวอร์อัปเดตไม่สำเร็จ: {exc}"

        if not data.get("ok"):
            return None, str(data.get("error") or "โหลดข้อมูลเวอร์ชันล่าสุดไม่สำเร็จ")
        rel_raw = data.get("release")
        if not isinstance(rel_raw, dict) or not rel_raw.get("download_url"):
            return None, "ยังไม่มีไฟล์อัปเดตบนเซิร์ฟเวอร์"

        dl_url = str(rel_raw["download_url"]).strip()
        if dl_url.startswith("/"):
            dl_url = f"{self.api_base_url}{dl_url}"

        return (
            ReleaseInfo(
                version=str(rel_raw.get("version") or APP_VERSION),
                download_url=dl_url,
                sha256=str(rel_raw.get("sha256") or "").strip().lower(),
                changelog=str(rel_raw.get("changelog") or ""),
                is_mandatory=bool(rel_raw.get("is_mandatory")),
            ),
            "OK",
        )

    def download_installer(
        self,
        download_url: str,
        dest_path: Path,
        expected_sha256: str = "",
        progress_cb: Optional[Callable[[int, int], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        timeout: float = 30.0,
    ) -> Tuple[bool, str]:
        """Stream-download Setup.exe with progress callback, sanity checks, and optional SHA-256 verification."""
        url = download_url.strip()
        if url.startswith("/") and self.api_base_url:
            url = f"{self.api_base_url}{url}"

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest_path.with_suffix(dest_path.suffix + ".part")
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"RobloxAutoRejoiner/{APP_VERSION}"},
            method="GET",
        )

        hasher = hashlib.sha256()
        downloaded = 0
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                with part_path.open("wb") as fh:
                    while True:
                        if cancel_check and cancel_check():
                            fh.close()
                            try:
                                part_path.unlink(missing_ok=True)
                            except Exception:
                                pass
                            return False, "ยกเลิกการดาวน์โหลดแล้ว"
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total)
        except Exception as exc:
            try:
                part_path.unlink(missing_ok=True)
            except Exception:
                pass
            return False, f"ดาวน์โหลดไฟล์อัปเดตไม่สำเร็จ: {exc}"

        if downloaded < 512 * 1024:
            try:
                part_path.unlink(missing_ok=True)
            except Exception:
                pass
            return False, f"ไฟล์ที่ดาวน์โหลดมีขนาดเล็กผิดปกติ ({downloaded} bytes) กรุณาลองใหม่"

        # Verify PE header ('MZ') so we never execute an HTML error page
        try:
            with part_path.open("rb") as fh:
                magic = fh.read(2)
            if magic != b"MZ":
                part_path.unlink(missing_ok=True)
                return False, "ไฟล์ที่ดาวน์โหลดไม่ใช่ตัวติดตั้ง Windows (.exe) ที่ถูกต้อง"
        except Exception as exc:
            return False, f"ตรวจสอบไฟล์ไม่สำเร็จ: {exc}"

        if expected_sha256:
            actual = hasher.hexdigest().lower()
            if actual != expected_sha256.strip().lower():
                try:
                    part_path.unlink(missing_ok=True)
                except Exception:
                    pass
                return False, "ค่า SHA-256 ของไฟล์ไม่ตรงกับที่เซิร์ฟเวอร์ระบุ (ไฟล์อาจเสียหาย)"

        try:
            if dest_path.exists():
                dest_path.unlink()
            part_path.rename(dest_path)
        except Exception as exc:
            return False, f"บันทึกไฟล์ตัวติดตั้งไม่สำเร็จ: {exc}"

        return True, str(dest_path)
