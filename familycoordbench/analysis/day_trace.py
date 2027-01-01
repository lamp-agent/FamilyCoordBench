"""Replay four reader configurations for one matched household day, offline."""

from __future__ import annotations

import argparse
import json
import zlib
from collections import deque
from hashlib import sha256
from pathlib import Path

from ..experiments import instructions, intentions, pipeline
from ..experiments.runtime import prompt_sha256
from ..records import check, digest, encode, json_bytes, manifest, read_log
from ..world.traces import record

PROTOCOL = "fcb-reader-day/0.24.0-draft.1"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _prompts(root, model, language, order):
    """Keep the model's displayed order separate from the service menu."""
    task_index = {}
    addresses = {}
    for title in ("instructions", "intentions"):
        path = root / title / model / "responses.jsonl"
        rows = {}
        for line in path.read_bytes().splitlines():
            item = json.loads(line)
            rec = item["record"]
            address = rec["prompt_sha256"]
            _require(address not in rows, "ambiguous model call")
            rows[address] = rec
        addresses[title] = rows
    for trial in instructions.items():
        lang, _, arrangement, variant = trial["key"]
        if lang != language or arrangement != order or variant < 0:
            continue
        task, detail, *options = trial["prompt"][1].split("\n")
        options = [x[3:] for x in options]
        key = pipeline._key(lang, task, detail, options, order)
        _require(key not in task_index, "ambiguous task prompt")
        task_index[key] = (trial["prompt"], options)
    return task_index, addresses


def _attribute(reading, model, language, order, prompts):
    """Attach a verified saved model call after the scheduler has acted."""
    if reading["reader"] == "rules":
        return
    _require(reading["reader"] == model, "wrong model")
    tasks, addresses = prompts
    if reading["kind"] == "reply":
        prompt = intentions.prompt(language, reading["text"], order)
        study, letters, values = "intentions", intentions.LABELS, intentions.ORDERS[order]
    else:
        key = pipeline._key(language, reading["task"], reading["detail"], reading["options"], order)
        prompt, values = tasks[key]
        study, letters = "instructions", instructions.LABELS
    address = prompt_sha256(*prompt)
    rec = addresses[study][address]
    letter = rec["choice"]
    _require(values[letters.index(letter)] == reading["decision"], "choice differs from displayed menu")
    reading["call"] = {
        "study": study,
        "prompt_sha256": address,
        "system": prompt[0],
        "user": prompt[1],
        "letter": letter,
        "logits": rec["logits"],
    }


class _Observer:
    """Copy the visible inputs to the two readers and forward their decisions unchanged."""

    def __init__(self, policy, arm):
        self.policy = policy
        self.steps = []
        self.seen = 0
        self.replies = deque()
        model, _, component = arm.partition("/")
        self.task_reader = model if component in ("tasks", "both") else "rules"
        self.reply_reader = model if component in ("replies", "both") else "rules"
        self.read, self.interpret = policy.reader, policy.interpret
        policy.reader, policy.interpret = self.task, self.reply

    def act(self, obs):
        self.steps.append([])
        events = obs["events"]
        self.replies.extend(e for e in events[self.seen :] if e["type"] == "reply")
        self.seen = len(events)
        action = self.policy.act(obs)
        _require(not self.replies, "unmatched incoming reply")
        return action

    def task(self, title, detail, options, language):
        choice = self.read(title, detail, options, language)
        self.steps[-1].append(
            {
                "kind": "task",
                "reader": self.task_reader,
                "task": title,
                "detail": detail,
                "options": list(options),
                "decision": choice,
            }
        )
        return choice

    def reply(self, text):
        event = self.replies.popleft()
        _require(event["text"] == text, "wrong incoming reply")
        decision = self.interpret(text)
        self.steps[-1].append(
            {
                "kind": "reply",
                "reader": self.reply_reader,
                "text": text,
                "member": event["member"],
                "received": event["minute"],
                "decision": decision,
            }
        )
        return decision


def _run(row, arm, order, plan, cache, bank, model, prompts):
    policy, readings = pipeline._policy(arm, order, row["language"], cache)
    observer = _Observer(policy, arm)
    trace, env = record(row["home"], 1, observer, last=row["case"], language=row["language"], bank=bank)
    (turn,) = trace["turns"]
    (score,) = env.evaluate()
    (ledger,) = env.evidence()
    run = row["runs"][plan["run_order"].index([arm, order])]
    pos = run["path"]
    _require(type(pos) is int and 0 <= pos < len(row["paths"]), "invalid recorded path")
    path = row["paths"][pos]
    _require(row["first"] == turn["first"] and row["need"] == score["need"], "different opening or need")
    _require(encode(run) == encode(dict(path=pos, **readings)), "reader history differs")
    expected = {
        "trace_sha256": digest(trace),
        "actions": turn["actions"],
        "scores": {k: score[k] for k in pipeline.METRICS},
    }
    _require(encode(path) == encode(expected), "action trace or outcome differs")
    steps = []
    for action, seen in zip(ledger["actions"], observer.steps, strict=True):
        for reading in seen:
            _attribute(reading, model, row["language"], order, prompts)
        steps.append(dict(**action, readings=seen))
    return {
        "trace_sha256": path["trace_sha256"],
        "steps": steps,
        "scores": score,
        "booking": ledger["booking"],
        "charges": ledger["charges"],
    }


