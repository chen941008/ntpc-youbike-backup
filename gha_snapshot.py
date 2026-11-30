"""Save one official NTPC YouBike 2.0 snapshot as gzip, keyed by five-minute UTC slot.

Backup for an AWS Learner Lab collector that stops when its lab session closes. Same JSON
body as the Lambda; files land at raw/ntpc-youbike2/YYYY/MM/DD/HHMMZ.json.gz.
"""
import gzip
import json
import sys
import time
from pathlib import Path

from snapshot import encode_snapshot, fetch_raw, floor_slot, object_key, utc_text

for attempt in range(3):
    try:
        fetched_at, raw = fetch_raw()
        slot = floor_slot(fetched_at)
        body = encode_snapshot(slot, fetched_at, raw)
        break
    except Exception as exc:
        print(f"attempt {attempt + 1}: {type(exc).__name__}: {exc}", file=sys.stderr)
        time.sleep(15 * (attempt + 1))
else:
    sys.exit(1)

path = Path(object_key(slot) + ".gz")
if path.exists():
    print(json.dumps({"snapshot_slot": utc_text(slot), "status": "already_written"}))
    sys.exit(0)
path.parent.mkdir(parents=True, exist_ok=True)
path.write_bytes(gzip.compress(body, mtime=0))
print(json.dumps({"snapshot_slot": utc_text(slot), "status": "written", "fetched_at": utc_text(fetched_at),
                  "bytes": path.stat().st_size, "path": path.as_posix()}))
