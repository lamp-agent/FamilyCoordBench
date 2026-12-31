"""Prepare, measure and replay the public CPU studies without changing a reference run."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import zlib

from . import contacts, instructions, intentions, pipeline, recovery, repeat
from .checkpoints import GGUF
from ..analysis import reader_effects
from ..records import check, create, digest, json_bytes

STUDIES = {
    "instructions": instructions,
    "intentions": intentions,
    "recovery": recovery,
    "contacts": contacts,
    "pipeline": pipeline,
    "reader-effects": reader_effects,
}
LIVE = ("instructions", "intentions", "recovery", "contacts")


def design(root, *, pilot=False):
    """No model calls. Compare complete plans, rerun controls and optionally check pilot rows."""
    root = Path(root)
    fingerprints = {}
    for name, module in STUDIES.items():
        expected = module.plan()
        check(root / name / "plan.json", json_bytes(expected))
        fingerprints[name] = digest(expected)
    recovery._check_plan(root / "recovery")
    if pilot:
        counts = repeat.verify_pilot(root / "instruction-pilot")
        if any(n != instructions.plan()["trials"] for n in counts.values()):
            raise ValueError("incomplete pilot")
    return fingerprints


def prepare(root):
    root = Path(root)
    root.mkdir(parents=True)
    for name, module in STUDIES.items():
        module.prepare(root / name)
    return design(root)


def collect(root, model):
    """A single checkpoint, one model in memory at a time. No model downloads."""
    root = Path(root)
    if model not in GGUF:
        raise ValueError("unknown model")
    design(root)
    for name in LIVE:
        module = STUDIES[name]
        path = root / name
        if model not in module.plan()["models"]:
            continue
        if (path / "manifest.json").exists():
            module.finalize(path, verify=True)
        else:
            module.collect(path, model)


def _options(root, name):
    if name == "pipeline":
        return {"sources": root}
    if name == "reader-effects":
        return {"archive": root / "pipeline", "sources": root}
    return {}


def _seal_one(root, name):
    """Build derived outputs in scratch. Never edit a raw log or replace a conflicting file."""
    target, module = root / name, STUDIES[name]
    kwargs = _options(root, name)
    if not (target / "manifest.json").exists():
        with TemporaryDirectory(prefix="fcb-seal-") as tmp:
            scratch = Path(tmp)
            files = ["plan.json"]
            if name == "recovery":
                files.append("controls.jsonl.gz")
            if name in LIVE:
                log = "responses.jsonl" if name in LIVE[:2] else "decisions.jsonl"
                for model in module.plan()["models"]:
                    files.extend((model + "/metadata.json", model + "/" + log))
            for source in files:
                dest = scratch / source
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(target / source, dest)
            module.finalize(scratch, verify=False, **kwargs)
            # Publish the seal last. If interrupted, an exact existing file is reusable.
            manifest = scratch / "manifest.json"
            outputs = [p for p in sorted(scratch.iterdir())
                       if p.is_file() and p.name not in files and p != manifest]
            for path in [*outputs, manifest]:
                out = target / path.name
                if out.exists():
                    check(out, path.read_bytes())
                else:
                    create(out, path.read_bytes())
    module.finalize(target, verify=True, **kwargs)


def finish(root, *, verify):
    root = Path(root)
    design(root)
    for name, module in STUDIES.items():
        if verify:
            module.finalize(root / name, verify=True, **_options(root, name))
        else:
            _seal_one(root, name)
        print(name, "verified", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "verify", "run", "seal", "replay"):
        cmd = commands.add_parser(command)
        cmd.add_argument("root", type=Path)
        if command == "verify":
            cmd.add_argument("--pilot", action="store_true", help="also verify original file-bound rows")
        if command == "run":
            cmd.add_argument("model", choices=GGUF)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            print(prepare(args.root))
        elif args.command == "verify":
            print(design(args.root, pilot=args.pilot))
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            finish(args.root, verify=args.command == "replay")
    except (OSError, ValueError, KeyError, TypeError, EOFError, RuntimeError, zlib.error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
