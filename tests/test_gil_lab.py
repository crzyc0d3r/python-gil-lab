"""Tests for gil_lab. Standard-library ``unittest`` only.

Everything here passes on a regular (GIL) CPython. The one free-threaded
expectation — CPU-bound threads actually scaling — is skipped unless the
suite runs on a build with the GIL disabled (PEP 703, Python 3.13t+).

Run with:  python -m unittest discover -s tests -v
"""

import json
import sys
import unittest

from gil_lab import benchmarks, gil_info, race_condition, workloads

# Small sizes so the whole suite stays fast.
TINY_N = 200_000
TINY_IO = 0.02
TINY_ITER = 2_000

GIL_ON = gil_info.gil_enabled()


class WorkloadTests(unittest.TestCase):
    def test_countdown_counts_to_zero(self):
        self.assertEqual(workloads.countdown(10), 0)
        self.assertEqual(workloads.countdown(0), 0)

    def test_simulated_io_returns_duration(self):
        self.assertEqual(workloads.simulated_io(0.0), 0.0)


class GilInfoTests(unittest.TestCase):
    def test_gil_enabled_is_bool(self):
        self.assertIsInstance(gil_info.gil_enabled(), bool)

    def test_probe_agreement(self):
        """Without the 3.13+ probe, the GIL must be reported as enabled."""
        if not hasattr(sys, "_is_gil_enabled"):
            self.assertTrue(gil_info.gil_enabled())

    def test_collect_snapshot(self):
        info = gil_info.collect()
        self.assertGreaterEqual(info.cpu_count, 1)
        self.assertGreater(info.switch_interval_s, 0)
        self.assertEqual(info.gil_probe_available, hasattr(sys, "_is_gil_enabled"))
        # Snapshot must be JSON-serializable (used by run_demo --json).
        json.dumps(info.to_dict())

    def test_format_report_mentions_gil(self):
        report = gil_info.format_report(gil_info.collect())
        self.assertIn("GIL", report)
        self.assertIn("Interpreter", report)


class BenchmarkTests(unittest.TestCase):
    def test_suite_runs_and_reports(self):
        results = benchmarks.run_suite(
            n=TINY_N, io_seconds=TINY_IO, workers=2, include_processes=True
        )
        names = [r.name for r in results]
        self.assertEqual(
            names,
            ["cpu-single", "cpu-threads", "cpu-processes", "io-single", "io-threads"],
        )
        for r in results:
            self.assertGreater(r.seconds, 0.0, r.name)
        json.dumps([r.to_dict() for r in results])

    def test_suite_can_skip_processes(self):
        results = benchmarks.run_suite(
            n=TINY_N, io_seconds=TINY_IO, workers=2, include_processes=False
        )
        self.assertNotIn("cpu-processes", [r.name for r in results])

    def test_format_table_lists_every_scenario(self):
        results = benchmarks.run_suite(
            n=TINY_N, io_seconds=TINY_IO, workers=2, include_processes=False
        )
        table = benchmarks.format_table(results)
        for r in results:
            self.assertIn(r.name, table)
        self.assertIn("speedup", table)

    def test_io_threads_overlap_even_with_gil(self):
        """time.sleep releases the GIL, so two 50 ms waits in two threads
        must finish well before the 100 ms a sequential run needs."""
        elapsed = benchmarks.io_multi_thread(seconds=0.05, workers=2)
        self.assertLess(elapsed, 0.09)

    @unittest.skipUnless(GIL_ON, "only meaningful while the GIL is enabled")
    def test_cpu_threads_do_not_beat_single_thread_under_gil(self):
        """The headline GIL effect: two CPU-bound threads take about as long
        as one thread doing the work twice (generous margin for CI noise)."""
        single = benchmarks.cpu_single_thread(n=1_000_000, calls=2)
        threaded = benchmarks.cpu_multi_thread(n=1_000_000, workers=2)
        self.assertGreater(threaded, single * 0.5)

    @unittest.skipUnless(
        not GIL_ON, "requires a free-threaded (PEP 703) build with the GIL disabled"
    )
    def test_cpu_threads_scale_without_gil(self):
        """On 3.13t/3.14t with the GIL off, two threads should clearly beat
        the sequential arrangement of the same work."""
        single = benchmarks.cpu_single_thread(n=4_000_000, calls=2)
        threaded = benchmarks.cpu_multi_thread(n=4_000_000, workers=2)
        self.assertLess(threaded, single * 0.75)


class RaceConditionTests(unittest.TestCase):
    def test_ordered_outcomes_differ(self):
        t1_first = race_condition.run_ordered(("t1", "t2"))
        t2_first = race_condition.run_ordered(("t2", "t1"))
        self.assertEqual(t1_first, [1, 2, 3])
        self.assertEqual(t2_first, [1, 2, 4])
        self.assertNotEqual(t1_first, t2_first)

    def test_concurrent_trials_tally_all_runs(self):
        trials = 10
        outcomes = race_condition.run_concurrent_trials(trials)
        self.assertEqual(sum(outcomes.values()), trials)
        for observed in outcomes:
            self.assertIn(observed, ("[1, 2, 3]", "[1, 2, 4]"))

    def test_locked_counter_is_exact(self):
        result = race_condition.count_with_threads(
            iterations=TINY_ITER, workers=2, use_lock=True
        )
        self.assertEqual(result["observed"], result["expected"])
        self.assertEqual(result["lost"], 0)

    def test_unsafe_counter_never_overcounts(self):
        result = race_condition.count_with_threads(
            iterations=TINY_ITER, workers=2, use_lock=False
        )
        self.assertLessEqual(result["observed"], result["expected"])
        # Both threads ran to completion; even with heavy clobbering the
        # counter cannot plausibly end below half of one thread's share.
        self.assertGreaterEqual(result["observed"], TINY_ITER // 2)

    def test_unsafe_counter_typically_loses_updates(self):
        """With a forced yield between read and write, lost updates are all
        but guaranteed on any build; retry a few times to keep this stable."""
        for _ in range(5):
            result = race_condition.count_with_threads(
                iterations=TINY_ITER, workers=2, use_lock=False, yield_between=True
            )
            if result["lost"] > 0:
                return
        self.fail("no lost updates observed in 5 attempts (extremely unlikely)")


if __name__ == "__main__":
    unittest.main()
