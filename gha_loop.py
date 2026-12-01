"""Run inside one GitHub Actions job: save a snapshot every five minutes until the deadline.

Each slot is fetched 20 seconds after it starts, committed and pushed on its own, so a
cancelled job keeps everything saved so far. The workflow dispatches the next job afterwards.

    python gha_loop.py <minutes>
"""
import gzip
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from snapshot import encode_snapshot, fetch_raw, floor_slot, object_key, utc_text

STEP = timedelta(minutes=5)
DELAY = timedelta(seconds=20)


def git(*args):
    subprocess.run(["git", *args], check=True)


def save(slot):
    path = Path(object_key(slot) + ".gz")
    if path.exists():
        return {"snapshot_slot": utc_text(slot), "status": "already_written"}
    for attempt in range(3):
        try:
            fetched_at, raw = fetch_raw()
            if floor_slot(fetched_at) != slot:
                return {"snapshot_slot": utc_text(slot), "status": "missed_slot"}
            body = encode_snapshot(slot, fetched_at, raw)
            break
        except Exception as exc:
            print(f"{utc_text(slot)} attempt {attempt + 1}: {type(exc).__name__}: {exc}", file=sys.stderr)
            time.sleep(15 * (attempt + 1))
    else:
        return {"snapshot_slot": utc_text(slot), "status": "failed"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(body, mtime=0))
    git("add", str(path))
    git("commit", "-q", "-m", f"snapshot {utc_text(slot)}")
    for wait in (0, 5, 10, 20):
        time.sleep(wait)
        if subprocess.run(["git", "pull", "--rebase", "-q"]).returncode == 0 and \
                subprocess.run(["git", "push", "-q"]).returncode == 0:
            return {"snapshot_slot": utc_text(slot), "status": "written", "fetched_at": utc_text(fetched_at)}
    return {"snapshot_slot": utc_text(slot), "status": "push_failed"}


def main(minutes):
    deadline = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    slot = floor_slot(datetime.now(timezone.utc))
    while True:
        target = slot + DELAY
        now = datetime.now(timezone.utc)
        if target > deadline:
            break
        if now < target:
            time.sleep((target - now).total_seconds())
        if datetime.now(timezone.utc) < slot + STEP:
            print(json.dumps(save(slot)), flush=True)
        slot += STEP


if __name__ == "__main__":
    main(int(sys.argv[1]))
