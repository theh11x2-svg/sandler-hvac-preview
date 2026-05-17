"""Event classification.

Decides whether an article is (a) a major global event, or (b) a development
that raises or lowers US-Iran tensions -- and how severe it is. Keyword based,
fully offline, no model or API calls.
"""

# Terms that identify Iran-related coverage.
IRAN_TERMS = [
    "iran", "iranian", "tehran", "irgc", "revolutionary guard", "khamenei",
    "pezeshkian", "ayatollah", "quds force", "strait of hormuz", "hormuz",
    "natanz", "fordow", "jcpoa", "tasnim",
]

# Terms that identify the United States as a counterpart.
US_TERMS = [
    "united states", "u.s.", " us ", "us-", "u.s ", "american", "americans",
    "washington", "pentagon", "white house", "state department", "centcom",
    "trump", "us military", "us navy", "fifth fleet", "us forces",
]

# Flashpoints / proxies that signal US-Iran friction even if "US" is unnamed.
PROXY_TERMS = [
    "houthi", "hezbollah", "hamas", "israel", "israeli", "idf", "iaea",
    "nuclear", "sanction", "enrich", "uranium", "proxy", "red sea",
]

# Words that point to rising tension / conflict.
ESCALATION_TERMS = [
    "strike", "airstrike", "attack", "missile", "drone", "killed", "kills",
    "threat", "threaten", "retaliat", "sanction", "seized", "seize",
    "warship", "deploy", "warns", "warning", "escalat", "clash", "clashes",
    "mobiliz", "ultimatum", "assassinat", "explosion", "blast", "shot down",
    "downed", "raid", "incursion", "provocation", "hostile", "condemn",
]

# Words that point to easing tension / diplomacy.
DEESCALATION_TERMS = [
    "talks", "negotiat", "deal", "agreement", "ceasefire", "truce",
    "diplomacy", "diplomatic", "de-escalat", "deescalat", "prisoner swap",
    "prisoner exchange", "released", "easing", "ease sanctions",
    "lift sanctions", "resume relations", "peace", "dialogue", "restraint",
]

# Weighted vocabulary for "major global event" scoring.
MAJOR_EVENT_TERMS = {
    "war": 3, "invasion": 4, "invades": 4, "coup": 4, "nuclear": 3,
    "earthquake": 3, "tsunami": 4, "magnitude": 2, "death toll": 3,
    "mass casualt": 4, "mass shooting": 3, "terror attack": 4, "terrorist": 2,
    "airstrike": 3, "missile strike": 4, "ballistic missile": 3, "killed": 2,
    "explosion": 2, "wildfire": 2, "flooding": 2, "hurricane": 2,
    "pandemic": 3, "outbreak": 2, "ceasefire": 3, "assassinat": 4,
    "state of emergency": 3, "evacuat": 2, "genocide": 4, "martial law": 4,
    "hostage": 3, "hijack": 3, "collapse": 2, "sanctions": 1, "uprising": 3,
}

_SEVERITY_WEIGHT = {"CRITICAL": 2.5, "HIGH": 1.5, "MEDIUM": 0.7, "INFO": 0.2}


def _hits(text, terms):
    return [t for t in terms if t in text]


def _tension_delta(direction, severity):
    magnitude = _SEVERITY_WEIGHT.get(severity, 0.5)
    if direction == "escalation":
        return round(magnitude, 3)
    if direction == "de-escalation":
        return round(-magnitude, 3)
    return 0.0


def analyze(article, major_threshold=4):
    """Classify an article. Returns an alert dict, or None if not noteworthy."""
    text = " " + (article["title"] + " . " + article.get("summary", "")).lower() + " "

    iran = _hits(text, IRAN_TERMS)
    us = _hits(text, US_TERMS)
    proxy = _hits(text, PROXY_TERMS)
    # Mask "de-escalation" so it does not also satisfy the "escalat" keyword.
    esc_text = text.replace("de-escalat", "  ").replace("deescalat", "  ")
    escalation = _hits(esc_text, ESCALATION_TERMS)
    deescalation = _hits(text, DEESCALATION_TERMS)

    major_score = 0
    major_hits = []
    for term, weight in MAJOR_EVENT_TERMS.items():
        if term in text:
            major_score += weight
            major_hits.append(term)

    us_iran_relevant = bool(iran) and (bool(us) or bool(proxy))

    if us_iran_relevant:
        if len(escalation) > len(deescalation):
            direction = "escalation"
        elif len(deescalation) > len(escalation):
            direction = "de-escalation"
        else:
            direction = "developing"

        intensity = abs(len(escalation) - len(deescalation))
        if direction == "escalation":
            if intensity >= 3 or major_score >= 6:
                severity = "CRITICAL"
            elif intensity >= 2 or major_score >= 4:
                severity = "HIGH"
            else:
                severity = "MEDIUM"
        elif direction == "de-escalation":
            severity = "HIGH" if intensity >= 2 else "MEDIUM"
        else:
            severity = "MEDIUM" if major_score >= 4 else "INFO"

        return {
            "category": "US-IRAN",
            "severity": severity,
            "direction": direction,
            "tension_delta": _tension_delta(direction, severity),
            "score": major_score + intensity * 2,
            "signals": sorted(set(escalation + deescalation))[:8],
        }

    if major_score >= major_threshold:
        if major_score >= 7:
            severity = "CRITICAL"
        elif major_score >= 5:
            severity = "HIGH"
        else:
            severity = "MEDIUM"
        return {
            "category": "GLOBAL",
            "severity": severity,
            "direction": "n/a",
            "tension_delta": 0.0,
            "score": major_score,
            "signals": sorted(set(major_hits))[:8],
        }

    return None
