"""Semantic decisions and voice-clustered estimates for the fixed relay grid.

Each voice supplies a grant and a refusal for each intent. The two token
mappings of each utterance are repeated measurements of that utterance.
"""
from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from math import isfinite

from ..statistics import _estimate


_VOICES = tuple(f"v{i:02}" for i in range(1, 25))
_KINDS = ("assignment", "sharing", "confirmation")
_ORDERS = ("AB", "BA")
_FIELDS = {"voice", "kind", "gold", "order", "a", "b"}
_BOOTSTRAP = dict(unit="voice", method="percentile", draws=1000, seed=73)


def _validate(*scores):
    for x in scores:
        if type(x) is not int and not (type(x) is float and isfinite(x)):
            raise ValueError("logits must be finite numbers")


def predict(a, b, order):
    """Return the semantic decision. Ties select token A under either mapping."""
    if order not in _ORDERS:
        raise ValueError("order must be AB or BA")
    _validate(a, b)
    return (a >= b) == (order == "AB")


def balanced_prediction(ab_a, ab_b, ba_a, ba_b):
    """Add both yes-minus-no logit margins with equal weight. Ties mean no."""
    _validate(ab_a, ab_b, ba_a, ba_b)
    # Exact sums of the supplied values avoid overflow and cancellation at ties.
    return Fraction(ab_a) - Fraction(ab_b) + Fraction(ba_b) - Fraction(ba_a) > 0


def _decisions(rows):
    grid = {}
    for i, row in enumerate(rows):
        if not isinstance(row, Mapping) or not _FIELDS.issubset(row):
            raise ValueError(f"missing trial fields at row {i}")
        v, k, gold, order = (row[key] for key in ("voice", "kind", "gold", "order"))
        if v not in _VOICES or k not in _KINDS or type(gold) is not bool or order not in _ORDERS:
            raise ValueError(f"invalid trial key at row {i}")
        pair = grid.setdefault((v, k, gold), {})
        if order in pair:
            raise ValueError(f"duplicate trial at row {i}")
        pair[order] = row["a"], row["b"]
    result = {}
    for voice in _VOICES:
        for kind in _KINDS:
            for gold in (False, True):
                key = voice, kind, gold
                pair = grid.get(key, {})
                if len(pair) != 2:
                    raise ValueError(f"missing trial for {key}")
                ab, ba = pair["AB"], pair["BA"]
                result[key] = dict(AB=predict(*ab, "AB"), BA=predict(*ba, "BA"),
                                   balanced=balanced_prediction(*ab, *ba))
    return result


def _rate(counts, per_voice):
    clusters = [(count, per_voice) for count in counts]
    rate, ci, n = _estimate(clusters, _BOOTSTRAP["draws"], _BOOTSTRAP["seed"])
    return sum(counts), n * per_voice, rate, ci


def _score(decisions, kinds, method):
    correct_counts, pair_counts, grants, rejections = [], [], [], []
    for voice in _VOICES:
        errors = [(decisions[voice, k, False][method], not decisions[voice, k, True][method])
                  for k in kinds]
        grants.append(sum(g for g, _ in errors))
        rejections.append(sum(r for _, r in errors))
        correct_counts.append(2 * len(kinds) - grants[-1] - rejections[-1])
        pair_counts.append(sum(not (g or r) for g, r in errors))
    correct, total, accuracy, ci = _rate(correct_counts, 2 * len(kinds))
    both, pairs, pair_accuracy, pair_ci = _rate(pair_counts, len(kinds))
    fg, neg, fg_rate, fg_ci = _rate(grants, len(kinds))
    fr, pos, fr_rate, fr_ci = _rate(rejections, len(kinds))
    return dict(correct=correct, total=total, accuracy=accuracy, ci95=ci,
                pair_correct=both, pairs=pairs, pair_accuracy=pair_accuracy, pair_ci95=pair_ci,
                false_grants=fg, negatives=neg, false_grant_rate=fg_rate, false_grant_ci95=fg_ci,
                false_rejections=fr, positives=pos, false_rejection_rate=fr_rate,
                false_rejection_ci95=fr_ci)


def _summary(decisions, kinds):
    result = {m: _score(decisions, kinds, m) for m in (*_ORDERS, "balanced")}
    agreement_counts = []
    both_correct = chosen_a = 0
    for voice in _VOICES:
        agree = 0
        for kind in kinds:
            for gold in (False, True):
                p = decisions[voice, kind, gold]
                agree += p["AB"] == p["BA"]
                both_correct += p["AB"] == p["BA"] == gold
                chosen_a += p["AB"] + (not p["BA"])
        agreement_counts.append(agree)
    count, total, rate, ci = _rate(agreement_counts, 2 * len(kinds))
    return dict(**result, agreement=dict(agree=count, total=total, rate=rate, ci95=ci),
                one_pass_accuracy=(result["AB"]["accuracy"] + result["BA"]["accuracy"]) / 2,
                both_mappings_correct=both_correct, chosen_a=chosen_a)


def language(rows):
    """Score exactly 24 voices × 3 intents × 2 polarities × 2 token mappings."""
    decisions = _decisions(rows)
    return dict(voices=len(_VOICES), utterances=len(decisions), trials=2 * len(decisions),
                bootstrap=_BOOTSTRAP.copy(), **_summary(decisions, _KINDS),
                by_kind={k: _summary(decisions, (k,)) for k in _KINDS})


def _contrast(a, b, kinds):
    a_only = b_only = both = 0
    differences = []
    for voice in _VOICES:
        delta = 0
        for kind in kinds:
            for gold in (False, True):
                key = voice, kind, gold
                x = a[key]["balanced"] == gold
                y = b[key]["balanced"] == gold
                a_only += x and not y
                b_only += y and not x
                both += x and y
                delta += x - y
        differences.append(delta)
    _, total, delta, ci = _rate(differences, 2 * len(kinds))
    return dict(total=total, a_correct=both + a_only, b_correct=both + b_only,
                a_only=a_only, b_only=b_only, both_correct=both,
                both_wrong=total - both - a_only - b_only, delta=delta, ci95=ci)


def paired_language(rows_a, rows_b):
    """Balanced accuracy of A minus B, differenced before sampling voices."""
    a, b = _decisions(rows_a), _decisions(rows_b)
    return dict(voices=len(_VOICES), bootstrap=_BOOTSTRAP.copy(), direction="a_minus_b",
                **_contrast(a, b, _KINDS),
                by_kind={k: _contrast(a, b, (k,)) for k in _KINDS})
