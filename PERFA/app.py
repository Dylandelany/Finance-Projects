"""
Jalankan PERFA:  python app.py

Saat pertama kali dijalankan, skrip ini:
1. membuat virtual environment ``.venv`` di folder project (bila belum ada),
2. menginstal paket dari ``requirements.txt``,
3. menjalankan server di http://127.0.0.1:5000 dan membuka browser.

Run berikutnya langsung ke langkah 3.

Opsi lingkungan:
  PERFA_PORT=5001         ganti port
  PERFA_NO_BROWSER=1      jangan buka browser otomatis
  PERFA_NO_BOOTSTRAP=1    jangan buat .venv / instal otomatis
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQUIRED = ("flask", "pandas", "numpy", "statsmodels", "plotly", "yfinance")


def _missing() -> list[str]:
    return [m for m in REQUIRED if importlib.util.find_spec(m) is None]


def _venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def _in_project_venv() -> bool:
    return Path(sys.prefix).resolve() == VENV.resolve()


def _bootstrap() -> None:
    """Pastikan dependensi ada; bila perlu, buat .venv lalu jalankan ulang di sana."""
    if not _missing() or os.environ.get("PERFA_NO_BOOTSTRAP"):
        return

    req = str(ROOT / "requirements.txt")
    if _in_project_venv():
        print("[PERFA] Menginstal dependensi yang belum ada...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", req])
        return

    py = _venv_python()
    if not py.exists():
        print(f"[PERFA] Membuat virtual environment di {VENV} ...")
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    print("[PERFA] Menginstal dependensi (sekali saja, butuh internet)...")
    subprocess.check_call([str(py), "-m", "pip", "install", "--upgrade", "pip", "-q"])
    subprocess.check_call([str(py), "-m", "pip", "install", "-r", req])
    print("[PERFA] Menjalankan ulang di .venv ...")
    sys.exit(subprocess.call([str(py), str(Path(__file__).resolve()), *sys.argv[1:]]))


def main() -> None:
    _bootstrap()

    from perfa.web import app

    port = int(os.environ.get("PERFA_PORT", "5000"))
    url = f"http://127.0.0.1:{port}"
    if not os.environ.get("PERFA_NO_BROWSER"):
        import threading
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    print(f"[PERFA] Berjalan di {url}  (Ctrl+C untuk berhenti)")
    # Hanya listen di localhost: aplikasi ini untuk pemakaian lokal, tanpa login.
    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
