"""Authenticated SaaS client for In-App Login, Google OAuth Handoff, PromptPay Top-Up, and E2EE Cloud Sync."""

from __future__ import annotations

import base64
import json
import mimetypes
import platform
import secrets
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cloud_crypto import (
    CloudCryptoError,
    clear_dpapi_session,
    decrypt_cloud_bundle,
    encrypt_cloud_bundle,
    load_dpapi_session,
    save_dpapi_session,
)
from config import APP_VERSION, AppConfig, auto_detect_ram_folder
from license_client import DEFAULT_LICENSE_API_URL
from ram_controller import resolve_ram_exe
from ram_manager import get_default_managed_ram_dir


ALLOWED_RAM_SYNC_FILES = {
    "RAMSettings.ini",
    "RAMTheme.ini",
    "RecentGames.json",
    "AccountData.json",
    "AccountControlData.json",
}

SENSITIVE_LOCAL_CONFIG_KEYS = {
    "license_key",
    "ram_folder",
    "top_games_cache",
}


class AccountAPIError(RuntimeError):
    """Raised when account authentication, payment, or cloud sync fails."""


class _AccountHTTPStatusError(AccountAPIError):
    """Internal AccountAPIError preserving HTTP status code."""

    def __init__(self, message: str, status_code: int = 0) -> None:
        self.status_code = status_code
        super().__init__(message)


