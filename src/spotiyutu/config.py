import os
import shutil
import socket
import sys
from pathlib import Path

from dotenv import load_dotenv


def _exe_name(base: str) -> str:
    return f"{base}.exe" if sys.platform == "win32" else base


def _ensure_executable(path: Path) -> None:
    if sys.platform != "win32" and path.exists():
        try:
            mode = path.stat().st_mode
            if not (mode & 0o111):
                path.chmod(mode | 0o755)
        except OSError:
            pass


def get_app_dir() -> Path:
    """Return directory alongside executable/app bundle (if frozen) or current working directory."""
    if getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"):
        exe_path = Path(sys.executable).resolve()
        # If running from a macOS .app bundle (Foo.app/Contents/MacOS/spotiyutu),
        # place downloads/ and .env next to the .app bundle rather than hidden inside it.
        if (
            sys.platform == "darwin"
            and len(exe_path.parents) >= 4
            and exe_path.parent.name == "MacOS"
            and exe_path.parents[1].name == "Contents"
            and exe_path.parents[2].suffix == ".app"
        ):
            return exe_path.parents[3]
        return exe_path.parent
    return Path.cwd()


# Load .env from app directory if present
ENV_PATH = get_app_dir() / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)
else:
    load_dotenv()


def out_dir() -> Path:
    """Return download directory. Defaults to ./downloads next to script/executable."""
    raw = os.getenv("SPOTIYUTU_OUT", "").strip()
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            p = get_app_dir() / p
    else:
        p = get_app_dir() / "downloads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_local_ip() -> str:
    """Determine the LAN IP address of this machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            ip = "127.0.0.1"
    finally:
        s.close()
    return ip


def admin_password() -> str:
    """Return the admin password, defaulting to 'admin'."""
    return os.getenv("SPOTIYUTU_PASSWORD", "admin")


def verify_admin_password(candidate: str) -> bool:
    """Check if provided password matches admin password."""
    return bool(candidate and candidate == admin_password())


def spotify_creds() -> tuple[str | None, str | None]:
    return os.getenv("SPOTIPY_CLIENT_ID"), os.getenv("SPOTIPY_CLIENT_SECRET")


def spotify_redirect() -> str:
    return os.getenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8888/callback")


def spotify_cache() -> str:
    cache_name = os.getenv("SPOTIPY_CACHE", ".spotify_cache")
    p = Path(cache_name)
    if not p.is_absolute():
        p = get_app_dir() / p
    return str(p)


def _prepend_to_path(bin_dir: str) -> None:
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep) if current else []
    if bin_dir not in parts:
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{current}" if current else bin_dir


def get_ffmpeg_dir() -> str | None:
    ffmpeg_name = _exe_name("ffmpeg")
    ffprobe_name = _exe_name("ffprobe")

    # 1. Check PyInstaller bundled temp folder (_MEIPASS)
    if hasattr(sys, "_MEIPASS"):
        meipass_path = Path(sys._MEIPASS)
        if (meipass_path / ffmpeg_name).exists():
            _ensure_executable(meipass_path / ffmpeg_name)
            _ensure_executable(meipass_path / ffprobe_name)
            _prepend_to_path(str(meipass_path))
            return str(meipass_path)

    # 2. Check executable/app/bin folder (portable / alongside binary)
    app_dir = get_app_dir()
    for cand_dir in (
        app_dir,
        app_dir / "ffmpeg",
        app_dir / "bin",
        Path(__file__).resolve().parents[2] / "bin",
    ):
        if (cand_dir / ffmpeg_name).exists():
            _ensure_executable(cand_dir / ffmpeg_name)
            _ensure_executable(cand_dir / ffprobe_name)
            _prepend_to_path(str(cand_dir))
            return str(cand_dir)

    # 3. Check system PATH
    loc = shutil.which("ffmpeg")
    if loc:
        return str(Path(loc).parent)

    # 4. Platform-specific standard installation paths
    if sys.platform == "darwin":
        for mac_bin in (Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
            if (mac_bin / "ffmpeg").exists():
                _prepend_to_path(str(mac_bin))
                return str(mac_bin)

    # 5. Check imageio-ffmpeg bundled binary
    try:
        import imageio_ffmpeg

        exe_raw = imageio_ffmpeg.get_ffmpeg_exe()
        if exe_raw and Path(exe_raw).exists():
            exe_p = Path(exe_raw)
            bin_dir = exe_p.parent
            named_ffmpeg = bin_dir / ffmpeg_name
            if not named_ffmpeg.exists():
                try:
                    shutil.copy(exe_p, named_ffmpeg)
                except Exception:
                    pass
            _ensure_executable(named_ffmpeg)
            _prepend_to_path(str(bin_dir))
            return str(bin_dir)
    except Exception:
        pass

    # 6. Windows common installation locations (WinGet packages, Program Files)
    if sys.platform == "win32":
        candidates = []
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            candidates.append(
                Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
            )
        candidates.append(Path("C:/Program Files/ffmpeg/bin"))

        for base in candidates:
            if base.exists():
                for exe in base.rglob("ffmpeg.exe"):
                    bin_dir = str(exe.parent)
                    _prepend_to_path(bin_dir)
                    return bin_dir
    return None


def check_ffmpeg() -> bool:
    return get_ffmpeg_dir() is not None


def get_ffmpeg_exe() -> str | None:
    """Return the absolute path to ffmpeg binary."""
    ffmpeg_name = _exe_name("ffmpeg")
    d = get_ffmpeg_dir()
    if d:
        p = Path(d) / ffmpeg_name
        if p.exists():
            _ensure_executable(p)
            return str(p)
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def get_quickjs_exe() -> str | None:
    """Locate bundled or installed QuickJS (qjs / qjs.exe) executable for yt-dlp EJS."""
    qjs_name = _exe_name("qjs")

    # 1. PyInstaller bundled temp folder (_MEIPASS)
    if hasattr(sys, "_MEIPASS"):
        meipass_qjs = Path(sys._MEIPASS) / qjs_name
        if meipass_qjs.exists():
            _ensure_executable(meipass_qjs)
            return str(meipass_qjs)

    # 2. Alongside executable / project bin folder
    app_dir = get_app_dir()
    for cand in (
        app_dir / qjs_name,
        app_dir / "bin" / qjs_name,
        Path(__file__).resolve().parents[2] / "bin" / qjs_name,
    ):
        if cand.exists():
            _ensure_executable(cand)
            return str(cand)

    # 3. System PATH
    loc = shutil.which("qjs") or shutil.which("quickjs")
    if loc:
        return loc
    return None


def get_js_runtimes() -> dict[str, dict]:
    """Return yt-dlp js_runtimes config enabling deno/node/bun plus bundled QuickJS fallback."""
    runtimes: dict[str, dict] = {}

    deno_exe = shutil.which("deno")
    if not deno_exe and sys.platform == "darwin":
        for p in (Path("/opt/homebrew/bin/deno"), Path("/usr/local/bin/deno")):
            if p.exists():
                deno_exe = str(p)
                break
    if deno_exe:
        runtimes["deno"] = {"path": deno_exe}

    node_exe = shutil.which("node")
    if not node_exe and sys.platform == "win32":
        default_node = Path("C:/Program Files/nodejs/node.exe")
        if default_node.exists():
            node_exe = str(default_node)
    elif not node_exe and sys.platform == "darwin":
        for p in (Path("/opt/homebrew/bin/node"), Path("/usr/local/bin/node")):
            if p.exists():
                node_exe = str(p)
                break
    if node_exe:
        runtimes["node"] = {"path": node_exe}

    bun_exe = shutil.which("bun")
    if bun_exe:
        runtimes["bun"] = {"path": bun_exe}

    qjs_exe = get_quickjs_exe()
    if qjs_exe:
        runtimes["quickjs"] = {"path": qjs_exe}

    # Always allow default auto-discovery as a fallback if nothing was explicitly matched
    if not runtimes:
        runtimes = {"deno": {}, "node": {}, "quickjs": {}}

    return runtimes


def check_js_runtime() -> bool:
    if any(shutil.which(r) for r in ("deno", "node", "bun", "qjs", "quickjs")):
        return True
    if sys.platform == "win32" and Path("C:/Program Files/nodejs/node.exe").exists():
        return True
    if sys.platform == "darwin":
        for p in (
            Path("/opt/homebrew/bin/node"),
            Path("/usr/local/bin/node"),
            Path("/opt/homebrew/bin/deno"),
            Path("/usr/local/bin/deno"),
        ):
            if p.exists():
                return True
    return get_quickjs_exe() is not None


def get_public_status(port: int = 8765) -> dict:
    """Public status visible to all guests - does NOT leak secrets or passwords."""
    cid, sec = spotify_creds()
    cache_file = Path(spotify_cache())
    local_ip = get_local_ip()
    target_out = out_dir()
    return {
        "has_ffmpeg": check_ffmpeg(),
        "has_js_runtime": check_js_runtime(),
        "has_spotify_creds": bool(cid and sec),
        "is_logged_in": cache_file.exists() and cache_file.stat().st_size > 10,
        "local_ip": local_ip,
        "port": port,
        "lan_url": f"http://{local_ip}:{port}",
        "out_dir_display": str(target_out),
        "out_dir_name": target_out.name,
        "is_password_default": admin_password() == "admin",
    }


def default_download_options() -> dict:
    """Default download settings: 3 threads, 320 kbps, no track numbering, no m3u."""
    return {
        "threads": int(os.getenv("SPOTIYUTU_THREADS", "3")),
        "bitrate": os.getenv("SPOTIYUTU_BITRATE", "320"),
        "number": os.getenv("SPOTIYUTU_NUMBER", "false").lower()
        in ("true", "1", "yes"),
        "m3u": os.getenv("SPOTIYUTU_M3U", "false").lower() in ("true", "1", "yes"),
    }


def get_all_settings(port: int = 8765) -> dict:
    """Full settings for authenticated admin."""
    cid, sec = spotify_creds()
    pub = get_public_status(port=port)
    opts = default_download_options()
    return {
        **pub,
        "out_dir": str(out_dir().resolve()),
        "client_id": cid or "",
        "client_secret": sec or "",
        "redirect_uri": spotify_redirect(),
        "has_custom_password": os.getenv("SPOTIYUTU_PASSWORD") is not None
        and os.getenv("SPOTIYUTU_PASSWORD") != "admin",
        "threads": opts["threads"],
        "bitrate": opts["bitrate"],
        "number": opts["number"],
        "m3u": opts["m3u"],
    }


def save_settings(new_settings: dict, port: int = 8765) -> dict:
    """Save settings to .env file in app directory."""
    env_file = get_app_dir() / ".env"
    current_lines = (
        env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    )
    keys_map = {
        "out_dir": "SPOTIYUTU_OUT",
        "client_id": "SPOTIPY_CLIENT_ID",
        "client_secret": "SPOTIPY_CLIENT_SECRET",
        "redirect_uri": "SPOTIPY_REDIRECT_URI",
        "admin_password": "SPOTIYUTU_PASSWORD",
        "threads": "SPOTIYUTU_THREADS",
        "bitrate": "SPOTIYUTU_BITRATE",
        "number": "SPOTIYUTU_NUMBER",
        "m3u": "SPOTIYUTU_M3U",
    }
    env_data = {}
    for line in current_lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env_data[k.strip()] = v.strip()

    for setting_key, env_key in keys_map.items():
        if setting_key in new_settings and new_settings[setting_key] is not None:
            val = str(new_settings[setting_key]).strip()
            if isinstance(new_settings[setting_key], bool):
                val = "true" if new_settings[setting_key] else "false"
            if val or setting_key == "out_dir":
                env_data[env_key] = val
                os.environ[env_key] = val

    out_lines = [f"{k}={v}" for k, v in env_data.items()]
    env_file.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return get_all_settings(port=port)
