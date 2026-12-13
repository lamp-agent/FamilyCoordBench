"""Paired household analysis of the two-turn Talk reading experiment.

Each home supplies two pairs. Each pair has two arms and two writers. The
same household draws are used for all unconditional and conditional ratios
and for both sides of a writer comparison. No dialogue text enters this code.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from operator import itemgetter
from random import Random


_HOMES = tuple(range(800, 812))
_KINDS = ("clash", "resolve", "withdraw", "pending", "rest", "privacy")
_WRITERS = ("qwen05", "qwen3b")
_READERS = ("panel_a", "panel_b", "rule", "hold", "book")
_LABELS = "BNU"
_METRICS = ("match", "false_booking", "b_capture", "u_recall",
            "dialogue_exact", "pair_exact", "change_follow", "withdraw_follow")
_DRAWS, _SEED = 1000, 73


def _code(value):
    return isinstance(value, str) and len(value) == 2 and all(s in _LABELS for s in value)


def _validate(dialogues):
    if not isinstance(dialogues, list) or len(dialogues) != 96:
        raise ValueError("expected 96 two-turn dialogues")
    ids, pairs, cells, targets = set(), {}, set(), {}
    for row in dialogues:
        if not isinstance(row, dict):
            raise ValueError("expected a dialogue object")
        uid, home, pair, arm, kind, writer, target, choices = (
            row.get(key) for key in ("id", "home", "pair", "arm", "kind", "writer", "target", "choices"))
        if not all(isinstance(k, str) and k.strip() for k in (uid, pair)):
            raise ValueError("expected nonempty dialogue and pair IDs")
        if uid in ids:
            raise ValueError("duplicate dialogue ID")
        ids.add(uid)
        if (type(home) is not int or home not in _HOMES or type(arm) is not int or arm not in (0, 1)
                or kind not in _KINDS or writer not in _WRITERS):
            raise ValueError("invalid household, arm, kind or writer")
        if (not _code(target) or not isinstance(choices, dict)
                or not all(_code(choices.get(name)) for name in _READERS)):
            raise ValueError("each target and reader needs two labels from B, N and U")
        if pairs.setdefault(pair, (home, kind)) != (home, kind):
            raise ValueError("pair spans different homes or kinds")
        if targets.setdefault((pair, arm), target) != target:
            raise ValueError("writers disagree on the experimental target")
        cell = pair, arm, writer
        if cell in cells:
            raise ValueError("duplicate pair, arm and writer cell")
        cells.add(cell)
    if (Counter(h for h, _ in pairs.values()) != Counter(dict.fromkeys(_HOMES, 2))
            or Counter(k for _, k in pairs.values()) != Counter(dict.fromkeys(_KINDS, 4))):
        raise ValueError("expected two pairs per household and four per kind")
    if cells != {(p, a, w) for p in pairs for a in (0, 1) for w in _WRITERS}:
        raise ValueError("incomplete pair grid")


def _divide(n, d):
    return n / d if d else None


def _ci(values):
    ordered = sorted(x for x in values if x is not None)
    if len(ordered) < 2:
        return None
    bounds = []
    for tail in (1, 39):
        low, fraction = divmod((len(ordered) - 1) * tail, 40)
        x, y = ordered[low:low+2]
        bounds.append(x + (y-x) * (fraction / 40))
    return bounds


class _Resamples:
    def __init__(self):
        random = Random(_SEED)
        indices = range(len(_HOMES))
        self.draws = [itemgetter(*random.choices(indices, k=len(indices))) for _ in range(_DRAWS)]
        self.memo = {}

    def sums(self, counts):
        # Cache household count vectors only within this experiment.
        vector = tuple(counts[h] for h in _HOMES)
        if vector not in self.memo:
            self.memo[vector] = tuple(sum(draw(vector)) for draw in self.draws)
        return self.memo[vector]


def _rate(events, boot):
    denominator = Counter(home for home, _ in events)
    numerator = Counter(home for home, hit in events if hit)
    n, d = sum(numerator.values()), len(events)
    draws = ()
    if boot is not None and len(denominator) >= 2:
        draws = tuple(map(_divide, boot.sums(numerator), boot.sums(denominator)))
    rate = _divide(n, d)
    return dict(numerator=n, denominator=d, rate=rate, ci95=_ci(draws)), (rate, draws)


def _reading(rows, turns, reader):
    """reader=None compares the rule only to shared, observable panel labels."""
    observations = {name: [] for name in _METRICS}
    pairs = defaultdict(list)
    for row in rows:
        home, choices = row["home"], row["choices"]
        expected = row["target"] if reader else choices["panel_a"]
        actual = choices[reader or "rule"]
        hits = []
        for t in turns:
            if reader is None and expected[t] != choices["panel_b"][t]:
                continue
            label, vote = expected[t], actual[t]
            hits.append(label == vote)
            observations["match"].append((home, label == vote))
            if label == "B":
                observations["b_capture"].append((home, vote == "B"))
            else:
                observations["false_booking"].append((home, vote == "B"))
            if label == "U":
                observations["u_recall"].append((home, vote == "U"))
        if len(hits) != len(turns):
            continue
        exact = all(hits)
        observations["dialogue_exact"].append((home, exact))
        pairs[home, row["pair"], row["writer"]].append(exact)
        if len(turns) == 2 and expected[0] != expected[1]:
            observations["change_follow"].append((home, exact))
            if expected == "BN":
                observations["withdraw_follow"].append((home, exact))
    observations["pair_exact"] = [(home, all(hits)) for (home, _, _), hits in pairs.items() if len(hits) == 2]
    return observations


def _kappa(n, same, a_b, a_n, a_u, b_b, b_n, b_u):
    chance = a_b*b_b + a_n*b_n + a_u*b_u
    return _divide(n*same - chance, n*n - chance)


def _panel(rows, turns, boot, estimates):
    matrix = {a: dict.fromkeys(_LABELS, 0) for a in _LABELS}
    votes, dialogues = [], []
    margins = {(side, label): Counter() for side in (0, 1) for label in _LABELS}
    for row in rows:
        home = row["home"]
        left, right = row["choices"]["panel_a"], row["choices"]["panel_b"]
        dialogues.append((home, all(left[t] == right[t] for t in turns)))
        for t in turns:
            a, b = left[t], right[t]
            matrix[a][b] += 1
            margins[0, a][home] += 1
            margins[1, b][home] += 1
            votes.append((home, a == b))
    agreement, estimates["panel", "agreement"] = _rate(votes, boot)
    exact, estimates["panel", "dialogue_agreement"] = _rate(dialogues, boot)
    vectors = [Counter(h for h, _ in votes), Counter(h for h, same in votes if same), *margins.values()]
    kappa = _kappa(*(sum(v.values()) for v in vectors))
    samples = () if boot is None else tuple(map(_kappa, *(boot.sums(v) for v in vectors)))
    estimates["panel", "kappa"] = kappa, samples
    return dict(agreement=agreement, dialogue_agreement=exact, kappa=kappa, kappa_ci95=_ci(samples),
                matrix=matrix, disagreed=len(votes)-agreement["numerator"], both_u=matrix["U"]["U"],
                either_u=sum(margins[0, "U"].values()) + sum(margins[1, "U"].values()) - matrix["U"]["U"])


def _block(rows, turns=(0, 1), boot=None):
    estimates, readers = {}, {}
    panel = _panel(rows, turns, boot, estimates)
    for reader in (*_READERS, None):
        scores = {}
        for name, events in _reading(rows, turns, reader).items():
            scores[name], estimates[reader, name] = _rate(events, boot)
        readers[reader] = scores
    consensus = readers.pop(None)
    block = dict(homes=len({r["home"] for r in rows}), pairs=len({r["pair"] for r in rows}),
                 dialogues=len(rows), turns=len(rows)*len(turns), panel=panel,
                 readers=readers, rule_vs_consensus=consensus)
    return block, estimates


def _subtract(x, y):
    return x - y if x is not None and y is not None else None


def _contrast(left, right):
    panel, readers = {}, {name: {} for name in _READERS}
    for (reader, metric), (a, xs) in left.items():
        if reader is None:
            # The two writers may have different panel-consensus subsets.
            continue
        b, ys = right[reader, metric]
        group = panel if reader == "panel" else readers[reader]
        delta = _subtract(a, b)
        group[metric] = dict(delta=delta, ci95=_ci(map(_subtract, xs, ys)) if delta is not None else None)
    return dict(left="qwen3b", right="qwen05", panel=panel, readers=readers)


def summarize(dialogues: list[dict]) -> dict:
    """Summarize a complete Talk grid, preserving household and arm pairing.

    In round slices an exact dialogue means that round, and an exact pair
    means that round on both arms. Transition rates require both turns.
    Rule agreement with consensus is conditional on agreement at every
    included turn of the scored unit. A pair unit always fixes the writer.
    """
    _validate(dialogues)
    boot = _Resamples()
    overall, _ = _block(dialogues, boot=boot)
    by_writer, estimates = {}, {}
    for writer in _WRITERS:
        subset = [r for r in dialogues if r["writer"] == writer]
        by_writer[writer], estimates[writer] = _block(subset, boot=boot)
    by_round = {name: _block(dialogues, (i,))[0] for i, name in enumerate(("initial", "review"))}
    by_kind = {kind: _block([r for r in dialogues if r["kind"] == kind])[0] for kind in _KINDS}
    return dict(homes=overall["homes"], pairs=overall["pairs"], dialogues=len(dialogues), turns=2*len(dialogues),
                bootstrap=dict(unit="home", draws=_DRAWS, seed=_SEED, method="paired_percentile",
                               scope=["overall", "by_writer", "writer_delta"]),
                overall=overall, by_writer=by_writer, by_round=by_round, by_kind=by_kind,
                writer_delta=_contrast(estimates["qwen3b"], estimates["qwen05"]))
