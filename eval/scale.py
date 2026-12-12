"""Sequential, local SQLite scale test. Run each size in a fresh interpreter."""

import json
import platform
import sqlite3
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from cognex import MemoryEntry, MemoryStore, __version__

SIZES = (100, 1_000, 10_000, 100_000)
TOPICS = ("invoices", "sessions", "uploads", "webhooks", "reports")


def peak_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        # PROCESS_MEMORY_COUNTERS, with pointer-sized counters on 64-bit Windows.
        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("remaining", ctypes.c_size_t * 7),
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        get_process = ctypes.windll.kernel32.GetCurrentProcess
        get_process.restype = wintypes.HANDLE
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(get_process()), ctypes.byref(counters), counters.size
        ):
            raise ctypes.WinError()
        return counters.peak

    import resource

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == "darwin" else rss * 1024


def entry(i):
    topic = TOPICS[(i // 10) % len(TOPICS)]
    return MemoryEntry(
        id=f"record{i:06}",
        project=f"repo{i % 10}",
        content=f"Ticket{i:06} for {topic}. Retry delivery after {i % 60 + 1} seconds.",
    )


def measure(size):
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "scale.db"
        store = MemoryStore(db)
        try:
            start = perf_counter()
            for i in range(0, size, 1000):
                batch = [entry(j) for j in range(i, min(i + 1000, size))]
                if store.save_many(batch) != len(batch):
                    raise RuntimeError("Incomplete ingestion")
            elapsed = perf_counter() - start
            plan = store.get_search_type("invoices")
            timings = {"ticket": [], "topic": []}
            for i in range(50):
                idx = i * (size - 1) // 49
                topic = TOPICS[(idx // 10) % len(TOPICS)]
                project = f"repo{idx % 10}"
                for label, query in (("ticket", f"Ticket{idx:06}"), ("topic", topic)):
                    start = perf_counter()
                    hits = store.search(query=query, project=project, limit=5)
                    ms = (perf_counter() - start) * 1000
                    if not hits or any(
                        h.project != project or query not in h.content for h in hits
                    ):
                        raise RuntimeError(f"Invalid results for {query} in {project}")
                    timings[label].append(round(ms, 4))
        finally:
            store.close()
        with sqlite3.connect(db) as connection:
            if (
                connection.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
                != size
            ):
                raise RuntimeError("Stored record count mismatch")
        connection.close()
        results = {
            "records": size,
            "search_type": plan,
            "ingest_s": round(elapsed, 3),
            "records_per_s": round(size / elapsed, 1),
            "storage_bytes": sum(
                f.stat().st_size for f in db.parent.iterdir() if f.is_file()
            ),
            "peak_process_bytes": peak_bytes(),
        }
        for label, times in timings.items():
            results[label] = {
                "median_ms": median(times),
                "p95_ms": sorted(times)[47],
                "ms": times,
            }
        return results


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--size":
        size = int(sys.argv[2])
        if size not in SIZES:
            raise SystemExit("Unknown scale")
        print(json.dumps(measure(size)))
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python -m eval.scale")
    print(
        json.dumps(
            {
                "cognex": __version__,
                "python": platform.python_version(),
                "os": platform.system(),
                "sqlite": sqlite3.sqlite_version,
            }
        ),
        flush=True,
    )
    for size in SIZES:
        subprocess.run(
            [sys.executable, "-B", "-m", "eval.scale", "--size", str(size)], check=True
        )


if __name__ == "__main__":
    main()
