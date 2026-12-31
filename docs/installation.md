# Installing FamilyCoordBench offline

Use Python 3.10 or newer with `venv` and `ensurepip`. The benchmark and its rule policies run with the standard library. You can run from a source checkout immediately or build a wheel to use in another environment.

## Prepare the build dependency once

For a complete offline package including the published studies and their verification tools, follow the [reproduction guide](replication.md). The wheel below installs the simulator and command-line interfaces.

On a connected machine, run this command from the checkout. Copy the checkout and the resulting wheelhouse to the offline machine. The wheelhouse is under `runs/`, which Git ignores, so transfer it separately when using a Git archive.

~~~sh
python -m pip download --only-binary=:all: --no-deps --dest runs/build-deps setuptools==84.2.1
~~~

The verifier checks [the setuptools wheel on PyPI](https://pypi.org/project/setuptools/84.2.1/#files) against SHA-256 `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2`. Setuptools is only needed to build the wheel.

## Build and check offline

~~~sh
python -B tools/check_wheel.py --wheelhouse runs/build-deps --out runs/wheel
~~~

This command copies the package inputs to a temporary directory, creates a virtual environment, and builds with pip's index and cache disabled. It checks the wheel contents and license notices, installs the wheel, loads the bundled resources, then runs and replays a week of household tasks, a joint allocation problem and the timed handoff study outside the checkout. The last line gives the wheel name and SHA-256. The package version comes from `familycoordbench.__version__`.

Use a fresh output directory for each build. Omitting `--out` runs the same check and discards the wheel, which is useful in CI. If the wheelhouse is missing or the file hash differs, repeat the preparation step on a connected machine.

## Install the verified wheel

Transfer just the verified FamilyCoordBench wheel to an empty `runs/wheel` directory on the target machine. Create and activate an environment.

~~~sh
python -m venv .venv
. .venv/bin/activate
~~~

On Windows PowerShell use `.\.venv\Scripts\Activate.ps1` for the activation step. Then run the following commands. Choose an unused output directory.

~~~sh
python -m pip install --no-index --no-deps --find-links runs/wheel familycoordbench
familycoordbench run --days 7 --language en --out runs/week
familycoordbench verify runs/week
familycoordbench-joint run --out runs/joint
familycoordbench-joint verify runs/joint
familycoordbench-timing run --out runs/friday
familycoordbench-timing verify runs/friday
~~~

Open `runs/friday/report.html` to explore the timelines. The equivalent module command is `python -m familycoordbench.timing`.

## Check a wheel in a disconnected container

With `python:3.12-alpine` already available locally, the following POSIX shell command mounts only the wheel directory. It runs and verifies the study without a checkout. The temporary report disappears when the container exits.

~~~sh
docker run --rm --pull=never --network none --read-only --tmpfs /tmp:exec \
  --mount "type=bind,source=$PWD/runs/wheel,target=/wheels,readonly" \
  python:3.12-alpine sh -ec '
    python -m venv /tmp/venv
    . /tmp/venv/bin/activate
    python -m pip install --no-index --no-deps --find-links /wheels familycoordbench
    familycoordbench run --days 7 --out /tmp/week
    familycoordbench verify /tmp/week
    familycoordbench-joint run --out /tmp/joint
    familycoordbench-joint verify /tmp/joint
    familycoordbench-timing run --out /tmp/friday
    familycoordbench-timing verify /tmp/friday
  '
~~~

## Build the small practice container

The [Dockerfile](../Dockerfile) uses a pinned Python image. Build it once with that base image cached. The image includes both source packages and their license notices. It runs as UID 65534 and leaves published results, workers, model files and private research forms outside the image. These commands work offline with a local base image.

~~~sh
docker build --network=none --pull=false -t familycoordbench:practice .
docker run --rm --pull=never --read-only --network none --tmpfs /tmp:exec familycoordbench:practice
~~~

The default command runs seven English days. To keep a report, create a fresh writable local directory named `runs/container` and mount it at `/out`. The examples below use a POSIX shell. On Linux give the process permission to write that directory, for example by adding `--user "$(id -u):$(id -g)"` to the first command.

~~~sh
docker run --rm --pull=never --read-only --network none --mount "type=bind,source=$PWD/runs/container,target=/out" familycoordbench:practice run --days 30 --out /out/month
docker run --rm --pull=never --read-only --network none --mount "type=bind,source=$PWD/runs/container,target=/out,readonly" familycoordbench:practice verify /out/month
~~~

Open `runs/container/month/report.html` in your browser.

## What travels with the wheel

The wheel includes the `familycoordbench` and `fcb` packages, the relay utterances, the arena practice template and [license notices](../LICENSING.md). Code is MIT licensed. Synthetic material and documentation are CC BY 4.0. Model files, private study material, local runs and published archives stay outside the wheel.

Keep a full checkout of the corresponding commit for these workflows.

| Workflow | Files used from the checkout |
| --- | --- |
| Verify published studies and run the rank audit | `verify_local.py` and `results/` |
| Recreate the arena or forks studies | Archived evidence and receipts in `results/`, plus the forks planner in `examples/` |
| Run the reference simulation or talk reader | Workers in `examples/` |
| Run the original core and extended suites, prepare review kits, or open the dashboard | `run.py`, `study/`, `index.html` and the linked reports |

Run checkout-based commands from the repository root so their relative paths resolve to that revision. For example, `python -B verify_local.py --scope timing` checks the published timing archive. [Local model experiments](local-inference.md) require their own runtime and weights.
