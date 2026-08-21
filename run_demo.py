#!/usr/bin/env python3
"""Run the full GIL walkthrough: detect the interpreter, benchmark the three
classic scenarios (single-thread / multi-thread / multi-process), show the
I/O-bound contrast, then demonstrate the race conditions the GIL was built
to paper over.

Usage:
    python run_demo.py                 # quick defaults, a few seconds total
    python run_demo.py --n 30000000    # heavier CPU workload
    python run_demo.py --json results/run.json
    python3.14t run_demo.py            # on a free-threaded build

The multiprocessing scenario requires the ``if __name__ == "__main__"``
guard below: with the ``spawn`` start method (default on Windows/macOS)
worker processes re-import this file.
"""

import argparse
import json
import os
import sys

from gil_lab import benchmarks, gil_info, race_condition
from gil_lab.workloads import DEFAULT_IO_SECONDS, DEFAULT_N


def _section(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Make Python's GIL visible with quick benchmarks and race demos."
    )
    parser.add_argument(
        "--n", type=int, default=DEFAULT_N,
        help=f"loop count for the CPU-bound countdown (default: {DEFAULT_N:,})",
    )
    parser.add_argument(
        "--io-seconds", type=float, default=DEFAULT_IO_SECONDS,
        help=f"duration of one simulated I/O wait in seconds (default: {DEFAULT_IO_SECONDS})",
    )
    parser.add_argument(
        "--workers", type=int, default=2,
        help="threads/processes per scenario (default: 2, as in the classic demo)",
    )
    parser.add_argument(
        "--iterations", type=int, default=20_000,
        help="increments per thread in the lost-update demo (default: 20,000)",
    )
    parser.add_argument(
        "--trials", type=int, default=20,
        help="concurrent trials for the list race demo (default: 20)",
    )
    parser.add_argument(
        "--skip-processes", action="store_true",
        help="skip the multiprocessing scenario (useful on constrained sandboxes)",
    )
    parser.add_argument(
        "--json", metavar="PATH", default=None,
        help="also write all results as JSON to PATH",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    # ---- 1. Which interpreter are we on? --------------------------------
    _section("1) Interpreter report")
    info = gil_info.collect()
    print(gil_info.format_report(info))

    # ---- 2. CPU-bound + I/O-bound benchmarks ----------------------------
    _section("2) Same work, three arrangements (plus the I/O contrast)")
    results = benchmarks.run_suite(
        n=args.n,
        io_seconds=args.io_seconds,
        workers=args.workers,
        include_processes=not args.skip_processes,
    )
    print(benchmarks.format_table(results))

    print()
    if info.gil_enabled:
        print("Reading the table (GIL is ON):")
        print("  - cpu-threads ~= cpu-single: threads exist, but the GIL lets only")
        print("    ONE of them execute Python bytecode at a time. No speedup.")
        print("  - cpu-processes < cpu-single: each process has its own interpreter")
        print("    and its own GIL, so cores are actually used in parallel.")
        print("  - io-threads < io-single: blocking calls release the GIL, so")
        print("    threads still help for I/O-bound work.")
    else:
        print("Reading the table (GIL is OFF - free-threaded build):")
        print("  - cpu-threads should now scale like cpu-processes: threads run")
        print("    Python bytecode on multiple cores simultaneously (PEP 703).")
        print("  - Single-threaded code pays a modest overhead on these builds.")

    # ---- 3. Why the GIL existed: races on shared state ------------------
    _section("3) Why a GIL at all? Shared state + threads = races")
    first = race_condition.run_ordered(("t1", "t2"))
    second = race_condition.run_ordered(("t2", "t1"))
    print(f"start list {list(race_condition.START)!r}; t1 appends 4, t2 pops last")
    print(f"  t1 then t2 -> {first!r}")
    print(f"  t2 then t1 -> {second!r}")
    outcomes = race_condition.run_concurrent_trials(args.trials)
    print(f"  {args.trials} concurrent trials -> outcomes {outcomes}")
    print("  Same code, different answers: the timing of the threads decides.")

    print()
    unsafe = race_condition.count_with_threads(
        iterations=args.iterations, workers=args.workers, use_lock=False
    )
    locked = race_condition.count_with_threads(
        iterations=args.iterations, workers=args.workers, use_lock=True
    )
    print(f"lost-update demo ({args.workers} threads x {args.iterations:,} increments):")
    print(f"  no lock   : expected {unsafe['expected']:,}, observed "
          f"{unsafe['observed']:,}, lost {unsafe['lost']:,}")
    print(f"  with lock : expected {locked['expected']:,}, observed "
          f"{locked['observed']:,}, lost {locked['lost']:,}")
    print("  The GIL serializes bytecode instructions, NOT whole read-modify-write")
    print("  sequences - your own compound operations need locks either way.")

    # ---- 4. Optional JSON dump ------------------------------------------
    payload = {
        "interpreter": info.to_dict(),
        "benchmarks": [r.to_dict() for r in results],
        "race": {
            "ordered_t1_t2": first,
            "ordered_t2_t1": second,
            "concurrent_outcomes": outcomes,
            "lost_update_unsafe": unsafe,
            "lost_update_locked": locked,
        },
        "args": {
            "n": args.n,
            "io_seconds": args.io_seconds,
            "workers": args.workers,
            "iterations": args.iterations,
            "trials": args.trials,
        },
    }
    if args.json:
        out_dir = os.path.dirname(args.json)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        print(f"\nWrote JSON results to {args.json}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
