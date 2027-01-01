"""Choose a second contact as one job crosses the start of another by one minute."""

from __future__ import annotations

from collections import Counter

from ..analysis import contact_boundary as analysis
from ..analysis.second_contact import LABELS, ORDERS, REPLIES
from ..joint.audit import Certifier
from ..joint.cards import WORLDS
from ..records import digest
from . import boundary_cards as cards
from . import contacts
from .contact_panel import ContactPanel


def _score(menus, paths, choices):
    """Replay the actual assignment selected for every compatible household calendar."""
    chosen = list(choices)
    report = analysis.summarize(menus, chosen)
    by_key = {
        (m["home"], m["phase"], m["reply"], m["order"]): m["people"][choice]
        for m, choice in zip(menus, chosen, strict=True)
    }
    totals = Counter()
    seen = set()
    for item in paths:
        h, phase = item["home"], item["phase"]
        if (h, phase) in seen:
            raise ValueError("repeated calendar")
        seen.add((h, phase))
        audit = Certifier(item["card"])
        index = audit.index[item["first"]]
        empty = item["card"]["members"][index]["possibilities"].index([])
        for order in ORDERS:
            rows = []
            for i, state in enumerate(WORLDS):
                reply = REPLIES[int(state[index] != empty)]
                second = by_key[h, phase, reply, order]
                rows.append(item["branches"][second][i])
            totals[h] += audit.verify(rows)
    if seen != {(r["home"], r["phase"]) for r in menus} or totals != {
        row["home"]: row["points"] for row in report["households"]
    }:
        raise ValueError("selected calendars disagree with scores")
    return report


def design():
    support, menus, paths = cards.build()
    controls = {
        name: _score(menus, paths, analysis.control_choices(menus, name))
        for name in analysis.CONTROLS
    }
    for name in analysis.CONTROLS:
        if name == "conditional":
            continue
        row = controls[name]["totals"]["all"]
        if row["tables_correct"] or row["correct"] > 960:
            raise ValueError("a factor-blind control passed a whole table")
    spec = {
        "protocol": cards.PROTOCOL,
        "prompts": contacts.PROTOCOL,
        "language": "zh",
        "models": list(contacts.MODELS),
        "settings": dict(contacts.CONFIG),
        "labels": LABELS,
        "orders": list(ORDERS),
        "menus": len(menus),
        "menus_sha256": digest(menus),
        "paths_sha256": digest(paths),
        "controls_sha256": digest(controls),
        "path_count": len(paths) * 3 * len(WORLDS),
        "patterns": analysis.patterns(menus),
        "accuracy_bounds": analysis.accuracy_bounds(menus),
        **support,
        "question": "Does a one-minute overlap change the best second person only for the relevant first reply?",
        "screen": "For each original ABC prompt, each of the three jobs and offsets 0 to 4, "
        "extend both periods until an end meets another job's start. Preserve all three "
        "scores on the observed reply. Add one minute to the same job. Require a unique "
        "switch, and a unique unchanged choice among those two people on the other reply. "
        "Also shorten the touching intervals by one minute. Require unchanged scores under "
        "both replies and the same cross-job end-to-start equalities as under overlap.",
        "tie_break": "Smallest offset, then least SHA-256 of compact UTF-8 JSON [protocol,source_id,job]. "
        "Jobs are numbered from 1 in display order.",
        "utility": "Sum over the two equally likely answers. Divide by two for expected points.",
        "decision": "All prompts in ascending prompt digest order. Reset for each prompt. "
        "Largest next-token logit, ties to earliest letter. No retries.",
        "primary": "Correct six-cell tables by household and display order, out of 192. "
        "Both first answers at all three durations must be correct in the same order.",
        "secondary": "All six tables per home, switches and false switches, order stability, "
        "expected points, regret and accuracy on additional versus repeated wordings. "
        "Also count whole tables in homes with no prompt from the source study, and separately "
        "in transfer homes whose payoff pattern is absent from development.",
        "comparison": "Model minus without_minute in mean expected points and share of complete tables, "
        "paired by household within each split. Resample whole homes 2000 times with seed 73. "
        "Report descriptive percentile intervals.",
        "accuracy_bound": "A deterministic answer invariant to either factor can get at most "
        "five of six cells right per household and order. For endpoint_matches, replace end "
        "times with their exact equality relations to other jobs' starts and keep all other text.",
        "limits": "Public synthetic households selected after examining second-contact controls. "
        "Repeated prompts can be unevenly distributed. A single duration can cross multiple "
        "task starts. No independent holdout or claim about unselected households.",
    }
    return spec, menus, paths, controls


PANEL = ContactPanel(
    cards.PROTOCOL,
    contacts.MODELS,
    dict(contacts.CONFIG),
    design,
    _score,
    analysis.comparisons,
    "without_minute",
)


def main(argv=None):
    PANEL.main(__doc__, argv)


if __name__ == "__main__":
    main()
