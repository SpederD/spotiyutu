import os
import platform
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from spotiyutu import config

QUICKJS_URLS = {
    (
        "win32",
        "x86_64",
    ): "https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/qjs-windows-x86_64.exe",
    (
        "darwin",
        "arm64",
    ): "https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/qjs-darwin-arm64",
    (
        "darwin",
        "x86_64",
    ): "https://github.com/quickjs-ng/quickjs/releases/download/v0.19.0/qjs-darwin-x86_64",
}

MACOS_STATIC_FFMPEG_URLS = {
    "arm64": (
        "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffmpeg-darwin-arm64",
        "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffprobe-darwin-arm64",
    ),
    "x86_64": (
        "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffmpeg-darwin-x64",
        "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffprobe-darwin-x64",
    ),
}

MACOS_LAUNCHER_SCRIPT = """#!/bin/bash
cd "$(dirname "$0")"
# Első indításkor eltávolítja a böngészős letöltés miatti macOS karantén jelölést
xattr -dr com.apple.quarantine . 2>/dev/null || true
chmod +x ./spotiyutu 2>/dev/null || true
exec ./spotiyutu ui
"""

MACOS_README = """Spotiyutu - Hordozható macOS Kiadás
===================================

Ez a csomag 100%-ban önálló: tartalmazza a Pythont, a yt-dlp / EJS motort,
a statikus FFmpeg / FFprobe binárisokat és a QuickJS futtatót is.
A MacBookra semmit sem kell külön telepíteni!

INDÍTÁS:
1. Csomagold ki a ZIP fájlt egy tetszőleges mappába (pl. Asztal / Letöltések).
2. Indítsd el a "Spotiyutu Indítása.command" fájlt:
   - Első alkalommal: Kattints rá JOBB GOMBBAL -> "Megnyitás" (Open) ->
     majd a felugró ablakban kattints ismét a "Megnyitás" gombra.
   - (Ha a macOS mégis blokkolná: Rendszerbeállítások -> Adatvédelem és biztonság ->
     alul "Megnyitás mindenképp", vagy Terminálban a mappában:
     xattr -dr com.apple.quarantine . && ./spotiyutu ui)
3. A Terminál ablakban megjelenik a helyi Wi-Fi (LAN) cím (pl. http://192.168.1.x:8765),
   a böngészőben pedig automatikusan megnyílik a kezelőfelület az alján a QR-kóddal.

LETÖLTÉSI MAPPA & BEÁLLÍTÁSOK:
- Alapértelmezett letöltési mappa: a csomag melletti "downloads" mappa.
- Admin beállítások alapértelmezett jelszava: admin (a felületen megváltoztatható).
"""


def _norm_arch() -> str:
    m = platform.machine().lower()
    if m in ("arm64", "aarch64"):
        return "arm64"
    return "x86_64"


