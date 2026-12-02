"""
report_summary.py
backend/api/views/report_summary.py   (NEW FILE)

Best-six raw score + aggregate for terminal reports (Basic 1 -> JHS).

Rule implemented:
  * The four core subjects (Maths, English, Science, Social Studies) are
    always counted.
  * Plus the two highest-scoring remaining subjects.
  * raw_score  = sum of the six subject scores
  * aggregate  = sum of the six grades (1-9, lower is better)

Returns None for raw_score/aggregate when six subjects cannot be formed yet
(e.g. results still being entered), so a half-finished term never shows a
misleading aggregate.

Deliberately has no Django/grades imports so it is trivially testable.
"""

CORE_ORDER = ("maths", "english", "science", "social")


def core_key(subject_name):
    """Map a stored subject name to a core-subject key, or None."""
    n = (subject_name or "").strip().lower()
    if not n:
        return None
    if "math" in n:
        return "maths"
    if "english" in n:
        return "english"
    if "social" in n:  # checked before "science" so "Social Science" is Social
        return "social"
    if "science" in n and "computer" not in n:
        return "science"
    return None


def compute_best_six(subjects, enabled=True):
    """
    subjects: [{"name": str, "score": int, "grade": "1".."9"}, ...]
    enabled:  False for levels without an aggregate (nursery/KG).
    """
    result = {
        "raw_score": None,
        "aggregate": None,
        "best_six_subjects": [],
        "core_missing": [],
    }
    if not enabled or not subjects:
        return result

    rows = [s for s in subjects if s.get("score") is not None]

    chosen = []
    for key in CORE_ORDER:
        candidates = [i for i, s in enumerate(rows) if core_key(s["name"]) == key]
        if not candidates:
            result["core_missing"].append(key)
            continue
        # If several subjects match (e.g. "Maths" and "Mental Maths"), take the highest.
        chosen.append(max(candidates, key=lambda i: (rows[i]["score"], -i)))

    remaining = sorted(
        (i for i in range(len(rows)) if i not in chosen),
        key=lambda i: (-rows[i]["score"], i),
    )
    chosen += remaining[: 6 - len(chosen)]

    result["best_six_subjects"] = [rows[i]["name"] for i in chosen]

    if len(chosen) < 6 or result["core_missing"]:
        return result

    try:
        result["aggregate"] = sum(int(rows[i]["grade"]) for i in chosen)
    except (TypeError, ValueError):
        return result
    result["raw_score"] = int(round(sum(rows[i]["score"] for i in chosen)))
    return result