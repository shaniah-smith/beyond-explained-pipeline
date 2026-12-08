"""Spread the batch over the coming days and write scripts/batch/schedule.json  {title: ISO time (UTC)}.

Shorts: 5 a day at the US-Eastern peak windows for Shorts
  9am (morning scroll), 12pm (lunch), 3pm (after school), 6pm (commute), 9pm (evening binge)
  = 14:00, 17:00, 20:00, 23:00, 02:00(+1 day) UTC.
Long videos: 1 a day at 2pm Eastern = 19:00 UTC; the first one goes on the start day
  so the channel opens with a long video.
Every time lands after the 08:10 UTC daily upload run, so each video is uploaded before its slot.
Usage: python scripts/make_schedule.py 2026-12-06                      (first batch: scripts/batch)
       python scripts/make_schedule.py 2026-12-12 scripts/batch2       (later batch: added to the same
         schedule.json; Shorts start in the first free slot after the last Short already scheduled, long videos
         carry on Wed/Sat after the last long video already scheduled)"""
import datetime as dt
import json
import sys
from pathlib import Path

SHORT_SLOTS = [(0, 14), (0, 17), (0, 20), (0, 23), (1, 2)]  # (day offset, UTC hour)
LONG_DAYS = (0, 1, 2, 3, 4, 5, 6)  # a long video every day
LONG_HOUR = 19

here = Path(__file__).resolve().parent
out = here / "batch" / "schedule.json"
start = dt.date.fromisoformat(sys.argv[1])
src = Path(sys.argv[2]) if len(sys.argv) > 2 else here / "batch"
merge = src.resolve() != (here / "batch").resolve()
existing = json.loads(out.read_text()) if merge and out.exists() else {}
files = sorted(src.glob("slot-*.json"))
data = [json.loads(f.read_text()) for f in files]
shorts = []
for k in range(max(len(d["shorts"]) for d in data)):  # interleave lanes so topics alternate
    shorts += [d["shorts"][k]["title"] for d in data if k < len(d["shorts"])]
longs = [d["long_form"]["title"] for d in data if d.get("long_form", {}).get("title")]

sched = dict(existing)
taken = set(existing.values())
last_short = max((v for v in existing.values() if not v.endswith(f"T{LONG_HOUR}:00:00Z")), default="")
slot = 0
for t in shorts:
    while True:  # next free Shorts slot after the last Short already scheduled (no gaps, no double-booking)
        off, hour = SHORT_SLOTS[slot % len(SHORT_SLOTS)]
        when = f"{start + dt.timedelta(days=slot // len(SHORT_SLOTS) + off)}T{hour:02d}:00:00Z"
        slot += 1
        if when > last_short and when not in taken:
            break
    sched[t] = when
    taken.add(when)

old_longs = [v for k, v in existing.items() if v.endswith(f"T{LONG_HOUR}:00:00Z")]
if old_longs:  # carry on after the last long video already scheduled
    long_days, d = [], dt.date.fromisoformat(max(old_longs)[:10]) + dt.timedelta(days=1)
else:  # open with a long video on the start day
    long_days, d = [start], start + dt.timedelta(days=1)
while len(long_days) < len(longs):
    if d.weekday() in LONG_DAYS:
        long_days.append(d)
    d += dt.timedelta(days=1)
for t, day in zip(longs, long_days):
    sched[t] = f"{day}T{LONG_HOUR}:00:00Z"

out.write_text(json.dumps(dict(sorted(sched.items(), key=lambda kv: kv[1])), indent=1))
print(f"{len(shorts)} Shorts ({len(SHORT_SLOTS)}/day) + {len(longs)} long videos (2/week) "
      f"from {start} to {max(sched.values())[:10]}; {len(sched)} entries in {out.name}")
