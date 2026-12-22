"""Deterministic learning recommendations from first attempts on distinct questions."""
from collections import Counter
from datetime import datetime, timezone
from math import ceil

MIN_EVIDENCE = 3
MAX_FOCUS_TOPICS = 3


def topic_key(topic):
    return " ".join(topic.casefold().split())


def profile_topics(history, now=None):
    """History contains one first attempt per question, newest first, at most 12 per topic."""
    now = now or datetime.now(timezone.utc)
    profiles = []
    for row in history:
        attempts = row["attempts"][:12]
        if not attempts:
            continue
        # Beta(2,2) prior and more weight for the newest four distinct questions.
        weights = [2 if i < 4 else 1 for i in range(len(attempts))]
        score = (2 + sum(w * int(a["is_correct"]) for w, a in zip(weights, attempts))) / (4 + sum(weights))
        n = len(attempts)
        days = max(0, (now - attempts[0]["created_at"]).total_seconds() / 86400)
        if n < MIN_EVIDENCE:
            level, interval, difficulty = "insufficient_evidence", 1, "conceptual"
        elif score < .55:
            level, interval, difficulty = "needs_practice", 1, "fundamentals"
        elif score < .75:
            level, interval, difficulty = "developing", 3, "conceptual"
        else:
            level, interval, difficulty = "strong", 7, "application"
        # Keep review and exploration in the mix; don't equate one mistake with a weakness.
        priority = (1 - score) * min(n / MIN_EVIDENCE, 1) + .15 * min(days / interval, 2)
        profiles.append({
            "topic": row["topic"], "distinct_questions": n, "estimated_mastery": round(score, 4),
            "level": level, "difficulty": difficulty, "review_due": days >= interval,
            "review_in_days": max(0, ceil(interval - days)), "priority": round(priority, 6),
        })
    return sorted(profiles, key=lambda p: (-p["priority"], topic_key(p["topic"])))


def allocate_questions(profiles, count):
    """Keep >=20% general practice when count >=2; distribute remaining focus slots."""
    if not 1 <= count <= 15:
        raise ValueError("Count must be between 1 and 15")
    eligible = [p for p in profiles if p["distinct_questions"] >= MIN_EVIDENCE]
    if not eligible:
        return {"focus": [], "general_count": count}
    eligible = sorted(eligible, key=lambda p: (-p["priority"], topic_key(p["topic"])))
    budget = count if count == 1 else count - max(1, ceil(count * .2))
    # Highest priority gets first seat; diminishing returns give other topics a chance.
    candidates = eligible[:min(MAX_FOCUS_TOPICS, budget)]
    slots = Counter()
    for _ in range(budget):
        best = max(candidates, key=lambda p: p["priority"] / (1 + slots[p["topic"]]))
        slots[best["topic"]] += 1
    return {"focus": [{"topic": p["topic"], "count": slots[p["topic"]], "difficulty": p["difficulty"]}
                      for p in candidates if slots[p["topic"]]], "general_count": count - sum(slots.values())}


def restrict_plan(plan, supported_topics):
    focus = [p for p in plan["focus"] if p["topic"] in supported_topics]
    missing = sum(p["count"] for p in plan["focus"] if p["topic"] not in supported_topics)
    return {"focus": focus, "general_count": plan["general_count"] + missing}


def meets_plan(questions, plan):
    counts = Counter(topic_key(q["topic"]) for q in questions)
    return all(counts[topic_key(p["topic"])] >= p["count"] for p in plan["focus"])
