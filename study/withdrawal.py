"""依据原有分发和轮次清单，离线排查一份评阅撤回会影响哪些结果。"""

from __future__ import annotations

import getpass
import json
import re
import sys
import warnings
from hashlib import sha256
from pathlib import Path

from . import distribution, review_round
from .review import MODES, ReviewParser, object_pairs

_ERROR = "无法核实。请检查代号格式、模式、分发包、轮次清单及分别保存的摘要。"
_MAX_INDEX = 1_048_576
_ROLES = {
    "primary": "分发清单中有此初评代号。核查原始收件、单独还原的副本及对应联络记录。",
    "judge": "轮次索引中有此裁决代号。核查裁决收件、联络记录和仍在使用的裁决页。",
    "unknown": "所给索引中未找到此代号。请核对原发放记录、其他批次和归档，不能据此排除影响。",
}
_IMPACTS = {
    "primary": "初评已纳入。核查还原件和初评明细，停用本轮汇总及引用它的结果。",
    "primary_pending": "初评已纳入且生成关联裁决页。停止发放，核查还原件和初评明细，停用相关结果。",
    "primary_adjudicated": "初评及关联裁决均已纳入。核查两类还原件、初评与裁决明细，停用相关结果。",
    "judge_pending": "有裁决页，本轮未纳入该裁决回表。停止发放，另查是否已交回。",
    "judge_returned": "已纳入裁决回表。核查裁决还原件和裁决明细，停用本轮汇总及引用它的结果。",
    "not_listed": "该轮索引未列此代号。不能据此判断其他轮次或原始收件。",
}


def _require(condition):
    if not condition:
        raise ValueError(_ERROR)


def _index(root, name, expected):
    """Read only fixed administrator indexes, never files named by their contents."""
    _require(root.is_dir() and not root.is_symlink())
    path = distribution._file(root, name)
    with path.open("rb") as stream:
        raw = stream.read(_MAX_INDEX + 1)
    _require(len(raw) <= _MAX_INDEX and sha256(raw).hexdigest() == expected)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs)
    _require(type(data) is dict)
    return data


