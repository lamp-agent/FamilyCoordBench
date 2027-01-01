"""Re-tokenize saved CPU decisions using a local GGUF vocabulary, without inference."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
import zlib

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from familycoordbench.experiments import contacts, forecast, instructions, intentions, recovery, runtime
from familycoordbench.experiments.checkpoints import GGUF
from familycoordbench.experiments.decisions import ChoiceLog
from familycoordbench.records import check, digest, json_bytes, manifest
from tools import weights


STUDIES = {
    "instructions": instructions, "intentions": intentions, "contacts": contacts,
    "recovery": recovery, "forecast": forecast,
}


@contextmanager
def vocabulary(model, root):
    """Read one verified vocabulary. Never call the measurement runtime or fetch missing files."""
    weights.ensure(root, model, download=False)
    path = root / weights.catalog()[model]["file"]
    packages = runtime.LOCAL / "packages"
    local = packages.is_dir()
    if local:
        sys.path.insert(0, str(packages))
    try:
        import llama_cpp
    finally:
        if local:
            sys.path.pop(0)
    with closing(llama_cpp.Llama(model_path=str(path), vocab_only=True, n_gpu_layers=0,
                                 n_threads=1, n_ctx=1024, verbose=False)) as vocab:
        yield vocab, llama_cpp.__version__


class TokenCheck:
    def __init__(self, vocab, version, meta):
        runtime.validate_metadata(meta)
        if meta["backend"] != "gguf" or meta["version"] != version:
            raise ValueError("use the recorded llama-cpp-python version")
        self.vocab = vocab
        self.model_sha256 = meta["sha256"]
        self.template = meta["template"]
        self.bos = self.template == "phi3" and str(
            vocab.metadata.get("tokenizer.ggml.add_bos_token", "true")).lower() == "true"
        if self.bos != meta["add_bos"]:
            raise ValueError("add_bos differs from the vocabulary")
        self.template_sha256 = digest(vocab.metadata.get("tokenizer.chat_template"))
        if self.template_sha256 != meta["template_sha256"]:
            raise ValueError("template_sha256 differs from the vocabulary")
        self.count = self.total = 0
        self.label_ids = {}

    def _tokens(self, raw):
        return list(self.vocab.tokenize(raw, add_bos=self.bos, special=True))

    def inspect(self, prompt, labels, record):
        raw = runtime.render_prompt(*prompt, self.template).encode("utf-8")
        prefix = self._tokens(raw)
        ids = {}
        for letter in labels:
            candidate = self._tokens(raw + letter.encode("ascii"))
            if (len(candidate) != len(prefix) + 1 or candidate[:-1] != prefix
                    or candidate[-1] in ids.values()):
                raise ValueError(f"record {self.count + 1}: {letter} must add one distinct token")
            ids[letter] = candidate[-1]
        expected = dict(prompt_sha256=runtime.prompt_sha256(*prompt),
                        rendered_sha256=sha256(raw).hexdigest(), input_tokens=len(prefix),
                        tokens_sha256=digest(prefix), label_ids=ids)
        for field, value in expected.items():
            if record[field] != value:
                raise ValueError(f"record {self.count + 1}: {field} mismatch")
        for letter, token in ids.items():
            self.label_ids.setdefault(letter, set()).add(token)
        self.count += 1
        self.total += len(prefix)


class _EndOfPrefix(Exception):
    """The next distinct menu does not have a saved decision yet."""


class _Replay(ChoiceLog):
    def __init__(self, root, model, spec, settings, vocab, version):
        super().__init__(root, model, None, plan=spec, settings=settings)
        self.audit = TokenCheck(vocab, version, self.meta)

    def choose(self, prompt, labels):
        index = len(self.table)
        if index == len(self.lines) and (digest(prompt), labels) not in self.table:
            raise _EndOfPrefix
        choice = super().choose(prompt, labels)
        if len(self.table) != index:
            self.audit.inspect(prompt, labels, json.loads(self.lines[index])["record"])
        return choice


def _readers(folder, model, study, vocab, version):
    if study is instructions:
        check(folder / "plan.json", json_bytes(study.plan()))
        trials = list(study.items())
        meta, rows = study._prefix(folder / model, model, trials)
    else:
        spec, _, trials = study._validated(folder)
        meta, rows = study._prefix(folder, model, spec, trials)
    audit = TokenCheck(vocab, version, meta)
    for trial, row in zip(trials[:len(rows)], rows, strict=True):
        audit.inspect(trial["prompt"], study.LABELS, row)
    return audit, len(rows) == len(trials)


def _menus(folder, model, study, vocab, version):
    if study is forecast:
        spec, cards = study._inputs(folder)
    elif study is recovery:
        study._check_plan(folder)
        spec = json.loads((folder / "plan.json").read_bytes())
    else:
        spec = study.plan()
        check(folder / "plan.json", json_bytes(spec))
    log = _Replay(folder, model, spec, study.CONFIG, vocab, version)
    try:
        if study is contacts:
            for case in study.specs():
                study.play(case, model, log)
        elif study is recovery:
            for case in study.grid():
                study._record(case, model, lambda prompt: log.choose(prompt, study.LABELS))
        else:
            for case in cards:
                study.select(case, log)
    except _EndOfPrefix:
        return log.audit, False
    log.complete()
    return log.audit, True


def check_study(folder, model, study, vocab, version, *, complete=False, inspect=None):
    readers = study in (instructions, intentions)
    seal = folder / "manifest.json"
    sealed = seal.is_file()
    log = "responses.jsonl" if readers else "decisions.jsonl"
    names = ["plan.json", f"{model}/metadata.json", f"{model}/{log}"]
    expected = manifest(folder, study.PROTOCOL, names)
    if sealed:
        raw = seal.read_bytes()
        saved = json.loads(raw)
        if saved["protocol"] != study.PROTOCOL or any(
                saved["sha256"][key] != value for key, value in expected["sha256"].items()):
            raise ValueError("selected files differ from their manifest")
    if inspect is None:
        inspect = _readers if readers else _menus
    audit, finished = inspect(folder, model, study, vocab, version)
    if not audit.count or ((sealed or complete) and not finished):
        raise ValueError("empty or incomplete decision log")
    if seal.is_file() != sealed or manifest(folder, study.PROTOCOL, names) != expected:
        raise ValueError("study changed during tokenization check")
    if sealed:
        check(seal, raw)
    return dict(records=audit.count, input_tokens=audit.total, complete=finished, sealed=sealed,
                model_sha256=audit.model_sha256, selected_sha256=expected["sha256"],
                manifest_sha256=sha256(raw).hexdigest() if sealed else None,
                template=audit.template, template_sha256=audit.template_sha256, add_bos=audit.bos,
                llama_cpp=version, label_ids={s: sorted(ids) for s, ids in audit.label_ids.items()})


def verify(root, model, *, studies=None, weights_root=None, complete=False):
    root = Path(root)
    if model not in GGUF:
        raise ValueError("unknown GGUF model")
    eligible = [name for name, study in STUDIES.items() if model in getattr(study, "MODELS", GGUF)]
    selected = list(dict.fromkeys(studies)) if studies else [
        name for name in eligible if (root / name / model).exists()
        or (root / name / "manifest.json").exists()
        or (complete and (root / name / "plan.json").exists())]
    if not selected or any(name not in eligible for name in selected):
        raise ValueError("no applicable logs or unsupported model and study combination")
    for name in selected:
        if not (root / name / model / "metadata.json").is_file():
            raise ValueError(f"{name}: missing model metadata")
    directory = runtime.LOCAL if weights_root is None else Path(weights_root)
    report = {}
    with vocabulary(model, directory) as (vocab, version):
        for name in selected:
            try:
                report[name] = check_study(root / name, model, STUDIES[name], vocab, version,
                                           complete=complete)
            except ValueError as error:
                raise ValueError(f"{name}: {error}") from error
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="parent directory of the study folders")
    parser.add_argument("--model", action="append", choices=GGUF, required=True, help="repeat per model")
    parser.add_argument("--study", action="append", choices=tuple(STUDIES), help="repeat to limit scope")
    parser.add_argument("--weights", type=Path, help="local GGUF root used by tools/weights.py")
    parser.add_argument("--complete", action="store_true", help="require complete logs for planned studies")
    args = parser.parse_args(argv)
    for model in dict.fromkeys(args.model):
        try:
            data = verify(args.root, model, studies=args.study, weights_root=args.weights,
                          complete=args.complete)
        except (ImportError, OSError, ValueError, RuntimeError, TypeError, KeyError,
                IndexError, EOFError, zlib.error) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            parser.error(f"{model}: {reason}")
        print(json.dumps({"model": model, "studies": data}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
