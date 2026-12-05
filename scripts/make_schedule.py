"""Spread the batch over the coming days: 2 Shorts a day (15:00 + 21:00 UTC = 10am + 4pm US Eastern) and a long
video every 2-3 days (18:00 UTC). Writes scripts/batch/schedule.json  {title: ISO time}.
Usage: python scripts/make_schedule.py 2026-12-06"""
import datetime as dt
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent / "batch"
start = dt.date.fromisoformat(sys.argv[1])
shorts, longs = [], []
files = sorted(root.glob("slot-*.json"))
data = [json.loads(f.read_text()) for f in files]
for k in range(max(len(d["shorts"]) for d in data)):  # interleave lanes so topics alternate
    shorts += [d["shorts"][k]["title"] for d in data if k < len(d["shorts"])]
longs = [d["long_form"]["title"] for d in data if d.get("long_form", {}).get("title")]
sched = {}
for i, t in enumerate(shorts):
    day = start + dt.timedelta(days=i // 2)
    sched[t] = f"{day}T{'15' if i % 2 == 0 else '21'}:00:00Z"
days = (len(shorts) + 1) // 2
for j, t in enumerate(longs):
    day = start + dt.timedelta(days=round(j * days / max(1, len(longs))))
    sched[t] = f"{day}T18:00:00Z"
(root / "schedule.json").write_text(json.dumps(dict(sorted(sched.items(), key=lambda kv: kv[1])), indent=1))
print(f"{len(shorts)} Shorts + {len(longs)} long videos from {start} to {max(sched.values())[:10]}")
