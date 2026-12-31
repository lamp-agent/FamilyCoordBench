# Reproducing a GGUF checkpoint

To replay saved decisions, use the [offline instructions](installation.md). To repeat model inference, choose the alias in the study's metadata and use the same model bytes, prompt template and runtime settings. Each model has its own license on the publisher's repository. The benchmark distribution excludes model weights.

For the five checkpoint studies, the [CPU environment guide](cpu-repeat.md) provides a pinned Linux recipe and a container runner. It also lists the Windows package used for the comparison.

## Inspect and verify offline

To check the tokenizer, template, prompt length and candidate letter IDs against the actual files, use the [vocabulary check](tokenization.md). It reads the recorded decisions without generating new ones.

Run the following commands from a checkout with Python 3.10 or newer. The first prints the full public catalog as JSON, including the upstream repository, immutable revision, original filename, local relative path, byte count, SHA-256 and template. The second verifies two files already on disk.

~~~sh
python -B tools/weights.py
python -B tools/weights.py verify --model qwen05 --model smol17
~~~

Both commands use only the standard library and work offline. Repeat `--model` to select additional aliases. A missing file, different size or wrong digest yields a nonzero exit code. Supply `--weights runs/weights` to use a different root. Pass the same directory as `weights` to [open_runtime](local-inference.md).

## Download selected files

Only the explicit `download` command contacts Hugging Face. This example requests the two smallest checkpoints, totaling 784,210,240 bytes.

~~~sh
python -B tools/weights.py download --model smol360 --model qwen2_05
python -B tools/weights.py verify --model smol360 --model qwen2_05
~~~

The tool makes anonymous HTTPS GET requests for pinned files and follows redirects only to selected [Hugging Face delivery hosts](https://huggingface.co/docs/hub/en/models-downloading). It uses no login, token, environment proxy or cloud inference service. For a disconnected machine, copy the verified files with the same relative layout, then run `verify` again.

Use a local directory with hard link support. Symbolic links, Windows junctions and parent traversal are rejected. Downloads go to unique temporary files in the destination directory. After a transient interruption the tool retries once from the beginning. It checks the byte count and SHA-256 on disk before publishing a file. An existing match is reused. A different existing file stays untouched. To keep both versions, choose another weights root.

## Official files

Each link opens the exact file revision on the publisher's repository. The ten files together occupy 12,917,857,344 bytes.

| Alias | Official file at pinned revision | Bytes | Prompt template |
| --- | --- | ---: | --- |
| `qwen05` | [qwen2.5-0.5b-instruct-q4_k_m.gguf](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/blob/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf) | 491,400,032 | `chatml` |
| `smol17` | [smollm2-1.7b-instruct-q4_k_m.gguf](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/blob/2d4a76a30b4af41ecd395c35725ac11688d4cfe4/smollm2-1.7b-instruct-q4_k_m.gguf) | 1,055,609,536 | `chatml` |
| `qwen3b` | [qwen2.5-3b-instruct-q4_k_m.gguf](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/blob/7dabda4d13d513e3e842b20f0d435c732f172cbe/qwen2.5-3b-instruct-q4_k_m.gguf) | 2,104,932,768 | `chatml` |
| `qwen2_05` | [qwen2-0_5b-instruct-q4_k_m.gguf](https://huggingface.co/Qwen/Qwen2-0.5B-Instruct-GGUF/blob/198f08841147e5196a6a69bd0053690fb1fd3857/qwen2-0_5b-instruct-q4_k_m.gguf) | 397,805,248 | `chatml` |
| `smol360` | [smollm2-360m-instruct-q8_0.gguf](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF/blob/593b5a2e04c8f3e4ee880263f93e0bd2901ad47f/smollm2-360m-instruct-q8_0.gguf) | 386,404,992 | `chatml` |
| `qwen15` | [qwen2.5-1.5b-instruct-q4_k_m.gguf](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf) | 1,117,320,736 | `chatml` |
| `phi3mini` | [Phi-3-mini-4k-instruct-q4.gguf](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct-gguf/blob/a64113399c2f6b8ad3e11c394733a2ddadaa7f33/Phi-3-mini-4k-instruct-q4.gguf) | 2,393,231,072 | `phi3` |
| `qwen3_06` | [Qwen3-0.6B-Q8_0.gguf](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/blob/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf) | 639,446,688 | `qwen3-no-think` |
| `qwen3_17` | [Qwen3-1.7B-Q8_0.gguf](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/blob/90862c4b9d2787eaed51d12237eafdfe7c5f6077/Qwen3-1.7B-Q8_0.gguf) | 1,834,426,016 | `qwen3-no-think` |
| `qwen3_4` | [Qwen3-4B-Q4_K_M.gguf](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/bc640142c66e1fdd12af0bd68f40445458f3869b/Qwen3-4B-Q4_K_M.gguf) | 2,497,280,256 | `qwen3-no-think` |

The default root is `.local/` in the checkout. The [Relay models](../fcb/relay/protocol.py) retain their original paths. Store `qwen05` as `model.gguf`, the `smol17` file under `inference2/` and the `qwen3b` file under `inference3/`. The [seven additional files](../familycoordbench/experiments/checkpoints.py) keep their upstream names under `extra/`.

## Install the inference runtime separately

For a new CPU measurement, activate a dedicated Python environment and install the reference version of [llama-cpp-python](https://pypi.org/project/llama-cpp-python/0.3.19/). Building from source requires a native compiler. This step may contact the Python package index.

~~~sh
python -m pip install "llama-cpp-python==0.3.19"
~~~

Follow the [local inference example](local-inference.md) with the selected alias. The runtime verifies the digest again before loading. It uses ChatML for Qwen2, Qwen2.5 and SmolLM2, the Phi-3 role format for `phi3mini`, and a closed empty thinking block for Qwen3. Preserve the measured runtime version, seed, context size, thread count, template hash and prompt records with each run.
