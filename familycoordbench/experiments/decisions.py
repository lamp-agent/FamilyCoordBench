"""Bound, resumable decisions for policies that react to live observations."""

from __future__ import annotations

import json
from collections import Counter

from ..records import check, digest, encode, json_bytes, store
from .runtime import validate_metadata, validate_record


class ChoiceLog:
    """Within one experiment and checkpoint, score an identical prompt and menu once."""

    def __init__(self, root, model, runtime, *, plan, settings):
        self.model, self.runtime = model, runtime
        folder = root / model
        self.log = folder / "decisions.jsonl"
        if runtime is not None:
            validate_metadata(runtime.metadata)
            if any(runtime.metadata[k] != v for k, v in dict(model=model, **settings).items()):
                raise ValueError("runtime differs from the expected model or budget")
        if not folder.exists() and runtime is not None:
            folder.mkdir()
            store(folder / "metadata.json", runtime.metadata)
            self.log.touch(exist_ok=False)
        self.meta = json.loads((folder / "metadata.json").read_bytes())
        validate_metadata(self.meta)
        check(folder / "metadata.json", json_bytes(self.meta))
        if any(self.meta[k] != v for k, v in dict(model=model, **settings).items()):
            raise ValueError("unexpected model or budget")
        if runtime and encode(self.meta) != encode(runtime.metadata):
            raise ValueError("inconsistent runtime")
        self.binding = digest([plan, self.meta])
        self.lines = self.log.read_bytes().splitlines(keepends=True)
        self.table = {}
        self.counts = Counter()

    def choose(self, prompt, labels):
        key = digest(prompt)
        self.counts["decisions"] += 1
        if (key, labels) in self.table:
            self.counts["reused"] += 1
            return self.table[key, labels]
        index = len(self.table)
        if index < len(self.lines):
            line = self.lines[index]
            output = json.loads(line)["record"]
            if encode(dict(run_sha256=self.binding, prompt=key, labels=labels, record=output)) + b"\n" != line:
                raise ValueError("wrong decision schedule or model")
        elif self.runtime is not None:
            output = self.runtime.choose(*prompt, labels=labels)
            validate_record(output, *prompt, labels=labels, metadata=self.meta)
            with self.log.open("ab") as dest:
                dest.write(encode(dict(run_sha256=self.binding, prompt=key, labels=labels, record=output)) + b"\n")
            if index % 25 == 0:
                print(self.model, index + 1, "distinct calls", flush=True)
        else:
            raise ValueError("missing inference")
        validate_record(output, *prompt, labels=labels, metadata=self.meta)
        self.counts.update(
            calls=1,
            input_tokens=output["input_tokens"],
            output_tokens=output["output_tokens"],
            latency_us=round(1000 * output["latency_ms"]),
        )
        self.table[key, labels] = output["choice"]
        return output["choice"]

    def complete(self):
        if len(self.lines) > len(self.table):
            raise ValueError("extra inference after terminal state")
