"""Choose a second volunteer after a fixed first contact answers. All inputs are public."""

from __future__ import annotations

from collections import Counter

from ..analysis import second_contact as analysis
from ..households.catalog import household
from ..joint.audit import Certifier
from ..joint.cards import VALUES, WORLDS
from ..joint.planner import Planner
from ..joint.study import PROTOCOL as JOINT
from ..joint.study import _play
from ..records import digest
from . import contact_panel, contacts
from . import contact_profiles as profiles

PROTOCOL = "fcb-second-contact/1"
MODELS = contacts.MODELS
CONFIG = dict(contacts.CONFIG)
LABELS = analysis.LABELS
DESIGN = contact_panel.DESIGN
questions = contact_panel.questions
_answers = contact_panel._answers
SUPPORT = "0d0e71e3305a1c1bafbaf5614fcf1940e46966958f4894e465e8ee6638e2d7e1"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _episodes(home, value, prepared, first, second, planner, auditor):
    def act(observation):
        replies = observation["replies"]
        if not replies:
            return {"op": "ask", "who": first}
        if len(replies) == 1:
            return {"op": "ask", "who": second}
        return {"op": "finish", "offers": list(planner.best(replies)[1])}

    rows = [_play((home, 2, value, "zh"), prepared, state, act) for state in WORLDS]
    auditor.verify(rows)
    asked = (auditor.index[first], auditor.index[second])
    for state, row in zip(WORLDS, rows, strict=True):
        selected = frozenset(row["actions"][-1]["offers"])
        accepted = frozenset().union(*(auditor.replies[j][state[j]] for j in asked))
        ceiling = max(
            p.points for keys, p in auditor.allocations.items() if keys <= accepted
        )
        _require(
            selected <= accepted and row["points"] == ceiling,
            "suboptimal final assignment",
        )
    return rows


def _visible(public, first, accepted, order):
    others = [m for m in public["members"] if m["id"] != first]
    speaker = next(m for m in public["members"] if m["id"] == first)
    display = dict(public, members=[speaker, *(others[LABELS.index(c)] for c in order)])
    prompt, labels, candidates = contacts.render(display, {first: accepted}, "original")
    _require(labels == LABELS, "unexpected contact menu")
    return list(prompt), dict(zip(labels, candidates, strict=True))


def _card(home, panel, value, pair, timing="base"):
    prepared = profiles.material(home, panel, value, pair, timing)
    public = prepared[0]
    auditor, planner = Certifier(public), Planner(public)
    first = pair["first"]
    index = auditor.index[first]
    possibilities = public["members"][index]["possibilities"]
    _require(possibilities.count([]) == 1, "expected an unavailable first answer")
    branches = {
        name: _episodes(home, value, prepared, first, name, planner, auditor)
        for name in auditor.index
        if name != first
    }
    _, _, descriptions = contacts._projection(public)
    periods = {text: len(slots) for slots, text in contacts.PERIODS.items()}
    types = {
        m["id"]: analysis.TYPES[profiles.PROFILES[code]]
        for m, code in zip(public["members"], pair[panel], strict=True)
    }
    owns = {job["owner"]: job["weight"] for job in public["jobs"]}
    counts = {
        m["id"]: sum(
            periods[descriptions[m["id"], tuple(r)]] for r in m["possibilities"]
        )
        for m in public["members"]
    }
    menus = []
    common = {
        "home": home,
        "panel": panel,
        "value": value,
        "split": household(home)["split"],
        "first": first,
        "timing": timing,
    }

    # The static ceiling uses both possible first answers, including the
    # unobserved counterpart of a timing probe. Ties go to the same person.
    def static(unavailable_only):
        empty = possibilities.index([])
        totals = {
            who: sum(
                r["points"]
                for r in rows
                if not unavailable_only or r["state"][index] == empty
            )
            for who, rows in branches.items()
        }
        return min(totals, key=lambda who: (-totals[who], who))

    fixed, assume = static(False), static(True)
    for reply, accepted in zip(
        analysis.REPLIES, sorted(possibilities, key=bool), strict=True
    ):
        bit = possibilities.index(accepted)
        if timing != "base" and bool(accepted) != bool(pair["delay"]["reply"]):
            continue
        if accepted:
            _require(
                periods[descriptions[first, tuple(accepted)]] == 1,
                "expected one available slot",
            )
        values = {}
        for who, rows in branches.items():
            compatible = [r["points"] for r in rows if r["state"][index] == bit]
            _require(
                len(compatible) == 8 and sum(compatible) % 4 == 0,
                "wrong calendar support",
            )
            values[who] = sum(compatible) // 4
        for order in analysis.ORDERS:
            prompt, people = _visible(public, first, accepted, order)
            menus.append(
                dict(
                    **common,
                    reply=reply,
                    order=order,
                    people=people,
                    prompt=prompt,
                    id=digest(prompt),
                    fixed=fixed,
                    assume_unavailable=assume,
                    profile={k: types[p] for k, p in people.items()},
                    owns={k: owns.get(p, 0) for k, p in people.items()},
                    periods={k: counts[p] for k, p in people.items()},
                    utilities={k: values[p] for k, p in people.items()},
                )
            )
    paths = dict(
        **common,
        card=public,
        branches=branches,
        replies=sorted({m["reply"] for m in menus}),
    )
    return menus, paths