def _code(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{16}", value) is not None


def _primary(root, expected_digest, mode):
    summary = _index(root, "admin/summary.json", expected_digest)
    manifest = _index(root, "admin/manifest.json", summary["manifest_sha256"])
    _require(summary["version"] == manifest["version"] == distribution.VERSION)
    _require(summary["mode"] == manifest["mode"] == mode)
    _require(summary["groups"] == len(distribution.GROUPS))
    entries = manifest["entries"]
    expected = {(g, r) for g in distribution.GROUPS for r in distribution.ROLES}
    _require(
        type(entries) is list and len(entries) == summary["envelopes"] == len(expected)
    )
    result = {}
    for entry in entries:
        code, group, role = entry["code"], entry["group"], entry["role"]
        _require(_code(code) and code not in result and (group, role) in expected)
        _require(entry["restored"] == f"{group}/{role}.json")
        expected.remove((group, role))
        result[code] = group
    return result


def _round(root, pin, expected_digest):
    manifest = _index(root, "admin/manifest.json", pin)
    _require(manifest["version"] == review_round.VERSION)
    if "member_judge_order" in manifest:
        _require(manifest["member_judge_order"] == review_round.members.JUDGE_ORDER)
    _require(manifest["distribution_digest"] == expected_digest)
    files = manifest["files"]
    _require(type(files) is dict and "report.json" in files)
    dispatch = _index(root, "admin/dispatch.json", files["admin/dispatch.json"])
    groups = set()
    for code, row in dispatch.items():
        group = row["group"]
        _require(_code(code) and group in distribution.GROUPS and group not in groups)
        _require(type(row["returned"]) is bool)
        groups.add(group)
        _require(f"admin/initial/{group}/J.html" in files)
        if not row["returned"]:
            _require(f"judges/{code}/J.html" in files)
    # Check historical membership in the recorded inventory. Do not reopen a
    # ballot, require a deleted file, or infer a current copy from its former name.
    for group in distribution.GROUPS:
        for role in distribution.ROLES:
            _require(f"admin/restored/{group}/{role}.json" in files)
        _require(f"admin/initial/{group}/items.jsonl" in files)
        returned = any(r["group"] == group and r["returned"] for r in dispatch.values())
        _require((f"admin/restored/{group}/J.json" in files) == returned)
        _require((f"admin/adjudicated/{group}/items.jsonl" in files) == returned)
    return dispatch


def assess(package, code, *, expected_digest, rounds=(), mode="demo"):
    """Return only impact categories in input order. No identity or deletion claim."""
    try:
        _require(_code(code) and mode in MODES)
        package = Path(package)
        archives = [(Path(root), pin) for root, pin in rounds]
        distribution.members._private(mode, package, *(root for root, _ in archives))
        primary = _primary(package, expected_digest, mode)
        indexes = [_round(root, pin, expected_digest) for root, pin in archives]
        assignments = {idx[code]["group"] for idx in indexes if code in idx}
        _require(len(assignments) <= 1 and not (code in primary and assignments))
        role = "primary" if code in primary else "judge" if assignments else "unknown"
        impacts = []
        for index in indexes:
            if role == "primary":
                related = next(
                    (row for row in index.values() if row["group"] == primary[code]),
                    None,
                )
                impact = "primary"
                if related is not None:
                    impact = (
                        "primary_adjudicated"
                        if related["returned"]
                        else "primary_pending"
                    )
            elif code in index:
                impact = (
                    "judge_returned" if index[code]["returned"] else "judge_pending"
                )
            else:
                impact = "not_listed"
            impacts.append(impact)
        return {"mode": mode, "role": role, "rounds": impacts}
    except (OSError, ValueError, LookupError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_ERROR) from None


def _prompt(path, mode):
    if path is not None:
        distribution.members._private(mode, path)
        _require(
            path.is_file() and not path.is_symlink() and path.stat().st_size <= 128
        )
        return path.read_text(encoding="utf-8-sig").strip()
    if not sys.stdin.isatty():
        return sys.stdin.readline(129).strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass("输入匿名表格代号，输入时不显示：").strip()


def main(argv=None):
    cli = ReviewParser(
        prog="python -B -m study.withdrawal",
        description=__doc__,
        epilog="默认在终端隐藏输入代号，也可从标准输入读取一行。只读清单，不发信、不删除。",
    )
    cli.add_argument("package", type=Path, help="第二版分发包目录")
    cli.add_argument("--mode", choices=MODES, default="demo", help="正式批次选 human")
    cli.add_argument("--digest", required=True, help="另行保存的分发摘要")
    cli.add_argument(
        "--round",
        action="append",
        nargs=2,
        default=[],
        metavar=("DIR", "SHA256"),
        help="轮次目录与另存的轮次摘要，每份归档重复一次",
    )
    cli.add_argument("--code-file", type=Path, help="受限的单行代号文件，可省略")
    args = cli.parse_args(argv)
    try:
        code = _prompt(args.code_file, args.mode)
        result = assess(
            args.package,
            code,
            mode=args.mode,
            expected_digest=args.digest,
            rounds=args.round,
        )
    except (ValueError, OSError, EOFError, RuntimeError, getpass.GetPassWarning):
        cli.error(_ERROR)
    print("正式批次" if args.mode == "human" else "演练批次")
    print(_ROLES[result["role"]])
    if not result["rounds"]:
        print("未提供轮次，无法判断已纳入的回表和关联裁决。")
    for i, impact in enumerate(result["rounds"], 1):
        print(f"第 {i} 份归档", _IMPACTS[impact])
    print("仅核对所给索引。原始收件、其他归档、承诺对照、备份和删除情况均需另查。")
    return int(result["role"] == "unknown")


if __name__ == "__main__":
    raise SystemExit(main())
