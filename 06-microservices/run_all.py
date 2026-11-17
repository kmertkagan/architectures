"""Run all five services and the gateway on separate ports.

No Docker, no orchestrator. This script starts six uvicorn processes, each with
its own working directory, its own package and its own SQLite database. Stop it
with Ctrl+C and every child is terminated.

Order matters only for convenience: the gateway is last, and the peers are up
before the ordering service receives traffic.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

SERVICES: list[tuple[str, str, int]] = [
    ("customers", "customer_service.main:app", 8001),
    ("catalog", "catalog_service.main:app", 8002),
    ("payments", "payment_service.main:app", 8004),
    ("notifications", "notification_service.main:app", 8005),
    ("ordering", "ordering_service.main:app", 8003),
    ("gateway", "gateway.main:app", 8000),
]


def _working_directory(name: str) -> Path:
    return ROOT / "gateway" if name == "gateway" else ROOT / "services" / name


def main() -> int:
    processes: list[tuple[str, subprocess.Popen[bytes]]] = []
    try:
        for name, target, port in SERVICES:
            command = [
                sys.executable,
                "-m",
                "uvicorn",
                target,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ]
            print(f"[run_all] starting {name:<13} http://127.0.0.1:{port}")
            processes.append(
                (
                    name,
                    subprocess.Popen(command, cwd=_working_directory(name)),
                )
            )

        print("[run_all] gateway is http://127.0.0.1:8000 (Ctrl+C to stop)")
        while True:
            for name, process in processes:
                code = process.poll()
                if code is not None:
                    print(f"[run_all] {name} exited with code {code}")
                    return code or 1
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[run_all] stopping")
        return 0
    finally:
        for name, process in processes:
            if process.poll() is None:
                process.terminate()
        for name, process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                print(f"[run_all] killing {name}")
                process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
