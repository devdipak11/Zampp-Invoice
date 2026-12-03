"""Run the API (uvicorn --reload, :8000) and the Vite dev server (:5173, proxies /api) together.
Usage: python scripts/dev.py      (Ctrl+C stops both)"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = os.name == "nt"
PY = ROOT / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")


def main() -> None:
    py = str(PY if PY.exists() else sys.executable)
    api = subprocess.Popen([py, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"], cwd=ROOT / "backend")
    web = subprocess.Popen("npm run dev" if WIN else ["npm", "run", "dev"], cwd=ROOT / "frontend", shell=WIN)
    print("\n  API  http://localhost:8000/api/health\n  App  http://localhost:5173\n")
    try:
        api.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in (web, api):
            if p.poll() is not None:
                continue
            if WIN:  # kill the whole tree (npm -> node)
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.send_signal(signal.SIGINT)


if __name__ == "__main__":
    main()
