from __future__ import annotations

import re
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
        return effective_level(
            getattr(school_class, "level", None), getattr(school_class, "name", None)
        )

    level = getattr(result_or_school_class, "level", None)
    if level:
        return effective_level(level, getattr(result_or_school_class, "name", None))

    return "basic_7_9"


# ---------------------------------------------------------------------------
# Class types for the pre-school years
#
# All pre-school classes share the database level "nursery_kg", so the class
# NAME decides which entry form / scoring rule applies:
#   * Kindergarten 1 / 2 (names containing "kindergarten" or starting "KG")
#       -> effective level "kg":         SBA /100 + Exam /100, total = average
#   * Creche, Nursery 1 / 2 (names containing "creche" or "nursery")
#       -> effective level "nursery_kg": Exam /100 only, total = exam
# Every other class keeps its own level (basic_1_6, basic_7_9, ...).
# ---------------------------------------------------------------------------

_KG_NAME_RE = re.compile(r"kindergarten|\bkg", re.IGNORECASE)
_PRESCHOOL_NAME_RE = re.compile(r"nursery|cr[eè]che", re.IGNORECASE)
_PRESCHOOL_LEVELS = {"nursery_kg", "kg", "nursery", "creche"}


def effective_level(level: str | None, class_name: str | None = None) -> str:
    """Level used for scoring/grading: 'kg', 'nursery_kg', or the class's own level."""
    name = (class_name or "").strip()
    if str(level or "").strip().lower() == "kg":
        return "kg"  # class level set explicitly to Kindergarten
    if name:
        if _KG_NAME_RE.search(name):
            return "kg"
        if _PRESCHOOL_NAME_RE.search(name):
            return "nursery_kg"
    raw = str(level or "basic_7_9").strip().lower()
    if raw == "kg":
        return "kg"
    if raw in _PRESCHOOL_LEVELS:
        return "nursery_kg"
    return level or "basic_7_9"


def is_kg_level(level: str | None) -> bool:
    """Kindergarten 1/2: SBA /100 (stored in `test1`) and Exam /100."""
    return str(level or "").strip().lower() == "kg"


def is_preschool_level(level: str | None) -> bool:
    """Creche, Nursery and KG: letter grades, no positions, no aggregate."""
    return str(level or "").strip().lower() in _PRESCHOOL_LEVELS


def is_exam_only(level: str | None) -> bool:
    """Creche / Nursery 1 / Nursery 2: only an Exam mark /100 is entered."""
    if not level:
        return False
    return str(level).strip().lower() in {"nursery_kg", "nursery", "creche"}


def score_max(level: str | None) -> int:
    """Maximum of the displayed SBA and Exam columns: 100 for KG, 50 otherwise."""
    return 100 if is_kg_level(level) else 50


def validate_components(level: str | None, values: dict | None) -> dict:
    """Validate numeric score components for the active class level."""
    values = values or {}
    errors: dict[str, str] = {}

    if is_exam_only(level):
        exam = values.get("exam")
        if exam not in (None, ""):
            try:
                number = float(exam)
            except (TypeError, ValueError):
                errors["exam"] = "Exam mark must be numeric."
            else:
                if number < 0 or number > 100:
                    errors["exam"] = "Exam mark must be between 0 and 100."
        return errors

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
    exam_only = is_exam_only(level)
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
        total = round_half_up(exam, 1) if exam_only else round_half_up(sba + exam_score, 1)

    return {
        "exam_only": exam_only,
        "sba_raw": sba_raw,
        "sba": sba,
        "exam_score": exam_score,
        "total": total,
    }