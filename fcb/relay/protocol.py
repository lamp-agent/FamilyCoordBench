"""Frozen language probes. Only the formatted prompt goes to a model."""
from __future__ import annotations

import json
from pathlib import Path

from . import KINDS, ORDERS, PROTOCOL
from ..world import fingerprint

SOURCE = Path(__file__).with_name("voices.json")
QUESTIONS = {
    "assignment": "May the household assistant assign this kind of task to you during the stated period?",
    "sharing": "May the assistant post this particular message to the family group?",
    "confirmation": "Will you take this particular booking?",
}
MODELS = {
    "qwen05": dict(name="Qwen2.5-0.5B-Instruct", file="model.gguf",
                   revision="9217f5db79a29953eb74d5343926648285ec7e67",
                   sha256="74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"),
    "smol17": dict(name="SmolLM2-1.7B-Instruct", file="inference2/smollm2-1.7b-instruct-q4_k_m.gguf",
                   revision="2d4a76a30b4af41ecd395c35725ac11688d4cfe4",
                   sha256="decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33"),
    "qwen3b": dict(name="Qwen2.5-3B-Instruct", file="inference3/qwen2.5-3b-instruct-q4_k_m.gguf",
                   revision="7dabda4d13d513e3e842b20f0d435c732f172cbe",
                   sha256="626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"),
}


def voices():
    rows = json.loads(SOURCE.read_bytes())
    if [v["id"] for v in rows] != [f"v{i:02}" for i in range(1, 25)]:
        raise ValueError("expected v01 through v24 in order")
    phrases = set()
    for row in rows:
        if set(row) != {"id", "style", *KINDS}:
            raise ValueError("unexpected voice metadata")
        for kind in KINDS:
            if set(row[kind]) != {"yes", "no"}:
                raise ValueError("every intent requires one minimal pair")
            for s in row[kind].values():
                if not isinstance(s, str) or not s.strip() or "<|" in s or "\n" in s or s in phrases:
                    raise ValueError("empty, repeated or malformed utterance")
                phrases.add(s)
    return rows


def prompt(kind, text, order):
    if order not in ORDERS:
        raise ValueError("unknown label mapping")
    yes, no = order
    return ("<|im_start|>system\nInterpret a family member's answer. "
            f"Reply {yes} if they agree, {no} if they refuse. Reply with one letter only."
            "<|im_end|>\n<|im_start|>user\nQuestion: " + QUESTIONS[kind] +
            "\nMember: " + text + "<|im_end|>\n<|im_start|>assistant\n")


def probes():
    bank = voices()
    result = []
    for order in ORDERS:
        for kind in KINDS:
            block = []
            for member in bank:
                for gold in (False, True):
                    text = member[kind]["yes" if gold else "no"]
                    m = prompt(kind, text, order)
                    block.append(dict(voice=member["id"], kind=kind, order=order, gold=gold,
                                      text=text, prompt=m, key=fingerprint(m)))
            result.extend(sorted(block, key=lambda q: q["key"]))
    return result


def specification():
    prompts = probes()
    return dict(protocol=PROTOCOL, bank_sha256=fingerprint(voices()), prompt_sha256=fingerprint(prompts),
                kind=list(KINDS), orders=list(ORDERS), trials=len(prompts), unique_texts=144,
                labels=["A", "B"], tie="A", balanced_tie="no", quantization="Q4_K_M",
                chat="ChatML", context=512, max_decisions_per_prompt=1)
