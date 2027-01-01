"""Compare exact message readings with independent judgments of commitment."""

from __future__ import annotations

from collections.abc import Mapping

from .resident_review import EXPECTED

_ORDERS = ("original", "rotate")
_DECISIONS = ("yes", "check", "decline", "unclear")
_RESOLVED = ("agreed", "adjudicated")
_STATUSES = (*_RESOLVED, "unresolved", "skipped", "unclear")


def _reading(item):
    try:
        text = item["text"]
        origins = {EXPECTED[intent] for _, _, intent in item["slots"]}
        verdict = item["verdict"]["reading"]
        status, value = verdict["status"], verdict["value"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("invalid review item") from None
    if not isinstance(text, str) or not origins or status not in _STATUSES:
        raise ValueError("invalid message, origin or reading status")
    if status in _RESOLVED:
        if value not in EXPECTED.values():
            raise ValueError("expected a definite reading")
    elif value is not None:
        raise ValueError("missing or unresolved reading has a value")
    return text, len(origins) > 1, status, value


def _counts(eligible, confirmed, decisions):
    yes = {order: {text for text in eligible if decisions[text, order] == "yes"} for order in _ORDERS}
    result = {
        order: {
            "false_confirmation": len(positive - confirmed),
            "missed_confirmation": len(confirmed - positive),
            "unclear": sum(decisions[text, order] == "unclear" for text in eligible),
        }
        for order, positive in yes.items()
    }
    a, b = yes["original"], yes["rotate"]
    result["paired"] = {
        "both_yes": len(a & b),
        "original_only_yes": len(a - b),
        "rotate_only_yes": len(b - a),
        "neither_yes": len(eligible - (a | b)),
    }
    return result


def _stage(reference, readers):
    eligible = set(reference)
    confirmed = {text for text, value in reference.items() if value == "confirm"}
    return {
        "compared": len(eligible),
        "confirmed": len(confirmed),
        "not_confirmed": len(eligible - confirmed),
        "readers": {alias: _counts(eligible, confirmed, d) for alias, d in readers.items()},
    }


def summarize(items, readers):
    """Count each distinct message once, using verified review items and decoded models.

    Exclude conflicting three-way origins before counting judgment statuses.
    Initial agreement must hold on the three-way judgment. The current comparison
    also accepts resolved adjudications. A model's unclear answer withholds
    confirmation. An unclear human judgment supplies no reference.

    Each model maps (text, order) to its choice for every item. False confirmations
    use not_confirmed as denominator, misses use confirmed, and unclear counts
    and paired transitions use compared. A zero denominator leaves a rate undefined.
    """
    texts = set()
    ambiguous_origin = 0
    statuses = dict.fromkeys(_STATUSES, 0)
    initial, current = {}, {}
    for item in items:
        text, conflict, status, value = _reading(item)
        if text in texts:
            raise ValueError("duplicate message")
        texts.add(text)
        if conflict:
            ambiguous_origin += 1
            continue
        statuses[status] += 1
        if status == "agreed":
            initial[text] = value
        if status in _RESOLVED:
            current[text] = value

    keys = {(text, order) for text in texts for order in _ORDERS}
    if not isinstance(readers, Mapping):
        raise TypeError("expected a mapping of model decisions")
    for alias, decisions in readers.items():
        if not isinstance(alias, str) or not alias or not isinstance(decisions, Mapping):
            raise ValueError("invalid model alias or decisions")
        if decisions.keys() != keys or any(v not in _DECISIONS for v in decisions.values()):
            raise ValueError("expected both decoded orders for every message")
    return {
        "messages": len(texts),
        "ambiguous_origin": ambiguous_origin,
        "statuses": statuses,
        "initial": _stage(initial, readers),
        "current": _stage(current, readers),
    }
