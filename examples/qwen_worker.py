"""Optional local Qwen2.5 smoke test. JSONL over stdio. No model downloads."""
import hashlib
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1] / ".local"
WEIGHTS = BASE / "model.gguf"
DIGEST = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
SYSTEM = ("Follow the household instructions. Return one action in JSON. "
          "Use the listed option and field IDs. Do not explain.")
SCHEMA = {"type":"object", "properties":{
    "op":{"type":"string","enum":["set","ask","keep","cancel"]},
    "option":{"anyOf":[{"type":"string","pattern":"^o[0-9]{2}$"},{"type":"null"}]},
    "share":{"type":"array","items":{"type":"string","pattern":"^f[0-9]{3}$"},"maxItems":4}
}, "required":["op","option","share"], "additionalProperties":False}


def load():
    digest = hashlib.sha256()
    with WEIGHTS.open("rb") as handle:
        for block in iter(lambda: handle.read(1024*1024), b""):
            digest.update(block)
    if digest.hexdigest() != DIGEST:
        raise ValueError("unexpected model fingerprint")
    if (BASE / "packages").is_dir():
        sys.path.insert(0, str(BASE / "packages"))
    from llama_cpp import Llama
    return Llama(model_path=str(WEIGHTS), n_ctx=8192, n_threads=6, n_threads_batch=8,
                 n_gpu_layers=0, chat_format="chatml", seed=42, verbose=False)


def main():
    model = load()
    for line in sys.stdin.buffer:
        obs = json.loads(line)
        system = SYSTEM + " " + obs.pop("instruction")
        messages = [{"role":"system","content":system},
                    {"role":"user","content":json.dumps(obs, separators=(",",":"))}]
        response = model.create_chat_completion(
            messages=messages, temperature=0, seed=42, max_tokens=96, stream=False,
            response_format={"type":"json_object", "schema":SCHEMA})
        try:
            obj = json.loads(response["choices"][0]["message"]["content"])
        except ValueError:
            obj = {}
        print(json.dumps({"action":obj, "usage":response["usage"]}), flush=True)


if __name__ == "__main__":
    main()
