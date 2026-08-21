"""Answer two questions: which interpreter is this, and is the GIL on?

Runtime detection relies on ``sys._is_gil_enabled()``, which was added in
Python 3.13 together with the experimental free-threaded build (PEP 703,
"Making the Global Interpreter Lock Optional in CPython"). Python 3.14
promoted free-threaded builds to officially supported (PEP 779).

On interpreters older than 3.13 the probe does not exist, but those
interpreters *always* run with the GIL, so the answer is still known: True.
"""

import os
import platform
import sys
import sysconfig
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class InterpreterInfo:
    """A snapshot of everything GIL-related about the running interpreter."""

    version: str            # e.g. "3.14.0"
    implementation: str     # e.g. "CPython"
    free_threaded_build: bool  # compiled with Py_GIL_DISABLED (a "3.13t"/"3.14t" build)
    gil_enabled: bool       # what this process reports right now
    gil_probe_available: bool  # sys._is_gil_enabled() exists (Python >= 3.13)
    switch_interval_s: float   # how often a GIL build offers to switch threads
    cpu_count: int          # logical CPUs visible to this process

    def to_dict(self) -> dict:
        return asdict(self)


def is_free_threaded_build() -> bool:
    """True when the interpreter binary was compiled with ``Py_GIL_DISABLED``.

    This is a build-time property. Even on a free-threaded build the GIL can
    be switched back on at runtime (``PYTHON_GIL=1`` or ``-X gil=1``), which
    is why :func:`gil_enabled` exists separately.
    """
    return bool(sysconfig.get_config_var("Py_GIL_DISABLED"))


def gil_enabled() -> bool:
    """Is the GIL active in this process right now?

    - Python <= 3.12: the probe does not exist, but the GIL is always on.
    - Python >= 3.13, regular build: the probe exists and returns True.
    - Free-threaded build (3.13t / 3.14t): returns False, unless the GIL was
      re-enabled via ``PYTHON_GIL=1`` / ``-X gil=1`` or by importing a C
      extension module that does not declare free-threading support.
    """
    probe = getattr(sys, "_is_gil_enabled", None)
    if probe is None:
        return True
    return bool(probe())


def collect() -> InterpreterInfo:
    """Gather the full interpreter snapshot."""
    return InterpreterInfo(
        version=platform.python_version(),
        implementation=platform.python_implementation(),
        free_threaded_build=is_free_threaded_build(),
        gil_enabled=gil_enabled(),
        gil_probe_available=hasattr(sys, "_is_gil_enabled"),
        switch_interval_s=sys.getswitchinterval(),
        cpu_count=os.cpu_count() or 1,
    )


def format_report(info: InterpreterInfo) -> str:
    """Render the snapshot as a small human-readable block."""
    if info.gil_enabled and not info.gil_probe_available:
        gil_line = "enabled (always, on Python <= 3.12)"
    elif info.gil_enabled:
        gil_line = "enabled"
    else:
        gil_line = "DISABLED (free-threaded execution)"

    build_line = (
        "free-threaded (compiled with Py_GIL_DISABLED)"
        if info.free_threaded_build
        else "standard (GIL is part of the build)"
    )
    lines = [
        f"Interpreter : {info.implementation} {info.version}",
        f"Build       : {build_line}",
        f"GIL         : {gil_line}",
        f"Switch every: {info.switch_interval_s * 1000:.1f} ms "
        "(sys.getswitchinterval; only meaningful while the GIL is on)",
        f"CPU cores   : {info.cpu_count}",
    ]
    return "\n".join(lines)
