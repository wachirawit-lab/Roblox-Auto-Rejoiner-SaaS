"""Build standalone RobloxAutoRejoiner.exe (PyInstaller) and Setup installer (Inno Setup 6)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
ASSETS = ROOT / "assets"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
OUTPUT_DIR = ROOT / "output"
ISS_FILE = ROOT / "installer" / "setup.iss"


def find_iscc() -> Path | None:
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path.home() / r"AppData\Local\Programs\Inno Setup 6\ISCC.exe",
    ]
    for p in candidates:
        if p.is_file():
            return p
    found = shutil.which("iscc")
    return Path(found) if found else None


def generate_build_config() -> None:
    """Inject optional LICENSE_API_URL and LICENSE_HMAC_SECRET from env into build_config.py."""
    import os

    api_url = (
        os.environ.get("LICENSE_API_URL", "").strip()
        or "https://roblox-auto-rejoiner-saas.wachirawit-kru.workers.dev"
    ).rstrip("/")
    hmac_secret = os.environ.get("LICENSE_HMAC_SECRET", "").strip()
    out = SRC / "build_config.py"
    out.write_text(
        f'"""Auto-generated at build time."""\n'
        f"DEFAULT_LICENSE_API_URL = {api_url!r}\n"
        f"EMBEDDED_HMAC_SECRET = {hmac_secret!r}\n",
        encoding="utf-8",
    )


def main() -> int:
    print("== 1. Cleaning old build/dist artifacts ==")
    generate_build_config()
    for folder in (BUILD_DIR, DIST_DIR):
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("== 2. Building standalone .exe via PyInstaller ==")
    pyi_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "RobloxAutoRejoiner",
        "--icon",
        str(ASSETS / "roblox.ico"),
        "--paths",
        str(SRC),
        "--add-data",
        f"{ASSETS / 'roblox.ico'};assets",
        "--add-data",
        f"{ASSETS / 'fonts'};assets/fonts",
        str(SRC / "app.py"),
    ]
    subprocess.check_call(pyi_cmd, cwd=str(ROOT))

    exe_path = DIST_DIR / "RobloxAutoRejoiner" / "RobloxAutoRejoiner.exe"
    if not exe_path.is_file():
        print(f"[ERROR] Expected executable not found: {exe_path}")
        return 1
    print(f"[OK] Built executable: {exe_path}")

    print("== 3. Smoke testing built .exe (--check) ==")
    subprocess.check_call([str(exe_path), "--check"], cwd=str(exe_path.parent))
    print("[OK] Executable smoke test passed!")

    print("== 4. Building Windows Setup Installer via Inno Setup 6 ==")
    iscc = find_iscc()
    if not iscc:
        print("[WARN] Inno Setup 6 (ISCC.exe) not found — skipped Setup.exe build.")
        return 0

    subprocess.check_call([str(iscc), str(ISS_FILE)], cwd=str(ROOT))
    def _ver_key(p: Path) -> tuple[int, ...]:
        m = re.search(r"([0-9]+(?:\.[0-9]+)*)", p.name)
        return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)

    installers = sorted(OUTPUT_DIR.glob("RobloxAutoRejoiner_Setup_*.exe"), key=_ver_key)
    if installers:
        latest = installers[-1]
        print(f"[OK] Built Windows Installer: {latest} ({latest.stat().st_size / (1024*1024):.2f} MB)")
        web_dl_dir = ROOT / "web" / "public" / "downloads"
        web_dl_dir.mkdir(parents=True, exist_ok=True)
        for old_file in web_dl_dir.glob("RobloxAutoRejoiner_Setup_*.exe"):
            if old_file.name != latest.name:
                old_file.unlink(missing_ok=True)
        dest = web_dl_dir / latest.name
        shutil.copy2(latest, dest)
        print(f"[OK] Synced installer to web CDN folder: {dest}")

        # Generate latest-release.json so Cloudflare Workers auto-syncs Supabase app_releases on deploy
        ver_match = re.search(r"Setup_v([0-9]+\.[0-9]+\.[0-9]+)", latest.name)
        ver = ver_match.group(1) if ver_match else ""
        if not ver:
            cfg_text = (SRC / "config.py").read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', cfg_text)
            ver = m.group(1) if m else "1.0.0"

        sha256 = hashlib.sha256(latest.read_bytes()).hexdigest().lower()
        manifest_path = web_dl_dir / "latest-release.json"
        changelog = f"อัปเดต Roblox Auto Rejoiner v{ver}"
        is_mandatory = False
        if manifest_path.is_file():
            try:
                prev = json.loads(manifest_path.read_text(encoding="utf-8"))
                if prev.get("version") == ver and prev.get("changelog"):
                    changelog = prev["changelog"]
                    is_mandatory = bool(prev.get("is_mandatory", False))
            except Exception:
                pass

        manifest_data = {
            "version": ver,
            "download_url": f"/downloads/{latest.name}",
            "sha256": sha256,
            "changelog": changelog,
            "is_mandatory": is_mandatory,
            "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Wrote release manifest: {manifest_path} (v{ver} | sha256={sha256})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
