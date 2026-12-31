"""Deterministic, UTF-8 experiment records shared by the new studies."""
from __future__ import annotations

import gzip
from hashlib import sha256
import json
from pathlib import Path


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest(value) -> str:
    return sha256(encode(value)).hexdigest()


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       indent=2) + "\n").encode("utf-8")


def create(path, payload):
    with Path(path).open("xb") as file:
        file.write(payload)


def store(path, value):
    create(path, json_bytes(value))


def check(path, payload):
    if Path(path).read_bytes() != payload:
        raise ValueError(f"{Path(path).name} differs from replay")


def write_log(path, rows):
    with Path(path).open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw,
                                                    mode="wb", mtime=0) as out:
        for row in rows:
            out.write(encode(row) + b"\n")


def read_log(path, *, limit=1048576):
    with gzip.open(path, "rb") as handle:
        while True:
            line = handle.readline(limit + 1)
            if not line:
                break
            if len(line) > limit:
                raise ValueError("record too large")
            row = json.loads(line)
            if not isinstance(row, dict) or encode(row) + b"\n" != line:
                raise ValueError("noncanonical record")
            yield row


def manifest(folder, protocol, filenames):
    # Only caller-defined names are read, never paths from a manifest.
    return {"protocol": protocol, "sha256": {
        name: sha256((Path(folder) / name).read_bytes()).hexdigest()
        for name in filenames
    }}
