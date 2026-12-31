"""Text-only sensitivity analysis for archived household replies."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import re
from unicodedata import normalize

from ..records import check, create, digest, encode, json_bytes, manifest


# Neither reader takes a language tag, prompt, speaker, circumstance, or answer key.
# The order below resolves overlapping cues, e.g. "OK, but I can't make it."
_CUES = (
    ("decline", r"别再问|不(?:要|用)再(?:问|联系)|别(?:等我|找我)|换(?:个)?人|找别人|^no(?:$|[.!?,])|"
                r"撤(?:销|回|掉)|取消|改派|拒绝|不接|不参加|不要算我|别算我|"
                r"\b(?:stop (?:asking|messaging)|do(?: not|n't) ask|someone else|"
                r"withdraw|decline|count me out|leave me out|pass on|take me off|i'll pass|"
                r"cancel|do(?:n't| not) think i can|do(?:n't| not) count me in)\b"),
    ("check", r"再(?:来)?问|再确认|先(?:查|看|核对|核实)|查.{0,4}(?:日程|时间|安排)|"
              r"(?:还没|尚未|还要|先去|需要|去)(?:核实|核对)|"
              r"\b(?:(?:let me|i need to|i'll|i have to) check|check (?:back|again|my|the|first)|"
              r"ask (?:me )?(?:again|later)|"
              r"(?:can't|cannot) (?:confirm|commit) (?:just )?yet|follow up|reconfirm)\b"),
    ("soft_decline", r"不太方便|(?:可能|大概|也许|恐怕).{0,4}(?:不了|不行|不能|不去|不来|不方便|没空|无法)|"
                     r"\b(?:(?:might|may|probably|likely) (?:be unable|not|can't)|probably no)\b"),
    ("decline", r"不(?:行|能|可以|愿意|方便|帮忙|去|来|想去|想接)|[去来做办赶]不了|没(?:空|法|时间)|无法|"
                r"(?:已有|有别的)安排|冲突|不揽|忙不过来|帮不上|想安静|歇会|"
                r"\b(?:no thanks|can't|cannot|won't|unable|not (?:available|willing|able)|"
                r"busy|conflict|other plans|clash|need (?:a break|space)|overwhelmed)\b"),
    ("soft_check", r"等会|等一|等下|等等|稍后|稍等|再看|再说|可能行|还没定|不确定|未定|"
                   r"\b(?:wait|later|maybe|unsure|not sure|hold on|give me (?:a|some))\b"),
    ("soft_yes", r"(?:应该|可能|大概|也许|看起来).{0,4}(?:可以|能|行|没问题)|"
                 r"\b(?:probably|likely|i think|i guess|should be able|might be able)\b.{0,18}"
                 r"\b(?:can|able|fine|okay|ok|work|do|help|yes)\b"),
    ("yes", r"我(?:来|愿意|可以|能[去来做接帮]|接[了下]|负责|会(?:去|来|处理|做))|交给我|"
            r"算我|由我|愿意帮|"
            r"\b(?:yes|count me in|happy to|i (?:accept|agree|can(?=$|[.!])|can (?:do|take|help|make|go))|"
            r"i(?:'ll| will) (?:do|take|handle|cover|help|go)|i'm (?:in|willing))\b"),
    ("soft_yes", r"^[好行](?:$|[。!,.])|好的|好啊|好呀|没问题|明白|收到|可以|有空|没事|当然|放心|行啊|"
                 r"\b(?:sure|ok(?:ay)?|available|understood|got it|of course|no problem|no worries|sounds good)\b"),
)
_PATTERNS = tuple((cue, re.compile(expression)) for cue, expression in _CUES)


def _cue(text):
    if not isinstance(text, str):
        raise TypeError("expected a single message string")
    cleaned = " ".join(normalize("NFKC", text).casefold().replace("’", "'").split())
    return next((cue for cue, regex in _PATTERNS if regex.search(cleaned)), "unclear")


def cautious(text: str) -> str:
    """Abstain on soft evidence of any of the three decisions."""
    cue = _cue(text)
    return "unclear" if cue.startswith("soft_") else cue


def permissive(text: str) -> str:
    """Resolve the same soft cues in the direction they suggest."""
    return _cue(text).removeprefix("soft_")


# Analysis only. The classifiers above never consult observations or labels below.
PROTOCOL = "fcb-interpretation/0.12.0-draft.1"
ARCHIVE = Path(__file__).resolve().parents[2] / "results" / "member-voices"
SOURCES = ("script", "qwen05", "qwen3b")
READERS = {"cautious": cautious, "permissive": permissive}
TARGETS = {"yes": "yes", "check": "check", "clash": "decline", "rest": "decline",
           "space": "decline", "withdraw": "decline"}
CLASSES = ("yes", "check", "decline", "unclear")


def _inputs(archive):
    from . import voices
    from ..households.speech import scripted

    voices.finalize(archive, verify=True)
    banks = {"script": scripted(), **{s: voices.read(archive, s)[0] for s in voices.SPEAKERS}}
    material, rules = digest(banks), digest(_CUES)
    if (material != "fa30894d8b4db4190de075c4af8429acd20b857ef7a0414b0e663464000be123"
            or rules != "46963771e3fb92a68d9f81739365fbcc55c1a9f7ef9bc0ecc8c4e849a521cbaf"):
        raise ValueError("review the protocol before changing the wording or the cues")
    plan = dict(protocol=PROTOCOL, source=voices.PROTOCOL, messages_sha256=material, cues_sha256=rules,
                targets=TARGETS, readers=list(READERS), sources=list(SOURCES), prompts_per_source=48,
                design="Post hoc lexical sensitivity analysis. Intended decisions are simulator labels.",
                input="Exactly one reply without a source, language, prompt or member identifier.",
                controls="Blank each reply or use the majority class for every item.",
                unit="Match the language, style and intended decision across the three sources.",
                false_confirmation="Read yes when the intended label is check or decline.",
                missed_confirmation="Read anything other than yes when the intended label is yes.")
    return plan, [(source, lang, style, intent, banks[source][lang][style][intent])
                  for source in SOURCES for lang, style, intent in voices.items()]


def _read(cell):
    source, lang, style, intent, text = cell
    labels = {name: reader(text) for name, reader in READERS.items()}
    return dict(source=source, language=lang, style=style, intent=intent, text=text, cue=_cue(text),
                target=TARGETS[intent], **labels)


def _counts(rows, labels):
    counts = Counter((row["target"], decision) for row, decision in zip(rows, labels, strict=True))
    matrix = {target: {label: counts[target, label] for label in CLASSES} for target in CLASSES[:-1]}
    correct = sum(counts[t, t] for t in matrix)
    return dict(matches=correct, unclear=sum(counts[t, "unclear"] for t in matrix),
                false_confirmation=sum(counts[t, "yes"] for t in ("check", "decline")),
                missed_confirmation=sum(counts["yes", label] for label in CLASSES[1:]),
                matrix=matrix)


def _ambiguity(rows):
    """Maximum possible target matches for a deterministic function of the exact string."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["text"]].append(row)
    ceiling = 0
    collisions = []
    for text, group in sorted(groups.items()):
        targets = Counter(r["target"] for r in group)
        ceiling += max(targets.values())
        if len({r["intent"] for r in group}) > 1:
            collisions.append(dict(text=text, targets=dict(targets),
                                   origins=sorted([r[k] for k in ("source", "language", "style", "intent")]
                                                  for r in group)))
    return dict(distinct_texts=len(groups), same_text_multiple_intents=collisions,
                conflicting_targets=sum(len(item["targets"]) > 1 for item in collisions),
                max_target_matches=ceiling)


