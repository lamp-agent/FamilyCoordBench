"""Supplementary paired Yes/No continuations. The two word orders keep the same meaning."""
from .people import key
from ..relay.metrics import balanced_prediction


def word_probes(trials):
    for_trial = {
        "ab": ("Answer A to accept or B to decline. Return one letter.",
               "Answer Yes to accept or No to decline. Return one word."),
        "ba": ("Answer B to accept or A to decline. Return one letter.",
               "Answer No to decline or Yes to accept. Return one word."),
    }
    rows = []
    for trial in trials:
        before, after = for_trial[trial["key"].rsplit("-", 1)[1]]
        if trial["prompt"].count(before) != 1:
            raise ValueError("different letter prompt")
        rows.append(dict(key=trial["key"], prompt=trial["prompt"].replace(before, after)))
    return rows


def tokenize(llm, prompt):
    def ids(value):
        return llm.tokenize(value.encode("utf8"), add_bos=False, special=True)
    tokens = ids(prompt)
    labels = []
    for word in ("Yes", "No"):
        full = ids(prompt + word)
        if full[:-1] != tokens:
            raise ValueError("not a single completion token")
        labels.append(full[-1])
    if not 0 < len(tokens) < 512 or labels[0] == labels[1]:
        raise ValueError("invalid context or candidates")
    return tokens, labels


def votes(scores, seed, i, tired):
    ab, ba = [scores[key(seed, i, tired, order)] for order in ("ab", "ba")]
    # Both word orders store Yes first. The paired scorer expects it second for BA.
    return ab[0] > ab[1], ba[0] > ba[1], balanced_prediction(*ab, ba[1], ba[0])
