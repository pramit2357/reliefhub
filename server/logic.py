"""Triage and volunteer matching. Pure functions, no database."""

from math import asin, cos, radians, sin, sqrt

URGENCY = {"low": 10, "medium": 25, "high": 45, "critical": 70}
CATEGORY = {"rescue": 30, "medical": 25, "shelter": 12, "water": 10, "food": 8, "other": 5}
MATCH_RADIUS_KM = 50


def priority(urgency: str, category: str, people: int, vulnerable: bool, hours_waiting: float) -> int:
    """Higher means attend first. Waiting time counts so old requests do not starve."""
    return round(
        URGENCY[urgency]
        + CATEGORY[category]
        + min(people, 20)
        + (10 if vulnerable else 0)
        + min(max(hours_waiting, 0), 24)
    )


def distance_km(lat1, lng1, lat2, lng2) -> float | None:
    """Great-circle (haversine) distance, or None if either point is unknown."""
    if None in (lat1, lng1, lat2, lng2):
        return None
    lat1, lng1, lat2, lng2 = map(radians, (lat1, lng1, lat2, lng2))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(a))


def match(volunteer, task, workload: int = 0) -> dict:
    """Score 0-100: skills 60, closeness 30, availability 10, minus 10 per active task."""
    required = set(task.skills)
    matched = sorted(required & set(volunteer.skills))
    score = 60 * (len(matched) / len(required) if required else 1)

    km = distance_km(volunteer.lat, volunteer.lng, task.lat, task.lng)
    if km is not None:
        score += 30 * max(0, 1 - km / MATCH_RADIUS_KM)
    if volunteer.available:
        score += 10
    score -= 10 * workload

    return {
        "score": max(0, round(score)),
        "distance_km": None if km is None else round(km, 1),
        "matched_skills": matched,
    }
