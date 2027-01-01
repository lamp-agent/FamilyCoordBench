"""Pair offline review notices with individual ZIPs. Nothing is sent or collected."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import briefing, distribution
from .resident_review import _private
from .review import ReviewParser, compact, digest
from .timing_review import _load

VERSION = "fcb-review-dispatch/1"
_FAILED = "核对失败，请检查模式、原表、分发包、知情说明、日期、独立目录及另存的摘要。"


def _require(condition):
    if not condition:
        raise ValueError(_FAILED)


def _fingerprint(files):
    """Include the notice index and the contents of each page, even where groups share a page."""
    return digest({name: sha256(data).hexdigest() for name, data in files.items()})


def _demo_notices(distribution_digest):
    # Fixed, past dates keep a rehearsal reproducible without a live configuration.
    settings = briefing.template()
    settings.update(dict.fromkeys(briefing._FIELDS, "仅供演练，无实际安排"))
    settings.update(distribution_digest=distribution_digest, return_channel="仅供演练，请勿交回")
    settings["compensation"] = dict.fromkeys(briefing._PAY, "仅供演练，无实际补偿")
    due = briefing._local(datetime(2001, 1, 10, 9, tzinfo=timezone.utc)).isoformat(timespec="minutes")
    for number, row in enumerate(settings["groups"].values()):
        row.update(
            minutes=10 + number, return_by=due, withdraw_through="2001-01-16", delete_on="2001-01-17"
        )
    return briefing._documents(settings, "demo")[0]


def _notices(config, briefings, collection, distribution_digest):
    # Use the same validated settings and rebuilt bytes for checking, hashing and copying.
    _require(config.is_file() and config.stat().st_size <= 65536)
    settings = _load(config)
    briefing._validate(settings, distribution_digest, collection, datetime.now(timezone.utc))
    files, _ = briefing._documents(settings, "human")
    briefing._check(briefings, files)
    return files


def _pair(collection, notices, mode, distribution_digest):
    # The index and ZIPs come from the in-memory replay, never from unchecked file paths.
    index = json.loads(notices["admin/index.json"])
    _require(
        index["version"] == briefing.VERSION
        and index["mode"] == mode
        and index["distribution_digest"] == distribution_digest
        and index["groups"].keys() == set(distribution.GROUPS)
    )
    prefix = "仅供演练-" if mode == "demo" else ""
    files = {}
    for code, entry in collection.items():
        folder = prefix + code
        files[f"{folder}/01-先提供/知情说明.html"] = notices[index["groups"][entry.group]]
        files[f"{folder}/02-同意后提供/{code}.zip"] = distribution._zip(entry)
    return files


def _export(out, files):
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".dispatch-", dir=out.parent) as work:
        stage = Path(work) / "paired"
        stage.mkdir(mode=0o700)
        for relative, data in files.items():
            (stage / relative).parent.parent.mkdir(mode=0o700, exist_ok=True)
            briefing._write(stage / relative, data)
        briefing._check(stage, files)
        distribution._new(out)
        stage.rename(out)


def _dispatch(
    source,
    package,
    out,
    *,
    mode,
    expected_digest,
    replay,
    expected_dispatch_digest=None,
    config=None,
    briefings=None,
):
    source, package, out = map(Path, (source, package, out))
    paths = [source, package, out]
    if mode == "human":
        config, briefings = map(Path, (config, briefings))
        paths.extend((config, briefings))
        _private(mode, *paths, out.parent, briefings.parent)
    _require(
        all(not path.is_symlink() and path.resolve() == path.parent.resolve() / path.name for path in paths)
    )
    resolved = [path.resolve() for path in paths]
    _require(
        not any(
            a.is_relative_to(b) for i, a in enumerate(resolved) for j, b in enumerate(resolved) if i != j
        )
    )
    if not replay:
        distribution._new(out)
    _require(isinstance(expected_digest, str) and re.fullmatch("[a-f0-9]{64}", expected_digest))
    summary, collection = distribution._verified(source, package, mode, expected_digest)
    _require(
        summary["version"] == "fcb-review-distribution/2"
        and summary["mode"] == mode
        and len(collection) == 12
    )
    notices = (
        _notices(config, briefings, collection, expected_digest)
        if mode == "human"
        else _demo_notices(expected_digest)
    )
    files = _pair(collection, notices, mode, expected_digest)
    receipt = {
        "version": VERSION,
        "mode": mode,
        "groups": len(distribution.GROUPS),
        "envelopes": len(collection),
        "distribution_digest": expected_digest,
        "briefing_digest": _fingerprint(notices),
    }
    receipt["digest"] = digest(dict(receipt, files=_fingerprint(files)))
    if replay:
        _require(expected_dispatch_digest == receipt["digest"])
    else:
        _export(out, files)
    briefing._check(out, files)
    return receipt


def _run(*args, **options):
    # Lower-level file and JSON exceptions can include local paths, form codes or organizer details.
    try:
        return _dispatch(*args, **options)
    except (KeyError, OSError, ValueError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_FAILED) from None


def prepare(source, package, config, briefings, out, *, expected_digest):
    """Prepare one private two-step directory per anonymous form code."""
    return _run(
        source,
        package,
        out,
        mode="human",
        config=config,
        briefings=briefings,
        expected_digest=expected_digest,
        replay=False,
    )


def verify(source, package, config, briefings, out, *, expected_digest, expected_dispatch_digest):
    return _run(
        source,
        package,
        out,
        mode="human",
        config=config,
        briefings=briefings,
        expected_digest=expected_digest,
        replay=True,
        expected_dispatch_digest=expected_dispatch_digest,
    )


def demo(source, package, out, *, expected_digest):
    """Rehearse with a verified demo distribution and fictional notices only."""
    return _run(source, package, out, mode="demo", expected_digest=expected_digest, replay=False)


def verify_demo(source, package, out, *, expected_digest, expected_dispatch_digest):
    return _run(
        source,
        package,
        out,
        mode="demo",
        expected_digest=expected_digest,
        replay=True,
        expected_dispatch_digest=expected_dispatch_digest,
    )


def main(argv=None):
    parser = ReviewParser(prog="python -m study.dispatch", description=__doc__)
    commands = {"prepare": prepare, "verify": verify, "demo": demo, "verify-demo": verify_demo}
    actions = parser.add_subparsers(dest="task", required=True)
    for name in commands:
        sub = actions.add_parser(name)
        formal = ("config", "briefings") if name in ("prepare", "verify") else ()
        for key in ("source", "package", *formal, "out"):
            sub.add_argument(key, type=Path)
        sub.add_argument(
            "--digest",
            dest="expected_digest",
            required=True,
            help="independently recorded distribution digest",
        )
        if name.startswith("verify"):
            sub.add_argument(
                "--dispatch-digest",
                dest="expected_dispatch_digest",
                required=True,
                help="independently recorded digest from prepare or demo",
            )
    options = vars(parser.parse_args(argv))
    command = commands[options.pop("task")]
    try:
        print(compact(command(**options)))
    except ValueError:
        parser.error(_FAILED)


if __name__ == "__main__":
    main()
