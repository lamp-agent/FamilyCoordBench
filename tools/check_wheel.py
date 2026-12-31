"""Build from a local wheelhouse, install, and replay outside the checkout."""
from __future__ import annotations

import argparse
from email.parser import BytesParser
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import venv
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
BACKEND = "setuptools-84.2.1-py3-none-any.whl"
BACKEND_SHA256 = "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"
LICENSES = ("LICENSE", "LICENSE-DATA", "LICENSING.md")
RESOURCES = ("fcb/arena/practice.html", "fcb/relay/voices.json")


def stage(source: Path) -> set[str]:
    """Copy only build inputs. Keep setuptools' build and egg-info outside the checkout."""
    payload = set(RESOURCES)
    for name in ("familycoordbench", "fcb"):
        for file in (ROOT / name).rglob("*.py"):
            if (file.parent / "__init__.py").is_file():
                payload.add(file.relative_to(ROOT).as_posix())
    for name in sorted(payload | {"pyproject.toml", "README.md", "MANIFEST.in", *LICENSES}):
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return payload


def check_contents(wheel: Path, source: Path, expected: set[str]) -> None:
    with ZipFile(wheel) as archive:
        info = wheel.name.removesuffix("-py3-none-any.whl") + ".dist-info"
        metadata = BytesParser().parsebytes(archive.read(f"{info}/METADATA"))
        if (metadata["Requires-Python"] != ">=3.10" or metadata["Requires-Dist"]
                or metadata["License-Expression"] != "MIT AND CC-BY-4.0"):
            raise ValueError("unexpected Python, dependencies or license in wheel metadata")
        files = {name: name for name in expected}
        files.update({f"{info}/licenses/{name}": name for name in LICENSES})
        allowed = set(files) | {f"{info}/{name}" for name in (
            "METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")}
        names = archive.namelist()
        if len(names) != len(set(names)) or set(names) != allowed:
            raise ValueError(f"duplicate, missing or unexpected wheel files: {set(names) ^ allowed}")
        for name, original in files.items():
            if archive.read(name) != (source / original).read_bytes():
                raise ValueError(f"changed file in wheel: {name}")


def check(wheelhouse: Path, out: Path | None) -> None:
    backend = wheelhouse / BACKEND
    if not backend.is_file() or hashlib.sha256(backend.read_bytes()).hexdigest() != BACKEND_SHA256:
        raise ValueError(f"missing or mismatched {backend}. See docs/installation.md")
    with tempfile.TemporaryDirectory(prefix="fcb-wheel-") as tmp:
        work = Path(tmp).resolve()
        source, packages, env = work / "source", work / "packages", work / "venv"
        packages.mkdir()
        shutil.copyfile(backend, packages / BACKEND)
        payload = stage(source)
        venv.EnvBuilder(with_pip=True).create(env)
        scripts = env / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = scripts / ("python" + suffix)
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
        clean.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PYTHONNOUSERSITE="1")
        # ZIP's earliest timestamp keeps the wall clock out of the wheel's digest.
        clean.setdefault("SOURCE_DATE_EPOCH", "315532800")

        def run(*args):
            subprocess.run(args, cwd=work, env=clean, check=True)

        pip = [python, "-I", "-m", "pip", "--disable-pip-version-check", "--no-cache-dir"]
        offline = ["--no-deps", "--no-index", "--find-links", packages]
        run(*pip, "wheel", *offline, "--wheel-dir", work, source)
        wheel, = work.glob("familycoordbench-*-py3-none-any.whl")
        check_contents(wheel, source, payload)
        run(*pip, "install", *offline, wheel)
        run(python, "-I", "-c", """
from importlib.metadata import version
from importlib.resources import files
from familycoordbench import __version__
from fcb.relay.protocol import voices
assert version("familycoordbench") == __version__
assert voices() and files("fcb.arena").joinpath("practice.html").read_bytes()
""")
        run(python, "-I", "-m", "fcb", "--help")
        cli = scripts / ("familycoordbench" + suffix)
        run(cli, "--version")
        run(cli, "evaluate", "run", "--rule", "cautious", "--out", work / "cohort")
        run(cli, "evaluate", "verify", work / "cohort")
        run(cli, "contingency", "run", "--out", work / "forecasts")
        run(cli, "contingency", "verify", work / "forecasts")
        run(cli, "run", "--days", "7", "--language", "en", "--out", work / "household")
        run(cli, "verify", work / "household")
        joint = scripts / ("familycoordbench-joint" + suffix)
        run(joint, "run", "--out", work / "joint")
        run(joint, "verify", work / "joint")
        timing = scripts / ("familycoordbench-timing" + suffix)
        run(timing, "run", "--out", work / "timing")
        run(timing, "verify", work / "timing")
        if out is not None:
            out.mkdir(parents=True, exist_ok=True)
            with (out / wheel.name).open("xb") as handle:
                handle.write(wheel.read_bytes())
        print(f"Verified {wheel.name}  sha256={hashlib.sha256(wheel.read_bytes()).hexdigest()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, required=True, help=f"directory containing {BACKEND}")
    parser.add_argument("--out", type=Path, help="keep the verified wheel here without overwriting one")
    args = parser.parse_args()
    try:
        check(args.wheelhouse, args.out)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
