"""Curator-only sampling and verification. Publish only the aggregate receipt."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import secrets

from .audit import _case, _check
from .protocol import ARMS, ORDERS, RULES, SEEDS, changes, present, screen
from .unseen import generate_pool
from .world import STRATA, generate
from ..suite import encode
from ..world import fingerprint

TAG = "fcb-review-reserve/1"


def _screens(worlds):
    return {fingerprint(RULES + "\n\n" + screen(present(w, a, order)))
            for w in worlds for a in ARMS for order in ORDERS}


def _menus(worlds):
    # Exclude hidden costs of representation (IDs, duration) and all message text.
    return {fingerprint(sorted((j["service"], o["slot"], o["cost"], o["member"],
                                o["guest"] or "", o["asset"] or "")
                               for j in w[a]["board"]["jobs"] for o in j["options"]))
            for w in worlds for a in ARMS}


def _reversed(world):
    (path, before, after), = changes(world["base"], world["changed"])
    if path[-1] == "text":
        return world["prior"]["board"]["fields"][path[2]]["text"] != before
    if path[-1] == "sender":
        return before == world["base"]["notices"][path[1]]["subject"]
    if path[-1] == "allow":
        return not before
    return before < after if path[-1] == "budget" else before > after


def receipt(pool):
    """Use both the production legality check and independent graph search."""
    _check([w["seed"] for w in pool] == list(SEEDS), "missing or reordered case")
    public = [generate(i) for i in SEEDS]
    screens = _screens(pool)
    menus = _menus(pool)
    _check(len(screens) == 192 and screens.isdisjoint(_screens(public)), "display collision")
    _check(len(menus) == 48 and menus.isdisjoint(_menus(public)), "menu collision")
    totals = Counter()
    by_day = {d: Counter() for d in range(19, 90, 10)}
    reverse = Counter()
    for w in pool:
        checks = _case(w)
        totals.update(checks)
        by_day[w["due"]].update(checks)
        by_day[w["due"]][w["stratum"]] += 1
        reverse[w["stratum"]] += _reversed(w)
    for row in by_day.values():
        _check(all(row[t] == 1 for t in STRATA) and row["ask_base"] == row["ask_changed"] == 1
               and row["commit_both"] == 4, "imbalanced date")
    _check(all(reverse[t] == 4 for t in STRATA), "imbalanced direction")
    _check(totals["recent_refusal_base"] == totals["recent_refusal_changed"]
           and totals["last_line_changes"] == 0, "last-line cue")
    _check(totals["disjoint_first_actions"] == 40 and totals["identical_all_answer_states"] == 8,
           "unmatched action sets")
    return dict(protocol=TAG, scope="synthetic development candidate, structural checks only",
                pool_sha256=fingerprint(pool), public_pool_sha256=fingerprint(public),
                households=48, distinct_first_prompts=len(screens), distinct_menus=len(menus),
                public_prompt_overlap=0, public_menu_overlap=0, reversed_per_stratum=4,
                strata=len(STRATA), households_per_stratum=8, dates=len(by_day),
                audit={k: totals[k] for k in (
                    "shared_legal_priors", "one_line_one_leaf_pairs", "disjoint_first_actions",
                    "identical_all_answer_states", "ask_base", "ask_changed", "commit_both",
                    "screen_and_action_checks", "hidden_reply_display_checks", "last_line_changes",
                    "recent_refusal_base", "recent_refusal_changed")})


def _raw(value):
    return (encode(value) + "\n").encode("ascii")


def _save_once(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as output:
        output.write(_raw(value))


def curate(folder, target, *, create=False):
    folder, target = Path(folder).resolve(), Path(target).resolve()
    if "study-private" not in folder.parts[:-1] or folder == target or folder in target.parents:
        raise ValueError("place the draw under study-private/ and the receipt outside the draw")
    draw, archive = folder/"draw.json", folder/"worlds.json"
    if create:
        if target.exists():
            raise FileExistsError(target)
        folder.mkdir(exist_ok=False, parents=True)
        key = secrets.token_bytes(32)
        _save_once(draw, {"protocol": TAG, "sampling_entropy": key.hex()})
    else:
        params = json.loads(draw.read_bytes())
        key = bytes.fromhex(params["sampling_entropy"])
        _check(draw.read_bytes() == _raw({"protocol": TAG, "sampling_entropy": key.hex()}),
               "changed draw format")
    pool = generate_pool(key)
    if create:
        _save_once(archive, pool)
    _check(archive.read_bytes() == _raw(pool), "private pool differs from draw")
    report = receipt(pool)
    if create:
        _save_once(target, report)
    _check(target.read_bytes() == _raw(report), "public receipt differs from draw")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["create", "verify"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    result = curate(args.folder, args.receipt, create=args.operation == "create")
    print(result["scope"], result["households"], "households,", result["pool_sha256"])


if __name__ == "__main__":
    main()
