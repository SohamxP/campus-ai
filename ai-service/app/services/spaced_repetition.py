"""Deterministic SM-2-inspired scheduling; not a trained or validated retention model."""
from datetime import timedelta
from math import ceil

DAY = 1440
MAX_INTERVAL = 365 * DAY
RATINGS = ("again", "hard", "good", "easy")


def schedule_review(previous, rating, now):
    if rating not in RATINGS:
        raise ValueError("Invalid rating")
    previous = previous or {}
    interval = previous.get("interval_minutes", 0)
    ease = float(previous.get("ease", 2.5))
    repetitions = previous.get("repetitions", 0)
    lapses = previous.get("lapses", 0)
    if rating == "again":
        next_interval = 10
        repetitions = 0
        lapses += 1
        ease -= .2
    elif rating == "hard":
        next_interval = max(DAY, ceil(interval * 1.2))
        repetitions += 1
        ease -= .15
    elif rating == "good":
        next_interval = DAY if repetitions == 0 else 3 * DAY if repetitions == 1 else max(DAY, ceil(interval * ease))
        repetitions += 1
    else:
        next_interval = 4 * DAY if repetitions == 0 else max(4 * DAY, ceil(interval * ease * 1.3))
        repetitions += 1
        ease += .15
    next_interval = min(MAX_INTERVAL, max(10, next_interval))
    ease = round(min(3, max(1.3, ease)), 2)
    return {"due_at": now + timedelta(minutes=next_interval),
            "interval_minutes": next_interval, "ease": ease,
            "repetitions": repetitions, "lapses": lapses,
            "version": previous.get("version", 0) + 1,
            "last_rating": rating, "last_reviewed_at": now}
