"""Save a small replayable match, including an optional external assistant."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import re

from ..bridge import Worker, WorkerError
from ..households.catalog import household
from ..records import check, create, encode, json_bytes, manifest, read_log, store, write_log
from .agreements import outcomes
from .environment import PROTOCOL
from .policies import POLICIES, Rule
from .traces import record, replay, episode
from .view import render

FILES = ("match.json", "episodes.jsonl.gz", "results.json", "report.html")
DEFAULT = ("agreement", "reactive", "immediate", "no_repair")


def _check(config):
    if (type(config) is not dict or set(config) != {"protocol", "home", "days", "language",
                                                      "policies", "external", "last"}
            or config["protocol"] != PROTOCOL):
        raise ValueError("unexpected match configuration")
    home = config["home"]
    household(home)
    arms, label = config["policies"], config["external"]
    if (type(arms) is not list or len(arms) > len(POLICIES)
            or any(a not in POLICIES for a in arms) or len(arms) != len(set(arms))):
        raise ValueError("choose distinct public policies")
    if label is not None and (not isinstance(label, str) or not re.fullmatch("[a-z][a-z0-9_]{0,31}", label)
                              or label in POLICIES or label in ("prototype", "constructor")):
        raise ValueError("use a new short, lowercase public label")
    if not arms and label is None:
        raise ValueError("choose an assistant")


def _options(config):
    return dict(seed=config["home"], days=config["days"], language=config["language"], last=config["last"])


def _score(env):
    total = Counter()
    for item, other in zip(env.outcomes, outcomes(env), strict=True):
        total.update({k:v for k,v in {**item, **other}.items() if type(v) is int and k != "day"})
        total["need_"+item["need"]] += 1
    return dict(total, days=len(env.outcomes))


def _artifacts(root, config, matches, verify):
    emit = check if verify else create
    scores = {label: _score(env) for label, env in matches.items()}
    emit(root / "results.json", json_bytes(scores))
    text = render(household(config["home"]), {label:episode(env) for label,env in matches.items()},
                  language=config["language"])
    emit(root / "report.html", text.encode("utf-8"))
    return scores


def run(root, *, home=1000, days=7, last=None, language="zh", policies=DEFAULT, worker=None,
        label=None, timeout=10, pass_key=False):
    root = Path(root)
    config = dict(protocol=PROTOCOL, home=home, days=days, last=last,
                  language=language, policies=list(policies), external=label)
    _check(config)
    if bool(worker) != (label is not None) or pass_key and not worker:
        raise ValueError("specify both a label and a worker for an external assistant")
    root.mkdir(parents=True)
    store(root/"match.json", config)
    rows, matches = [], {}
    for name in policies:
        data, matches[name] = record(**_options(config), agent=Rule(name))
        rows.append(dict(arm=name, record=data))
    if worker:
        try:
            with Worker(worker, timeout=timeout, pass_env=("FCB_COMPAT_API_KEY",) if pass_key else ()) as agent:
                data, matches[label] = record(**_options(config), agent=agent)
        except WorkerError as exc:
            # A transport failure is visible but never a valid scored submission.
            store(root/"failure.json", dict(protocol=PROTOCOL, label=label, transport_error=exc.code))
            raise
        rows.append(dict(arm=label, record=data))
    write_log(root/"episodes.jsonl.gz", rows)
    scores = _artifacts(root, config, matches, False)
    store(root/"manifest.json", manifest(root, PROTOCOL, FILES))
    return scores


def verify(root):
    root = Path(root)
    check(root/"manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    config = json.loads((root/"match.json").read_bytes())
    _check(config)
    check(root/"match.json", json_bytes(config))
    names = config["policies"] + ([config["external"]] if config["external"] else [])
    matches = {}
    for name, row in zip(names, read_log(root/"episodes.jsonl.gz"), strict=True):
        data = row["record"]
        if (set(row) != {"arm", "record"} or name != row["arm"] or data["feedback"] is not True
                or any(encode(data[k]) != encode(config[k]) for k in ("home", "days", "last", "language"))):
            raise ValueError("wrong match case")
        # The replay never executes a user-supplied command.
        agent = Rule(name) if name in POLICIES else None
        matches[name] = replay(data, agent=agent)
    return _artifacts(root, config, matches, True)
