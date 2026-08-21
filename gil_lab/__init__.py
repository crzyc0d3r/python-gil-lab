"""gil_lab: small, stdlib-only demos that make Python's GIL visible.

Modules:
    workloads       CPU-bound and I/O-bound functions used by every demo.
    gil_info        Which interpreter is this, and is the GIL on right now?
    benchmarks      Single-thread vs. multi-thread vs. multi-process timings.
    race_condition  Why the GIL exists: shared mutable state and lost updates.
"""

__all__ = ["workloads", "gil_info", "benchmarks", "race_condition"]
__version__ = "1.0.0"
