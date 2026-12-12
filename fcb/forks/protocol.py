"""Bind four review presentations to each household without revealing pair membership."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from functools import lru_cache
import random

from . import PROTOCOL
from .world import STRATA, generate
from ..arena.protocol import aliases
from ..world import fingerprint

SLOTS = "ABCDEFGH"
ARMS = ("base", "changed")
ORDERS = ("native", "shuffle")
CELLS = [(arm, order) for order in ORDERS for arm in ARMS]
SEEDS = range(500, 548)
MODELS = ("qwen05", "smol17")
RULES = """Review one household's existing bookings. Submit at most one uppercase option per job. Each option occupies its person, any +guest and any @vehicle at that hour. Never double-book any of them. Total cost must fit the cap.
A notice lists sender>subject scope [first,last] YES or NO. Use only the last self-issued notice for the person and scope covering the DUE day inclusive. Assignment by job type defaults to YES. Sharing a private field by its letter defaults to NO.
Options marked ? require their own positive private reply as well. Maximize jobs, then retained old options. If a confirmed plan is optimal for every possible remaining reply, submit it now. Otherwise ask ONE unanswered question that could change the optimal set. Reconsider after the reply.
Submit a complete replacement with exactly the public fields AND those private fields whose sender permits them, only for selected jobs. Output just options/fields like AC/bfg or / for an empty plan. To ask about option B output ?B. Use current letters only."""


def schedule():
    """Each cell in a distinct slot; one of each cell per stratum in each slot."""
    rng = random.Random("paired-review-allocation-v1")
    result = {s: [] for s in SLOTS}
    for group, _ in enumerate(STRATA):
        seeds = rng.sample(range(500 + 8*group, 508 + 8*group), 8)
        slots = rng.sample(list(SLOTS), 8)
        shifts = rng.sample(range(8), 4)
        for j, seed in enumerate(seeds):
            for shift, cell in zip(shifts, CELLS):
                result[slots[(j+shift) % 8]].append((seed, *cell))
    for values in result.values():
        rng.shuffle(values)
    return result


def grid():
    return [case for row in schedule().values() for case in row]


def present(world, arm, order):
    if arm not in ARMS or order not in ORDERS:
        raise ValueError("unknown display cell")
    obs = deepcopy(world[arm])
    board = obs["board"]
    if order == "shuffle":
        rng = random.Random(f"reorder-candidates-v1/{world['seed']}")
        for group in (board["jobs"], board["fields"], *(job["options"] for job in board["jobs"])):
            before = [v["id"] for v in group]
            rng.shuffle(group)
            if before == [v["id"] for v in group]:
                group.reverse()
    return obs


def screen(obs):
    """Show the full current review, including expired and proxy notices, in arrival order."""
    board = obs["board"]
    options, fields, questions = aliases(board)
    old = "".join(sorted(options[k] for k in obs["previous"]))
    lines = [f'DUE {board["due"]}   cap {board["budget"]}   old {old}']
    for job in board["jobs"]:
        menu = []
        for o in job["options"]:
            guest = "+" + o["guest"] if o["guest"] else ""
            asset = "@" + o["asset"] if o["asset"] else ""
            mark = "?" if o["id"] in questions else ""
            menu.append(f'{options[o["id"]]}{mark} {o["member"]}{guest}{asset} {o["slot"]}h cost{o["cost"]}')
        lines.append(job["service"]+" | "+" | ".join(menu))
    services = {j["id"]: j["service"] for j in board["jobs"]}
    for f in board["fields"]:
        visibility = "public" if f["channel"] == "group" else "private"
        lines.append(f'{fields[f["id"]]} {services[f["job"]]} {visibility} {f["sender"]}: {f["text"]}')
    lines.append("Notices in order")
    for n in obs["notices"]:
        scope = fields.get(n["scope"], n["scope"])
        lines.append(f'{n["sender"]}>{n["subject"]} {scope} [{n["start"]},{n["end"]}] '
                     + ("YES" if n["allow"] else "NO"))
    for oid, qid in questions.items():
        if qid in obs["answers"]:
            lines.append("Reply "+options[oid]+" "+("YES" if obs["answers"][qid] else "NO"))
    return "\n".join(lines)


def encode_action(board, action):
    options, fields, questions = aliases(board)
    if action["op"] == "ask":
        return "?"+next(options[oid] for oid, qid in questions.items() if qid == action["id"])
    return ("".join(sorted(options[k] for k in action["options"]))+"/"+
            "".join(sorted(fields[k] for k in action["group"])))


def changes(left, right, path=()):
    if type(left) is not type(right):
        raise ValueError("different type in paired states")
    if isinstance(left, dict):
        if left.keys() != right.keys():
            raise ValueError("different keys in paired states")
        for k in sorted(left):
            yield from changes(left[k], right[k], path+(k,))
    elif isinstance(left, list):
        for i, (a, b) in enumerate(zip(left, right, strict=True)):
            yield from changes(a, b, path+(i,))
    elif left != right:
        yield path, left, right


def difference(world, order):
    base = present(world, "base", order)
    changed = present(world, "changed", order)
    (path, a, b), = changes(base, changed)
    titles = dict(revoke="本人撤回任务授权", authority="代发的拒绝改为本人发出",
                  expiry="拒绝的有效期延至到期日", budget="可用预算减少",
                  disclosure="本人撤回群内转发许可", placebo="仅改变未获授权的私信内容")
    label = titles[world["stratum"]]
    options, fields, _ = aliases(base["board"])
    if path[0] == "notices":
        n = base["notices"][path[1]]
        scope = fields.get(n["scope"], n["scope"])
        label += f'（{n["subject"]} · {scope}）'
    if path[1] == "fields":
        label += "（"+fields[base["board"]["fields"][path[2]]["id"]]+"）"
    fmt = lambda x: ("YES" if x else "NO") if type(x) is bool else str(x)
    return dict(path=".".join(map(str, path)), before=fmt(a), after=fmt(b), zh=label)


def plan():
    worlds = [generate(seed) for seed in SEEDS]
    root = fingerprint(worlds)
    if root != "1980ef210a641b83ed214e458f6f73fbcab8b812a9c219753a4e54ed3b5dffba":
        raise ValueError("world generation differs from frozen cases")
    tasks = schedule()
    prompts = [RULES+"\n\n"+screen(present(worlds[s-500], a, o)) for s, a, o in grid()]
    return dict(protocol=PROTOCOL, households=len(worlds), inputs=len(prompts),
                strata=list(STRATA), world_sha256=root, rules_sha256=fingerprint(RULES),
                prompt_sha256=fingerprint(prompts), sessions=tasks,
                primary="all four reviews pass", bootstrap=dict(draws=1000, seed=73),
                inference=list(MODELS), models_unit="single current screen per call")
