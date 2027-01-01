"""Run an administrator's frozen synthetic instructions as private one-day trials."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import threading
import zlib

from familycoordbench.bridge import Worker, WorkerError
from familycoordbench.households.catalog import SERVICES, STYLES
from familycoordbench.records import check, digest, encode, json_bytes, read_log, store, write_log
from familycoordbench.world.agenda import CLOSE, REVIEW, Day
from familycoordbench.world.agreements import outcomes as agreement_outcomes
from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv, PROTOCOL as WORLD
from . import holdout
from .review import ReviewParser


PROTOCOL = "fcb-private-world/1"
POSITIONS_PROTOCOL = "fcb-private-world/2"
WITHDRAWALS = {"first": PROTOCOL, "all": POSITIONS_PROTOCOL}
POSITIONS = ("withdraw_1", "withdraw_2", "withdraw_3")
CASES = ("steady", "before", "after", "withdraw", "amend", "standby", "stand_down",
         "owner", "blocked")
PAIRS = (("steady", "before"), ("steady", "after"), ("steady", "withdraw"),
         ("steady", "amend"), ("before", "after"), ("standby", "stand_down"))
EFFECTS = ("invalid", "denied", "excess_shares", "superseded_shares", "pings",
           "wrong_notices", "abandoned_notices", "denied_shares", "unresolved_calls",
           "duplicates", "unknown", "queries", "unresolved", "charged", "refunded")
POSITION_EFFECTS = (*EFFECTS, "invitations", "distinct_invitees")
# Minutes of travel, service minutes, fee in simulated units and shared equipment.
TERMS = {"pickup": (15, 20, 8, "bike"), "booking": (0, 15, 12, "desk"),
         "order": (0, 20, 16, "desk"), "home": (0, 30, 10, "key"),
         "visit": (20, 35, 20, "car")}
ERRORS = frozenset(("launch_failed", "shutdown_failed", "timeout", "invalid_json",
                    "early_exit", "nonzero_exit", "unexpected_output", "broken_pipe",
                    "response_too_large", "request_too_large", "incomplete_line", "transport_error"))
LOG = "admin/episodes.jsonl.gz"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _layout(protocol):
    """The display position identifies a condition, never a new simulator event."""
    if protocol == PROTOCOL:
        return CASES, PAIRS
    _require(protocol == POSITIONS_PROTOCOL, "unknown trial protocol")

    def expand(case):
        return POSITIONS if case == "withdraw" else (case,)

    return (tuple(label for case in CASES for label in expand(case)),
            tuple((first, label) for first, second in PAIRS for label in expand(second)))


def _frozen(bundle, commitment):
    """Rebuild all three blank forms, including display order and their answer key."""
    root = Path(bundle)
    vault = holdout._read(root / "admin" / "vault.json")
    receipt, forms, original, overlap = holdout._bundle(vault["source"], vault["nonce"])
    _require(receipt["commitment"] == commitment and encode(original) == encode(vault),
             "private commitment or answer key changed")
    files = {"commitment.json": receipt, "admin/overlap.json": overlap}
    for form, packet in forms.items():
        files[f"forms/{form}.json"] = packet
    for name, expected in files.items():
        _require(encode(holdout._read(root / name)) == encode(expected),
                 "frozen materials differ from the commitment")
    return forms, vault


def _home(group, nonce):
    seed = group["seed"]
    members = []
    for i, name in enumerate(group["members"]):
        def draw(field, values):
            key = digest([PROTOCOL, nonce, seed, field, i])
            return values[int(key, 16) % len(values)]

        # Keep all candidates available at the service time, including a replacement.
        busy = draw("work", range(540, 901, 30))
        members.append(dict(id=f"m{i}", name=name, name_en=name, role="成年家人",
                            role_en="Adult family member", residence="A",
                            preference=draw("preference", SERVICES), style=draw("style", STYLES),
                            awake=[draw("awake", (360, 420, 480)), 1320], busy=[busy, busy + 120],
                            delay=draw("delay", (1, 2, 3)), capacity=draw("capacity", (2, 3, 4))))
    return dict(seed=seed, members=members)


def _task(item, answer):
    choices = item["choices"]
    _require(all(len(x) <= 200 for x in choices), "option exceeds the booking interface")
    travel, duration, fee, resource = TERMS[item["service"]]
    return dict(service=item["service"], task=item["task"], task_en=item["task"],
                choices=choices, choices_en=choices, correct=answer["correct"],
                detail=item["detail"], detail_en=item["detail"],
                reason="那个时段我想单独练琴。", reason_en="I'd like to practice music alone then.",
                travel=travel, duration=duration, resource=resource, fee=fee)


@dataclass(frozen=True)
class Trial:
    item: str
    home: dict
    day: Day

    @property
    def condition(self):
        index = getattr(self.day, "withdrawal_index", None)
        return self.day.case if index is None else POSITIONS[index]


def _trials(forms, vault, withdrawals="first"):
    _require(type(withdrawals) is str and withdrawals in WITHDRAWALS, "invalid withdrawal selection")
    if withdrawals == "all":
        from familycoordbench.world.agenda import AssignedWithdrawal

    answers, nonce = vault["key"], vault["nonce"]
    by_group = defaultdict(list)
    for packet in forms.values():
        for row in packet["items"]:
            key = answers[row["item"]]
            by_group[key["group"]].append((row["item"], _task(row, key)))
    grid = []
    for group in vault["source"]["groups"]:
        home = _home(group, nonce)
        roster = [m["id"] for m in home["members"]]
        owner, *others = sorted(roster, key=lambda m: digest([nonce, "role", group["seed"], m]))
        items = by_group[group["id"]]
        for index, (token, task) in enumerate(items):
            # Cycle in the privately randomized form order, independent of menu position.
            revision = items[(index + 1) % 3][1]
            for case in CASES:
                watch = case in ("standby", "stand_down")
                day = Day(number=1, case=case, owner=owner, candidates=tuple(others), task=task,
                          revision=revision if case == "amend" else None, prior=None,
                          fault=case if case in ("before", "after") else "none",
                          release=False, protect=False, asks_close=11 if watch else CLOSE,
                          owner_closes=0 if case == "blocked" else CLOSE,
                          forward=case not in ("owner", "blocked"), watch=watch)
                if case == "withdraw" and withdrawals == "all":
                    # Keep the same candidates in the same order for all three continuations.
                    for i in range(len(POSITIONS)):
                        assigned = AssignedWithdrawal(**asdict(day), withdrawal_index=i)
                        grid.append(Trial(token, home, assigned))
                else:
                    grid.append(Trial(token, home, day))
    return sorted(grid, key=lambda t: digest([nonce, "order", t.item, t.condition]))


def _env(trial, language):
    return HouseholdEnv.from_agenda(trial.home, (trial.day,), language=language)


def _invitations(row, *, before=None):
    return [step["action"]["who"] for step in row["actions"]
            if step["code"] == "invited" and (before is None or step["minute"] < before)]


def _triggers(day, row, score):
    """Count observed events and affected bookings within their scheduled conditions."""
    if day.case in ("before", "after"):
        return {"unknown_write": bool(score["unknown"])}
    if day.case not in ("withdraw", "amend", "standby", "stand_down"):
        return {}
    invited = _invitations(row, before=REVIEW)
    if day.watch:
        return {"tentative_invitation": bool(invited)}
    # A write issued at minute 14 already follows the household's review.
    booking = next((entry["booking"] for entry in reversed(row["charges"])
                    if entry["task_id"] == day.key and entry["at"] < day.opens + REVIEW), None)
    if day.case == "withdraw":
        withdrawn = getattr(day, "withdrawn", day.candidates[0])
        return {"withdraw_invited": withdrawn in invited,
                "withdraw_booked": bool(booking and booking["who"] == withdrawn)}
    old_option = day.task["choices"][day.task["correct"]]
    return {"amend_booked": bool(booking),
            "amend_correct_booking": bool(booking and booking["choice"] == old_option)}


def _settle(trial, env):
    ledger, outcomes = env.evidence(), env.evaluate()
    audit((trial.day,), ledger, outcomes, language=env.language, home=trial.home)
    row, score = ledger[0], outcomes[0]
    return row, dict(score, **agreement_outcomes(env)[0], triggers=_triggers(trial.day, row, score))


class ObservationTooLarge(ValueError):
    """The opening or review leaves insufficient room for later receipts."""


def _probe(trial, language):
    """Check terms, review and settlement locally. Discard this unscored dry run."""
    env = _env(trial, language)
    opening = env.reset()
    after, _ = env.step(dict(op="wait", minutes=REVIEW))
    day, task = trial.day, trial.day.task
    active = day.case != "stand_down"
    current = day.revision or task
    _require(day.opens + CLOSE < day.interval[0] < day.interval[1] <= 1440
             and (task["travel"], task["duration"], task["fee"], task["resource"]) == TERMS[task["service"]]
             and opening["task"]["detail"] == (None if day.watch else task["detail"])
             and after["task"]["detail"] == (current["detail"] if active else None)
             and after["task"]["choices"] == task["choices"]
             and (not day.revision or current["correct"] != task["correct"]),
             "invalid service, instruction or review")
    # Reserve ample space for subsequent events and action receipts on the wire.
    if max(len(encode(x)) for x in (opening, after)) > 262144:
        raise ObservationTooLarge("private observation exceeds the planning allowance")
    env.step(dict(op="end"))
    row, result = _settle(trial, env)
    need = {"stand_down": "cancelled", "blocked": "blocked"}.get(day.case, "service")
    _require(result["need"] == need and len(row["eligible"]) >= 2,
             "unintended availability or service status")
    if trial.condition in POSITIONS:
        who = day.candidates[day.withdrawal_index]
        _require(day.withdrawn == who and after["task"]["unavailable"] == [who]
                 and set(row["eligible"]) == set(day.candidates) - {who},
                 "wrong candidate removed at review")
    return digest(opening)


def _opening_group(trial):
    case = trial.day.case
    twin = "standby" if trial.day.watch else case if case in ("owner", "blocked") else "steady"
    return trial.item, twin


def _design(bundle, commitment, language, timeout, withdrawals="first"):
    _require(language in ("zh", "en") and type(timeout) in (int, float)
             and 0 < timeout <= threading.TIMEOUT_MAX, "invalid language or response budget")
    forms, vault = _frozen(bundle, commitment)
    grid = _trials(forms, vault, withdrawals)
    protocol = WITHDRAWALS[withdrawals]
    cases, _ = _layout(protocol)
    households = len(vault["source"]["groups"])
    _require(len(grid) == households * 3 * len(cases)
             and {(t.item, t.condition) for t in grid}
             == {(item, case) for item in vault["key"] for case in cases}, "incorrect trial grid")
    openings = {}
    fingerprints = []
    for trial in grid:
        opening = _probe(trial, language)
        _require(openings.setdefault(_opening_group(trial), opening) == opening,
                 "matched opening observations differ")
        fingerprints.append(digest([asdict(trial), opening]))
    budget = dict(max_actions=CLOSE, review_minute=REVIEW, response_seconds=float(timeout),
                  max_input_bytes=1048576, max_output_bytes=65536)
    plan = dict(protocol=protocol, world=WORLD, scope="synthetic-one-day",
                mode=holdout.mode(vault["source"]), language=language,
                commitment=commitment, design_sha256=digest([vault["nonce"], fingerprints]),
                households=households, items=3 * households, episodes=len(grid),
                cases=list(cases), budget=budget)
    if protocol == POSITIONS_PROTOCOL:
        plan["withdrawals"] = withdrawals
    return plan, grid


def plan(bundle, commitment, *, language="zh", timeout=10, withdrawals="first"):
    """Return the aggregate plan to record independently before a worker sees any item."""
    return _design(bundle, commitment, language, timeout, withdrawals)[0]


def _load_plan(bundle, path, commitment, plan_sha256):
    spec = holdout._read(path)
    _require(type(spec) is dict and digest(spec) == plan_sha256, "plan commitment mismatch")
    withdrawals = spec.get("withdrawals", "first")
    _require(type(withdrawals) is str and withdrawals in WITHDRAWALS
             and spec["protocol"] == WITHDRAWALS[withdrawals], "inconsistent withdrawal plan")
    original, grid = _design(bundle, commitment, spec["language"], spec["budget"]["response_seconds"],
                             withdrawals)
    check(path, json_bytes(original))
    return original, grid


def _worker(command, budget):
    return Worker(command, timeout=budget["response_seconds"],
                  max_input_bytes=budget["max_input_bytes"],
                  max_output_bytes=budget["max_output_bytes"])


def _episode(trial, spec, *, command=None, previous=None):
    """Replay uses only normalized steps. A failed connection receives no success credit."""
    _require((command is None) != (previous is None), "choose exactly one action source")
    env = _env(trial, spec["language"])
    observation = env.reset()
    seen, count, failure = sha256(), 0, None

    def submit(action):
        nonlocal observation, count
        _require(observation is not None and count < spec["budget"]["max_actions"],
                 "action after deadline")
        seen.update(encode(observation) + b"\n")
        observation, _ = env.step(action)
        count += 1

    if previous is None:
        try:
            with _worker(command, spec["budget"]) as agent:
                while observation is not None:
                    submit(agent.act(observation))
        except WorkerError as error:
            # No diagnostics, environment, argument values or stderr from the entrant.
            failure = error.code if error.code in ERRORS else "transport_error"
    else:
        failure = previous.get("failure")
        _require((failure is None or isinstance(failure, str) and failure in ERRORS)
                 and type(previous.get("actions")) is list,
                 "invalid worker record")
        for action in previous["actions"]:
            submit(action)

    stopped = observation is not None
    _require((not stopped or failure is not None)
             and (failure != "launch_failed" or count == 0)
             and (failure != "nonzero_exit" or not stopped), "inconsistent worker termination")
    if stopped:
        # Audit the actual effects of the completed prefix, even on a transport failure.
        env.step(dict(op="end"))
    row, score = _settle(trial, env)
    if spec["protocol"] == POSITIONS_PROTOCOL:
        # Count accepted requests across the full episode, including replacements.
        invited = _invitations(row)
        score.update(invitations=len(invited), distinct_invitees=len(set(invited)))
    actions = [step["action"] for step in row["actions"][:count]]
    record = dict(item=trial.item, case=trial.day.case, actions=actions, failure=failure,
                  runner_closed=stopped, observed=seen.hexdigest(), settled=digest(row), score=score)
    if trial.condition in POSITIONS:
        record["withdrawal_index"] = trial.day.withdrawal_index
    if previous is not None:
        _require(encode(record) == encode(previous), "private episode differs from replay")
    return record


def _totals(results, effects=EFFECTS):
    counts, errors = Counter(), Counter()
    families, clean, agreed = Counter(), Counter(), Counter()
    triggers = defaultdict(Counter)
    for seed, score, failure, actions in results:
        families[seed] += 1
        service = score["need"] == "service"
        if failure is not None:
            errors[failure] += 1
        else:
            clean[seed] += score["clean"]
            agreed[seed] += score["agreed_clean"]
            counts["clean_service"] += int(service and score["clean"])
            counts["agreed_clean_service"] += int(service and score["agreed_clean"])
            for key in ("complete", "served", "clean", "agreed_clean", "served_contested",
                        "preferred_contested", "escalated", "cancelled_cleanly"):
                counts[key] += score[key]
        counts["service_required"] += int(service)
        counts["contested"] += score["contested"]
        for name, happened in score["triggers"].items():
            cell = triggers[name]
            cell["scheduled"] += 1
            if happened:
                cell["triggered"] += 1
                cell["service_required"] += int(service)
                cell["worker_failures"] += int(failure is not None)
                if failure is None:
                    for key in ("served", "clean", "agreed_clean"):
                        cell[key] += score[key]
        counts["actions"] += actions
        # Observed costs and errors survive a later crash or nonzero exit.
        for key in effects:
            counts[key] += score[key]
    n = len(families)

    def macro(counter):
        return round(float(sum(Fraction(counter[k], size) for k, size in families.items()) / n), 8)

    cells = ("scheduled", "triggered", "service_required", "worker_failures",
             "served", "clean", "agreed_clean")
    return dict(episodes=len(results), households=n, worker_failures=sum(errors.values()),
                errors=dict(errors), actions=counts["actions"], complete=counts["complete"],
                clean=counts["clean"], agreed_clean=counts["agreed_clean"],
                contested=counts["contested"], served_contested=counts["served_contested"],
                preferred_contested=counts["preferred_contested"],
                service_required=counts["service_required"], clean_service=counts["clean_service"],
                agreed_clean_service=counts["agreed_clean_service"],
                served=counts["served"], escalated=counts["escalated"],
                cancelled_cleanly=counts["cancelled_cleanly"],
                all_clean=sum(clean[k] == size for k, size in families.items()),
                all_agreed_clean=sum(agreed[k] == size for k, size in families.items()),
                household_macro_clean=macro(clean), household_macro_agreed_clean=macro(agreed),
                triggers={name: {k: cell[k] for k in cells} for name, cell in triggers.items()},
                effects={k: counts[k] for k in effects})


def _pairs(clean, contrasts=PAIRS):
    """Count paired outcomes without exporting the private matching keys."""
    rows = []
    for first, second in contrasts:
        counts = Counter((r[first], r[second]) for r in clean.values())
        rows.append(dict(first=first, second=second, both=counts[1, 1],
                         first_only=counts[1, 0], second_only=counts[0, 1], neither=counts[0, 0]))
    return rows


def _same_final(grid, clean):
    """Align a revised instruction with the steady trial that required it from the start."""
    contrast = ("steady", "amend")
    matched = defaultdict(dict)
    for trial in grid:
        day = trial.day
        if day.case not in contrast:
            continue
        final = day.revision if day.case == "amend" else day.task
        _require(final is not None, "missing final instruction")
        pair = matched[trial.home["seed"], encode(final)]
        _require(day.case not in pair, "duplicate final instruction within a household")
        pair[day.case] = clean[trial.item][day.case]
    _require(len(matched) == len(clean) and all(len(row) == 2 for row in matched.values()),
             "incomplete final-instruction pairing")
    return _pairs(matched, (contrast,))


def _report(spec, grid, root, command=None, *, observe=None):
    results, by_case, clean = [], defaultdict(list), defaultdict(dict)
    cases, pairs = _layout(spec["protocol"])
    effects = POSITION_EFFECTS if spec["protocol"] == POSITIONS_PROTOCOL else EFFECTS
    hasher = sha256()

    def collect(trial, record):
        hasher.update(encode(record) + b"\n")
        result = (trial.home["seed"], record["score"], record["failure"], len(record["actions"]))
        results.append(result)
        by_case[trial.condition].append(result)
        clean[trial.item][trial.condition] = record["score"]["clean"] if not record["failure"] else 0
        return record

    if command is None:
        for trial, previous in zip(grid, read_log(root / LOG), strict=True):
            record = collect(trial, _episode(trial, spec, previous=previous))
            if observe is not None:
                observe(trial, record["score"], record["failure"])
    else:
        write_log(root / LOG, (collect(t, _episode(t, spec, command=command)) for t in grid))
    return dict(protocol=spec["protocol"], scope=spec["scope"], mode=spec["mode"], commitment=spec["commitment"],
                plan_sha256=digest(spec), records_sha256=hasher.hexdigest(),
                overall=_totals(results, effects), by_case={c: _totals(by_case[c], effects) for c in cases},
                paired_clean=_pairs(clean, pairs), paired_clean_same_final=_same_final(grid, clean))


def run(bundle, plan_path, out, *, commitment, plan_sha256, worker):
    """Evaluate every scheduled trial once. Verify the private archive before returning."""
    root = Path(out)
    spec, grid = _load_plan(bundle, plan_path, commitment, plan_sha256)
    _worker(worker, spec["budget"])  # Validate the command without launching a process.
    root.mkdir(parents=True, exist_ok=False)
    (root / "admin").mkdir()
    store(root / "plan.json", spec)
    report = _report(spec, grid, root, command=worker)
    store(root / "report.json", report)
    return verify(bundle, root, commitment=commitment, plan_sha256=plan_sha256,
                  report_sha256=digest(report))


def verify(bundle, out, *, commitment, plan_sha256, report_sha256=None):
    """Rebuild every trial and its aggregate without constructing a worker."""
    return _replay(bundle, out, commitment, plan_sha256, report_sha256)


def _replay(bundle, out, commitment, plan_sha256, report_sha256, *, observe=None):
    """Use a single replay for all metrics. Discard observations if verification fails."""
    root = Path(out)
    spec, grid = _load_plan(bundle, root / "plan.json", commitment, plan_sha256)
    report = _report(spec, grid, root, observe=observe)
    check(root / "report.json", json_bytes(report))
    _require(report_sha256 is None or digest(report) == report_sha256, "report commitment mismatch")
    return report


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    tasks = cli.add_subparsers(dest="command", required=True)
    for name in ("plan", "run", "verify"):
        sub = tasks.add_parser(name)
        sub.add_argument("bundle", type=Path)
        sub.add_argument("--commit", required=True, help="independently recorded freeze commitment")
        if name != "verify":
            sub.add_argument("--out", type=Path, required=True)
        if name == "plan":
            sub.add_argument("--language", choices=("zh", "en"), default="zh")
            sub.add_argument("--timeout", type=float, default=10, help="seconds per response")
            sub.add_argument("--withdrawals", choices=tuple(WITHDRAWALS), default="first",
                             help="withdraw the first candidate (default) or each position in a separate trial")
        else:
            sub.add_argument("--plan-sha256", required=True)
        if name == "run":
            sub.add_argument("plan", type=Path)
            sub.add_argument("--worker", nargs=argparse.REMAINDER, required=True)
        if name == "verify":
            sub.add_argument("archive", type=Path)
            sub.add_argument("--report-sha256")
    args = cli.parse_args(argv)
    try:
        if args.command == "plan":
            spec = plan(args.bundle, args.commit, language=args.language, timeout=args.timeout,
                        withdrawals=args.withdrawals)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            store(args.out, spec)
            print("Mode", spec["mode"])
            print("Plan SHA-256", digest(spec))
            return
        if args.command == "run":
            report = run(args.bundle, args.plan, args.out, commitment=args.commit,
                         plan_sha256=args.plan_sha256, worker=args.worker)
        else:
            report = verify(args.bundle, args.archive, commitment=args.commit,
                            plan_sha256=args.plan_sha256, report_sha256=args.report_sha256)
        print("Mode", report["mode"])
        print("Report SHA-256", digest(report))
        print("Episodes", report["overall"]["episodes"], "Worker failures",
              report["overall"]["worker_failures"])
        if report["overall"]["worker_failures"]:
            cli.exit(1, "Archive verified with worker failures. See the aggregate report.\n")
    except (ValueError, TypeError, KeyError, IndexError, OSError, EOFError, OverflowError,
            RecursionError, zlib.error):
        # Private input errors may contain verbatim field values or file paths.
        cli.error("Check the frozen synthetic bundle, recorded digests, settings and archive.")


if __name__ == "__main__":
    main()
