from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


def round_half_up(value, digits: int = 1):
    """Round values using standard "half up" semantics."""
    quant = Decimal("1").scaleb(-digits)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def result_level(result_or_school_class) -> str:
    """Return the class level for a Result-like object or a SchoolClass-like object."""
    if result_or_school_class is None:
        return "basic_7_9"

    school_class = getattr(result_or_school_class, "school_class", None)
    if school_class is None and hasattr(result_or_school_class, "student"):
        school_class = getattr(result_or_school_class.student, "school_class", None)

    if school_class is not None:
        return getattr(school_class, "level", "basic_7_9") or "basic_7_9"

    level = getattr(result_or_school_class, "level", None)
    if level:
        return level

    return "basic_7_9"


def is_kg_level(level: str | None) -> bool:
    """
    Nursery / KG classes (KG1, KG2, Nursery 1, Nursery 2): teachers enter two
    raw marks, SBA out of 100 and Exam out of 100. The SBA mark is stored in the
    existing `test1` column (no schema change); group_work/test2 are not used.
    """
    if not level:
        return False
    return str(level).strip().lower() in {"nursery_kg", "nursery", "kg"}


def is_exam_only(level: str | None) -> bool:
    """
    No class is exam-only any more: Nursery/KG now also record SBA components
    (SBA /100 + Exam /100 = Total /100). The function is kept so existing
    callers keep working.
    """
    return False


def score_max(level: str | None) -> int:
    """Maximum of the displayed SBA and Exam columns: 100 for KG, 50 otherwise."""
    return 100 if is_kg_level(level) else 50


def validate_components(level: str | None, values: dict | None) -> dict:
    """Validate numeric score components for the active class level."""
    values = values or {}
    errors: dict[str, str] = {}

    if is_kg_level(level):
        # SBA (stored in test1) and Exam are each out of 100.
        for field, label in (("test1", "SBA"), ("exam", "Exam")):
            raw = values.get(field)
            if raw in (None, ""):
                continue
            try:
                number = float(raw)
            except (TypeError, ValueError):
                errors[field] = f"{label} must be numeric."
                continue
            if number < 0 or number > 100:
                errors[field] = f"{label} must be between 0 and 100."
        return errors

    caps = {
        "test1": 20,
        "group_work": 20,
        "test2": 20,
        "exam": 100,
    }

    for field, max_value in caps.items():
        raw = values.get(field)
        if raw in (None, ""):
            continue
        try:
            number = float(raw)
        except (TypeError, ValueError):
            errors[field] = f"{field} must be numeric."
            continue
        if number < 0 or number > max_value:
            errors[field] = f"{field} must be between 0 and {max_value}."

    test1 = float(values.get("test1") or 0)
    group_work = float(values.get("group_work") or 0)
    test2 = float(values.get("test2") or 0)
    if test1 + group_work + test2 > 60:
        errors["sba_total"] = "SBA components must not exceed 60 total."

    return errors


def result_scores(result) -> dict:
    """Return total and component scores for the active SBA-based schema."""
    level = result_level(result)
    kg = is_kg_level(level)
    test1 = float(getattr(result, "test1", 0) or 0)
    group_work = float(getattr(result, "group_work", 0) or 0)
    test2 = float(getattr(result, "test2", 0) or 0)
    exam = float(getattr(result, "exam", 0) or 0)

    sba_raw = round_half_up(test1 + group_work + test2, 1)

    if kg:
        # SBA /100 (entered directly, stored in test1) and Exam /100.
        # Total = their average, so it is also out of 100.
        sba = round_half_up(test1, 1) if test1 else 0.0
        sba_raw = sba
        exam_score = round_half_up(exam, 1) if exam else 0.0
        if sba:
            total = round_half_up((sba + exam_score) / 2, 1)
        else:
            # Older KG records only have an exam mark (they were exam-only).
            # With no SBA entered, keep their original total (the exam mark)
            # so past reports do not suddenly halve.
            total = exam_score
    else:
        sba = round_half_up((sba_raw / 60) * 50, 1) if sba_raw else 0.0
        exam_score = round_half_up((exam / 100) * 50, 1) if exam else 0.0
        total = round_half_up(sba + exam_score, 1)

    return {
        "exam_only": False,
        "sba_raw": sba_raw,
        "sba": sba,
        "exam_score": exam_score,
        "total": total,
    }