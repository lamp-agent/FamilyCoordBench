"""Describe the local CPU inference stack without reading prompts or model weights."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[1] / ".local/packages"
DEPENDENCIES = (
    "llama-cpp-python",
    "numpy",
    "typing-extensions",
    "diskcache",
    "jinja2",
    "markupsafe",
)
LIBRARIES = ("llama", "ggml", "ggml-base", "ggml-cpu")
FEATURES = (
    "SSE3",
    "SSSE3",
    "AVX",
    "AVX2",
    "AVX512",
    "F16C",
    "FMA",
    "BMI2",
    "LLAMAFILE",
    "OPENMP",
    "REPACK",
)


def _thread_count(name):
    value = os.environ.get(name)
    if value is None:
        return None
    return int(value) if re.fullmatch("[1-9][0-9]{0,4}", value) else "other"


def _native(folder, system):
    fmt = {"Windows": "{}.dll", "Linux": "lib{}.so"}.get(system)
    if fmt is None:
        raise ValueError("this CPU comparison supports Windows and Linux")
    return {
        name: sha256((folder / fmt.format(name)).read_bytes()).hexdigest()
        for name in LIBRARIES
    }


def record():
    # Match the import preference used by experiments.runtime in a fresh process.
    local = PACKAGES.is_dir()
    if local:
        sys.path.insert(0, str(PACKAGES))
    try:
        import llama_cpp
        import numpy

        packages = {k: version(k) for k in DEPENDENCIES}
    finally:
        if local:
            sys.path.remove(str(PACKAGES))
    if (
        packages["llama-cpp-python"] != llama_cpp.__version__
        or packages["numpy"] != numpy.__version__
    ):
        raise ValueError("loaded modules and distribution metadata disagree")
    flags = set(
        re.findall(
            r"([A-Z0-9_]+)\s*=\s*1\b",
            llama_cpp.llama_print_system_info().decode("ascii"),
        )
    )
    system = platform.system()
    return {
        "protocol": "fcb-cpu-stack/1",
        "platform": system,
        "machine": platform.machine(),
        "python": platform.python_version(),
        "packages": packages,
        "features": sorted(flags.intersection(FEATURES)),
        "thread_limits": {
            k: _thread_count(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")
        },
        "native_sha256": _native(Path(llama_cpp.__file__).parent / "lib", system),
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    dest = cli.add_mutually_exclusive_group()
    dest.add_argument("--out", type=Path, help="save the current stack to a new file")
    dest.add_argument(
        "--verify", type=Path, help="compare this installation to a saved record"
    )
    args = cli.parse_args(argv)
    try:
        data = (
            json.dumps(record(), indent=2, sort_keys=True, allow_nan=False) + "\n"
        ).encode()
        if args.out:
            with args.out.open("xb") as f:
                f.write(data)
        elif args.verify:
            if args.verify.read_bytes() != data:
                raise ValueError("CPU stack differs, run without arguments to inspect")
        else:
            print(data.decode(), end="")
            return
        print(sha256(data).hexdigest())
    except (ImportError, OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
