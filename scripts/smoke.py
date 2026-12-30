"""Start isolated demo servers, verify the proxy and stop both processes."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
HTTP = build_opener(ProxyHandler({}))


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(process, url):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Server exited with {process.returncode}")
        try:
            with HTTP.open(url, timeout=2) as response:
                return response.read()
        except OSError:
            time.sleep(0.3)
    raise RuntimeError(f"Server did not respond at {url}")


def main(directory):
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node is required")
    port = available_port()
    api = f"http://127.0.0.1:{port}"
    processes = []
    try:
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
            env={**os.environ, "DB_MODE": "demo", "OFFICER_KEY": "", "DEMO_FILE": str(Path(directory) / "smoke.db")},
            cwd=ROOT / "backend",
        )
        processes.append(backend)
        status = json.loads(wait_for(backend, api + "/api/health/ready"))
        assert status == {"status": "ready", "database": "demo"}
        web_port = available_port()
        web = f"http://127.0.0.1:{web_port}"
        frontend = subprocess.Popen(
            [node, "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", str(web_port)],
            env={**os.environ, "API_PROXY_TARGET": api},
            cwd=ROOT / "frontend",
        )
        processes.append(frontend)
        assert b'id="root"' in wait_for(frontend, web)
        assert b"createRoot" in wait_for(frontend, web + "/src/main.tsx")
        assert json.loads(wait_for(frontend, web + "/api/health/ready")) == status
        print("API, Vite and same-origin proxy passed")
    finally:
        for process in reversed(processes):
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(directory)
