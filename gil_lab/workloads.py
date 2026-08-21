"""CPU-bound and I/O-bound workloads shared by every demo in this repo.

Only module-level functions live here on purpose: the multiprocessing
``spawn`` start method (the default on Windows and macOS) sends target
functions to worker processes by importable reference, so lambdas or nested
functions would break the multi-processing benchmark on those platforms.
"""

import time

#: Default loop count for the CPU-bound task. Chosen so one call takes a few
#: hundred milliseconds on a typical machine: long enough to measure, short
#: enough that the whole demo finishes in seconds.
DEFAULT_N = 10_000_000

#: Default duration of one simulated I/O wait, in seconds.
DEFAULT_IO_SECONDS = 0.25


def countdown(n: int = DEFAULT_N) -> int:
    """A deliberately long, pure-Python, CPU-bound function.

    It keeps the interpreter busy in the bytecode evaluation loop the whole
    time, which is exactly the kind of work the GIL serializes: on a GIL
    build, two threads running ``countdown`` concurrently cannot make
    progress at the same time, so two threads take about as long as one
    thread doing the work twice.
    """
    while n > 0:
        n -= 1
    return n


def simulated_io(seconds: float = DEFAULT_IO_SECONDS) -> float:
    """An I/O-bound stand-in built on ``time.sleep``.

    Blocking calls (socket reads, disk access, ``sleep``) release the GIL
    while they wait. That is why multi-threading still helps I/O-bound
    Python programs even on a GIL build: the lock is only required while a
    thread executes bytecode, not while it waits on the operating system.
    """
    time.sleep(seconds)
    return seconds