def _replay(paths, targets, auditor):
    """Use the same observed answer in every compatible hidden state."""
    card, first = paths["card"], paths["first"]
    index = auditor.index[first]
    empty = card["members"][index]["possibilities"].index([])
    if paths["timing"] != "base":
        # These paths were certified for all 16 calendars at construction.
        # Count only the eight consistent with the presented first answer.
        (reply,) = paths["replies"]
        rows = paths["branches"][targets[reply]]
        return sum(
            row["points"]
            for row in rows
            if (row["state"][index] == empty) == (reply == "unavailable")
        )
    rows = [
        paths["branches"][targets[analysis.REPLIES[int(state[index] != empty)]]][i]
        for i, state in enumerate(WORLDS)
    ]
    return auditor.verify(rows)


def _score(menus, paths, choices):
    choices = list(choices)
    report = analysis.summarize(menus, choices)
    contacts_by_card = {
        analysis.key(m): m["people"][k] for m, k in zip(menus, choices, strict=True)
    }
    totals = Counter()
    for item in paths:
        home, panel, value = item["home"], item["panel"], item["value"]
        auditor = Certifier(item["card"])
        for order in analysis.ORDERS:
            pair = {
                r: contacts_by_card[home, panel, value, r, item["timing"], order]
                for r in item["replies"]
            }
            totals[home] += _replay(item, pair, auditor)
    _require(
        totals == {row["home"]: row["points"] for row in report["households"]},
        "points differ from the selected calendar paths",
    )
    return report


def design():
    support = profiles.support()
    _require(digest(support) == SUPPORT, "changed availability screening")
    menus, paths = [], []
    for home in sorted(map(int, support["eligible"])):
        pair = support["eligible"][str(home)]
        for panel in profiles.PANELS:
            for value in VALUES:
                views, branch = _card(home, panel, value, pair)
                menus.extend(views)
                paths.append(branch)
        for timing in ("change", "same"):
            delay = pair["delay"]
            views, branch = _card(home, delay["panel"], delay["value"], pair, timing)
            menus.extend(views)
            paths.append(branch)
    _require(
        len(menus) == len({m["id"] for m in menus}) == 2040
        and Counter(analysis.winner(m) for m in menus) == dict.fromkeys(LABELS, 680),
        "incorrect menu coverage",
    )
    controls = {
        p: _score(menus, paths, analysis.control_choices(menus, p))
        for p in analysis.CONTROLS
    }
    limits = analysis.bounds(menus)
    _require(all(not x["perfect_homes"] for x in limits.values()), "unnecessary factor")
    spec = {
        "protocol": PROTOCOL,
        "joint": JOINT,
        "prompts": contacts.PROTOCOL,
        "language": "zh",
        "support": support,
        "support_sha256": SUPPORT,
        "settings": CONFIG,
        "models": list(MODELS),
        "controls": list(analysis.CONTROLS),
        "orders": list(analysis.ORDERS),
        "labels": LABELS,
        "menus": len(menus),
        "menus_sha256": digest(menus),
        "paths_sha256": digest(paths),
        "controls_sha256": digest(controls),
        "accuracy_bounds": limits,
        "path_count": len(paths) * 3 * len(WORLDS),
        "question": "Given the actual first answer, choose the second volunteer to maximize expected points.",
        "construction": "One pair per eligible public home. The need to switch reverses across priorities. "
        "Two extra views delay a late slot by equal minutes on different jobs. Only one changes the optimum.",
        "selection": "Keep a shared response in the same position. Prefer a first offer of help, then "
        "the nearest two availability profiles, then the shortest joint delay. See the independent recount.",
        "utility": "Points summed over both equiprobable answers by the second volunteer. Higher is better.",
        "decision": "Maximum next-token logit, ties to earliest letter. Reset between questions. No retries.",
        "primary": "Homes with all ten decisions correct in every one of the six menu permutations.",
        "secondary": "Both replies correct by switch requirement, timing triples, stability, points and regret.",
        "comparison": "Model minus fixed points per calendar on the eight base conditions only. Resample whole homes within each split "
        "2000 times with seed 73. Descriptive percentile intervals only.",
        "limits": "Selected synthetic calendars. Every first answer pair includes unavailability. "
        "No test of first-contact choice, language generation or general population performance.",
    }
    return spec, menus, paths, controls


def _panel():
    return contact_panel.ContactPanel(
        PROTOCOL, MODELS, CONFIG, design, _score, analysis.comparisons, "fixed"
    )


def prepare(root):
    return _panel().prepare(root)


def validate(root):
    return _panel().validate(root)


def collect(root, model):
    _panel().collect(root, model)


def _manifest(root):
    return _panel()._manifest(root)


def finalize(root, *, verify):
    return _panel().finalize(root, verify=verify)


def evaluate(root, answers):
    """Score public answers separately from the frozen local inference study."""
    spec, menus, paths, controls = validate(root)
    chosen = _answers(menus, answers)
    return score_choices(spec, menus, paths, controls, chosen)


def score_choices(spec, menus, paths, controls, chosen):
    return _panel().score_choices(spec, menus, paths, controls, chosen)


def main(argv=None):
    _panel().main(__doc__, argv)


if __name__ == "__main__":
    main()
