"""Why CPython kept a GIL for three decades: shared mutable state.

Threads share the same memory. The moment two threads touch the same object,
the final result can depend on *when* each thread runs — a race condition.
Serializing bytecode execution with one big lock (the GIL) made the
interpreter's own internals (reference counts, dict/list internals) safe
without fine-grained locking everywhere.

Two demos live here:

1. Order-dependent output (:func:`run_ordered`, :func:`run_concurrent_trials`)
   Two threads mutate the same list: ``t1`` appends 4, ``t2`` pops the last
   element. Starting from ``[1, 2, 3]``:

   - t1 first, then t2:  append -> [1, 2, 3, 4], pop -> [1, 2, 3]
   - t2 first, then t1:  pop    -> [1, 2],       append -> [1, 2, 4]

   Same code, two different answers. Whichever thread the scheduler runs
   first wins.

2. Lost updates (:func:`count_with_threads`)
   Two threads increment one counter with a non-atomic read-modify-write.
   Without a lock, increments vanish; with a ``threading.Lock`` the total is
   exact. Note that the GIL never protected you from THIS bug: it serializes
   individual bytecode instructions, not whole read-modify-write sequences,
   so your own compound operations still need locks — GIL or no GIL.
"""

import threading
import time
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

#: The list both threads share at the start of every list demo.
START: Tuple[int, ...] = (1, 2, 3)


def t1_append(shared: List[int]) -> None:
    """Thread 1's operation: append 4 to the shared list."""
    shared.append(4)


def t2_pop(shared: List[int]) -> None:
    """Thread 2's operation: pop the last element of the shared list."""
    shared.pop()


_ACTIONS = {"t1": t1_append, "t2": t2_pop}


def run_ordered(order: Sequence[str] = ("t1", "t2")) -> List[int]:
    """Run the two list operations in a forced order and return the result.

    Each thread is started and joined before the next one begins, so the
    outcome is deterministic for a given ``order``. Comparing
    ``run_ordered(("t1", "t2"))`` with ``run_ordered(("t2", "t1"))`` shows
    that the "answer" depends entirely on scheduling order.
    """
    shared = list(START)
    for name in order:
        t = threading.Thread(target=_ACTIONS[name], args=(shared,), name=name)
        t.start()
        t.join()
    return shared


def run_concurrent_trials(trials: int = 20) -> Dict[str, int]:
    """Run both list operations concurrently many times; tally the outcomes.

    To make the nondeterminism visible in a short run, the start order is
    alternated between trials — which is exactly the point: nothing in the
    code says which thread goes first, so timing decides the result.
    Returns a mapping like ``{"[1, 2, 3]": 10, "[1, 2, 4]": 10}``.
    """
    outcomes: Counter = Counter()
    for i in range(trials):
        shared = list(START)
        a = threading.Thread(target=t1_append, args=(shared,))
        b = threading.Thread(target=t2_pop, args=(shared,))
        first, second = (a, b) if i % 2 == 0 else (b, a)
        first.start()
        second.start()
        first.join()
        second.join()
        outcomes[str(shared)] += 1
    return dict(outcomes)


# --------------------------------------------------------------------------
# Lost updates: the non-atomic counter
# --------------------------------------------------------------------------

def _unsafe_worker(counter: Dict[str, int], iterations: int,
                   yield_between: bool) -> None:
    """Increment via read-modify-write with NO lock (buggy on purpose)."""
    for _ in range(iterations):
        value = counter["value"]          # 1. read
        if yield_between:
            time.sleep(0)                 # invite a thread switch mid-update
        counter["value"] = value + 1      # 2. write (may clobber a peer's write)


def _locked_worker(counter: Dict[str, int], iterations: int,
                   yield_between: bool, lock: threading.Lock) -> None:
    """The same increment, but the read-modify-write is one critical section."""
    for _ in range(iterations):
        with lock:
            value = counter["value"]
            if yield_between:
                time.sleep(0)
            counter["value"] = value + 1


def count_with_threads(iterations: int = 20_000,
                       workers: int = 2,
                       use_lock: bool = False,
                       yield_between: bool = True) -> Dict[str, int]:
    """Have ``workers`` threads each add ``iterations`` to a shared counter.

    Returns ``{"expected": ..., "observed": ..., "lost": ...}``. With
    ``use_lock=False`` the increment is a racy read-modify-write and updates
    are typically lost; with ``use_lock=True`` the result is always exact.

    ``yield_between`` inserts a ``time.sleep(0)`` between the read and the
    write to make the race easy to observe in a short run. The bug exists
    without it too — it just takes more iterations to show up.
    """
    counter = {"value": 0}
    lock: Optional[threading.Lock] = threading.Lock() if use_lock else None

    threads = []
    for i in range(workers):
        if use_lock:
            t = threading.Thread(
                target=_locked_worker,
                args=(counter, iterations, yield_between, lock),
                name=f"locked-{i}",
            )
        else:
            t = threading.Thread(
                target=_unsafe_worker,
                args=(counter, iterations, yield_between),
                name=f"unsafe-{i}",
            )
        threads.append(t)

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    expected = iterations * workers
    observed = counter["value"]
    return {"expected": expected, "observed": observed, "lost": expected - observed}
