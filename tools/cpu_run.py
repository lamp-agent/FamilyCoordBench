"""Run the five checkpoint studies inside a local Linux CPU image with networking disabled."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools import weights

PANEL = (
    "smol360",
    "qwen2_05",
    "qwen05",
    "qwen3_06",
    "qwen15",
    "smol17",
    "qwen3_17",
    "phi3mini",
    "qwen3b",
    "qwen3_4",
)
INPUTS = ("familycoordbench", "fcb", "tools", "results/member-voices")
MEASURE = ("/out/measurement", "--transfer", "--follow-up")


def _mount(source, target, *, write=False):
    path = str(source.resolve(strict=True))
    if any(c in path for c in ',"\n\r'):
        raise ValueError("use mount paths without quotes, commas or line breaks")
    spec = f"type=bind,source={path},target={target}"
    return ["--mount", spec if write else spec + ",readonly"]


def _command(image, folder, *, write=False, weight=None):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("expected a full local image ID from docker build --iidfile")
    user = (
        f"{os.getuid()}:{os.getgid()}"
        if getattr(os, "getuid", lambda: 0)()
        else "65534:65534"
    )
    cmd = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "164",
        "--memory",
        "7g",
        "--user",
        user,
        "--tmpfs",
        "/tmp:rw,nosuid,size=512m",
        "--workdir",
        "/bench",
        "--env",
        "PYTHONUNBUFFERED=1",
    ]
    for name in INPUTS:
        cmd.extend(_mount(ROOT / name, "/bench/" + name))
    cmd.extend(_mount(folder, "/out", write=write))
    if weight is not None:
        local, alias = weight
        weights.ensure(local, alias)
        file = weights.catalog()[alias]["file"]
        cmd.extend(_mount(local / file, "/bench/.local/" + file))
    return [*cmd, image, "python", "-B"]


def run(args):
    image = args.image_id.read_text("ascii").strip()
    workspace = args.folder.resolve()
    if (
        ROOT.is_relative_to(workspace)
        or workspace.is_relative_to(ROOT)
        and not workspace.is_relative_to(ROOT / "runs")
        or workspace == ROOT / "runs"
    ):
        raise ValueError(
            "choose a new subdirectory of runs or a separate location outside the project"
        )
    if args.action == "prepare":
        workspace.mkdir(parents=True)
    elif not (workspace / "stack.json").is_file():
        raise ValueError("prepare a workspace first")

    def invoke(*command, write=False, model=None):
        weight = (args.weights, model) if model else None
        cmd = _command(image, workspace, write=write, weight=weight)
        # Keep stdout as JSON Lines in the tokenization command.
        quiet = args.action == "tokens" and command[0] == "tools/cpu_record.py"
        subprocess.run(
            [*cmd, *command], check=True, stdout=subprocess.DEVNULL if quiet else None
        )

    def measure(action, *aliases):
        invoke(
            "-m",
            "familycoordbench.experiments.measurement",
            action,
            MEASURE[0],
            *aliases,
            *MEASURE[1:],
            write=action in ("prepare", "run", "seal"),
            model=aliases[0] if aliases else None,
        )

    if args.action == "prepare":
        invoke("tools/cpu_record.py", "--out", "/out/stack.json", write=True)
        measure("prepare")
        return
    invoke("tools/cpu_record.py", "--verify", "/out/stack.json")
    if args.action in ("run", "tokens"):
        selected = PANEL if args.all_models else (args.model,)
        for alias in selected:
            print(args.action, alias, flush=True, file=sys.stderr)
            if args.action == "run":
                measure("run", alias)
            else:
                invoke(
                    "tools/check_tokenization.py",
                    MEASURE[0],
                    "--model",
                    alias,
                    "--complete",
                    model=alias,
                )
    else:
        measure(args.action)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify", "run", "tokens", "seal", "replay"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument(
            "folder", type=Path, help="dedicated directory such as runs/cpu"
        )
        cmd.add_argument(
            "--image-id",
            type=Path,
            default=ROOT / "runs/cpu-image.id",
            help="local image ID file (default: runs/cpu-image.id)",
        )
        if action in ("run", "tokens"):
            cmd.add_argument("--weights", type=Path, default=ROOT / ".local")
            models = cmd.add_mutually_exclusive_group(required=True)
            models.add_argument("--model", choices=PANEL)
            models.add_argument("--all-models", action="store_true")
    try:
        run(parser.parse_args(argv))
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"container exited with {exc.returncode}\n")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
