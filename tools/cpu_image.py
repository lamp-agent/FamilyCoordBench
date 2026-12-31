"""Prepare a verified Linux x86-64 CPU build directory. Only --download contacts publishers."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

# The filenames come from this lock, never from the server or a directory listing.
# Each value holds the byte count, SHA-256 and original download directory.
LOCK = {
    "diskcache-5.6.3-py3-none-any.whl": (
        45_550,
        "5e31b2d5fbad117cc363ebaf6b689474db18a1f6438bc82358b024abd4c2ca19",
        "https://files.pythonhosted.org/packages/3f/27/4570e78fc0bf5ea0ca45eb1de3818a23787af9b390c0b0a0033a1b8236f9/",
    ),
    "jinja2-3.1.6-py3-none-any.whl": (
        134_899,
        "85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67",
        "https://files.pythonhosted.org/packages/62/a1/3d680cbfd5f4b8f15abc1d571870c5fc3e594bb582bc3b64ea099db13e56/",
    ),
    "libgcc-15.2.0-r5.apk": (
        80_348,
        "393dcd32629f06d7d85409c272d142d0c082772d10b87ef55ee82f47de3be637",
        "https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/",
    ),
    "libgomp-15.2.0-r5.apk": (
        153_729,
        "e7204aad00e31d544e0a34eac5a7eb7d3586d2b7b22afd6e5907189c4e0337cc",
        "https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/",
    ),
    "libstdc++-15.2.0-r5.apk": (
        961_295,
        "14c987b556f5385a5db18376e788c75f37d85321b8dc1920d926ea7daac1d6f6",
        "https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/",
    ),
    "llama_cpp_python-0.3.19-cp312-cp312-linux_x86_64.whl": (
        13_459_125,
        "ca1b372a3f5b30dcd0a73179a33b0f675adbb805bc64f6f656f208a71ff631d4",
        "https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/",
    ),
    "markupsafe-3.0.4-cp312-cp312-musllinux_1_2_x86_64.whl": (
        23_048,
        "c9a7f43c0b202b334cc9184af09bb8f21d3a209e038efaf106936fb69e6b026e",
        "https://files.pythonhosted.org/packages/0c/fe/fb1e79be0fea60aa32602ebefc9c35a82bb42b4df157285ab7dfec12341a/",
    ),
    "numpy-2.4.6-cp312-cp312-musllinux_1_2_x86_64.whl": (
        18_368_541,
        "e5805d5a22fd19c8ccff10a9561f9df94436b0545619ea579db2d3c35294bce2",
        "https://files.pythonhosted.org/packages/ef/fc/85b7c4eff9b4966ade25c2273cf7e7012e92366c032058653934b37de044/",
    ),
    "typing_extensions-4.16.0-py3-none-any.whl": (
        45_571,
        "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",
        "https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/",
    ),
}

DOCKERFILE = b"""FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
COPY packages/ /apks/
RUN apk add --no-network --no-cache /apks/*.apk
COPY wheels/ /wheels/
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=6 PYTHONUTF8=1
RUN python -B -m pip install --no-index --no-compile --no-cache-dir --find-links=/wheels llama-cpp-python==0.3.19
USER 65534:65534
RUN python -B -c 'import llama_cpp,numpy;print(llama_cpp.__version__,numpy.__version__,llama_cpp.llama_print_system_info().decode())'
WORKDIR /bench
"""


def plan():
    return {
        "base": DOCKERFILE.splitlines()[0].decode().removeprefix("FROM "),
        "dockerfile_sha256": sha256(DOCKERFILE).hexdigest(),
        "files": {
            name: {"size": size, "sha256": digest, "url": prefix + name}
            for name, (size, digest, prefix) in LOCK.items()
        },
    }


def _relative(name):
    return Path("packages" if name.endswith(".apk") else "wheels", name)


def _read(name, stream):
    size, expected, _ = LOCK[name]
    data = stream.read(size + 1)
    if len(data) != size or sha256(data).hexdigest() != expected:
        raise ValueError(f"size or digest mismatch for {name}")
    return data


def prepare(out, *, local=None, download=False):
    if (local is not None) == download:
        raise ValueError("choose one source")
    if out.exists() or out.is_symlink():
        raise FileExistsError("choose a new directory")
    # Check the entire 33 MB set before writing any build inputs.
    data = {Path("Dockerfile"): DOCKERFILE}
    for name, (_, _, prefix) in LOCK.items():
        if download:
            request = Request(
                prefix + name,
                headers={"User-Agent": "FamilyCoordBench CPU environment"},
            )
            with urlopen(request, timeout=90) as source:
                data[_relative(name)] = _read(name, source)
        else:
            with (local / name).open("rb") as source:
                data[_relative(name)] = _read(name, source)
    out.mkdir(parents=True)
    for path, payload in data.items():
        (out / path).parent.mkdir(exist_ok=True)
        with (out / path).open("xb") as f:
            f.write(payload)
    verify(out)


def verify(folder):
    expected = {
        Path("packages"),
        Path("wheels"),
        Path("Dockerfile"),
        *map(_relative, LOCK),
    }
    if (
        folder.is_symlink()
        or {p.relative_to(folder) for p in folder.rglob("*")} != expected
        or any((folder / p).is_symlink() for p in expected)
    ):
        raise ValueError("unexpected build directory contents")
    if (folder / "Dockerfile").read_bytes() != DOCKERFILE:
        raise ValueError("Dockerfile differs")
    for name in LOCK:
        with (folder / _relative(name)).open("rb") as source:
            _read(name, source)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser(
        "plan", help="list all sources and checksums without downloading"
    )
    make = actions.add_parser("prepare", help="create a new Docker build directory")
    make.add_argument("folder", type=Path)
    source = make.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--local", type=Path, help="directory containing nine downloaded files"
    )
    source.add_argument(
        "--download", action="store_true", help="fetch exactly the files in the plan"
    )
    actions.add_parser(
        "verify", help="check an existing directory offline"
    ).add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.command == "plan":
        print(json.dumps(plan(), sort_keys=True, indent=2))
        return
    try:
        if args.command == "prepare":
            prepare(args.folder, local=args.local, download=args.download)
        else:
            verify(args.folder)
    except (OSError, HTTPException, ValueError) as error:
        parser.error(str(error))
    print(f"Verified Dockerfile and {len(LOCK)} runtime files.")


if __name__ == "__main__":
    main()
