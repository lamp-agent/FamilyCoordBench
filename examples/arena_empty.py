"""JSONL transport demonstration. Submit no bookings and no messages."""
import json
import re
import sys


for line in sys.stdin.buffer:
    request = json.loads(line)
    ids = re.findall(r"^#([1-6]) ", request["prompt"], re.M)
    response = " ".join(i + ":/" for i in ids)
    reply = {"request_id": request["request_id"], "response": response}
    print(json.dumps(reply), flush=True)