def inspect(root, *, home, model, language="zh", order="original", source="script"):
    """Require intact source seals and exactly reproduce the four selected paths."""
    root = Path(root)
    folder = root / "pipeline"
    _require(
        model in pipeline.GGUF
        and source in pipeline.SOURCES
        and language in pipeline.LANGS
        and order in pipeline.ORDERS,
        "unknown reader condition",
    )
    plan = pipeline.plan()
    family = next((f for f in plan["cohort"] if f["home"] == home), None)
    _require(family is not None, "unknown household")
    seal = json_bytes(manifest(folder, pipeline.PROTOCOL, pipeline.FILES))
    check(folder / "manifest.json", seal)
    check(folder / "plan.json", json_bytes(plan))
    sources, banks, cache = pipeline._sources(root)
    check(folder / "sources.json", json_bytes(sources))
    rows = [
        item
        for item in read_log(folder / "episodes.jsonl.gz")
        if (item["home"], item["language"], item["source"]) == (home, language, source)
    ]
    _require(len(rows) == 1, "expected one matched household day")
    (row,) = rows
    _require(all(row[k] == v for k, v in family.items()), "wrong household schedule")
    prompts = _prompts(root, model, language, order)
    arms = ("rules", f"{model}/tasks", f"{model}/replies", f"{model}/both")
    results = {arm: _run(row, arm, order, plan, cache, banks[source], model, prompts) for arm in arms}
    check(folder / "manifest.json", json_bytes(manifest(folder, pipeline.PROTOCOL, pipeline.FILES)))
    check(folder / "manifest.json", seal)
    for name in ("instructions", "intentions"):
        raw = (root / name / "manifest.json").read_bytes()
        _require(
            sha256(raw).hexdigest() == sources["manifests_sha256"][name], "source changed during replay"
        )
        files = json.loads(raw)["sha256"]
        path = f"{model}/responses.jsonl"
        _require(sha256((root / name / path).read_bytes()).hexdigest() == files[path], "model log changed")
    return {
        "protocol": PROTOCOL,
        "pipeline_manifest_sha256": sha256(seal).hexdigest(),
        "condition": dict(
            **family, source=source, language=language, order=order, model=model, need=row["need"]
        ),
        "arms": results,
    }


def describe(report):
    """Compact view of the observed readings, actions and receipts. No hidden intentions."""
    c = report["condition"]
    lines = [f"{c['home']} · {c['case']} · {c['language']} · {c['source']} · {c['order']} · {c['need']}"]
    for name, result in report["arms"].items():
        score = result["scores"]
        lines += [
            "",
            f"{name}    served={score['served']}  clean={score['clean']}  who={score['who'] or '–'}",
        ]
        for step in result["steps"]:
            prefix = f"+{step['minute']:02d}"
            for r in step["readings"]:
                if r["kind"] == "reply":
                    words = r["member"] + " " + json.dumps(r["text"], ensure_ascii=False)
                else:
                    words = json.dumps(r["detail"], ensure_ascii=False)
                call = " " + r["call"]["letter"] if "call" in r else ""
                lines.append(f"{prefix}  {words} → {r['reader']}{call} → {r['decision']}")
            action = step["action"]
            if action["op"] != "wait":
                args = " ".join(str(action[k]) for k in ("op", "who", "choice") if k in action)
                lines.append(f"{prefix}  {args} → {step['code']}")
    return "\n".join(lines)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--home", type=int, required=True)
    cli.add_argument("--model", choices=pipeline.GGUF, required=True)
    cli.add_argument("--language", choices=pipeline.LANGS, default="zh")
    cli.add_argument("--source", choices=pipeline.SOURCES, default="script")
    cli.add_argument("--order", choices=pipeline.ORDERS, default="original")
    cli.add_argument(
        "--json", action="store_true", help="include all waits, receipts, prompts, scores and charge events"
    )
    args = cli.parse_args(argv)
    try:
        data = inspect(
            args.root,
            home=args.home,
            model=args.model,
            language=args.language,
            order=args.order,
            source=args.source,
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError, zlib.error, EOFError) as error:
        cli.error(str(error))
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) if args.json else describe(data))


if __name__ == "__main__":
    main()
