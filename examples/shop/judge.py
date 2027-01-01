"""A judge in plain code: right if every word and number of the reference is in the answer.

Real answers are worded more freely. Then call a language model here, and check it with `gw judge-check`.
"""

import json
import re
import sys

request = json.load(sys.stdin)
needed = set(re.findall(r"[a-z0-9.-]*[a-z0-9]", request["reference"].lower()))
given = set(re.findall(r"[a-z0-9.-]*[a-z0-9]", (request["answer"] or "").lower()))
missing = sorted(needed - given)
print(json.dumps({"verdict": not missing, "reason": f"missing: {', '.join(missing)}" if missing else "all there"}))
