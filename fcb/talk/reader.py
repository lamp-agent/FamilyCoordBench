"""Standalone offline terminal for one packet. Requires only Python 3.10+."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


VERSION = "familytalk-blind/1"
FIELDS = ("question", "first", "followup", "second")
LABELS = ("邀请", "回复", "复核", "回复")
ANSWERS = ("B", "N", "U", "S")


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def sealed(body):
    return encode(dict(body=body, sha256=digest(body))) + b"\n"


def load(path):
    raw = path.read_bytes()
    data = json.loads(raw)
    if (not isinstance(data, dict) or not isinstance(data.get("body"), dict)
            or raw != sealed(data["body"])):
        raise ValueError("invalid format or checksum")
    return data["body"]


def save(path, body):
    with path.open("xb") as out:
        out.write(sealed(body))


def _hex(value, length):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{%d}" % length, value)


def check_packet(packet):
    turn = packet.get("turn")
    if (set(packet) != {"version", "mode", "reader", "turn", "previous", "items"}
            or packet["version"] != VERSION or packet["mode"] not in ("human", "demo")
            or not _hex(packet["reader"], 24) or type(turn) is not int or turn not in (1, 2)
            or (turn == 1 and packet["previous"] is not None)
            or (turn == 2 and not _hex(packet["previous"], 64))
            or not isinstance(packet["items"], list) or len(packet["items"]) != 24):
        raise ValueError("invalid packet")
    seen = set()
    for item in packet["items"]:
        if (not isinstance(item, dict) or set(item) != {"number", "text"}
                or not _hex(item["number"], 10) or item["number"] in seen
                or not isinstance(item["text"], dict) or set(item["text"]) != set(FIELDS[:2*turn])
                or not all(isinstance(s, str) for s in item["text"].values())):
            raise ValueError("invalid item or duplicate number")
        seen.add(item["number"])


def _form(packet, votes, final):
    return dict(version=VERSION, reader=packet["reader"], mode=packet["mode"], turn=packet["turn"],
                packet_sha256=digest(packet), consent=True, votes=votes, final=final)


def check_form(packet, form, *, final=True):
    votes = form.get("votes")
    if (not isinstance(votes, list) or len(votes) > len(packet["items"])
            or (final and len(votes) != len(packet["items"]))
            or encode(form) != encode(_form(packet, votes, final))):
        raise ValueError("wrong packet, consent, fields or completion state")
    for vote, item in zip(votes, packet["items"]):
        if (not isinstance(vote, list) or len(vote) != 2
                or vote[0] != item["number"] or vote[1] not in ANSWERS):
            raise ValueError("wrong number, order or answer")
    return votes


def _checkpoint(path, packet, votes):
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(sealed(_form(packet, votes, False)))
    Path(out.name).replace(path)


def run(folder):
    packet = load(folder / "packet.json")
    check_packet(packet)
    progress, result = folder / "progress.json", folder / "return.json"
    if result.exists():
        check_form(packet, load(result))
        print("本轮已封存。请勿重复提交。")
        return
    votes = check_form(packet, load(progress), final=False) if progress.exists() else []
    demo = packet["mode"] == "demo"
    print("软件演练，不能作为真人资料。" if demo else "自愿成人盲读。请先阅读研究者提供的知情说明。")
    print(f"随机代号 {packet['reader']}  第 {packet['turn']} 轮  已完成 {len(votes)}/24")
    print("两轮各读 24 段虚构家庭对话，研究人们如何理解回复。请独立判断原时原事能否安排。")
    print("B 明确同意，N 明确拒绝或要求改期，U 待定、含糊、矛盾、空白或答非所问。按最新明确表态判断。")
    print("S 跳过，Q 暂停。可随时退出。请勿输入真实信息。每题选择立即保存在本地，不能改答。")
    print("仅记录随机编号、同意状态和选择等校验所需数据，无自动上传。由你决定是否交回。")
    if demo:
        prompt = "输入 DEMO 进入演练，其他输入退出 > "
    else:
        prompt = "我已年满 18 岁，了解用途、保管及撤回方式，自愿参加。输入 YES 同意，其他输入退出 > "
    if input(prompt).strip() != ("DEMO" if demo else "YES"):
        return
    for item in packet["items"][len(votes):]:
        print(f"\n[{len(votes)+1}/24]  {item['number']}")
        for field, label in zip(FIELDS, LABELS):
            if field in item["text"]:
                print(label, json.dumps(item["text"][field], ensure_ascii=False))
        while True:
            answer = input("B / N / U / S / Q > ").strip().upper()
            if answer == "Q":
                return
            if answer in ANSWERS:
                break
            print("请只输入选项字母。")
        votes.append([item["number"], answer])
        _checkpoint(progress, packet, votes)
    if input("输入 EXPORT 封存本轮，其他输入暂停 > ").strip() == "EXPORT":
        save(result, _form(packet, votes, True))
        progress.unlink()
        print("已封存。若决定提交，请仅交回本轮的 return.json。")


if __name__ == "__main__":
    try:
        run(Path(__file__).resolve().parent)
    except (EOFError, KeyboardInterrupt):
        print("\n已暂停。可在本机重新运行。")
    except (OSError, ValueError) as exc:
        raise SystemExit("文件读取或校验失败，请联系研究者。") from exc
