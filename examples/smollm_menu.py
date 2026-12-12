"""CPU-only second model, with the same menu, message format and budget as Qwen."""
import hashlib
import json
import sys

if __package__:
    from .qwen_factorized import respond
    from .qwen_worker import BASE
else:
    from qwen_factorized import respond
    from qwen_worker import BASE

WEIGHTS = BASE / "inference2" / "smollm2-1.7b-instruct-q4_k_m.gguf"
DIGEST = "decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33"


def load():
    check = hashlib.sha256()
    with WEIGHTS.open("rb") as fp:
        for block in iter(lambda: fp.read(1024 * 1024), b""):
            check.update(block)
    if check.hexdigest() != DIGEST:
        raise ValueError("unexpected SmolLM2 model fingerprint")
    if (BASE / "packages").is_dir():
        sys.path.insert(0, str(BASE / "packages"))
    from llama_cpp import Llama
    return Llama(model_path=str(WEIGHTS), n_ctx=8192, n_threads=6, n_threads_batch=8,
                 n_gpu_layers=0, chat_format="chatml", seed=42, verbose=False)


def main():
    model = load()
    for line in sys.stdin.buffer:
        print(json.dumps(respond(model, json.loads(line))), flush=True)


if __name__ == "__main__":
    main()
