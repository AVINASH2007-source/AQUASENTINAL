"""Cross-platform development commands. Run with Python 3.12+."""

import argparse
import json
import time
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
BACK = ROOT / "backend"
WEB = ROOT / "frontend"
VENV = BACK / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NPM = shutil.which("npm.cmd" if os.name == "nt" else "npm")


def run(*args, cwd=BACK, **env):
    subprocess.run(args, cwd=cwd, check=True, env={**os.environ, **env})


def module(*args, **env):
    run(PY, "-m", *args, **env)


def npm(*args):
    if not NPM:
        raise SystemExit("Install Node.js 22.18+ with npm")
    run(NPM, *args, cwd=WEB)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=[
        "install", "api", "demo", "hackathon", "web", "migrate", "check", "smoke", "integration", "db", "up"
    ])
    action = parser.parse_args().command
    if action == "install":
        if not PY.exists():
            run(sys.executable, "-m", "venv", str(VENV))
        npm("ci")
        module("pip", "install", "-r", "requirements-dev.txt")
    elif action == "web":
        npm("run", "dev", "--", "--host", "127.0.0.1")
    elif action == "hackathon":
        env = {"DB_MODE": "demo", "HACKATHON_MODE": "1", "DEMO_FILE": str(BACK / "hackathon.db")}
        run(PY, ROOT / "scripts/seed_demo.py", cwd=ROOT, **env)
        node = shutil.which("node")
        if not node:
            raise SystemExit("Install Node.js 22.18+")
        report = ROOT / "hackathon-startup.log"
        report.write_text("Starting VELLAMAI\n", encoding="utf-8")
        http = build_opener(ProxyHandler({}))
        processes = []

        def record(message):
            print(message, flush=True)
            with report.open("a", encoding="utf-8") as log:
                log.write(message + "\n")

        def wait_for(url):
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                for process in processes:
                    if process.poll() is not None:
                        raise RuntimeError(f"Server process exited: {process.returncode}")
                try:
                    with http.open(url, timeout=3) as response:
                        return response.read()
                except OSError:
                    time.sleep(.5)
            raise RuntimeError(f"Server did not respond at {url}")

        try:
            processes.append(subprocess.Popen(
                [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--no-access-log"],
                cwd=BACK, env={**os.environ, **env}))
            status = json.loads(wait_for("http://127.0.0.1:8000/api/health/ready"))
            if status.get("database") != "demo" or status.get("status") != "ready":
                raise RuntimeError("Wrong database mode or backend not ready")
            record("Backend health: " + json.dumps(status))
            processes.append(subprocess.Popen(
                [node, "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
                cwd=WEB, env={**os.environ, "API_PROXY_TARGET": "http://127.0.0.1:8000"}))
            page = wait_for("http://127.0.0.1:5173/")
            if b'id="root"' not in page:
                raise RuntimeError("Unexpected frontend response")
            proxy = json.loads(wait_for("http://127.0.0.1:5173/api/health/ready"))
            if proxy != status:
                raise RuntimeError("Proxy health mismatch")
            zones = json.loads(wait_for("http://127.0.0.1:5173/api/v1/risk-zones"))
            if not zones:
                raise RuntimeError("Demo database has no risk zones")
            record(f"Frontend and backend proxy verified; {len(zones)} risk zones loaded.")
            record("OPEN: http://127.0.0.1:5173/")
            record("API docs: http://127.0.0.1:8000/docs")
            while all(process.poll() is None for process in processes):
                time.sleep(1)
            raise RuntimeError("A server stopped unexpectedly")
        except KeyboardInterrupt:
            record("Stopping VELLAMAI")
        except Exception as exc:
            record(f"ERROR: {exc}")
            raise
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
    elif action in {"demo", "api"}:
        module("uvicorn", "app.main:app", "--reload", "--reload-dir", "app",
               "--no-access-log", **({"DB_MODE": "demo"} if action == "demo" else {}))
    elif action == "migrate":
        module("alembic", "upgrade", "head")
        module("app.intelligence.runtime")
    elif action == "check":
        npm("run", "lint")
        npm("run", "build")
        npm("test")
        module("pip", "check")
        module("pytest", "-q")
        module("ruff", "check", "app", "tests", "migrations", "../scripts")
        module("mypy")
    elif action == "integration":
        module("pytest", "-q", "tests/test_postgres.py", "tests/test_v1.py", "tests/test_geo.py", TEST_POSTGRES="1")
    elif action == "smoke":
        run(PY, ROOT / "scripts/smoke.py")
    elif action == "db":
        run("docker", "compose", "up", "-d", "--wait", "db", cwd=ROOT)
    elif action == "up":
        run("docker", "compose", "up", "--build", cwd=ROOT)


if __name__ == "__main__":
    main()
