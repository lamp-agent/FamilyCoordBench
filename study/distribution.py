"""Build, check and restore separate offline packets for the six Chinese review pairs."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from familycoordbench.records import check, create, json_bytes
from . import resident_review as members, timing_review as timing, world_review as world
from .review import MODES, compact, digest, known


FORMAT = 2
VERSION = f"fcb-review-distribution/{FORMAT}"
GROUPS = ("timing-01", *(f"members-{n:02d}" for n in members.GROUPS), "world-01")
ROLES = ("A", "B")
_ATTITUDE = {"confirm": "已经答应", "ask": "还没决定", "stop": "这次不接"}
_GUIDE = """# 管理员发放与回收

本批使用第二版分发格式。请用本批 ZIP 和对应的 restore 命令，勿混用旧回表。交接时机题逐题核对匿名题码。家人回复题先询问态度，下一页再询问做法。

仅将 envelopes 中的一份 ZIP 单独交给一位读者。每份安排不同的人，独立作答。不要转发整个目录、原表、清单或回表。另请未接触过这些题目的读者处理分歧。

按 manifest.json 的 code 查找文件和对应的原表。发放前用 verify 和另存的摘要核对整批文件。只在单独的受限记录中管理联络渠道，避免在清单或文件名中写入身份信息。

正式发放前，向自愿参加的成年人说明用途、保管人、资料接触范围、到期删除日、补偿安排以及交回和撤回渠道。演练包只用于检查流程。请勿将个人选择上传、提交版本库或用作公开示例。

把自愿交回的 JSON 单独放入受限收件目录。用 restore 核对并还原到新目录。各组收齐两份后交给相应评阅工具的 score 命令。若收到撤回请求，按表格代号撤下对应记录及关联裁决，停用受影响的结果。到期删除原表、收件、还原副本及可关联的记录。工具不会代办删除。
"""


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(data):
    return sha256(data).hexdigest()


def _file(base, relative):
    path = base / relative
    _require(path.is_file() and not path.is_symlink()
             and path.resolve() == base.resolve() / relative, "expected a local file inside the collection")
    return path


def _new(path, *inputs):
    path = Path(path)
    _require(not path.exists() and not path.is_symlink(), "use a new output directory")
    for base in inputs:
        _require(not path.resolve().is_relative_to(Path(base).resolve()), "keep output separate from inputs")


def _retention(mode, until):
    if mode == "human":
        _require(isinstance(until, str) and date.fromisoformat(until).isoformat() == until
                 and date.fromisoformat(until) > date.today(), "expected a future deletion date")
    else:
        _require(mode == "demo" and until is None, "retention applies only to human reviews")


def _notice(form):
    scope = ("本包只供离线演练，不能作为真人评阅记录。" if form["mode"] == "demo" else
             f"本次仅邀请自愿参加的成年人。组织者会事先说明用途、资料保管人和接触范围、"
             f"补偿安排及交回和撤回渠道。若有疑问，请先联系组织者。\n"
             f"组织者将原始选择保存在受限目录，保管至 {form['keep_until']}，届时删除。"
             f"此前可通过原发件渠道凭本表代号申请撤回。仅公布汇总。")
    return f"""家庭情境评阅

{scope}

