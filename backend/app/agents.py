"""Rule-based stand-ins. Replace each function with the real agent later."""
import math
import re

def extract(text: str) -> dict:
    t = text.lower()

    def has(*words):
        return any(w in t for w in words)

    count = re.search(r"(\d+)\s*(people|persons|பேர்)", t)
    return {
        "people": int(count.group(1)) if count else None,  # never guessed
        "vulnerable": has("elderly", "grand", "child", "pregnant", "disabled", "வயதான", "குழந்தை"),
        "needs_boat": has("trapped", "surrounded", "சிக்கி"),
        "danger": has("trapped", "entering", "drowning", "help", "உதவி", "சிக்கி"),
    }

def priority(info: dict) -> int:
    return 40 * info["danger"] + 20 * info["vulnerable"] + 20 * info["needs_boat"]

def distance_km(a, b, c, d) -> float:
    a, b, c, d = map(math.radians, (a, b, c, d))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))

def recommend(incident, teams):
    """Nearest suitable team by straight line. This is not a road route."""
    if incident["lat"] is None or incident["lon"] is None:
        return None
    fit = [t for t in teams if t["has_boat"] or not incident["needs_boat"]]
    return min(fit, key=lambda t: distance_km(incident["lat"], incident["lon"], t["lat"], t["lon"]), default=None)
