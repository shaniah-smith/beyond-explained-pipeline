"""Spread the batch over the coming days and write scripts/batch/schedule.json  {title: ISO time (UTC)}.

Shorts: 5 a day at the US-Eastern peak windows for Shorts
  9am (morning scroll), 12pm (lunch), 3pm (after school), 6pm (commute), 9pm (evening binge)
  = 14:00, 17:00, 20:00, 23:00, 02:00(+1 day) UTC.
Long videos: 2 a week (Wed + Sat) at 2pm Eastern = 19:00 UTC; the first one goes on the start day
  so the channel opens with a long video.
Every time lands after the 08:10 UTC daily upload run, so each video is uploaded before its slot.
Usage: python scripts/make_schedule.py 2026-12-06"""
import datetime as dt
import json
import sys
from pathlib import Path

SHORT_SLOTS = [(0, 14), (0, 17), (0, 20), (0, 23), (1, 2)]  # (day offset, UTC hour)
LONG_DAYS = (2, 5)  # Wednesday, Saturday
LONG_HOUR = 19

root = Path(__file__).resolve().parent / "batch"
start = dt.date.fromisoformat(sys.argv[1])
files = sorted(root.glob("slot-*.json"))
data = [json.loads(f.read_text()) for f in files]
shorts = []
for k in range(max(len(d["shorts"]) for d in data)):  # interleave lanes so topics alternate
    shorts += [d["shorts"][k]["title"] for d in data if k < len(d["shorts"])]
longs = [d["long_form"]["title"] for d in data if d.get("long_form", {}).get("title")]

sched = {}
for i, t in enumerate(shorts):
    off, hour = SHORT_SLOTS[i % len(SHORT_SLOTS)]
    day = start + dt.timedelta(days=i // len(SHORT_SLOTS) + off)
    sched[t] = f"{day}T{hour:02d}:00:00Z"

long_days, d = [start], start + dt.timedelta(days=1)
while len(long_days) < len(longs):
    if d.weekday() in LONG_DAYS:
        long_days.append(d)
    d += dt.timedelta(days=1)
for t, day in zip(longs, long_days):
    sched[t] = f"{day}T{LONG_HOUR}:00:00Z"

(root / "schedule.json").write_text(json.dumps(dict(sorted(sched.items(), key=lambda kv: kv[1])), indent=1))
print(f"{len(shorts)} Shorts ({len(SHORT_SLOTS)}/day) + {len(longs)} long videos (2/week) "
      f"from {start} to {max(sched.values())[:10]}")
