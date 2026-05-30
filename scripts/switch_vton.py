"""
Switch the active Virtual Try-On model in one command.

Writes VTON_MODEL to the repo .env (so the helper picks it up) and, with
--restart, kills the running helper on :8010 and relaunches it with the chosen
model using the base conda Python.

    python scripts/switch_vton.py fashn   --restart
    python scripts/switch_vton.py fitdit  --restart
    python scripts/switch_vton.py leffa
    python scripts/switch_vton.py --status

Models:
    fashn   fashn-vton           (current; weights at fashn-vton/weights)
    fitdit  BoyuanJiang/FitDiT   (weights via download_vton_models.py --model fitdit)
    leffa   franciszzj/Leffa     (weights via download_vton_models.py --model leffa)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
MODELS = ["fashn", "fitdit", "leffa"]
CONDA_PY = os.getenv("CONDA_PYTHON", r"C:\Users\ishak\anaconda3\python.exe")


def set_env_var(key: str, value: str):
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    out, found = [], False
    for ln in lines:
        if ln.strip().startswith(f"{key}="):
            out.append(f"{key}={value}")
            found = True
        else:
            out.append(ln)
    if not found:
        out.append(f"{key}={value}")
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")


def current_model() -> str:
    if ENV.exists():
        for ln in ENV.read_text(encoding="utf-8").splitlines():
            if ln.strip().startswith("VTON_MODEL="):
                return ln.split("=", 1)[1].strip()
    return "fashn (default)"


def kill_helper():
    # Windows: free port 8010.
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
        pids = {ln.split()[-1] for ln in out.splitlines() if ":8010" in ln and "LISTENING" in ln}
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
            print(f"killed helper PID {pid}")
    except Exception as exc:
        print(f"(could not kill helper automatically: {exc})")


def start_helper(model: str):
    env = dict(os.environ, VTON_MODEL=model)
    log = ROOT / "logs" / "ml_backend.log"
    log.parent.mkdir(exist_ok=True)
    py = CONDA_PY if Path(CONDA_PY).exists() else sys.executable
    print(f"starting helper with {py} (VTON_MODEL={model}) -> {log}")
    with open(log, "w") as f:
        subprocess.Popen([py, str(ROOT / "scripts" / "ml_backend.py"), "--port", "8010"],
                         env=env, stdout=f, stderr=subprocess.STDOUT, cwd=str(ROOT))
    print("helper launching (first try-on loads the model).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", nargs="?", choices=MODELS)
    ap.add_argument("--restart", action="store_true", help="restart the :8010 helper")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    if args.status or not args.model:
        print("active VTON model:", current_model())
        print("available:", ", ".join(MODELS))
        return

    set_env_var("VTON_MODEL", args.model)
    print(f"VTON_MODEL set to '{args.model}' in {ENV}")
    if args.restart:
        kill_helper()
        start_helper(args.model)
    else:
        print("Restart the helper to apply (or rerun with --restart).")


if __name__ == "__main__":
    main()
