"""Measure the local engine with synthetic ORU messages over a real HTTP socket.

Install psutil in a QA environment to run this optional tool.
"""
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (100, 500, 1000)


def benchmark(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    environment = os.environ | {
        "FORGE_HTTP_PORT": str(port), "FORGE_MLLP_PORT": "0",
        "FORGE_DB": str(Path(directory) / "bench.sqlite"), "FORGE_EXTERNAL_DELIVERY": "0",
    }
    start = time.perf_counter()
    with subprocess.Popen([sys.executable, "-m", "forge"], env=environment, cwd=ROOT,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
        try:
            return measure(server.pid, port, start)
        finally:
            if server.poll() is None:
                for child in psutil.Process(server.pid).children(recursive=True):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                server.terminate()
            server.wait(timeout=10)


def measure(pid, port, start):
    launcher = psutil.Process(pid)
    raw = (ROOT / "examples" / "ORU-R01.hl7").read_text(encoding="utf-8")
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=15, trust_env=False) as client:
        while True:
            try:
                client.get("/api/stats", timeout=0.3).raise_for_status()
                break
            except httpx.RequestError:
                if time.perf_counter() - start > 60 or not launcher.is_running():
                    raise
                time.sleep(0.05)
        startup = time.perf_counter() - start
        # On Windows the virtual-environment launcher starts the real interpreter.
        candidates = [launcher, *launcher.children(recursive=True)]
        process = max(candidates, key=lambda candidate: candidate.memory_info().rss)
        if process.memory_info().rss < 32 * 1024 ** 2:
            raise RuntimeError("Could not identify the running Python server process")
        time.sleep(1)
        mib = 1024 ** 2
        cpu = process.cpu_times()
        idle_start = time.perf_counter()
        time.sleep(2)
        idle_cpu = (sum(process.cpu_times()[:2]) - sum(cpu[:2])) / (time.perf_counter() - idle_start) * 100
        idle = process.memory_info().rss / mib
        results = []
        for count in COUNTS:
            latencies = []
            stop = threading.Event()
            peak = [process.memory_info().rss]

            def sample_memory():
                while not stop.wait(0.05):
                    peak[0] = max(peak[0], process.memory_info().rss)

            sampler = threading.Thread(target=sample_memory)
            sampler.start()
            cpu = process.cpu_times()
            started = time.perf_counter()
            try:
                for index in range(count):
                    message = raw.replace("DEMO-CONTROL", f"BENCH-{count}-{index}")
                    tick = time.perf_counter()
                    response = client.post("/api/messages", content=message, headers={"Content-Type": "text/plain"})
                    response.raise_for_status()
                    assert response.json()["status"] == "transformed"
                    latencies.append((time.perf_counter() - tick) * 1000)
            finally:
                stop.set()
                sampler.join()
            elapsed = time.perf_counter() - started
            p95 = statistics.quantiles(latencies, n=100, method="inclusive")[94]
            results.append(dict(messages=count, seconds=round(elapsed, 2), per_second=round(count / elapsed, 2),
                                median_ms=round(statistics.median(latencies), 2), p95_ms=round(p95, 2),
                                peak_mib=round(peak[0] / mib, 2),
                                cpu_one_core_pct=round((sum(process.cpu_times()[:2]) - sum(cpu[:2])) / elapsed * 100, 2)))
            print(f"Measured {count} submissions in {elapsed:.2f}s (PID {process.pid})", file=sys.stderr)
        stats = client.get("/api/stats").json()
        assert stats["received"] == stats["transformed"] == sum(COUNTS)
        return dict(startup_seconds=round(startup, 2), idle_mib=round(idle, 2), idle_cpu_one_core_pct=round(idle_cpu, 2),
                    host_memory_mib=round(psutil.virtual_memory().total / mib), logical_cpus=psutil.cpu_count(),
                    batches=results, transformed=stats["transformed"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="fhirforge-bench-") as temp:
        print(json.dumps(benchmark(temp), indent=2))
