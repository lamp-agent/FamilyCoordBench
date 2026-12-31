"""Inspect pinned GGUF files offline. Only 'download' can contact Hugging Face."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from familycoordbench.experiments import checkpoints, runtime


# Relay recorded runtime paths and digests. Only these upstream names and sizes
# are absent from the runtime pins. In particular, model.gguf is a local name.
RELAY = {
    "qwen05": ("qwen2.5-0.5b-instruct-q4_k_m.gguf", 491400032),
    "smol17": ("smollm2-1.7b-instruct-q4_k_m.gguf", 1055609536),
    "qwen3b": ("qwen2.5-3b-instruct-q4_k_m.gguf", 2104932768),
}
# Fixed Hub delivery hosts. See https://huggingface.co/.well-known/meta.json.
DELIVERY = {
    "cas-bridge.xethub.hf.co", "transfer.xethub.hf.co", "transfer.xethub-eu.hf.co",
    "cdn-lfs.huggingface.co", "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
    "aws.cdn.hf.co", "us.aws.cdn.hf.co", "us-east-1.aws.cdn.hf.co", "us-west-2.aws.cdn.hf.co",
    "eu-west-3.aws.cdn.hf.co", "ap-southeast-1.aws.cdn.hf.co", "us.gcp.cdn.hf.co",
    "us-east1.us.gcp.cdn.hf.co", "us-central1.us.gcp.cdn.hf.co", "us-west4.us.gcp.cdn.hf.co",
    "europe-west4.us.gcp.cdn.hf.co", "asia-southeast1.us.gcp.cdn.hf.co",
}
BLOCK = 1024 * 1024


class WeightError(ValueError):
    """A message safe to display without local paths or signed URLs."""


class Interrupted(WeightError):
    """A transient download failure."""


def catalog():
    files = dict(RELAY)
    for alias, _, _, filename, size, _, _ in checkpoints.FILES:
        files[alias] = filename, size
    rows = {}
    for alias in checkpoints.GGUF:
        pin = runtime._gguf_spec(alias, None)
        filename, size = files[alias]
        rows[alias] = dict(alias=alias, **pin, filename=filename, bytes=size)
    return rows


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _target(root, pin, create):
    # Refuse traversal, network shares, symlinks and Windows junctions.
    win = PureWindowsPath(root)
    if (".." in win.parts or win.drive.startswith("\\\\") or (win.drive and not win.root)
            or not re.fullmatch(r"(?:[A-Za-z0-9][\w.+-]*/)*[A-Za-z0-9][\w.+-]*\.gguf",
                                pin["file"], re.ASCII)):
        raise WeightError("unsafe weights path")
    path = root.absolute() / pin["file"]
    for directory in reversed(path.parents):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            if not create:
                raise WeightError("missing weights directory") from None
            directory.mkdir(exist_ok=True)
            info = directory.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise WeightError("expected an ordinary directory without links")
    return path


def _verified(path, pin):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if _linked(info) or not stat.S_ISREG(info.st_mode):
        raise WeightError("expected an ordinary file without links")
    if info.st_size != pin["bytes"]:
        raise WeightError("file size differs from the pin")
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(BLOCK), b""):
            digest.update(block)
    if digest.hexdigest() != pin["sha256"]:
        raise WeightError("SHA-256 differs from the pin")
    return True


def _network(call, *args):
    try:
        return call(*args)
    except (OSError, HTTPException):
        raise Interrupted("transfer interrupted") from None


@contextmanager
def _response(pin):
    # No proxy discovery, cookie jar, token lookup, user-supplied URL or request body.
    host = "huggingface.co"
    path = f"/{pin['source']}/resolve/{pin['revision']}/{pin['filename']}"
    for _ in range(4):
        with closing(HTTPSConnection(host, timeout=60)) as conn:
            _network(conn.request, "GET", path)
            with closing(_network(conn.getresponse)) as reply:
                if reply.status in (301, 302, 303, 307, 308):
                    url = urlsplit(reply.getheader("Location", ""))
                    if (url.scheme != "https" or url.netloc not in DELIVERY or url.fragment
                            or not url.path.startswith("/") or url.path.startswith("//")):
                        raise WeightError("unexpected download redirect")
                    host = url.netloc
                    path = url.path + ("?" + url.query if url.query else "")
                    continue
                if reply.status in (408, 429, 500, 502, 503, 504):
                    raise Interrupted(f"temporary HTTP {reply.status}")
                if reply.status != 200:
                    raise WeightError(f"download failed with HTTP {reply.status}")
                length = reply.getheader("Content-Length")
                if length is not None and length != str(pin["bytes"]):
                    raise WeightError("unexpected download size")
                yield reply
                return
    raise WeightError("too many redirects")


def _download(path, pin):
    # Keep partial bytes out of the runtime path. Publishing via a hard link
    # fails atomically if another process created the destination meanwhile.
    output = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False)
    partial = Path(output.name)
    try:
        with output, _response(pin) as reply:
            remaining = pin["bytes"]
            while block := _network(reply.read, min(BLOCK, remaining + 1)):
                remaining -= len(block)
                if remaining < 0:
                    raise WeightError("download exceeds expected size")
                output.write(block)
            if remaining:
                raise Interrupted("incomplete download")
        if not _verified(partial, pin):
            raise WeightError("temporary file missing")
        os.link(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def ensure(root, alias, *, download=False):
    pin = catalog().get(alias)
    if pin is None:
        raise WeightError("unknown model alias")
    path = _target(Path(root), pin, download)
    if _verified(path, pin):
        return "verified"
    if not download:
        raise WeightError("missing file")
    try:
        _download(path, pin)
    except Interrupted:
        time.sleep(1)
        _download(path, pin)
    return "downloaded"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("list", help="show the public file pins as JSON (default)")
    pins = catalog()
    for action in ("verify", "download"):
        command = commands.add_parser(action, allow_abbrev=False)
        command.add_argument("--model", choices=tuple(pins), action="append", required=True,
                             help="select one alias, repeat for additional files")
        command.add_argument("--weights", type=Path, default=runtime.LOCAL,
                             help="local weights root (default: checkout's .local directory)")
    args = parser.parse_args(argv)
    if args.action in (None, "list"):
        print(json.dumps(list(pins.values()), indent=2))
        return 0
    failed = False
    for alias in dict.fromkeys(args.model):
        pin = pins[alias]
        try:
            status = ensure(args.weights, alias, download=args.action == "download")
            print(f"{alias} {status} {pin['bytes']} bytes sha256={pin['sha256']}", flush=True)
        except KeyboardInterrupt:
            print(f"{alias}: cancelled", file=sys.stderr)
            return 130
        except (ValueError, OSError, HTTPException) as exc:
            failed = True
            reason = str(exc) if isinstance(exc, WeightError) else "file or transfer error"
            print(f"{alias}: {reason}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
