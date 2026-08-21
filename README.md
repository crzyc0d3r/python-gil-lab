# python-gil-lab

**See Python's Global Interpreter Lock (GIL) with your own eyes — and see it disappear on a free-threaded build.**

For years the GIL has been the single biggest bottleneck for multi-threaded Python: it restricts a process to running **one thread of Python bytecode at a time**, so CPU-bound multi-threading performs like single-threading no matter how many cores you have. Since Python 3.13 (experimental, [PEP 703](https://peps.python.org/pep-0703/)) and officially in Python 3.14 ([PEP 779](https://peps.python.org/pep-0779/)), you can run CPython **without** the GIL for the first time.

This repo is a small, stdlib-only lab that demonstrates the whole story in a few seconds:

1. **The classic benchmark** — the same CPU-bound work arranged three ways:
   - *single-threading*: one thread calls a long function twice, back to back;
   - *multi-threading*: two threads call it once each — **no speedup on a GIL build**;
   - *multi-processing*: two processes call it once each — real speedup, because every process has its own interpreter and its own GIL.
2. **The I/O contrast** — blocking calls release the GIL, so threads *do* help for I/O-bound work even with the GIL on.
3. **Why the GIL exists** — thread safety. Two threads mutating one list produce different answers depending on who runs first (a race condition), and a non-atomic counter loses updates without a lock.
4. **Why multiprocessing isn't a free workaround** — processes are isolated: no shared memory, IPC complexity, startup overhead (documented below and visible in the timings at small workloads).
5. **Interpreter detection** — `sys._is_gil_enabled()` probing, so the same code reports and interprets results correctly on 3.10+, 3.13+, and free-threaded (3.13t/3.14t) builds.

Everything is offline, dependency-free, and finishes in seconds.

## Code map

| Path | Responsibility |
|---|---|
| `run_demo.py` | CLI entry point. Prints the interpreter report, runs the benchmark suite, prints the results table with speedups, runs both race-condition demos, optionally dumps everything as JSON (`--json`). |
| `gil_lab/__init__.py` | Package marker and module index. |
| `gil_lab/workloads.py` | The two workloads: `countdown(n)` (pure-Python CPU-bound loop, the "long function" the GIL serializes) and `simulated_io(seconds)` (a `time.sleep` wait that releases the GIL). Top-level functions so `multiprocessing` spawn can pickle them. |
| `gil_lab/gil_info.py` | Interpreter introspection: version, free-threaded build detection (`sysconfig` `Py_GIL_DISABLED`), runtime GIL state (`sys._is_gil_enabled()` with a correct fallback for <= 3.12), switch interval, CPU count. |
| `gil_lab/benchmarks.py` | The five scenarios (`cpu-single`, `cpu-threads`, `cpu-processes`, `io-single`, `io-threads`), timing helpers, and the aligned results table with speedups vs. each baseline. |
| `gil_lab/race_condition.py` | Thread-safety demos: order-dependent list mutation (`t1` appends, `t2` pops — `[1, 2, 3]` vs `[1, 2, 4]`) and the lost-update counter with and without a `threading.Lock`. |
| `tests/test_gil_lab.py` | 17 `unittest` tests. All pass on a regular (GIL) CPython; the free-threaded scaling test skips itself unless the GIL is actually disabled. |
| `requirements.txt` | Empty on purpose — standard library only (kept with a comment). |
| `.gitignore` | Ignores `__pycache__/` and benchmark artifacts (`results/`). |

## How the pieces fit

```mermaid
flowchart TD
    CLI[run_demo.py] --> INFO[gil_lab/gil_info.py<br/>which interpreter? GIL on?]
    CLI --> BENCH[gil_lab/benchmarks.py<br/>5 timed scenarios]
    CLI --> RACE[gil_lab/race_condition.py<br/>order races + lost updates]
    BENCH --> WORK[gil_lab/workloads.py<br/>countdown / simulated_io]
    INFO --> OUT[report + results table + interpretation]
    BENCH --> OUT
    RACE --> OUT
    OUT -->|--json| JSON[(results/*.json)]
    TESTS[tests/test_gil_lab.py] -.verify.-> BENCH
    TESTS -.verify.-> RACE
    TESTS -.verify.-> INFO
```

## Run it

Requires Python 3.10+ (any regular build works; a free-threaded 3.13t/3.14t build unlocks the finale). No dependencies.

```bash
python run_demo.py                  # full walkthrough, ~2 seconds
python run_demo.py --n 30000000     # heavier CPU workload, clearer gaps
python run_demo.py --workers 4      # 4 threads / 4 processes per scenario
python run_demo.py --json results/run.json
python run_demo.py --skip-processes # e.g. on sandboxes that forbid fork/spawn
```

Tests (stdlib `unittest`, no runner needed):

```bash
python -m unittest discover -s tests -v
```

### Example output (regular GIL build, CPython 3.10, 2 cores)

```text
scenario         wall time   speedup  note
------------------------------------------
cpu-single          0.291s     1.00x  2 calls of countdown(10,000,000), sequential, one thread
cpu-threads         0.281s     1.03x  2 threads, one countdown(10,000,000) each
cpu-processes       0.150s     1.94x  2 processes, one countdown(10,000,000) each
io-single           0.501s     1.00x  2 waits of 0.25s, sequential, one thread
io-threads          0.251s     2.00x  2 threads, one 0.25s wait each
```

Two threads, two cores, and still ~1.0x on CPU-bound work — that is the GIL. The race section then shows *why* CPython kept it:

```text
start list [1, 2, 3]; t1 appends 4, t2 pops last
  t1 then t2 -> [1, 2, 3]
  t2 then t1 -> [1, 2, 4]

lost-update demo (2 threads x 20,000 increments):
  no lock   : expected 40,000, observed 20,000, lost 20,000
  with lock : expected 40,000, observed 40,000, lost 0
```

## Trying it without the GIL (free-threaded Python)

On a free-threaded build, the exact same `run_demo.py` reports `GIL: DISABLED` and `cpu-threads` scales like `cpu-processes` — threads finally run Python bytecode on multiple cores at once.

Getting a free-threaded interpreter:

- **python.org installers** (3.13+): tick the *"free-threaded binaries"* option during install; the binary is `python3.13t` / `python3.14t`.
- **uv**: `uv python install 3.14t` then `uv run --python 3.14t run_demo.py`.
- **pyenv**: `pyenv install 3.14t-dev` (or a released `3.14t` version).

Useful switches on those builds:

```bash
python3.14t run_demo.py              # GIL off (default on the t-build)
PYTHON_GIL=1 python3.14t run_demo.py # force the GIL back ON for comparison
python3.14t -X gil=0 run_demo.py     # explicit, same as the default
```

Expected shape of the table per interpreter (2 workers, 2+ cores):

| Scenario | 3.10–3.14 regular (GIL on) | 3.13t/3.14t (GIL off) |
|---|---|---|
| `cpu-threads` vs `cpu-single` | ~1.0x (no gain) | ~2x |
| `cpu-processes` vs `cpu-single` | ~2x | ~2x |
| `io-threads` vs `io-single` | ~2x | ~2x |

The test suite encodes the same expectations: `test_cpu_threads_do_not_beat_single_thread_under_gil` runs on GIL builds, while `test_cpu_threads_scale_without_gil` is skipped unless `sys._is_gil_enabled()` returns `False`.

## FAQ the demos answer

**Why did Python keep a suboptimal lock for 30+ years?** Thread safety. Threads share memory; one big lock made the interpreter's internals (reference counts, list/dict state) safe without fine-grained locking on every object. The race demos show what unsynchronized sharing does. Note the flip side, also demonstrated: the GIL serializes *bytecode instructions*, not your compound operations — your own read-modify-write sequences need locks either way.

**If multiprocessing works, why not always use it?** Processes are isolated — they cannot share objects directly the way threads do. You pay for inter-process communication (pipes, queues, shared memory), serialization, and per-process interpreter startup (visible in `cpu-processes` at small `--n`).

**Does the GIL hurt I/O-bound programs?** Mostly no: blocking calls release the GIL, which is why `io-threads` gets a full 2x even on a GIL build.

## References

- [PEP 703 — Making the Global Interpreter Lock Optional in CPython](https://peps.python.org/pep-0703/)
- [PEP 779 — Criteria for supported status for free-threaded Python](https://peps.python.org/pep-0779/)
- [Python 3.13 release notes: free-threaded CPython](https://docs.python.org/3/whatsnew/3.13.html#free-threaded-cpython)
- [Python 3.14 release notes: free-threaded mode officially supported](https://docs.python.org/3/whatsnew/3.14.html)
- [Python HOWTO: Free-threading](https://docs.python.org/3/howto/free-threading-python.html)
- [`threading`](https://docs.python.org/3/library/threading.html) and [`multiprocessing`](https://docs.python.org/3/library/multiprocessing.html) docs
- [py-free-threading.github.io](https://py-free-threading.github.io/) — ecosystem compatibility tracker
