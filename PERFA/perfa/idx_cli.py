"""Pembungkus idx-cli (https://idx.rasyidanaf.com).

idx-cli opsional. Dicari langsung di PATH (Linux/macOS), atau lewat WSL di
Windows. Kalau tidak ada, fitur yang memakainya (FLOW) menampilkan pesan dan
bagian lain tetap jalan.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import threading

_TICKER_RE = re.compile(r"^[A-Z0-9]{2,8}$")

_lock = threading.Lock()
_cmd_cache: list[str] | None = None
_cmd_checked = False


class IdxError(RuntimeError):
    pass


def valid_ticker(symbol: str) -> bool:
    return bool(_TICKER_RE.match(symbol))


def _detect() -> list[str] | None:
    exe = shutil.which("idx")
    if exe:
        return [exe]
    if os.name == "nt" and shutil.which("wsl.exe"):
        try:
            p = subprocess.run(
                ["wsl.exe", "-e", "bash", "-lc", "command -v idx"],
                capture_output=True, timeout=20,
            )
            if p.returncode == 0 and p.stdout.strip():
                return ["wsl.exe", "-e", "bash", "-lc"]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def idx_command() -> list[str] | None:
    """Prefix perintah untuk memanggil idx, atau None bila tidak tersedia."""
    global _cmd_cache, _cmd_checked
    with _lock:
        if not _cmd_checked:
            _cmd_cache = _detect()
            _cmd_checked = True
        return _cmd_cache


def available() -> bool:
    return idx_command() is not None


def run_json(args: list[str], timeout: int = 120):
    """Jalankan ``idx -o json <args>`` dan kembalikan JSON hasilnya."""
    prefix = idx_command()
    if prefix is None:
        raise IdxError("idx-cli tidak ditemukan (PATH atau WSL).")

    full = ["-o", "json", *args]
    if prefix[-1] == "-lc":  # lewat WSL: satu string perintah bash, semua argumen di-quote
        cmd = prefix + ["idx " + shlex.join(full)]
    else:
        cmd = prefix + full

    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise IdxError(f"idx timeout setelah {timeout} detik.") from exc
    except OSError as exc:
        raise IdxError(f"Gagal menjalankan idx: {exc}") from exc

    out = p.stdout.decode("utf-8", errors="replace").strip()
    err = p.stderr.decode("utf-8", errors="replace").strip()

    for text in (out, err):
        if text.startswith("{") and '"error":true' in text.replace(" ", ""):
            try:
                msg = json.loads(text).get("message", text)
            except json.JSONDecodeError:
                msg = text
            raise IdxError(str(msg))

    if p.returncode != 0:
        raise IdxError(err or out or f"idx keluar dengan kode {p.returncode}.")
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise IdxError("Output idx bukan JSON yang valid.") from exc