class AccountClient:
    """Manages SaaS JWT session (stored encrypted via Windows DPAPI), Top-Up, and E2EE Cloud Sync."""

    def __init__(self, api_base_url: str = "") -> None:
        self.api_base_url = (api_base_url or DEFAULT_LICENSE_API_URL).strip().rstrip("/")
        self._lock = threading.RLock()
        self._supabase_url: str = ""
        self._supabase_key: str = ""
        self._site_url: str = self.api_base_url
        self._access_token: str = ""
        self._refresh_token: str = ""
        self._email: str = ""
        self._user_id: str = ""
        self._display_name: str = ""
        self._is_vip: bool = False
        self._is_admin: bool = False
        self._vip_expires_at: str = ""
        self._restore_saved_session()

    def set_api_base_url(self, api_base_url: str) -> None:
        clean = (api_base_url or DEFAULT_LICENSE_API_URL).strip().rstrip("/")
        if clean:
            self.api_base_url = clean

    @property
    def is_logged_in(self) -> bool:
        return bool(self._access_token or self._refresh_token)

    @property
    def email(self) -> str:
        return self._email

    @property
    def user_id(self) -> str:
        return self._user_id

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def is_vip(self) -> bool:
        if self._is_admin:
            return True
        if not self._is_vip or not self._vip_expires_at:
            return False
        try:
            exp_dt = datetime.fromisoformat(self._vip_expires_at.replace("Z", "+00:00"))
            return exp_dt.timestamp() > time.time()
        except Exception:
            return self._is_vip

    @property
    def is_admin(self) -> bool:
        return self._is_admin

    @property
    def vip_expires_at(self) -> str:
        return self._vip_expires_at

    @staticmethod
    def _decode_jwt_payload(token: str) -> Dict[str, Any]:
        parts = (token or "").split(".")
        if len(parts) < 2:
            return {}
        b64 = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
        try:
            raw = base64.urlsafe_b64decode(b64.encode("ascii"))
            obj = json.loads(raw.decode("utf-8", errors="ignore"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    def _restore_saved_session(self) -> None:
        data = load_dpapi_session()
        if not data:
            return
        self._access_token = str(data.get("access_token") or "")
        self._refresh_token = str(data.get("refresh_token") or "")
        self._email = str(data.get("email") or "")
        self._user_id = str(data.get("user_id") or "")
        self._display_name = str(data.get("display_name") or "")
        if self._access_token and (not self._user_id or not self._email or not self._display_name):
            claims = self._decode_jwt_payload(self._access_token)
            self._user_id = self._user_id or str(claims.get("sub") or "")
            self._email = self._email or str(claims.get("email") or "")
            meta = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
            self._display_name = self._display_name or str(
                meta.get("display_name") or meta.get("username") or meta.get("full_name") or meta.get("name") or ""
            ).strip()

    def _persist_session(self) -> None:
        save_dpapi_session(
            {
                "access_token": self._access_token,
                "refresh_token": self._refresh_token,
                "email": self._email,
                "user_id": self._user_id,
                "display_name": self._display_name,
            }
        )

    def _clear_session_unlocked(self) -> None:
        self._access_token = ""
        self._refresh_token = ""
        self._email = ""
        self._user_id = ""
        self._display_name = ""
        clear_dpapi_session()

    def logout(self) -> None:
        with self._lock:
            self._clear_session_unlocked()

    def _http_json(
        self,
        url: str,
        method: str = "GET",
        body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 12.0,
    ) -> Dict[str, Any]:
        hdrs = {"User-Agent": f"RobloxAutoRejoiner/{APP_VERSION}"}
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                txt = resp.read().decode("utf-8", errors="ignore")
                return json.loads(txt) if txt.strip() else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="ignore")
            try:
                err_obj = json.loads(raw)
                msg = (
                    err_obj.get("error")
                    or err_obj.get("error_description")
                    or err_obj.get("msg")
                    or err_obj.get("message")
                    or f"HTTP {exc.code}"
                )
            except Exception:
                msg = raw.strip()[:200] or f"HTTP {exc.code}"
            if exc.code == 401:
                raise _AccountHTTPStatusError(f"เซสชันหมดอายุหรือยังไม่ได้เข้าสู่ระบบ: {msg}", 401) from exc
            raise _AccountHTTPStatusError(msg, int(exc.code)) from exc
        except Exception as exc:
            raise AccountAPIError(f"เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ: {exc}") from exc

    def _ensure_public_config(self) -> Tuple[str, str, str]:
        if self._supabase_url and self._supabase_key:
            return self._supabase_url, self._supabase_key, (self._site_url or self.api_base_url)
        data = self._http_json(f"{self.api_base_url}/api/config", timeout=10.0)
        sb_url = str(data.get("supabaseUrl") or "").strip().rstrip("/")
        sb_key = str(data.get("supabaseKey") or "").strip()
        site_url = str(data.get("siteUrl") or self.api_base_url).strip().rstrip("/")
        if not sb_url or not sb_key:
            raise AccountAPIError("เซิร์ฟเวอร์ยังไม่ได้ตั้งค่า Supabase URL / Key")
        self._supabase_url = sb_url
        self._supabase_key = sb_key
        self._site_url = site_url
        return sb_url, sb_key, site_url

    def _apply_tokens(self, access_token: str, refresh_token: str, email_hint: str = "", display_hint: str = "") -> Dict[str, Any]:
        claims = self._decode_jwt_payload(access_token)
        uid = str(claims.get("sub") or "")
        mail = str(claims.get("email") or email_hint or self._email or "")
        meta = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
        disp = str(
            display_hint
            or meta.get("display_name")
            or meta.get("username")
            or meta.get("full_name")
            or meta.get("name")
            or self._display_name
            or ""
        ).strip()
        self._access_token = access_token.strip()
        self._refresh_token = refresh_token.strip()
        if uid:
            self._user_id = uid
        if mail:
            self._email = mail
        if disp:
            self._display_name = disp
        self._persist_session()
        return {"email": self._email, "user_id": self._user_id, "display_name": self._display_name}

    def login_with_email(self, email: str, password: str) -> Dict[str, Any]:
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise AccountAPIError("กรุณากรอกอีเมลและรหัสผ่าน")
        sb_url, sb_key, _ = self._ensure_public_config()
        res = self._http_json(
            f"{sb_url}/auth/v1/token?grant_type=password",
            method="POST",
            body={"email": clean_email, "password": password},
            headers={"apikey": sb_key, "Content-Type": "application/json"},
            timeout=12.0,
        )
        at = str(res.get("access_token") or "")
        rt = str(res.get("refresh_token") or "")
        if not at or not rt:
            raise AccountAPIError("เข้าสู่ระบบไม่สำเร็จ (ไม่ได้รับ Token)")
        user_obj = res.get("user") if isinstance(res.get("user"), dict) else {}
        return self._apply_tokens(at, rt, str(user_obj.get("email") or clean_email))

    def register_account(self, username: str, email: str, password: str) -> Dict[str, Any]:
        clean_user = (username or "").strip()
        clean_email = (email or "").strip().lower()
        if len(clean_user) < 2:
            raise AccountAPIError("ชื่อผู้ใช้ต้องมีอย่างน้อย 2 ตัวอักษร")
        if not clean_email or "@" not in clean_email:
            raise AccountAPIError("รูปแบบอีเมลไม่ถูกต้อง")
        if len(password or "") < 6:
            raise AccountAPIError("รหัสผ่านต้องมีอย่างน้อย 6 ตัวอักษร")

        self._http_json(
            f"{self.api_base_url}/api/auth/register",
            method="POST",
            body={"username": clean_user, "email": clean_email, "password": password},
            timeout=14.0,
        )
        return self.login_with_email(clean_email, password)

    def send_forgot_password(self, email: str) -> str:
        clean_email = (email or "").strip().lower()
        if not clean_email or "@" not in clean_email:
            raise AccountAPIError("กรุณากรอกอีเมลให้ถูกต้อง")
        res = self._http_json(
            f"{self.api_base_url}/api/auth/forgot-password",
            method="POST",
            body={"email": clean_email},
            timeout=14.0,
        )
        return str(res.get("message") or f"ส่งลิงก์ตั้งรหัสผ่านใหม่ไปที่ {clean_email} แล้ว")

    def login_with_google(self, cancel_event: Optional[threading.Event] = None, timeout_sec: float = 300.0) -> Dict[str, Any]:
        """
        Launch website Google OAuth via default browser and receive session securely
        via POST to an ephemeral 127.0.0.1 loopback server protected by a CSPRNG state nonce.
        """
        _, _, site_url = self._ensure_public_config()
        expected_state = secrets.token_urlsafe(24)
        allowed_origin = urllib.parse.urlparse(site_url)
        allowed_origin_str = f"{allowed_origin.scheme}://{allowed_origin.netloc}".lower()

        result_holder: Dict[str, Any] = {}
        done_evt = threading.Event()
        parent_ref = self

        class _CallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_cors(self) -> None:
                req_origin = (self.headers.get("Origin") or "").strip().rstrip("/")
                allow_org = req_origin if req_origin.lower() == allowed_origin_str else allowed_origin_str
                self.send_header("Access-Control-Allow-Origin", allow_org)
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Cache-Control", "no-store")

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self._send_cors()
                self.end_headers()

            def do_POST(self) -> None:
                if self.path != "/desktop-callback":
                    self.send_response(404)
                    self._send_cors()
                    self.end_headers()
                    return
                try:
                    length = min(65536, max(0, int(self.headers.get("Content-Length") or 0)))
                    raw = self.rfile.read(length)
                    payload = json.loads(raw.decode("utf-8", errors="ignore"))
                except Exception:
                    self.send_response(400)
                    self._send_cors()
                    self.end_headers()
                    return

                state = str(payload.get("state") or "")
                at = str(payload.get("access_token") or "")
                rt = str(payload.get("refresh_token") or "")
                mail = str(payload.get("email") or "")
                if not secrets.compare_digest(state, expected_state) or not at or not rt:
                    self.send_response(403)
                    self._send_cors()
                    self.end_headers()
                    self.wfile.write(b"Invalid state or missing tokens")
                    return

                result_holder["access_token"] = at
                result_holder["refresh_token"] = rt
                result_holder["email"] = mail
                self.send_response(200)
                self._send_cors()
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
                done_evt.set()

        server = ThreadingHTTPServer(("127.0.0.1", 0), _CallbackHandler)
        port = int(server.server_address[1])
        srv_thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.25}, daemon=True)
        srv_thread.start()

        try:
            auth_url = (
                f"{site_url}/login?"
                + urllib.parse.urlencode({"desktop_port": str(port), "desktop_state": expected_state})
            )
            webbrowser.open(auth_url)

            deadline = time.monotonic() + timeout_sec
            while not done_evt.wait(0.25):
                if cancel_event is not None and cancel_event.is_set():
                    raise AccountAPIError("ยกเลิกการเข้าสู่ระบบด้วย Gmail")
                if time.monotonic() >= deadline:
                    raise AccountAPIError("หมดเวลารอการเข้าสู่ระบบด้วย Gmail (120 วินาที)")
        finally:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass

        return parent_ref._apply_tokens(
            result_holder["access_token"],
            result_holder["refresh_token"],
            result_holder.get("email", ""),
        )

    def ensure_valid_jwt(self, force_refresh: bool = False) -> str:
        with self._lock:
            if not self._access_token and not self._refresh_token:
                raise AccountAPIError("กรุณาเข้าสู่ระบบบัญชีสมาชิกก่อนใช้งาน")

            if self._access_token and not force_refresh:
                claims = self._decode_jwt_payload(self._access_token)
                exp = float(claims.get("exp") or 0)
                if exp > time.time() + 90:
                    return self._access_token

            if not self._refresh_token:
                self._clear_session_unlocked()
                raise AccountAPIError("เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่")

            sb_url, sb_key, _ = self._ensure_public_config()
            try:
                res = self._http_json(
                    f"{sb_url}/auth/v1/token?grant_type=refresh_token",
                    method="POST",
                    body={"refresh_token": self._refresh_token},
                    headers={"apikey": sb_key, "Content-Type": "application/json"},
                    timeout=12.0,
                )
            except _AccountHTTPStatusError as exc:
                if exc.status_code in (400, 401, 403):
                    self._clear_session_unlocked()
                    raise AccountAPIError("เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่") from exc
                raise
            except AccountAPIError:
                # Transient network/timeout error: preserve saved refresh token so user isn't forcibly logged out
                raise

            at = str(res.get("access_token") or "")
            rt = str(res.get("refresh_token") or self._refresh_token)
            if not at:
                self._clear_session_unlocked()
                raise AccountAPIError("รีเฟรชเซสชันไม่สำเร็จ กรุณาเข้าสู่ระบบใหม่")
            user_obj = res.get("user") if isinstance(res.get("user"), dict) else {}
            self._apply_tokens(at, rt, str(user_obj.get("email") or self._email))
            return self._access_token

    def _auth_request(
        self,
        path: str,
        method: str = "GET",
        body: Optional[Dict[str, Any]] = None,
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        jwt = self.ensure_valid_jwt()
        try:
            return self._http_json(
                f"{self.api_base_url}{path}",
                method=method,
                body=body,
                headers={"Authorization": f"Bearer {jwt}"},
                timeout=timeout,
            )
        except _AccountHTTPStatusError as exc:
            if exc.status_code == 401 and self._refresh_token:
                jwt = self.ensure_valid_jwt(force_refresh=True)
                try:
                    return self._http_json(
                        f"{self.api_base_url}{path}",
                        method=method,
                        body=body,
                        headers={"Authorization": f"Bearer {jwt}"},
                        timeout=timeout,
                    )
                except _AccountHTTPStatusError as exc2:
                    if exc2.status_code == 401:
                        with self._lock:
                            self._clear_session_unlocked()
                    raise
            raise

    # ── Account, Trial, HWID & PromptPay Payment APIs ────────────────────────

    def get_me(self) -> Dict[str, Any]:
        return self._auth_request("/api/license/me", method="GET", timeout=14.0)

    def claim_trial(self) -> Dict[str, Any]:
        return self._auth_request("/api/license/claim-trial", method="POST", body={}, timeout=14.0)

    def reset_hwid(self, license_id: str) -> Dict[str, Any]:
        return self._auth_request(
            "/api/license/reset-hwid",
            method="POST",
            body={"license_id": license_id},
            timeout=14.0,
        )

    def create_payment(
        self,
        plan_id: str,
        mode: str = "new",
        license_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"plan_id": plan_id, "mode": mode}
        if mode == "renew" and license_id:
            payload["license_id"] = license_id
        return self._auth_request("/api/payment/create", method="POST", body=payload, timeout=14.0)

    def verify_slip(self, payment_id: str, image_path: str) -> Dict[str, Any]:
        p = Path(image_path)
        if not p.is_file():
            raise AccountAPIError("ไม่พบไฟล์รูปสลิปที่เลือก")
        raw_bytes = p.read_bytes()
        if len(raw_bytes) > 8 * 1024 * 1024:
            raise AccountAPIError("ขนาดรูปสลิปต้องไม่เกิน 8 MB")

        jwt = self.ensure_valid_jwt()
        boundary = f"----RBXAutoRejoiner{uuid.uuid4().hex}"
        mime, _ = mimetypes.guess_type(str(p))
        mime = mime or "image/jpeg"
        safe_name = p.name.replace('"', "")

        body_parts = [
            f"--{boundary}\r\n".encode("utf-8"),
            b'Content-Disposition: form-data; name="payment_id"\r\n\r\n',
            payment_id.encode("utf-8"),
            b"\r\n",
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="file"; filename="{safe_name}"\r\n'.encode("utf-8"),
            f"Content-Type: {mime}\r\n\r\n".encode("utf-8"),
            raw_bytes,
            b"\r\n",
            f"--{boundary}--\r\n".encode("utf-8"),
        ]
        body_bytes = b"".join(body_parts)

        req = urllib.request.Request(
            f"{self.api_base_url}/api/payment/verify-slip",
            data=body_bytes,
            headers={
                "Authorization": f"Bearer {jwt}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": f"RobloxAutoRejoiner/{APP_VERSION}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25.0) as resp:
                txt = resp.read().decode("utf-8", errors="ignore")
                return json.loads(txt) if txt.strip() else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="ignore")
            try:
                err_obj = json.loads(raw)
                msg = err_obj.get("error") or f"HTTP {exc.code}"
            except Exception:
                msg = raw.strip()[:220] or f"HTTP {exc.code}"
            raise AccountAPIError(msg) from exc
        except Exception as exc:
            raise AccountAPIError(f"ส่งสลิปตรวจสอบไม่สำเร็จ: {exc}") from exc

    # ── Encrypted E2EE Cloud Sync ────────────────────────────────────────────

    def list_cloud_backups(self, slot_name: str = "default") -> List[Dict[str, Any]]:
        q = urllib.parse.urlencode({"slot": slot_name})
        res = self._auth_request(f"/api/cloud-sync/list?{q}", method="GET", timeout=14.0)
        items = res.get("backups")
        return items if isinstance(items, list) else []

    def delete_cloud_backup(self, backup_id: str) -> Dict[str, Any]:
        return self._auth_request(
            "/api/cloud-sync/delete",
            method="POST",
            body={"id": backup_id},
            timeout=14.0,
        )

    @staticmethod
    def build_cloud_bundle(cfg: AppConfig, include_account_data: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Package Auto Rejoiner config + RAM config files cleanly (excluding machine-bound HWID/License/local paths).
        Returns (bundle_dict, non_sensitive_summary_dict).
        """
        raw_cfg = asdict(cfg)
        portable_cfg = {k: v for k, v in raw_cfg.items() if k not in SENSITIVE_LOCAL_CONFIG_KEYS}

        ram_files: Dict[str, str] = {}
        exe = resolve_ram_exe(cfg.ram_folder)
        ram_dir = exe.parent if exe else (Path(cfg.ram_folder) if cfg.ram_folder else None)
        if ram_dir and ram_dir.is_dir():
            for fname in ("RAMSettings.ini", "RAMTheme.ini", "RecentGames.json"):
                fp = ram_dir / fname
                if fp.is_file() and fp.stat().st_size <= 256_000:
                    ram_files[fname] = base64.b64encode(fp.read_bytes()).decode("ascii")
            if include_account_data:
                for fname in ("AccountData.json", "AccountControlData.json"):
                    fp = ram_dir / fname
                    if fp.is_file() and fp.stat().st_size <= 400_000:
                        ram_files[fname] = base64.b64encode(fp.read_bytes()).decode("ascii")

        bundle = {
            "schema": 2,
            "app_version": APP_VERSION,
            "autojoin_config": portable_cfg,
            "ram_files": ram_files,
        }
        summary = {
            "account_count": len(cfg.selected_usernames or []),
            "saved_games_count": len(cfg.saved_games or []),
            "has_ram_settings": "RAMSettings.ini" in ram_files,
            "has_account_data": "AccountData.json" in ram_files,
        }
        return bundle, summary

    def push_encrypted_backup(
        self,
        cfg: AppConfig,
        passphrase: str,
        include_account_data: bool = False,
        slot_name: str = "default",
    ) -> Dict[str, Any]:
        jwt = self.ensure_valid_jwt()
        uid = self._user_id or str(self._decode_jwt_payload(jwt).get("sub") or "")
        if not uid:
            me = self.get_me()
            uid = str((me.get("profile") or {}).get("id") or "")
            self._user_id = uid
            self._persist_session()
        if not uid:
            raise AccountAPIError("ไม่สามารถระบุตัวตนบัญชีผู้ใช้ (User ID) ได้")

        bundle, summary = self.build_cloud_bundle(cfg, include_account_data=include_account_data)
        try:
            envelope = encrypt_cloud_bundle(bundle, passphrase=passphrase, user_id=uid, slot_name=slot_name)
        except CloudCryptoError as exc:
            raise AccountAPIError(str(exc)) from exc

        envelope["device_label"] = platform.node()[:48] or "Windows PC"
        envelope["includes_account_data"] = bool(summary.get("has_account_data"))
        envelope["item_summary"] = summary

        return self._auth_request("/api/cloud-sync/push", method="POST", body=envelope, timeout=20.0)

    def pull_and_decrypt_backup(
        self,
        backup_id: str,
        passphrase: str,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        jwt = self.ensure_valid_jwt()
        uid = self._user_id or str(self._decode_jwt_payload(jwt).get("sub") or "")
        if not uid:
            me = self.get_me()
            uid = str((me.get("profile") or {}).get("id") or "")
            self._user_id = uid
        q = urllib.parse.urlencode({"id": backup_id, "include_payload": "1"})
        res = self._auth_request(f"/api/cloud-sync/list?{q}", method="GET", timeout=18.0)
        envelope = res.get("backup")
        if not isinstance(envelope, dict):
            raise AccountAPIError("ไม่พบข้อมูล Cloud Backup ที่ต้องการกู้คืน")
        try:
            bundle = decrypt_cloud_bundle(envelope, passphrase=passphrase, user_id=uid)
        except CloudCryptoError as exc:
            raise AccountAPIError(str(exc)) from exc
        return envelope, bundle

    @staticmethod
    def apply_restored_bundle(
        bundle: Dict[str, Any],
        current_cfg: AppConfig,
        restore_ram_settings: bool = True,
        restore_account_data: bool = False,
    ) -> Tuple[AppConfig, List[str]]:
        """
        Safely merge decrypted Cloud Backup into AppConfig and allowlisted RAM files.
        Creates .pre_cloud_backup copies before overwriting any RAM file.
        """
        notes: List[str] = []
        raw_portable = bundle.get("autojoin_config")
        merged_dict = asdict(current_cfg)
        if isinstance(raw_portable, dict):
            for k, v in raw_portable.items():
                if k in SENSITIVE_LOCAL_CONFIG_KEYS:
                    continue
                if k in merged_dict:
                    merged_dict[k] = v

        # Resolve RAM folder cleanly for THIS machine
        if not merged_dict.get("ram_folder") or not Path(str(merged_dict["ram_folder"])).is_dir():
            detected = auto_detect_ram_folder()
            if detected:
                merged_dict["ram_folder"] = detected

        restored_cfg = AppConfig(**merged_dict)
        notes.append("กู้คืนตั้งค่า Auto Rejoiner (เกม / Private Server / โหมดทำงาน / Watchdog / Telegram) สำเร็จ")

        ram_files = bundle.get("ram_files")
        if isinstance(ram_files, dict) and (restore_ram_settings or restore_account_data):
            exe = resolve_ram_exe(restored_cfg.ram_folder)
            target_dir = (
                exe.parent
                if exe
                else (
                    Path(restored_cfg.ram_folder)
                    if restored_cfg.ram_folder
                    else get_default_managed_ram_dir()
                )
            )
            target_dir.mkdir(parents=True, exist_ok=True)
            if not restored_cfg.ram_folder:
                restored_cfg.ram_folder = str(target_dir)

            files_to_write: List[str] = []
            if restore_ram_settings:
                files_to_write.extend(["RAMSettings.ini", "RAMTheme.ini", "RecentGames.json"])
            if restore_account_data:
                files_to_write.extend(["AccountData.json", "AccountControlData.json"])

            has_valid_ram_payload = any(
                fname in ALLOWED_RAM_SYNC_FILES
                and isinstance(ram_files.get(fname), str)
                and ram_files.get(fname, "").strip()
                for fname in files_to_write
            )
            ram_closed_for_restore = False
            ram_still_open_with_games = False
            if has_valid_ram_payload:
                try:
                    from roblox_monitor import RobloxProcessMonitor

                    mon = RobloxProcessMonitor()
                    if mon.is_ram_running():
                        if mon.count_game_clients() == 0:
                            mon.close_ram_processes()
                            time.sleep(0.6)
                            ram_closed_for_restore = True
                        else:
                            ram_still_open_with_games = True
                except Exception:
                    pass

            restored_names: List[str] = []
            has_dpapi_acct = False
            for fname in files_to_write:
                if fname not in ALLOWED_RAM_SYNC_FILES:
                    continue
                b64_val = ram_files.get(fname)
                if not isinstance(b64_val, str) or not b64_val.strip():
                    continue
                try:
                    raw_bytes = base64.b64decode(b64_val.strip(), validate=True)
                except Exception:
                    continue
                if fname == "AccountData.json" and raw_bytes[:4] == b"\x01\x00\x00\x00":
                    has_dpapi_acct = True
                dest = target_dir / fname
                if dest.is_file():
                    shutil.copy2(dest, target_dir / f"{fname}.pre_cloud_backup")
                dest.write_bytes(raw_bytes)
                restored_names.append(fname)

            if restored_names:
                notes.append(f"กู้คืนไฟล์ RAM ({', '.join(restored_names)}) ลงใน {target_dir} สำเร็จ")
                if ram_closed_for_restore:
                    notes.append("ปิด RAM เดิมก่อนเขียนไฟล์ให้แล้ว (ระบบจะเปิด RAM ใหม่พร้อมค่าที่กู้คืนให้อัตโนมัติ)")
                elif ram_still_open_with_games:
                    notes.append("มีหน้าต่างเกม Roblox เปิดอยู่ — แนะนำให้รีสตาร์ท RAM 1 ครั้งหลังปิดเกมเพื่อโหลดไฟล์ที่กู้คืน")
            if has_dpapi_acct:
                notes.append(
                    "หมายเหตุ AccountData.json: ไฟล์จาก RAM เข้ารหัสด้วย Windows DPAPI ของเครื่องเดิม "
                    "— หากย้ายข้ามเครื่อง/Windows User ใหม่และ RAM ไม่โหลดรายชื่อ กรุณาตั้งรหัสผ่านใน RAM หรือ Add Account ใหม่บนเครื่องนี้ (กู้คืน UserID + รายการไอดีใน Auto Rejoiner ให้ครบแล้ว)"
                )

        return restored_cfg, notes

    # ── Direct-to-Supabase Live Farm Monitor Telemetry (0 Cloudflare Worker Requests) ──

    @staticmethod
    def _is_missing_farm_table_error(msg: str) -> bool:
        low = (msg or "").lower()
        return (
            "pgrst205" in low
            or "42p01" in low
            or "could not find the table" in low
            or ("relation" in low and "farm_nodes" in low and "does not exist" in low)
        )

    def push_farm_heartbeat(self, telemetry: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Upsert per-PC farm status directly to Supabase PostgREST using the user's JWT + RLS.
        Bypasses Cloudflare Workers completely (0 Worker requests/day consumed).
        """
        if not self.is_logged_in:
            return False, "not_logged_in"

        try:
            jwt = self.ensure_valid_jwt()
        except AccountAPIError as exc:
            if not self.is_logged_in:
                return False, "session_expired"
            return False, str(exc)

        uid = self._user_id or str(self._decode_jwt_payload(jwt).get("sub") or "")
        if not uid:
            return False, "missing_user_id"

        sb_url, sb_key, _ = self._ensure_public_config()
        row = dict(telemetry)
        row["user_id"] = uid
        row["last_heartbeat_at"] = datetime.now(timezone.utc).isoformat()

        url = f"{sb_url}/rest/v1/farm_nodes?on_conflict=user_id,device_id"
        headers = {
            "apikey": sb_key,
            "Authorization": f"Bearer {jwt}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }
        try:
            self._http_json(url, method="POST", body=row, headers=headers, timeout=8.0)
            return True, "ok"
        except _AccountHTTPStatusError as exc:
            if exc.status_code == 401 and self._refresh_token:
                try:
                    jwt = self.ensure_valid_jwt(force_refresh=True)
                except AccountAPIError as ref_exc:
                    if not self.is_logged_in:
                        return False, "session_expired"
                    return False, str(ref_exc)
                headers["Authorization"] = f"Bearer {jwt}"
                try:
                    self._http_json(url, method="POST", body=row, headers=headers, timeout=8.0)
                    return True, "ok"
                except _AccountHTTPStatusError as exc2:
                    if exc2.status_code == 401:
                        with self._lock:
                            self._clear_session_unlocked()
                        return False, "session_expired"
                    msg2 = str(exc2)
                    if self._is_missing_farm_table_error(msg2):
                        return False, "migration_required"
                    return False, msg2
                except AccountAPIError as exc2:
                    msg2 = str(exc2)
                    if self._is_missing_farm_table_error(msg2):
                        return False, "migration_required"
                    return False, msg2
            if exc.status_code == 401:
                with self._lock:
                    self._clear_session_unlocked()
                return False, "session_expired"
            msg = str(exc)
            if self._is_missing_farm_table_error(msg):
                return False, "migration_required"
            return False, msg
        except Exception as exc:
            return False, str(exc)

    @property
    def site_url(self) -> str:
        """Public SaaS web origin used for Remote Verify links."""
        return (self._site_url or self.api_base_url or DEFAULT_LICENSE_API_URL).strip().rstrip("/")

    @staticmethod
    def _is_missing_verify_table_error(msg: str) -> bool:
        low = (msg or "").lower()
        return (
            "pgrst205" in low
            or "42p01" in low
            or "could not find the table" in low
            or ("relation" in low and ("verify_sessions" in low or "verify_commands" in low) and "does not exist" in low)
        )

    def _sb_authed_json(
        self,
        path_and_query: str,
        method: str = "GET",
        body: Optional[Any] = None,
        prefer: str = "",
        timeout: float = 8.0,
    ) -> Tuple[bool, Any, str]:
        """Execute a direct Supabase PostgREST call using JWT + RLS (0 Cloudflare Worker quota)."""
        if not self.is_logged_in:
            return False, None, "not_logged_in"
        try:
            jwt = self.ensure_valid_jwt()
        except AccountAPIError as exc:
            return False, None, ("session_expired" if not self.is_logged_in else str(exc))

        sb_url, sb_key, _ = self._ensure_public_config()
        url = f"{sb_url}/rest/v1/{path_and_query.lstrip('/')}"
        headers = {
            "apikey": sb_key,
            "Authorization": f"Bearer {jwt}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer

        for attempt in range(2):
            try:
                data = self._http_json(url, method=method, body=body, headers=headers, timeout=timeout)
                return True, data, "ok"
            except _AccountHTTPStatusError as exc:
                if exc.status_code == 401 and attempt == 0 and self._refresh_token:
                    try:
                        jwt = self.ensure_valid_jwt(force_refresh=True)
                    except AccountAPIError as ref_exc:
                        return False, None, ("session_expired" if not self.is_logged_in else str(ref_exc))
                    headers["Authorization"] = f"Bearer {jwt}"
                    continue
                if exc.status_code == 401:
                    with self._lock:
                        self._clear_session_unlocked()
                    return False, None, "session_expired"
                msg = str(exc)
                if self._is_missing_verify_table_error(msg):
                    return False, None, "migration_required"
                return False, None, msg
            except Exception as exc:
                msg = str(exc)
                if self._is_missing_verify_table_error(msg):
                    return False, None, "migration_required"
                return False, None, msg
        return False, None, "unknown"

    def upsert_verify_session(
        self,
        device_id: str,
        device_label: str,
        username: str,
        pid: Optional[int],
        frame_b64: str,
        frame_w: int,
        frame_h: int,
        ttl_seconds: int = 600,
    ) -> Tuple[Optional[str], str]:
        """Upsert an ephemeral Remote Verify session (1 row per account, overwritten in place)."""
        if not self.is_logged_in:
            return None, "not_logged_in"
        try:
            jwt = self.ensure_valid_jwt()
        except AccountAPIError as exc:
            return None, ("session_expired" if not self.is_logged_in else str(exc))
        uid = self._user_id or str(self._decode_jwt_payload(jwt).get("sub") or "")
        if not uid:
            return None, "missing_user_id"

        now_dt = datetime.now(timezone.utc)
        exp_dt = datetime.fromtimestamp(time.time() + max(60, int(ttl_seconds)), tz=timezone.utc)
        row = {
            "user_id": uid,
            "device_id": device_id[:64],
            "device_label": device_label[:48],
            "username": username[:64],
            "pid": int(pid) if pid else None,
            "status": "pending",
            "frame_b64": frame_b64 or "",
            "frame_w": int(frame_w or 0),
            "frame_h": int(frame_h or 0),
            "frame_seq": 1,
            "frame_updated_at": now_dt.isoformat(),
            "expires_at": exp_dt.isoformat(),
            "updated_at": now_dt.isoformat(),
        }
        ok, data, reason = self._sb_authed_json(
            "verify_sessions?on_conflict=user_id,device_id,username",
            method="POST",
            body=row,
            prefer="resolution=merge-duplicates,return=representation",
            timeout=10.0,
        )
        if not ok:
            return None, reason
        if isinstance(data, list) and data and isinstance(data[0], dict):
            sid = str(data[0].get("id") or "").strip()
            if sid:
                return sid, "ok"
        if isinstance(data, dict) and data.get("id"):
            return str(data["id"]), "ok"
        return None, "missing_session_id"

    def update_verify_frame(
        self,
        session_id: str,
        frame_b64: str,
        frame_w: int,
        frame_h: int,
        frame_seq: int,
        ttl_seconds: int = 600,
    ) -> Tuple[bool, str]:
        """Overwrite the single ephemeral frame on an active verify session."""
        if not session_id:
            return False, "missing_session_id"
        now_dt = datetime.now(timezone.utc)
        exp_dt = datetime.fromtimestamp(time.time() + max(60, int(ttl_seconds)), tz=timezone.utc)
        sid_q = urllib.parse.quote(session_id, safe="")
        patch = {
            "frame_b64": frame_b64 or "",
            "frame_w": int(frame_w or 0),
            "frame_h": int(frame_h or 0),
            "frame_seq": int(frame_seq or 1),
            "frame_updated_at": now_dt.isoformat(),
            "expires_at": exp_dt.isoformat(),
            "updated_at": now_dt.isoformat(),
        }
        ok, _data, reason = self._sb_authed_json(
            f"verify_sessions?id=eq.{sid_q}",
            method="PATCH",
            body=patch,
            prefer="return=minimal",
            timeout=10.0,
        )
        return ok, reason

    def get_verify_session_status(self, session_id: str) -> Tuple[bool, str, str]:
        """Fetch current status of a verify session. Returns (ok, status, reason)."""
        if not session_id:
            return False, "", "missing_session_id"
        sid_q = urllib.parse.quote(session_id, safe="")
        ok, data, reason = self._sb_authed_json(
            f"verify_sessions?id=eq.{sid_q}&select=status,expires_at",
            method="GET",
            timeout=6.0,
        )
        if not ok:
            return False, "", reason
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return True, str(data[0].get("status") or ""), "ok"
        return True, "closed", "ok"

    def close_verify_session(self, session_id: str, status: str = "resolved") -> Tuple[bool, str]:
        """Close a verify session and immediately wipe the ephemeral screenshot."""
        if not session_id:
            return False, "missing_session_id"
        eff_st = status if status in ("resolved", "expired", "closed") else "closed"
        sid_q = urllib.parse.quote(session_id, safe="")
        now_iso = datetime.now(timezone.utc).isoformat()
        ok, _data, reason = self._sb_authed_json(
            f"verify_sessions?id=eq.{sid_q}",
            method="PATCH",
            body={
                "status": eff_st,
                "frame_b64": "",
                "updated_at": now_iso,
            },
            prefer="return=minimal",
            timeout=8.0,
        )
        return ok, reason

    def poll_verify_commands(self, session_id: str) -> Tuple[bool, List[Dict[str, Any]], str]:
        """Fetch unexpired queued user pointer commands for a verify session."""
        if not session_id:
            return False, [], "missing_session_id"
        sid_q = urllib.parse.quote(session_id, safe="")
        now_iso = urllib.parse.quote(datetime.now(timezone.utc).isoformat(), safe="")
        ok, data, reason = self._sb_authed_json(
            f"verify_commands?session_id=eq.{sid_q}&status=eq.queued&expires_at=gt.{now_iso}"
            "&select=id,action,x1,y1,x2,y2,duration_ms&order=created_at.asc&limit=10",
            method="GET",
            timeout=6.0,
        )
        if not ok:
            return False, [], reason
        return True, (data if isinstance(data, list) else []), "ok"

    def ack_verify_command(self, cmd_id: str, status: str = "done") -> Tuple[bool, str]:
        """Mark a queued verify command done or error so it never replays."""
        if not cmd_id:
            return False, "missing_cmd_id"
        cid_q = urllib.parse.quote(cmd_id, safe="")
        eff = "done" if status == "done" else "error"
        ok, _data, reason = self._sb_authed_json(
            f"verify_commands?id=eq.{cid_q}",
            method="PATCH",
            body={"status": eff},
            prefer="return=minimal",
            timeout=6.0,
        )
        return ok, reason

    def refresh_vip_status(self) -> Tuple[bool, str]:
        """Fetch account-level VIP / Admin status from /api/license/me."""
        if not self.is_logged_in:
            self._is_vip = False
            self._is_admin = False
            self._vip_expires_at = ""
            return False, "not_logged_in"
        try:
            me = self.get_me()
            prof = me.get("profile") if isinstance(me, dict) else {}
            disp = str((prof or {}).get("display_name") or "").strip()
            if disp and disp != self._display_name:
                with self._lock:
                    self._display_name = disp
                    self._persist_session()
            role = str((prof or {}).get("role") or "user").lower()
            is_admin = bool(me.get("is_admin")) or role == "admin"
            vip_exp = str(me.get("vip_expires_at") or "")
            is_vip = is_admin or bool(me.get("is_vip"))
            self._is_admin = is_admin
            self._is_vip = is_vip
            self._vip_expires_at = vip_exp
            return is_vip, ("admin" if is_admin else ("vip" if is_vip else "standard"))
        except Exception as exc:
            return self._is_vip, str(exc)[:120]

    def push_gem_history(
        self,
        device_id: str,
        device_label: str,
        total_gems: int,
        account_count: int,
        verify_total: int = 0,
    ) -> Tuple[bool, str]:
        """Insert a compact Gem OCR summary row directly via RLS (VIP/Admin Phase 2 charts)."""
        if not self.is_logged_in:
            return False, "not_logged_in"
        if not self.is_vip:
            return False, "vip_required"
        try:
            jwt = self.ensure_valid_jwt()
        except AccountAPIError as exc:
            return False, ("session_expired" if not self.is_logged_in else str(exc))
        uid = self._user_id or str(self._decode_jwt_payload(jwt).get("sub") or "")
        if not uid:
            return False, "missing_user_id"
        row = {
            "user_id": uid,
            "device_id": device_id[:64],
            "device_label": device_label[:48],
            "total_gems": int(max(0, total_gems)),
            "account_count": int(max(0, account_count)),
            "verify_total": int(max(0, verify_total)),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        ok, _data, reason = self._sb_authed_json(
            "gem_history",
            method="POST",
            body=row,
            prefer="return=minimal",
            timeout=8.0,
        )
        return ok, reason

    def send_discord_notify(
        self,
        category: str,
        title: str,
        detail: str = "",
        username: str = "",
        session_id: str = "",
    ) -> Tuple[bool, str]:
        """Forward Verify / Gem / Error alerts to user's linked Discord DM or Private Thread via Workers API."""
        if not self.is_logged_in:
            return False, "not_logged_in"
        try:
            res = self._auth_request(
                "/api/discord/notify",
                method="POST",
                body={
                    "category": category,
                    "title": title[:180],
                    "detail": detail[:900],
                    "username": username[:64],
                    "session_id": session_id[:64],
                },
                timeout=8.0,
            )
            return bool(res.get("ok")), str(res.get("detail") or res.get("reason") or "ok")
        except Exception as exc:
            return False, str(exc)[:120]

    def poll_device_commands(self, device_id: str) -> List[Dict[str, Any]]:
        """Poll queued Discord/Web remote commands (start_farm, stop_farm, scan_gems) for this PC."""
        if not self.is_logged_in or not device_id:
            return []
        now_q = urllib.parse.quote(datetime.now(timezone.utc).isoformat(), safe="")
        dev_q = urllib.parse.quote(device_id[:64], safe="")
        ok, data, _ = self._sb_authed_json(
            f"device_commands?device_id=eq.{dev_q}&status=eq.queued&expires_at=gt.{now_q}&select=id,command,payload&order=created_at.asc&limit=5",
            method="GET",
            timeout=6.0,
        )
        return data if (ok and isinstance(data, list)) else []

    def ack_device_command(self, cmd_id: str, status: str = "done") -> None:
        if not cmd_id or not self.is_logged_in:
            return
        cid_q = urllib.parse.quote(cmd_id, safe="")
        self._sb_authed_json(
            f"device_commands?id=eq.{cid_q}",
            method="PATCH",
            body={
                "status": "done" if status == "done" else "error",
                "acked_at": datetime.now(timezone.utc).isoformat(),
            },
            prefer="return=minimal",
            timeout=5.0,
        )

    def get_discord_link_status(self) -> Dict[str, Any]:
        return self._auth_request("/api/discord/link-code", method="GET", timeout=10.0)

    def create_discord_link_code(self) -> Dict[str, Any]:
        return self._auth_request("/api/discord/link-code", method="POST", body={}, timeout=10.0)
