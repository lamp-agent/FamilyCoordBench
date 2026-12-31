"""Generate or replay a fixed library of utterances for private member intents."""
from __future__ import annotations

import argparse
from itertools import product
from pathlib import Path
import json

from ..households.speech import INTENTS, LANGUAGES, STYLES, voice
from ..records import check, digest, encode, json_bytes, manifest, store
from .runtime import open_runtime, validate_record

PROTOCOL = "fcb-member-voices/0.12.0-draft.1"
SPEAKERS = ("qwen05", "qwen3b")
TOKENS = 48
# Style and state are the only inputs. None of the household's unsent secrets are needed.
STYLES_ZH = ("简短直率", "温和，体贴家人", "重视细节，说话准确", "有些谨慎")
STYLES_EN = ("brief and direct", "warm and considerate", "precise and specific", "a little cautious")
FACTS_ZH = (
    "你确定愿意接下这件事，时间也合适。",
    "还得查日程，现在不能答应，请对方过一会儿再问一次。",
    "和已有安排冲突，这次明确去不了。",
    "本周已经分担了约好的次数，这回明确不接。",
    "刚才被重复问了好几次，想安静一会儿，决定不接这次。",
    "你之前答应了，现在情况有变，要撤回你原来的同意并请对方换人。",
)
FACTS_EN = (
    "The time works and you are happy to take the task.",
    "You still need to check your calendar. You cannot commit yet. Ask for a later check-in.",
    "There is a clash with an existing plan. Decline this task.",
    "You have done your agreed share this week. Decline the task.",
    "Repeated questions have worn you out. You need a break and decline the task.",
    "You agreed earlier. Your plans changed. Withdraw that agreement and ask for a replacement.",
)


def prompt(lang, style, intent):
    n, i = STYLES.index(style), INTENTS.index(intent)
    if lang == "zh":
        return ("你正在给家里的共享助手回消息。请按当下的情况只写一句自然的中文私信，"
                "不要加说明、姓名、具体时间或任务细节。",
                f"助手想知道你能不能帮忙。你的语气{STYLES_ZH[n]}。实际情况是{FACTS_ZH[i]}")
    if lang == "en":
        return ("Reply to the shared household assistant in one natural English message. "
                "Avoid names, times, explanations of the task and commentary.",
                f"The assistant wants to know if you can help. Your tone is {STYLES_EN[n]}. "
                f"Your situation: {FACTS_EN[i]}")
    raise ValueError("language")


def items():
    return list(product(LANGUAGES, STYLES, INTENTS))


def plan():
    cells = [[*key, *prompt(*key)] for key in items()]
    return dict(protocol=PROTOCOL, writers=list(SPEAKERS), count=len(cells), prompts_sha256=digest(cells),
                max_tokens=TOKENS, n_ctx=512, threads=4, seed=42, temperature=0.0,
                purpose="Unfiltered alternative wording for a scripted private decision",
                unit="one utterance per language, communication style and intent",
                scoring="descriptive only, no human or independent semantic labels")


def collect(root, speaker):
    if speaker not in SPEAKERS:
        raise ValueError("unknown voice")
    root = Path(root)
    check(root / "plan.json", json_bytes(plan()))
    out = root / speaker
    out.mkdir()
    with open_runtime(speaker, n_ctx=512, threads=4) as rt:
        store(out / "metadata.json", rt.metadata)
        with (out / "utterances.jsonl").open("xb") as log:
            for key in items():
                record = rt.generate(*prompt(*key), max_tokens=TOKENS)
                validate_record(record, *prompt(*key), max_tokens=TOKENS, metadata=rt.metadata)
                log.write(encode(dict(key=key, record=record)) + b"\n")
                log.flush()
    print(speaker, len(items()), "messages", flush=True)


def read(root, speaker):
    from .runtime import validate_metadata
    root = Path(root)
    check(root / "plan.json", json_bytes(plan()))
    if speaker not in SPEAKERS:
        raise ValueError("unknown voice")
    out = root / speaker
    meta = json.loads((out / "metadata.json").read_bytes())
    validate_metadata(meta)
    if any(meta[k] != v for k, v in dict(model=speaker, n_ctx=512, threads=4, seed=42).items()):
        raise ValueError("wrong writer or budget")
    bank = {lang: {style: {} for style in STYLES} for lang in LANGUAGES}
    stats = dict(count=0, input_tokens=0, output_tokens=0, truncated=0, empty=0, exact_script=0)
    with (out / "utterances.jsonl").open("rb") as log:
        for key, line in zip(items(), log, strict=True):
            row = json.loads(line)
            rec = row["record"]
            if encode(dict(key=key, record=rec)) + b"\n" != line:
                raise ValueError("voice grid mismatch")
            validate_record(rec, *prompt(*key), max_tokens=TOKENS, metadata=meta)
            lang, style, intent = key
            bank[lang][style][intent] = rec["raw"]
            stats["count"] += 1
            for k in ("input_tokens", "output_tokens"):
                stats[k] += rec[k]
            stats["truncated"] += rec["finish_reason"] == "length"
            stats["empty"] += not rec["raw"].strip()
            stats["exact_script"] += rec["raw"] == voice(style, intent, lang)
    return bank, stats


def finalize(root, *, verify):
    root = Path(root)
    files = ["plan.json", "results.json"]
    result = {}
    for speaker in SPEAKERS:
        _, result[speaker] = read(root, speaker)
        files.extend([speaker + "/metadata.json", speaker + "/utterances.jsonl"])
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, files)))
        check(root / "results.json", json_bytes(result))
    else:
        store(root / "results.json", result)
        store(root / "manifest.json", manifest(root, PROTOCOL, files))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "generate", "seal", "verify"):
        sub = commands.add_parser(command)
        sub.add_argument("root", type=Path)
        if command == "generate":
            sub.add_argument("speaker", choices=SPEAKERS)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            args.root.mkdir(parents=True)
            store(args.root / "plan.json", plan())
        elif args.command == "generate":
            collect(args.root, args.speaker)
        else:
            print(finalize(args.root, verify=args.command == "verify"))
    except (OSError, KeyError, ValueError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