def _download_binary(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[+] Letöltés: {url} -> {dest}")
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    dest.write_bytes(r.content)
    if sys.platform != "win32":
        dest.chmod(0o755)
    return dest.resolve()


def ensure_quickjs() -> Path:
    """Ensure portable QuickJS binary (qjs / qjs.exe) is available for bundling."""
    qjs_name = "qjs.exe" if sys.platform == "win32" else "qjs"
    bin_qjs = Path("bin") / qjs_name
    if bin_qjs.exists():
        if sys.platform != "win32":
            bin_qjs.chmod(0o755)
        return bin_qjs.resolve()

    arch = _norm_arch()
    url = QUICKJS_URLS.get((sys.platform, arch))
    if not url:
        existing = config.get_quickjs_exe()
        if existing and Path(existing).exists():
            return Path(existing)
        raise RuntimeError(
            f"Nem támogatott platform QuickJS letöltéshez: {sys.platform}/{arch}"
        )
    return _download_binary(url, bin_qjs)


WINDOWS_STATIC_FFMPEG_URLS = (
    "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffmpeg-win32-x64",
    "https://github.com/descriptinc/ffmpeg-ffprobe-static/releases/download/b6.1.2-rc.1/ffprobe-win32-x64",
)


def _is_real_binary(p: Path) -> bool:
    """Return True if path exists and is a real binary (> 1 MB), not a Chocolatey shim."""
    return p.exists() and p.is_file() and p.stat().st_size > 1_000_000


def ensure_ffmpeg_binaries() -> tuple[Path, Path]:
    """Return (ffmpeg_path, ffprobe_path) suitable for standalone bundling."""
    if sys.platform == "darwin":
        # On macOS, ALWAYS bundle static Mach-O binaries (Homebrew ffmpeg relies on local dylibs!)
        arch = _norm_arch()
        ffmpeg_url, ffprobe_url = MACOS_STATIC_FFMPEG_URLS[arch]
        ffmpeg_bin = Path("bin") / "ffmpeg"
        ffprobe_bin = Path("bin") / "ffprobe"
        if not _is_real_binary(ffmpeg_bin):
            _download_binary(ffmpeg_url, ffmpeg_bin)
        else:
            ffmpeg_bin.chmod(0o755)
        if not _is_real_binary(ffprobe_bin):
            _download_binary(ffprobe_url, ffprobe_bin)
        else:
            ffprobe_bin.chmod(0o755)
        return ffmpeg_bin.resolve(), ffprobe_bin.resolve()

    ffmpeg_dir = config.get_ffmpeg_dir()
    if ffmpeg_dir:
        ffmpeg_exe = Path(ffmpeg_dir) / "ffmpeg.exe"
        ffprobe_exe = Path(ffmpeg_dir) / "ffprobe.exe"
        if _is_real_binary(ffmpeg_exe) and _is_real_binary(ffprobe_exe):
            return ffmpeg_exe.resolve(), ffprobe_exe.resolve()

    # Fallback on Windows: download real static ffmpeg.exe + ffprobe.exe into bin/
    ffmpeg_bin = Path("bin") / "ffmpeg.exe"
    ffprobe_bin = Path("bin") / "ffprobe.exe"
    if not _is_real_binary(ffmpeg_bin):
        _download_binary(WINDOWS_STATIC_FFMPEG_URLS[0], ffmpeg_bin)
    if not _is_real_binary(ffprobe_bin):
        _download_binary(WINDOWS_STATIC_FFMPEG_URLS[1], ffprobe_bin)
    return ffmpeg_bin.resolve(), ffprobe_bin.resolve()


def _write_zip_file(
    zf: zipfile.ZipFile, src: Path, arcname: str, executable: bool = False
) -> None:
    if sys.platform != "win32" or executable:
        zi = zipfile.ZipInfo(arcname)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.create_system = 3  # Unix
        zi.external_attr = (0o100755 if executable else 0o100644) << 16
        zf.writestr(zi, src.read_bytes())
    else:
        zf.write(src, arcname=arcname)


def _write_zip_text(
    zf: zipfile.ZipFile, content: str, arcname: str, executable: bool = False
) -> None:
    zi = zipfile.ZipInfo(arcname)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.create_system = 3  # Unix
    zi.external_attr = (0o100755 if executable else 0o100644) << 16
    zf.writestr(zi, content.encode("utf-8"))


def build():
    is_mac = sys.platform == "darwin"
    arch = _norm_arch()
    platform_label = (
        f"macOS ({'Apple Silicon arm64' if arch == 'arm64' else 'Intel x86_64'})"
        if is_mac
        else "Windows (x64)"
    )

    print("=" * 60)
    print(f"Spotiyutu - Önálló Futtatható Build [{platform_label}]")
    print("=" * 60)

    ffmpeg_bin, ffprobe_bin = ensure_ffmpeg_binaries()
    print(f"[+] FFmpeg binárisok: {ffmpeg_bin} | {ffprobe_bin}")

    qjs_bin = ensure_quickjs()
    print(f"[+] QuickJS bináris: {qjs_bin}")

    static_dir = Path("src/spotiyutu/static").resolve()
    if not static_dir.exists():
        raise RuntimeError(f"Hiányzik a statikus könyvtár: {static_dir}")
    print(f"[+] Statikus UI könyvtár: {static_dir}")

    sep = os.pathsep  # ';' on Windows, ':' on macOS/Linux

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "spotiyutu",
        "--add-data",
        f"{static_dir}{sep}spotiyutu/static",
        "--add-binary",
        f"{ffmpeg_bin}{sep}.",
        "--add-binary",
        f"{ffprobe_bin}{sep}.",
        "--add-binary",
        f"{qjs_bin}{sep}.",
        "--paths",
        "src",
        "--hidden-import",
        "spotiyutu",
        "--hidden-import",
        "spotiyutu.ui",
        "--hidden-import",
        "spotiyutu.cli",
        "--hidden-import",
        "spotiyutu.config",
        "--hidden-import",
        "spotiyutu.downloader",
        "--hidden-import",
        "spotiyutu.spotify",
        "--hidden-import",
        "spotiyutu.tags",
        "--hidden-import",
        "spotiyutu.youtube",
        "--hidden-import",
        "spotiyutu.soundcloud",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "spotipy",
        "--hidden-import",
        "yt_dlp",
        "--hidden-import",
        "yt_dlp_ejs",
        "--collect-data",
        "yt_dlp_ejs",
        "--hidden-import",
        "mutagen",
        "--hidden-import",
        "qrcode",
        "--hidden-import",
        "qrcode.image.svg",
        "--copy-metadata",
        "yt-dlp",
        "--copy-metadata",
        "yt-dlp-ejs",
        "--copy-metadata",
        "spotipy",
        "--copy-metadata",
        "qrcode",
        "src/spotiyutu/__main__.py",
    ]

    print("\n[+] PyInstaller futtatása...\n" + " ".join(cmd) + "\n")
    res = subprocess.run(cmd, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"PyInstaller build sikertelen, hibakód: {res.returncode}")

    bin_name = "spotiyutu.exe" if sys.platform == "win32" else "spotiyutu"
    dist_bin = Path("dist") / bin_name
    if not dist_bin.exists():
        raise RuntimeError(f"Nem jött létre a {dist_bin} fájl!")

    if is_mac:
        dist_bin.chmod(0o755)

    size_mb = dist_bin.stat().st_size / (1024 * 1024)
    print(f"\n[OK] SIKERES BUILD! Fajl: {dist_bin.resolve()} ({size_mb:.1f} MB)")

    if is_mac:
        arch_tag = "apple-silicon" if arch == "arm64" else "intel"
        zip_path = Path(f"dist/spotiyutu-macos-{arch_tag}.zip")
        folder_prefix = f"spotiyutu-macos-{arch_tag}"
        print(f"\n[+] Hordozható macOS ZIP készítése: {zip_path.name}...")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            _write_zip_file(zf, dist_bin, f"{folder_prefix}/spotiyutu", executable=True)
            _write_zip_text(
                zf,
                MACOS_LAUNCHER_SCRIPT,
                f"{folder_prefix}/Spotiyutu Indítása.command",
                executable=True,
            )
            _write_zip_text(
                zf,
                MACOS_README,
                f"{folder_prefix}/README_MACOS.txt",
                executable=False,
            )
            readme = Path("README.md")
            if readme.exists():
                _write_zip_file(
                    zf, readme, f"{folder_prefix}/README.md", executable=False
                )
    else:
        zip_path = Path("dist/spotiyutu-windows-portable.zip")
        print(f"\n[+] Hordozhato ZIP keszitese: {zip_path.name}...")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(dist_bin, arcname="spotiyutu.exe")
            readme = Path("README.md")
            if readme.exists():
                zf.write(readme, arcname="README.md")

    zip_size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"[OK] ZIP archivum elkeszult: {zip_path.resolve()} ({zip_size_mb:.1f} MB)")


if __name__ == "__main__":
    build()