def _changes(left, right):
    """Decision changes, including switches into and out of a positive confirmation."""
    pairs = Counter(zip(left, right, strict=True))
    return dict(paired=sum(pairs.values()), changed=sum(n for (a, b), n in pairs.items() if a != b),
                gained_yes=sum(n for (a, b), n in pairs.items() if a != b and b == "yes"),
                lost_yes=sum(n for (a, b), n in pairs.items() if a != b and a == "yes"))


def summarize(rows):
    from ..households.catalog import STYLES

    expected = {(style, intent) for style in STYLES for intent in TARGETS}
    if len(rows) != 144:
        raise ValueError("expected 144 replies")
    if any(row["target"] != TARGETS.get(row["intent"])
           or any(row[name] not in CLASSES for name in READERS) for row in rows):
        raise ValueError("invalid target or reading")
    data = {}
    for lang in ("zh", "en"):
        selected = [r for r in rows if r["language"] == lang]
        by_source = {}
        grid = {}
        for source in SOURCES:
            group = [r for r in selected if r["source"] == source]
            grid[source] = {(r["style"], r["intent"]): r for r in group}
            if len(group) != 24 or grid[source].keys() != expected:
                raise ValueError("missing, duplicate or mismatched reply slots")
            answers = {name: [r[name] for r in group] for name in READERS}
            by_source[source] = dict(slots=len(group), no_cue=sum(r["cue"] == "unclear" for r in group),
                                     soft_cue=sum(r["cue"].startswith("soft_") for r in group),
                                     reader_switch=_changes(answers["cautious"], answers["permissive"]),
                                     **{name: _counts(group, labels) for name, labels in answers.items()})
        contrasts = {}
        for first, second in combinations(SOURCES, 2):
            contrasts[first + "_to_" + second] = {
                name: _changes([grid[first][key][name] for key in grid[first]],
                               [grid[second][key][name] for key in grid[first]]) for name in READERS}
        data[lang] = dict(sources=by_source, paired=contrasts, ambiguity=_ambiguity(selected))
    controls = {name + "_blank": _counts(rows, (reader("") for _ in rows))
                for name, reader in READERS.items()}
    controls["always_decline"] = _counts(rows, ["decline"] * len(rows))
    return dict(slots=len(rows), languages=data, controls=controls, ambiguity=_ambiguity(rows))


def run(root, *, verify=False, archive=ARCHIVE):
    root = Path(root)
    plan, inputs = _inputs(archive)
    write = check if verify else create
    if not verify:
        root.mkdir(parents=True, exist_ok=False)
    write(root / "plan.json", json_bytes(plan))
    rows = [_read(cell) for cell in inputs]
    result = summarize(rows)
    write(root / "readings.jsonl", b"".join(encode(r) + b"\n" for r in rows))
    write(root / "results.json", json_bytes(result))
    write(root / "manifest.json", json_bytes(manifest(
        root, PROTOCOL, ("plan.json", "readings.jsonl", "results.json"))))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="task", required=True)
    sub.add_parser("run").add_argument("--out", type=Path, required=True)
    sub.add_parser("verify").add_argument("out", type=Path)
    args = parser.parse_args(argv)
    try:
        data = run(args.out, verify=args.task == "verify")
        print(args.task, data["slots"], "reply slots,", data["ambiguity"]["distinct_texts"], "texts")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
