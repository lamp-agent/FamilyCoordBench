"""Pinned public GGUF files for opt-in, local inference only."""
from __future__ import annotations

from fcb.relay.protocol import MODELS


# label, repository, revision, filename, bytes, SHA-256, template
FILES = (
    ("qwen2_05", "Qwen/Qwen2-0.5B-Instruct-GGUF", "198f08841147e5196a6a69bd0053690fb1fd3857",
     "qwen2-0_5b-instruct-q4_k_m.gguf", 397805248,
     "f0a42bb979ca62b5e61f3bf924ab4b6a40aa091825ee7dcb4039949980ab81a8", "chatml"),
    ("smol360", "HuggingFaceTB/SmolLM2-360M-Instruct-GGUF", "593b5a2e04c8f3e4ee880263f93e0bd2901ad47f",
     "smollm2-360m-instruct-q8_0.gguf", 386404992,
     "48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201", "chatml"),
    ("qwen15", "Qwen/Qwen2.5-1.5B-Instruct-GGUF", "91cad51170dc346986eccefdc2dd33a9da36ead9",
     "qwen2.5-1.5b-instruct-q4_k_m.gguf", 1117320736,
     "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e", "chatml"),
    ("phi3mini", "microsoft/Phi-3-mini-4k-instruct-gguf", "a64113399c2f6b8ad3e11c394733a2ddadaa7f33",
     "Phi-3-mini-4k-instruct-q4.gguf", 2393231072,
     "8a83c7fb9049a9b2e92266fa7ad04933bb53aa1e85136b7b30f1b8000ff2edef", "phi3"),
    ("qwen3_06", "Qwen/Qwen3-0.6B-GGUF", "23749fefcc72300e3a2ad315e1317431b06b590a",
     "Qwen3-0.6B-Q8_0.gguf", 639446688,
     "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031", "qwen3-no-think"),
    ("qwen3_17", "Qwen/Qwen3-1.7B-GGUF", "90862c4b9d2787eaed51d12237eafdfe7c5f6077",
     "Qwen3-1.7B-Q8_0.gguf", 1834426016,
     "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a", "qwen3-no-think"),
    ("qwen3_4", "Qwen/Qwen3-4B-GGUF", "bc640142c66e1fdd12af0bd68f40445458f3869b",
     "Qwen3-4B-Q4_K_M.gguf", 2497280256,
     "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5", "qwen3-no-think"),
)
EXTRA = {k: dict(name=source.split("/")[1].rsplit("-", 1)[0], file="extra/"+filename,
                 source=source, revision=revision, sha256=sha, template=template)
         for k, source, revision, filename, _, sha, template in FILES}
GGUF = (*MODELS, *EXTRA)