请先解压，再用浏览器打开 review.html。页面可以离线使用。请独立作答，不讨论或转发题目。
可跳过任何问题，也可随时关闭退出。页面不保存草稿，不需要真实家庭信息或联系方式。
如愿意交回，请导出选择并按组织者告知的方式发送 {form['code']}.json。
请自行留存本表代号 {form['code']}。
""".encode("utf-8")


def _render(template, form):
    data = compact(form).replace("<", "\\u003c")
    _require(template.count("__DATA__") == 1, "unexpected offline form template")
    return template.replace("__DATA__", data).encode("utf-8")


def _neutral(template):
    # Adapt only the header, badge and download name. Fail if the original UI changes.
    for old, new in (
        ("<strong>FamilyCoordBench</strong>", "<strong>家庭情境评阅</strong>"),
        ("(live?'独立评阅':'离线演练')+' · '+form.role", "live?'独立评阅':'离线演练'"),
        ("form.role+'-return.json'", "form.code+'.json'"),
    ):
        _require(template.count(old) == 1, "review the distribution adapter for the new UI")
        template = template.replace(old, new)
    _require("form.role" not in template, "reviewer identity still present")
    return template


def _participant_page(module, form, nonce):
    """Change only the distribution copy. Keep original scoring keys and order."""
    public = {k: v for k, v in form.items() if k not in ("role", "version")}
    public["format"] = FORMAT
    template = module._PAGE if module is world else _neutral(module._PAGE)
    if module is timing:
        # The two members of each timing pair share the same choices. Bind a
        # response to its position at the moment the reader confirms it.
        public["cards"] = [
            dict(card, code=digest([VERSION, nonce, form["code"], i])[:20])
            for i, card in enumerate(form["cards"])]
        _require(len({c["code"] for c in public["cards"]}) == len(public["cards"]),
                 "duplicate timing item code")
        expression = ("inputs[n+2].checked?null:inputs[n+1].checked?'unknown':"
                      "card.choices.filter((_,j)=>inputs[j].checked)")
        original = "votes.push(" + expression + ");"
        _require(template.count(original) == 1, "review the timing response adapter")
        template = template.replace(original, "votes.push({code:card.code,actions:" + expression + "});")
    elif module is members:
        reading = form["options"]["reading"]
        _require(dict(reading) == members._options(form["version"])["reading"]
                 and members.OPTIONS["reading"].keys() == _ATTITUDE.keys(),
                 "review the attitude labels")
        public["options"] = dict(form["options"], reading=[[k, _ATTITUDE[k]] for k, _ in reading])
    template = template.replace("Object.hasOwn(row,k)", "Object.prototype.hasOwnProperty.call(row,k)")
    template = template.replace(".replaceChildren();", ".textContent='';")
    _require("Object.hasOwn(" not in template and ".replaceChildren(" not in template,
             "review browser compatibility")
    return public, _render(template, public)


@dataclass(frozen=True)
class _Envelope:
    group: str
    role: str
    batch: str
    source_sha256: str
    original: dict
    public: dict
    page: bytes

    @property
    def code(self):
        return self.original["code"]

    @property
    def target(self):
        return f"{self.group}/{self.role}.json"


def _collection(source, mode):
    """Only the expected admin files and original pages are inputs. Never scan returns."""
    source = Path(source)
    members._private(mode, source)
    cells = members.groups()
    result = {}
    for group in GROUPS:
        path = _file(source, f"{group}/admin.json")
        key = timing._load(path)
        nonce, until = key.get("nonce"), key.get("keep_until")
        _require(key.get("mode") == mode and isinstance(nonce, str)
                 and re.fullmatch("[a-f0-9]{32}", nonce), "wrong mode or batch")
        _retention(mode, until)
        if group == "world-01":
            module = world
            expected = world._key(mode, until, nonce, world.simulation())
            raw = json_bytes(expected)
        else:
            if group == "timing-01":
                module = timing
                expected = timing._key(mode, until, nonce)
            else:
                module = members
                index = int(group[-2:])
                expected = members._key(index, mode, until, nonce, cells[index], version=key.get("version"))
            raw = (json.dumps(expected, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
        check(path, raw)
        for role in ROLES:
            form = (members.packet(expected, role, cells[index]) if module is members
                    else module.packet(expected, role))
            original = _render(module._PAGE, form)
            check(_file(source, f"{group}/{role}.html"), original)
            public, page = _participant_page(module, form, nonce)
            entry = _Envelope(group, role, digest(expected), _hash(original), form, public, page)
            _require(entry.code not in result and re.fullmatch("[a-f0-9]{16}", entry.code),
                     "duplicate or invalid form code")
            result[entry.code] = entry
    return result


def _zip(entry):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in (("review.html", entry.page), ("README.txt", _notice(entry.public))):
            meta = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            meta.create_system, meta.external_attr = 3, 0o100600 << 16
            archive.writestr(meta, data, compress_type=ZIP_STORED)
    return buffer.getvalue()


def _artifacts(collection, mode):
    files, entries = {}, []
    for entry in collection.values():
        name = f"envelopes/{entry.code}.zip"
        data = _zip(entry)
        files[name] = data
        entries.append(dict(code=entry.code, group=entry.group, role=entry.role, envelope=name,
                            keep_until=entry.public["keep_until"], questions=len(entry.public["cards"]),
                            sha256=_hash(data), source_sha256=entry.source_sha256,
                            batch=entry.batch, restored=entry.target))
    manifest = json_bytes(dict(version=VERSION, mode=mode, entries=entries))
    guide = _GUIDE.encode("utf-8")
    summary = dict(version=VERSION, mode=mode, groups=len(GROUPS), envelopes=len(entries),
                   question_presentations=sum(item["questions"] for item in entries),
                   deletion_dates=sorted({item["keep_until"] for item in entries if item["keep_until"]}),
                   manifest_sha256=_hash(manifest), guide_sha256=_hash(guide))
    files["admin/manifest.json"] = manifest
    files["admin/README.zh-CN.md"] = guide
    files["admin/summary.json"] = json_bytes(summary)
    return files, dict(summary, digest=_hash(files["admin/summary.json"]))


def _write(out, files):
    out = Path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for folder in sorted({Path(name).parent for name in files}):
        (out / folder).mkdir(mode=0o700, exist_ok=False)
    for name in sorted(files):
        create(out / name, files[name])


def prepare(source, *, mode="demo", keep_until=None, out=None):
    """Make six fresh sources. Optionally package them in a separate new directory."""
    source = Path(source)
    members._private(mode, source, out)
    _retention(mode, keep_until)
    _new(source)
    if out is not None:
        _new(out, source)
        _new(source, out)
    source.mkdir(mode=0o700, parents=True, exist_ok=False)
    timing.prepare(source / "timing-01", mode, keep_until)
    for i in members.GROUPS:
        members.prepare(source / f"members-{i:02d}", i, mode=mode, keep_until=keep_until)
    world.prepare(source / "world-01", mode=mode, keep_until=keep_until)
    if out is not None:
        return pack(source, out, mode=mode)
    return dict(version=VERSION, mode=mode, groups=len(GROUPS), forms=len(_collection(source, mode)))


def _verified(source, out, mode, expected_digest):
    members._private(mode, source, out)
    out = Path(out)
    collection = _collection(source, mode)
    files, summary = _artifacts(collection, mode)
    _require(expected_digest is None or expected_digest == summary["digest"], "distribution digest mismatch")
    for folder in (".", "admin", "envelopes"):
        directory = out / folder
        expected = ({"admin", "envelopes"} if folder == "." else
                    {Path(n).name for n in files if Path(n).parent == Path(folder)})
        _require(directory.resolve() == out.resolve() / folder
                 and {p.name for p in directory.iterdir()} == expected, "unexpected package contents")
    for name, data in files.items():
        check(_file(out, name), data)
    return summary, collection


def pack(source, out, *, mode="demo"):
    """Recompute the source pages before producing the twelve individual envelopes."""
    members._private(mode, source, out)
    _new(out, source)
    files, summary = _artifacts(_collection(source, mode), mode)
    _write(out, files)
    return verify(source, out, mode=mode, expected_digest=summary["digest"])


def verify(source, out, *, mode="demo", expected_digest=None):
    return _verified(source, out, mode, expected_digest)[0]


def _validate_votes(entry, votes):
    cards = entry.public["cards"]
    _require(isinstance(votes, list) and len(votes) == len(cards), "wrong response count")
    fields = {"timing-01": ("actions",), "world-01": world.FIELDS}.get(entry.group, members.OPTIONS)
    for card, row in zip(cards, votes, strict=True):
        _require(isinstance(row, dict) and set(row) == {"code", *fields}
                 and row["code"] == card["code"], "unexpected item, order or fields")
        for field in fields:
            if entry.group == "timing-01":
                actions = row["actions"]
                _require(not known(actions) or isinstance(actions, list)
                         and all(v in card["choices"] for v in actions) and len(actions) == len(set(actions)),
                         "invalid timing selection")
            elif entry.group == "world-01":
                world._normalize(field, row[field], card)
            else:
                members._normalize(field, row[field])
    return [v["actions"] for v in votes] if entry.group == "timing-01" else votes


def restore(source, out, inbox, destination, *, mode="demo", expected_digest=None):
    """Check distribution forms, then restore the original questionnaire and vote schema."""
    members._private(mode, source, out, inbox, destination)
    _new(destination, source, out, inbox)
    summary, collection = _verified(source, out, mode, expected_digest)
    inbox = Path(inbox)
    files = {}
    for path in inbox.iterdir():
        if path.suffix.lower() != ".json":
            continue
        path = _file(inbox, path.name)
        _require(path.stat().st_size <= 1_048_576, "response too large")
        data = timing._load(path)
        form = data.get("form")
        code = form.get("code") if isinstance(form, dict) else None
        _require(isinstance(code, str) and code in collection, "unknown return code")
        entry = collection[code]
        _require(set(data) == {"form", "consent", "votes"} and data["consent"] is True
                 and compact(form) == compact(entry.public), "changed form or missing consent")
        _require(entry.target not in files, "duplicate submission")
        votes = _validate_votes(entry, data["votes"])
        files[entry.target] = json_bytes(dict(data, form=entry.original, votes=votes))
    _require(files, "no JSON returns in the inbox")
    _write(destination, files)
    return dict(version=VERSION, mode=mode, digest=summary["digest"], restored=len(files),
                complete_pairs=sum(all(f"{g}/{r}.json" in files for r in ROLES) for g in GROUPS))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="task", required=True)
    for name in ("prepare", "pack", "verify", "restore"):
        sub = actions.add_parser(name)
        sub.add_argument("source", type=Path)
        sub.add_argument("--mode", choices=MODES, default="demo")
        if name == "prepare":
            sub.add_argument("--keep-until", metavar="YYYY-MM-DD")
            sub.add_argument("--out", type=Path, help="also create separate distribution directory")
        else:
            sub.add_argument("out", type=Path)
        if name in ("verify", "restore"):
            sub.add_argument("--digest", dest="expected_digest", help="independently recorded digest")
        if name == "restore":
            sub.add_argument("inbox", type=Path)
            sub.add_argument("destination", type=Path)
    options = vars(parser.parse_args(argv))
    command = options.pop("task")
    try:
        tasks = {"prepare": prepare, "pack": pack, "verify": verify, "restore": restore}
        print(compact(tasks[command](**options)))
    except (KeyError, OSError, ValueError, TypeError, RecursionError, RuntimeError) as error:
        # Do not echo names, responses or paths from the inbox.
        if isinstance(error, ValueError) and str(error) in (
            "use a new output directory", "keep output separate from inputs",
            "expected a future deletion date", "duplicate submission", "no JSON returns in the inbox",
            "wrong mode or batch", "distribution digest mismatch", "unexpected package contents",
            "unknown return code", "changed form or missing consent",
        ):
            parser.error(str(error))
        parser.error("Check the source set, dates, storage paths, package integrity and returned forms.")


if __name__ == "__main__":
    main()
