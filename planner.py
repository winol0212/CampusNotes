"""
Study planner
=============
Pure functions (no Flask / database) so they are easy to test.

build_plan() turns "which exams, when, how hard, which topics left, and how
many hours a day can I study" into a day-by-day timetable:

  * Time is handed out in 30-minute blocks.
  * Each day the available blocks are shared between the (max 3) most urgent
    exams. An exam's weight = difficulty x urgency, so harder and closer exams
    get more time.
  * Every exam has a STUDY phase (working through its remaining topics in
    order) followed by a REVISION phase (the last 1-3 days: revise everything,
    mock test, final quick revision).
  * The exam day itself is kept free for that subject.
  * If there is not enough time, the plan says so and suggests how many hours
    a day are needed.
"""
import math
from datetime import timedelta

BLOCK = 30                                   # minutes per block
BLOCKS_BY_DIFFICULTY = {1: 2, 2: 3, 3: 4}    # default blocks for one topic
GENERIC_TOPICS = ["Core concepts", "Important definitions & formulas",
                  "Problem solving & practice", "Previous-year questions", "Focus areas"]
MAX_EXAMS_PER_DAY = 3
BOX_DAYS = [0, 1, 3, 7, 14, 30, 60]         # spaced-repetition interval for each box


def revision_days(days_to_exam):
    """How many of the final days are reserved for revision."""
    if days_to_exam <= 1:
        return days_to_exam
    if days_to_exam <= 4:
        return 1
    if days_to_exam <= 10:
        return 2
    return 3


def _rev_label(days_before_exam):
    if days_before_exam == 1:
        return "Final quick revision: key points & flashcards, sleep early"
    if days_before_exam == 2:
        return "Mock test + revise focus areas"
    return "Revision: go through all units"


def _largest_remainder(total, weights):
    """Split `total` whole blocks across items in proportion to weights."""
    s = sum(weights) or 1
    raw = [total * w / s for w in weights]
    out = [int(x) for x in raw]
    left = total - sum(out)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)
    for i in order[:left]:
        out[i] += 1
    return out


def build_plan(exams, daily_hours, rest_weekday, today):
    """
    exams: [{id, name, exam_date, difficulty, items:[{id, title, blocks}]}]
           `blocks` = 30-min blocks still needed for that topic.
    Returns {"sessions": [...], "summary": {...}}
    """
    capacity = max(1, int(round(daily_hours * 60 / BLOCK)))
    active = []
    for e in exams:
        d = (e["exam_date"] - today).days
        if d < 1:
            continue
        r = revision_days(d)
        queue = [dict(i) for i in e.get("items", []) if i.get("blocks", 0) > 0]
        if e.get("use_generic", not e.get("items")):
            b = BLOCKS_BY_DIFFICULTY.get(e.get("difficulty", 2), 3)
            queue = [{"id": None, "title": t, "blocks": b} for t in GENERIC_TOPICS]
        active.append({
            "id": e["id"], "name": e["name"], "date": e["exam_date"],
            "difficulty": e.get("difficulty", 2), "queue": queue,
            "needed": sum(q["blocks"] for q in queue),
            "study_end": e["exam_date"] - timedelta(days=1 + r),
            "scheduled_study": 0,
        })
    if not active:
        return {"sessions": [], "summary": {"exams": 0, "sessions": 0, "hours": 0, "feasible": True,
                                            "warnings": [], "suggested_daily_hours": daily_hours}}

    last_day = max(a["date"] for a in active) - timedelta(days=1)
    raw = []                                  # (day, exam_id, item_id, topic, kind)
    day = today
    usable_days = 0
    while day <= last_day:
        if rest_weekday is not None and day.weekday() == rest_weekday:
            day += timedelta(days=1)
            continue
        todays = [a for a in active if a["date"] > day]
        if todays:
            usable_days += 1
            weights = [a["difficulty"] * (1 + 6.0 / (a["date"] - day).days) for a in todays]
            top = sorted(range(len(todays)), key=lambda i: -weights[i])[:MAX_EXAMS_PER_DAY]
            chosen = [todays[i] for i in top]
            shares = _largest_remainder(capacity, [weights[i] for i in top])
            for a, blocks in zip(chosen, shares):
                days_left = (a["date"] - day).days
                for _ in range(blocks):
                    if day <= a["study_end"] and a["queue"]:
                        q = a["queue"][0]
                        raw.append((day, a["id"], q["id"], q["title"], "study"))
                        q["blocks"] -= 1
                        a["scheduled_study"] += 1
                        if q["blocks"] <= 0:
                            a["queue"].pop(0)
                    elif day <= a["study_end"]:
                        raw.append((day, a["id"], None, "Practice questions & past papers", "revision"))
                    else:
                        raw.append((day, a["id"], None, _rev_label(days_left), "revision"))
        day += timedelta(days=1)

    # merge consecutive identical blocks into sessions
    sessions = []
    for d, eid, iid, topic, kind in raw:
        if sessions and sessions[-1]["date"] == d and sessions[-1]["exam_id"] == eid \
                and sessions[-1]["topic"] == topic and sessions[-1]["item_id"] == iid:
            sessions[-1]["minutes"] += BLOCK
        else:
            sessions.append({"date": d, "exam_id": eid, "item_id": iid, "topic": topic,
                             "kind": kind, "minutes": BLOCK})
    sessions.sort(key=lambda s: (s["date"], s["exam_id"]))

    warnings, short_blocks = [], 0
    for a in active:
        left = sum(q["blocks"] for q in a["queue"])
        if left > 0:
            short_blocks += left
            warnings.append(f"{a['name']}: about {left * BLOCK / 60:.1f} h of topics will not fit before the exam.")
    suggested = daily_hours
    if short_blocks and usable_days:
        suggested = daily_hours + math.ceil(short_blocks / usable_days) * BLOCK / 60
    return {"sessions": sessions, "summary": {
        "exams": len(active), "sessions": len(sessions),
        "hours": round(sum(s["minutes"] for s in sessions) / 60, 1),
        "feasible": not short_blocks, "warnings": warnings,
        "suggested_daily_hours": round(suggested * 2) / 2}}


def next_review(box, rating, today):
    """
    Spaced repetition (Leitner boxes).
    rating: 'again' | 'hard' | 'good' | 'easy'  ->  (new_box, due_date)
    """
    top = len(BOX_DAYS) - 1
    if rating == "again":
        nb, days = 0, 0
    elif rating == "hard":
        nb = max(1, box)
        days = max(1, BOX_DAYS[nb] // 2)
    elif rating == "easy":
        nb = min(top, box + 2)
        days = BOX_DAYS[nb]
    else:
        nb = min(top, box + 1)
        days = BOX_DAYS[nb]
    return nb, today + timedelta(days=days)
