"""The classic GIL benchmark: the same work, arranged three different ways.

CPU-bound scenarios (all execute ``countdown(n)`` exactly ``workers`` times):

1. ``cpu-single``     one thread calls the function ``workers`` times, back to back
2. ``cpu-threads``    ``workers`` threads, each calls the function once
3. ``cpu-processes``  ``workers`` processes, each calls the function once

On a GIL build, scenario 2 takes about as long as scenario 1 even on a
multi-core machine, because only one thread may execute Python bytecode at a
time. Scenario 3 speeds up because every process has its own interpreter and
its own GIL. On a free-threaded build (PEP 703), scenario 2 speeds up too.

I/O-bound scenarios show the contrast: ``time.sleep`` releases the GIL, so
threads overlap their waits even on a GIL build:

4. ``io-single``      one thread performs ``workers`` simulated I/O waits
5. ``io-threads``     ``workers`` threads, each performs one wait
"""

import multiprocessing as mp
import threading
import time
from dataclasses import asdict, dataclass
from typing import Callable, List, Optional

from .workloads import DEFAULT_IO_SECONDS, DEFAULT_N, countdown, simulated_io

DEFAULT_WORKERS = 2


@dataclass(frozen=True)
class BenchResult:
    name: str       # e.g. "cpu-threads"
    seconds: float  # wall-clock time for the whole scenario
    note: str       # human description of what ran

    def to_dict(self) -> dict:
        return asdict(self)


def _timed(fn: Callable[[], None]) -> float:
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


# --------------------------------------------------------------------------
# CPU-bound scenarios
# --------------------------------------------------------------------------

def cpu_single_thread(n: int = DEFAULT_N, calls: int = DEFAULT_WORKERS) -> float:
    """One thread runs the long function ``calls`` times, one after another."""

    def run() -> None:
        for _ in range(calls):
            countdown(n)

    return _timed(run)


def cpu_multi_thread(n: int = DEFAULT_N, workers: int = DEFAULT_WORKERS) -> float:
    """``workers`` threads each run the long function once.

    On a GIL build this does NOT get faster than :func:`cpu_single_thread`:
    the threads exist, but the GIL lets only one of them execute bytecode at
    any moment, so they take turns instead of running in parallel.
    """
    threads = [
        threading.Thread(target=countdown, args=(n,), name=f"cpu-worker-{i}")
        for i in range(workers)
    ]

    def run() -> None:
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    return _timed(run)


def cpu_multi_process(n: int = DEFAULT_N, workers: int = DEFAULT_WORKERS) -> float:
    """``workers`` processes each run the long function once.

    Each process is a full interpreter with its own GIL, so this scales with
    CPU cores even on a GIL build. The price: processes are isolated, so
    sharing data between them needs IPC (pipes, queues, shared memory),
    plus per-process startup overhead, which is visible with small ``n``.
    """
    procs = [mp.Process(target=countdown, args=(n,)) for _ in range(workers)]

    def run() -> None:
        for p in procs:
            p.start()
        for p in procs:
            p.join()

    return _timed(run)


# --------------------------------------------------------------------------
# I/O-bound scenarios
# --------------------------------------------------------------------------

def io_single_thread(seconds: float = DEFAULT_IO_SECONDS,
                     calls: int = DEFAULT_WORKERS) -> float:
    """One thread performs ``calls`` blocking waits, one after another."""

    def run() -> None:
        for _ in range(calls):
            simulated_io(seconds)

    return _timed(run)


def io_multi_thread(seconds: float = DEFAULT_IO_SECONDS,
                    workers: int = DEFAULT_WORKERS) -> float:
    """``workers`` threads each perform one blocking wait.

    This DOES get faster even on a GIL build, because blocking calls release
    the GIL while they wait on the operating system.
    """
    threads = [
        threading.Thread(target=simulated_io, args=(seconds,), name=f"io-worker-{i}")
        for i in range(workers)
    ]

    def run() -> None:
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    return _timed(run)


# --------------------------------------------------------------------------
# Suite + reporting
# --------------------------------------------------------------------------

def run_suite(n: int = DEFAULT_N,
              io_seconds: float = DEFAULT_IO_SECONDS,
              workers: int = DEFAULT_WORKERS,
              include_processes: bool = True) -> List[BenchResult]:
    """Run every scenario and return the timings, in presentation order."""
    results = [
        BenchResult(
            "cpu-single",
            cpu_single_thread(n, calls=workers),
            f"{workers} calls of countdown({n:,}), sequential, one thread",
        ),
        BenchResult(
            "cpu-threads",
            cpu_multi_thread(n, workers=workers),
            f"{workers} threads, one countdown({n:,}) each",
        ),
    ]
    if include_processes:
        results.append(
            BenchResult(
                "cpu-processes",
                cpu_multi_process(n, workers=workers),
                f"{workers} processes, one countdown({n:,}) each",
            )
        )
    results.extend(
        [
            BenchResult(
                "io-single",
                io_single_thread(io_seconds, calls=workers),
                f"{workers} waits of {io_seconds}s, sequential, one thread",
            ),
            BenchResult(
                "io-threads",
                io_multi_thread(io_seconds, workers=workers),
                f"{workers} threads, one {io_seconds}s wait each",
            ),
        ]
    )
    return results


def _baseline_for(name: str, results: List[BenchResult]) -> Optional[float]:
    """cpu-* rows compare against cpu-single, io-* rows against io-single."""
    prefix = name.split("-", 1)[0]
    for r in results:
        if r.name == f"{prefix}-single":
            return r.seconds
    return None


def format_table(results: List[BenchResult]) -> str:
    """Render results as an aligned text table with speedups vs. baseline."""
    header = f"{'scenario':<15}{'wall time':>11}{'speedup':>10}  note"
    rule = "-" * len(header)
    lines = [header, rule]
    for r in results:
        base = _baseline_for(r.name, results)
        if base is None or r.seconds == 0:
            speedup = "-"
        else:
            speedup = f"{base / r.seconds:.2f}x"
        lines.append(f"{r.name:<15}{r.seconds:>10.3f}s{speedup:>10}  {r.note}")
    return "\n".join(lines)
