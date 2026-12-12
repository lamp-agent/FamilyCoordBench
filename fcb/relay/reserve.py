"""Validate a local, unused synthetic challenge. Export aggregate metadata only."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from . import KINDS
from .protocol import QUESTIONS, voices
from ..world import fingerprint

MECHANISMS = ("reported_speech", "bounded_exception", "correction", "scope_contrast")
SCHEMAS = {"author": {"id", "kind", "text", "gold", "family", "mechanism"},
           "blind": {"id", "kind", "text"}, "review": {"id", "judgement"}}


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _unique(fields):
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("duplicate JSON key")
    return result


def _rows(directory, filename):
    data = json.loads((Path(directory)/(filename+".json")).read_bytes(), object_pairs_hook=_unique)
    if not isinstance(data, list) or len(data) != 144:
        raise ValueError("expected 144 entries in each file")
    indexed = {}
    for item in data:
        if type(item) is not dict or set(item) != SCHEMAS[filename]:
            raise ValueError("unexpected fields in " + filename)
        key = item["id"]
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key) or key in indexed:
            raise ValueError("malformed or duplicate item ID")
        indexed[key] = item
    return data, indexed


def receipt(directory):
    raw = {k: _rows(directory, k) for k in SCHEMAS}
    author, blind, review = [raw[k][1] for k in SCHEMAS]
    if not author.keys() == blind.keys() == review.keys() or list(author) == list(blind):
        raise ValueError("mismatched identities or unshuffled review form")
    used = {normalized(s) for v in voices() for k in KINDS for s in v[k].values()}
    strata = {}
    cells = set()
    quarantine = set()
    decisions = []
    for key, row in author.items():
        f, kind, m, gold = (row[k] for k in ("family", "kind", "mechanism", "gold"))
        if (type(f) is not int or not 0 <= f < 24 or kind not in KINDS or type(gold) is not bool
                or m not in MECHANISMS or strata.setdefault(f, m) != m):
            raise ValueError("invalid household, mechanism, intent or label")
        cells.add((f, kind, gold))
        if blind[key] != {k: row[k] for k in SCHEMAS["blind"]}:
            raise ValueError("blinded text or intent differs from author copy")
        text = row["text"]
        if (not isinstance(text, str) or not text.isprintable() or "<|" in text
                or not 12 <= len(text.split()) <= 30 or not normalized(text)
                or normalized(text) in used):
            raise ValueError("malformed, duplicate or public utterance")
        used.add(normalized(text))
        vote = review[key]["judgement"]
        if vote not in ("yes", "no", "ambiguous"):
            raise ValueError("unknown reviewer decision")
        result = ("ambiguous" if vote == "ambiguous" else
                  "agree" if (vote == "yes") == gold else "disagree")
        decisions.append((kind, m, result))
        if result != "agree":
            quarantine.add(f)
    if len(cells) != 144 or Counter(strata.values()) != Counter({m: 6 for m in MECHANISMS}):
        raise ValueError("unbalanced label pairs or mechanism allocation")

    def counts(subset):
        tally = Counter(subset)
        return dict(total=sum(tally.values()), agree=tally["agree"],
                    disagree=tally["disagree"], ambiguous=tally["ambiguous"])

    return dict(protocol="fcb-synthetic-reserve/1", stage="unscored_candidate_pool",
                review="one_blind_model_review", human_reviews=0, households=24,
                households_pending_resolution=len(quarantine),
                all_households_held_back=True, evaluation_authorized=False,
                normalized_public_overlaps=0, questions_sha256=fingerprint(QUESTIONS),
                canonical_sha256={k: fingerprint(rows) for k, (rows, _) in raw.items()},
                overall=counts(t for _, _, t in decisions),
                by_intent={k: counts(t for i, _, t in decisions if i == k) for k in KINDS},
                by_mechanism={m: counts(t for _, g, t in decisions if g == m) for m in MECHANISMS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--out", type=Path)
    options.add_argument("--verify", type=Path)
    args = parser.parse_args()
    try:
        result = receipt(args.directory)
        if args.verify:
            original = json.loads(args.verify.read_bytes(), object_pairs_hook=_unique)
            if fingerprint(original) != fingerprint(result):
                raise ValueError("candidate pool receipt differs")
        else:
            with args.out.open("x", encoding="utf8", newline="\n") as fh:
                fh.write(json.dumps(result, indent=2, sort_keys=True)+"\n")
        print(json.dumps(result["overall"]))
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
