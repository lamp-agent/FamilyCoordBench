"""One observation per process. Run with --worker python -m examples.live_agent."""
import json
import sys
from fcb.live.policies import joint


def decide(observation):
    # Replace this function with a new decision rule or a local inference call.
    # Carry forward only the information explicitly included in the memory object.
    return joint(observation)


if __name__ == "__main__":
    request = json.loads(sys.stdin.buffer.readline())
    print(json.dumps(decide(request), allow_nan=False), flush=True)
