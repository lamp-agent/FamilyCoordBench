"""Exploratory, household-paired checks after changing the simulated speaker."""
from __future__ import annotations

import argparse
from pathlib import Path

from .paired import numerator, rate_contrast, holm
from ..households.catalog import seeds
from ..records import check, digest, json_bytes, manifest, read_log, store
from ..world.studies import FILES, PROTOCOL, _r, design, plan, voices

VERSION = "fcb-wording-sensitivity/0.19.0-draft.1"
SPEAKERS = ("script", "qwen05", "qwen3b")
MEASURES = ("clean", "complete", "denied")


def explore(rows):
    """Within a household, compare the same two readers under each voice."""
    expected = [(s["home"], s["arm"], s["language"]) for s in design("language")]
    opening = set(seeds("dev"))
    table = {}
    for row, (home, arm, lang) in zip(rows, expected, strict=True):
        split = "dev" if home in opening else "transfer"
        if any(row[k] != v for k,v in dict(home=home, arm=arm, split=split,
                                           case=f"7-None-{lang}").items()):
            raise ValueError("unexpected voice grid")
        clean, complete, denied = [numerator(row[k], 7) for k in MEASURES]
        if not 0 <= clean <= complete <= 7 or not 0 <= denied <= (7-clean)*29:
            raise ValueError("impossible outcome counts")
        table[home, arm, lang] = row
    comparisons = []
    for lang in ("zh", "en"):
        for split in ("dev", "transfer"):
            values = [r for (_, _, l),r in table.items() if l == lang and r["split"] == split]
            for speaker in SPEAKERS:
                for metric in MEASURES:
                    diff = rate_contrast(values, speaker+"_strict", speaker+"_loose", metric, 7, split=split)
                    comparisons.append(dict(language=lang, voice=speaker, **diff))
            changes = []
            for home in seeds(split):
                for speaker in SPEAKERS[1:]:
                    yes = table[home,speaker+"_strict",lang]["clean"]
                    no = table[home,speaker+"_loose",lang]["clean"]
                    changes.append(dict(home=home, split=split, arm=speaker, case=lang,
                                        clean_contrast=numerator(yes,7)-numerator(no,7)))
            diff = rate_contrast(changes, "qwen05", "qwen3b", "clean_contrast", 7,
                                 split=split, counts=True)
            comparisons.append(dict(language=lang, voice="interaction", **diff))
    adjust = holm([d["sign_p"] for d in comparisons])
    for r,p in zip(comparisons, adjust, strict=True):
        r["holm_p"] = p
    return _r(comparisons)


def compute(root):
    """Check the secondary analysis. Full action replay is a separate prerequisite."""
    root = Path(root)
    snapshot = manifest(root, PROTOCOL, FILES)
    check(root / "manifest.json", json_bytes(snapshot))
    check(root / "plan.json", json_bytes(plan("language", voices("language"))))
    return dict(protocol=VERSION, archive_sha256=digest(snapshot), exploratory=True,
                direction="Strict minus loose reader. Interaction is the difference in clean-completion "
                          "contrasts for Qwen 0.5B minus Qwen 3B utterances.",
                units="Mean per simulated day within one household. Denied attempts can exceed one per day.",
                tests="Sign test with Holm correction over the full exploratory family. "
                      "Use household bootstrap intervals as descriptive sensitivity.",
                comparisons=explore(read_log(root / "household-means.jsonl.gz")))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    opt = p.add_mutually_exclusive_group(required=True)
    opt.add_argument("--out", type=Path)
    opt.add_argument("--verify", type=Path)
    args = p.parse_args(argv)
    try:
        report = compute(args.root)
        if args.verify:
            check(args.verify, json_bytes(report))
        else:
            store(args.out, report)
        print(len(report["comparisons"]), "sensitivity contrasts")
    except (ValueError, OSError, KeyError, TypeError, EOFError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
