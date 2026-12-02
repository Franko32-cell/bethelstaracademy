"""
report_pdf_view.py
backend/api/views/report_pdf_view.py

Fixes in this pass (see accompanying notes):
  1. STAGE now shows the class the student was actually in for this
     term/year's results, not their current (possibly since-promoted)
     class. Previously this always read student.school_class, which is
     live/current — so an old report for a promoted student would show
     "STAGE: <new class>" and "NEXT CLASS: <same new class>", making it
     look like the student was promoted into the same class they were
     already in.
  2. Overall class POSITION removed from the visible report (subject-level
     POS. column is untouched). position/position_formatted are still
     computed and passed through internally in case anything else needs
     them later — only the printed row is gone.
  3. "PUPILS ON ROLL" (out_of) no longer over-counts a class when a
     student has stray duplicate Result rows left over under a different
     school_class_id (e.g. an uncleaned mid-term class change). A student
     is now only counted toward a class's roll if that class is where the
     MAJORITY of their subject rows for the term actually sit, rather than
     counting them if they merely have any row under that class id.
  4. PDF-building logic extracted out of StudentReportPDFView.get() into a
     plain generate_student_report_pdf(student_id, term, year) function.
     This is now the single source of truth for building the report PDF —
     both the download endpoint and the WhatsApp-send views
     (api/views/whatsapp_view.py) call it directly with plain term/year
     values. Do NOT reintroduce a pattern where some other view
     instantiates StudentReportPDFView() and calls .get() on it with a
     constructed request object: APIRequestFactory() (and similar) builds
     a plain Django WSGIRequest, not a DRF Request — the conversion that
     gives you request.query_params only happens inside APIView.dispatch(),
     which never runs unless the view goes through .as_view(). Calling
     .get() directly skips that entirely, causing
     AttributeError: 'WSGIRequest' object has no attribute 'query_params'
     the first time this was tried from a WhatsApp-send view in production.
"""

from html import escape
import io
import os
import re
import threading
from collections import Counter
from io import BytesIO
from urllib.parse import quote

import requests
from PIL import Image as PilImage, ImageOps

from django.conf import settings
from django.db import ProgrammingError
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.students.models import Student
from apps.results.models import Result, Report
from apps.results.scoring import is_exam_only, result_scores
from apps.attendance.models import Attendance
from apps.attendance.services import attendance_counts

from .grades import (
    has_promotion_fields,
    SCHOOL_NAMES,
    SCHOOL_MOTTOS,
    TERM_LABELS,
    get_thresholds,
    get_grade_and_remark,
    get_overall_grade,
    get_interp_rows,
    fmt_date,
)
from .result_view import assign_subject_positions
from .report_summary import compute_best_six
from apps.results.views import format_position

# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
BLUE = colors.HexColor("#1e3a5f")
BLUE2 = colors.HexColor("#1d4ed8")
LBLUE = colors.HexColor("#dbeafe")
MBLUE = colors.HexColor("#bfdbfe")
GRAY = colors.HexColor("#f8fafc")
MGRAY = colors.HexColor("#f1f5f9")
DGRAY = colors.HexColor("#374151")
LGRAY = colors.HexColor("#9ca3af")
WHITE = colors.white
GOLD = colors.HexColor("#b45309")
GOLD2 = colors.HexColor("#fef3c7")
GREEN = colors.HexColor("#15803d")
LGREEN = colors.HexColor("#dcfce7")
RED = colors.HexColor("#dc2626")
LRED = colors.HexColor("#fee2e2")
BLACK = colors.HexColor("#111827")
DIVIDER = colors.HexColor("#e2e8f0")
ACCENT = colors.HexColor("#0369a1")

LOGO_PATH = os.path.join(settings.BASE_DIR, "static", "images", "logo.jpeg")

# ---------------------------------------------------------------------------
# Logo cache — loaded once at module level, thread-safe
# ---------------------------------------------------------------------------
_logo_cache: bytes | None = None
_logo_lock = threading.Lock()


def _get_logo_bytes() -> bytes | None:
    """Load logo bytes from file system, caching at module level"""
    global _logo_cache
    if _logo_cache is not None:
        return _logo_cache
    with _logo_lock:
        if _logo_cache is not None:
            return _logo_cache
        if not os.path.exists(LOGO_PATH):
            return None
        try:
            with open(LOGO_PATH, "rb") as f:
                _logo_cache = f.read()
        except OSError:
            return None
        return _logo_cache


# ---------------------------------------------------------------------------
# Image loading — EXIF-corrected, memory-safe resize
# ---------------------------------------------------------------------------

def load_image_flowable(path_or_url: str, width: float, height: float) -> Image | None:
    """
    Loads an image from a local path or URL, corrects EXIF orientation,
    resizes to target dimensions, and returns a ReportLab Image flowable.
    Returns None on any failure so callers can fall back gracefully.
    """
    try:
        if path_or_url.startswith(("http://", "https://")):
            resp = requests.get(path_or_url, timeout=10, stream=True)
            resp.raise_for_status()
            raw = BytesIO()
            for chunk in resp.iter_content(chunk_size=8192):
                raw.write(chunk)
            raw.seek(0)
        elif os.path.exists(path_or_url):
            raw = BytesIO(open(path_or_url, "rb").read())
        else:
            return None

        pil = PilImage.open(raw)
        pil = ImageOps.exif_transpose(pil)
        target_w = int(width * 3.78)
        target_h = int(height * 3.78)
        pil.thumbnail((target_w, target_h), PilImage.LANCZOS)
        if pil.mode in ("RGBA", "P", "CMYK", "LA", "L"):
            pil = pil.convert("RGB")
        out = BytesIO()
        pil.save(out, format="JPEG", quality=75, optimize=True)
        pil.close()
        out.seek(0)
        return Image(out, width=width, height=height)
    except Exception:
        return None


def load_logo_flowable(width: float, height: float) -> Image | None:
    """Uses the module-level cache for the school logo."""
    raw = _get_logo_bytes()
    if raw is None:
        return None
    try:
        pil = PilImage.open(BytesIO(raw))
        pil = ImageOps.exif_transpose(pil)
        target_w = int(width * 3.78)
        target_h = int(height * 3.78)
        pil.thumbnail((target_w, target_h), PilImage.LANCZOS)
        if pil.mode in ("RGBA", "P", "CMYK", "LA", "L"):
            pil = pil.convert("RGB")
        out = BytesIO()
        pil.save(out, format="JPEG", quality=75, optimize=True)
        pil.close()
        out.seek(0)
        return Image(out, width=width, height=height)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# ReportLab helpers
# ---------------------------------------------------------------------------

def make_para(styles):
    """Create a paragraph helper function with given styles"""
    def para(text, size=9, bold=False, color=DGRAY, align=TA_LEFT):
        return Paragraph(str(text), ParagraphStyle(
            "p", parent=styles["Normal"], fontSize=size,
            fontName="Helvetica-Bold" if bold else "Helvetica",
            textColor=color, alignment=align, leading=size + 3,
        ))
    return para


def section_label_row(para, text: str, col_width: float) -> Table:
    """Create a flat section heading with a subtle bottom rule."""
    tbl = Table([[para(text, 8, bold=True, color=BLUE)]], colWidths=[col_width])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.8, MBLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tbl


# ---------------------------------------------------------------------------
# Report-fetching helper (mirrors report_view.py logic)
# ---------------------------------------------------------------------------

def _fetch_report(student, term: str, year: int):
    """
    Fetches the Report for (student, term, year).
    Returns (report_instance | None, has_promotion_fields: bool).
    """
    has_promo = has_promotion_fields()

    base_fields = [
        "id", "student", "term", "year", "attendance", "attendance_total",
        "interest", "conduct", "attitude", "teacher_remark", "head_teacher_remark",
        "vacation_date", "resumption_date",
    ]
    report_fields = base_fields + (["promotion_status", "next_class"] if has_promo else [])

    qs = Report.objects.filter(student=student, term=term, year=year).only(*report_fields)
    if has_promo:
        qs = qs.select_related("next_class").only(*report_fields, "next_class__name")

    try:
        report = qs.first()
        return report, has_promo
    except ProgrammingError as exc:
        if "promotion_status" in str(exc) or "next_class" in str(exc):
            fallback_qs = Report.objects.filter(student=student, term=term, year=year).only(*base_fields)
            return fallback_qs.first(), False
        raise


# ---------------------------------------------------------------------------
# Score helper
# ---------------------------------------------------------------------------

def _computed_score(result: Result) -> float:
    """Return the live score from the single source of truth for scoring."""
    return result_scores(result)["total"]


# ---------------------------------------------------------------------------
# PDF generation — plain function, no HTTP request involved
# ---------------------------------------------------------------------------
#
# Single source of truth for building a student's report PDF. Both
# StudentReportPDFView (the download endpoint) and the WhatsApp-send views
# in api/views/whatsapp_view.py call this directly with plain term/year
# values — see the module docstring above for why this must stay a plain
# function rather than going back through a fake-request view call.
#
# Raises Http404 (via get_object_or_404) if the student doesn't exist —
# callers running inside a DRF view get that turned into a normal 404
# response by DRF's default exception handling automatically.
# ---------------------------------------------------------------------------

def _whole(value):
    """Whole-number display (half-up). Empty/zero shows '-', like before."""
    if not value:
        return "-"
    from apps.results.scoring import round_half_up
    return str(int(round_half_up(value, 0)))


def generate_student_report_pdf(student_id, term, year):
    """
    Build a student's terminal report PDF for (student_id, term, year).

    Returns (buffer: BytesIO, pdf_size: int, filename: str). The buffer is
    already seek(0)'d and ready to read/upload/stream.
    """
    # ── Data fetching ─────────────────────────────────────────────
    student = get_object_or_404(
        Student.objects.select_related("school_class"), id=student_id,
    )

    results = (
        Result.objects
        .filter(student=student, term=term, year=year)
        .select_related("subject", "school_class")
    )

    report, has_promo = _fetch_report(student, term, year)

    level = getattr(student.school_class, "level", "basic_7_9") if student.school_class else "basic_7_9"
    thresholds = get_thresholds(level)
    show_position = level != "nursery_kg"
    school_name = SCHOOL_NAMES.get(level, "BETHEL STAR ACADEMY")
    school_motto = SCHOOL_MOTTOS.get(level, "POWER KNOWLEDGE WISDOM")
    interp_rows = get_interp_rows(level)

    # ── Attendance — single aggregate ───────────────────────────────
    # School days only: weekends/holidays are ignored and excused days are
    # left out (neither attended nor absent) — see apps/attendance/services.py.
    att = attendance_counts(Attendance.objects.filter(student=student, term=term, year=year))
    total_days = att["counted_days"]
    present_days = att["attended"]
    att_percent = round(att["percentage"]) if att["percentage"] is not None else 0

    # ── Class shown on the report (STAGE) ───────────────────────────
    # FIX: use the class the student was actually in when these
    # results were recorded, NOT student.school_class, which reflects
    # the student's CURRENT class. After a promotion, an older term's
    # report would otherwise show the student's new class as "STAGE"
    # (and, since NEXT CLASS also reflects the new class, it looked
    # like the student had been "promoted into the same class").
    # Falls back to the current class only when there are no results
    # at all for this term/year (nothing else to go on).
    results_list = list(results)
    own_class_counts = Counter(
        r.school_class_id for r in results_list if r.school_class_id is not None
    )
    term_school_class = None
    if own_class_counts:
        target_class_id = own_class_counts.most_common(1)[0][0]
        term_school_class = next(
            (r.school_class for r in results_list if r.school_class_id == target_class_id),
            None,
        )
    class_name = (
        term_school_class.name if term_school_class
        else (student.school_class.name if student.school_class else "-")
    )

    # ── Subjects ─────────────────────────────────────────────────
    subjects = []
    total_score = 0.0

    class_results = []
    valid_student_ids: set[int] = set()
    if show_position and results_list:
        # Group by the school_class each result was actually recorded
        # under for this term/year — NOT student.school_class, which
        # reflects the student's CURRENT class. After an end-of-term
        # promotion these can differ (e.g. promoted Basic 2 → Basic 3,
        # but their term3 results still belong to Basic 2), and
        # filtering by the current class silently returns zero
        # class_results, dropping subject positions for every
        # promoted student.
        result_class_ids = {
            r.school_class_id for r in results_list if r.school_class_id is not None
        }
        raw_class_results = []
        if result_class_ids:
            raw_class_results = list(
                Result.objects
                .filter(
                    school_class_id__in=result_class_ids,
                    term=term,
                    year=year,
                )
                .select_related("subject")
            )

        if raw_class_results:
            # FIX: a student can have a handful of stray Result rows
            # tagged to a class they don't really belong to anymore
            # (e.g. carried over from before a promotion, or a data
            # entry mistake). Simply filtering by school_class_id, as
            # above, pulls in EVERY such student — even one with only
            # 1-2 rows here — which inflates the roll count and
            # pollutes subject-position rankings with students who
            # don't really belong in this class.
            #
            # To catch this, fetch each candidate student's FULL
            # term/year row set (not pre-filtered by class) and only
            # keep students whose TRUE majority class — across ALL
            # their subjects, not just the ones that happened to match
            # this class_id — really is this class. (A student's own
            # class_id set was already computed above as
            # own_class_counts; do the same for every OTHER candidate
            # here.)
            candidate_student_ids = {r.student_id for r in raw_class_results}
            full_candidate_rows = Result.objects.filter(
                student_id__in=candidate_student_ids, term=term, year=year,
            ).values("student_id", "school_class_id")

            candidate_class_counts: dict[int, Counter] = {}
            for row in full_candidate_rows:
                candidate_class_counts.setdefault(
                    row["student_id"], Counter()
                )[row["school_class_id"]] += 1

            target_class_id = own_class_counts.most_common(1)[0][0] if own_class_counts else None
            valid_student_ids = {
                sid for sid, counts in candidate_class_counts.items()
                if target_class_id is not None
                and counts.most_common(1)[0][0] == target_class_id
            }

            # Only keep this class's rows for students whose OVERALL
            # majority class really is this one.
            class_results = [r for r in raw_class_results if r.student_id in valid_student_ids]

        if class_results:
            assign_subject_positions(class_results)
            positions = {r.id: r.subject_position for r in class_results}
            for r in results_list:
                r.subject_position = positions.get(r.id)

    for r in results_list:
        # FIX: recompute from components instead of trusting r.score,
        # which has been found to be stale/out-of-sync for some rows.
        # See _computed_score() docstring for why.
        score = int(round(_computed_score(r)))
        grade, remark = get_grade_and_remark(score, thresholds)
        metrics = result_scores(r)
        subjects.append({
            "name": r.subject.name,
            "test1": getattr(r, "test1", None),
            "group_work": getattr(r, "group_work", None),
            "test2": getattr(r, "test2", None),
            "exam": getattr(r, "exam", None),
            "sba": metrics.get("sba"),
            "exam_score": metrics.get("exam_score"),
            "score": score,
            "grade": grade,
            "remark": remark,
            "position": format_position(r.subject_position) if show_position and r.subject_position is not None else None,
        })
        total_score += score

    subject_count = len(subjects)
    average = round(total_score / subject_count) if subject_count else 0
    overall_grade = get_overall_grade(average, thresholds)

    # Best-six raw score + aggregate (Basic 1 -> JHS; not nursery/KG)
    best_six = compute_best_six(
        [{"name": s["name"], "score": s["score"], "grade": s["grade"]} for s in subjects],
        enabled=show_position,
    )

    # ── Class roll count + overall position ─────────────────────────
    # Overall class position is computed here for internal use, but is
    # intentionally no longer printed on the report — see build_pdf(),
    # where the POSITION row has been removed from info_rows. Only the
    # subject-level POS. column is still shown.
    position = None
    position_formatted = "N/A"

    # ── "Pupils on roll" (out_of) ───────────────────────────────────
    # FIX: this is enrollment headcount — "how many students are in
    # this class" — which is a completely different question from
    # "how many students have Result rows this term". It should never
    # be derived from Result data at all: Result rows are inherently
    # partial while a term is still being entered (a student with zero
    # rows so far is still on the roll), and can also be mistagged to
    # the wrong class_id by a data-entry error elsewhere (e.g. a
    # subject teacher's save defaulting to the wrong class for some
    # students) without that having anything to do with roll size.
    # Both failure modes were driving the wrong number here before.
    # Use the roster directly — always correct, independent of
    # Result completeness or tagging issues.
    out_of = (
        Student.objects.filter(school_class=student.school_class).count()
        if student.school_class else 0
    )

    if show_position and student.school_class:
        if class_results:
            totals: dict[int, list[int]] = {}
            for r in class_results:
                totals.setdefault(r.student_id, []).append(int(round(_computed_score(r))))

            averages = [
                (sid, round(sum(scores) / len(scores)))
                for sid, scores in totals.items() if scores
            ]
            averages.sort(key=lambda pair: (-pair[1], pair[0]))

            current_rank = 0
            prev_avg = object()
            class_positions = {}
            for i, (sid, avg) in enumerate(averages):
                if avg != prev_avg:
                    current_rank = i + 1
                    prev_avg = avg
                class_positions[sid] = current_rank

            position = class_positions.get(student.id)
            if position is not None:
                position_formatted = format_position(position)

    # ── Promotion fields ──────────────────────────────────────────
    vacation_date = None
    resumption_date = None
    promotion_status = None
    next_class_name = None

    if report:
        vacation_date = report.vacation_date
        resumption_date = report.resumption_date

        if has_promo:
            promotion_status = getattr(report, "promotion_status", None)
            if promotion_status:
                promotion_status = promotion_status.capitalize()

            next_class = getattr(report, "next_class", None)
            if next_class:
                next_class_name = next_class.name

    # ── Build PDF ────────────────────────────────────────────────
    buffer, pdf_size = build_pdf(
        student=student,
        class_name=class_name,
        subjects=subjects,
        average=average,
        overall_grade=overall_grade,
        total_score=total_score,
        out_of=out_of,
        position_formatted=position_formatted,
        present_days=present_days,
        total_days=total_days,
        att_percent=att_percent,
        report=report,
        term=term,
        year=year,
        level=level,
        show_position=show_position,
        school_name=school_name,
        school_motto=school_motto,
        interp_rows=interp_rows,
        vacation_date=vacation_date,
        resumption_date=resumption_date,
        promotion_status=promotion_status,
        next_class_name=next_class_name,
        raw_score_best_six=best_six["raw_score"],
        aggregate=best_six["aggregate"],
        show_aggregate=show_position,
    )

    name_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", student.full_name.strip()).strip("_")
    if not name_slug:
        name_slug = str(student.admission_number)
    filename = f"report_{name_slug}_{term}_{year}.pdf"

    return buffer, pdf_size, filename


# ---------------------------------------------------------------------------
# PDF View — thin HTTP wrapper around generate_student_report_pdf()
# ---------------------------------------------------------------------------

class StudentReportPDFView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, student_id):
        # ── Parameter validation ───────────────────────────────────────
        term = request.query_params.get("term")
        if not term:
            return Response({"error": "term is required"}, status=400)

        raw_year = request.query_params.get("year")
        if raw_year:
            try:
                year = int(raw_year)
            except (TypeError, ValueError):
                return Response({"error": "year must be a valid integer"}, status=400)
        else:
            year = getattr(settings, "CURRENT_YEAR", timezone.now().year)

        buffer, pdf_size, filename = generate_student_report_pdf(student_id, term, year)

        response = StreamingHttpResponse(
            iter([buffer.getvalue()]), content_type="application/pdf"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{quote(filename)}'
        )
        response["Content-Length"] = pdf_size
        return response


# ---------------------------------------------------------------------------
# PDF Building Function
# ---------------------------------------------------------------------------

def build_pdf(
    student, class_name, subjects, average, overall_grade, total_score, out_of,
    present_days, total_days, att_percent, report, term, year, level,
    show_position, position_formatted, school_name, school_motto, interp_rows,
    vacation_date, resumption_date, promotion_status, next_class_name,
    raw_score_best_six=None, aggregate=None, show_aggregate=False,
):
    """Build the complete PDF and return (BytesIO buffer, size)"""
    buffer = BytesIO()
    pdf = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    elements = []
    para = make_para(styles)
    FULL_W = A4[0] - 24 * mm

    # ── Header ──────────────────────────────────────────────────────
    logo_cell = load_logo_flowable(width=32 * mm, height=32 * mm) or para("", 9)

    photo_img = None
    if student.photo:
        photo_url = student.photo.url
        photo_path = (
            os.path.join(settings.MEDIA_ROOT, str(student.photo))
            if not photo_url.startswith("http") else None
        )
        photo_img = load_image_flowable(photo_path or photo_url, width=20 * mm, height=22 * mm)
    photo_cell = photo_img or para("", 9)

    school_center = [
        para(school_name, 15, bold=True, color=BLUE, align=TA_CENTER),
        para(school_motto, 7, bold=False, color=LGRAY, align=TA_CENTER),
        Spacer(1, 2 * mm),
        para("TERMINAL REPORT CARD", 11, bold=True, color=BLUE2, align=TA_CENTER),
        para(TERM_LABELS.get(term, term), 8, bold=False, color=DGRAY, align=TA_CENTER),
    ]

    header_table = Table(
        [[logo_cell, school_center, photo_cell]],
        colWidths=[36 * mm, 114 * mm, 36 * mm],
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "LEFT"),
        ("ALIGN", (2, 0), (2, 0), "RIGHT"),
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (0, 0), 6),
        ("RIGHTPADDING", (2, 0), (2, 0), 6),
    ]))
    elements.append(header_table)

    accent = Table([[""]], colWidths=[FULL_W])
    accent.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BLUE2),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(accent)
    elements.append(Spacer(1, 4 * mm))

    # ── Student info ────────────────────────────────────────────────
    # NOTE: class_name is now passed in from the caller — it reflects the
    # class the student was actually in for THIS term/year's results, not
    # their current (possibly since-promoted) class. Do not recompute it
    # here from student.school_class.
    avg_color = GREEN if average >= 60 else (GOLD if average >= 45 else RED)

    promotion_label = promotion_status if promotion_status else "N/A"
    next_class_label = next_class_name if next_class_name else "N/A"

    # FIX: overall class POSITION row removed from the printed report.
    # Subject-level positions (POS. column in the subject table below)
    # are unaffected. position_formatted is still accepted as a parameter
    # for now in case other callers rely on the signature, but it is no
    # longer rendered anywhere in this function.
    info_rows = [
        [
            para(f"<b>NAME:</b> {student.full_name}", 9),
            para(f"<b>TOTAL MARKS:</b> {int(round(total_score))}", 9, color=BLUE2),
        ],
        [
            para(f"<b>STAGE:</b> {class_name}", 9),
            para(f"<b>AVERAGE:</b> {average} | <b>GRADE:</b> {overall_grade}", 9, color=avg_color),
        ],
        [
            para(f"<b>PUPILS ON ROLL:</b> {out_of or '-'}", 9),
            para(f"<b>TERM:</b> {TERM_LABELS.get(term, term)}", 9),
        ],
        [
            para(f"<b>ADMISSION NO:</b> {student.admission_number}", 9),
            para(
                f"<b>BEST 6 RAW SCORE:</b> {raw_score_best_six if raw_score_best_six is not None else '-'}"
                f" | <b>AGGREGATE:</b> {aggregate if aggregate is not None else '-'}",
                9, color=BLUE2,
            ) if show_aggregate else para("", 9),
        ],
        [
            para(f"<b>PROMOTION STATUS:</b> {promotion_label}", 9, color=GREEN if promotion_status else BLUE2),
            para(f"<b>NEXT CLASS:</b> {next_class_label}", 9, color=BLUE2 if not next_class_name else DGRAY),
        ],
    ]
    info_table = Table(info_rows, colWidths=[93 * mm, 93 * mm])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, DIVIDER),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [WHITE, GRAY]),
    ]))
    elements.append(info_table)
    elements.append(Spacer(1, 4 * mm))

    # ── Subject table ───────────────────────────────────────────────
    elements.append(section_label_row(para, "ACADEMIC PERFORMANCE", FULL_W))
    elements.append(Spacer(1, 1 * mm))

    show_subject_position = show_position or any(sub.get("position") is not None for sub in subjects)

    exam_only = is_exam_only(level)
    if exam_only:
        subj_header = [
            para(" SUBJECT", 8, bold=True, color=WHITE),
            para("EXAM\n/100", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("TOTAL\n/100", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("GRADE", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("REMARK", 7, bold=True, color=WHITE, align=TA_CENTER),
        ]
        if show_subject_position:
            subj_header.insert(2, para("POS.", 7, bold=True, color=WHITE, align=TA_CENTER))
        col_widths = (
            [52 * mm, 18 * mm, 18 * mm, 16 * mm, 22 * mm, 30 * mm]
            if show_subject_position else
            [62 * mm, 22 * mm, 22 * mm, 18 * mm, 36 * mm]
        )
    else:
        subj_header = [
            para(" SUBJECT", 8, bold=True, color=WHITE),
            para("SBA\n/50", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("EXAM\n/50", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("TOTAL\n/100", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("GRADE", 7, bold=True, color=WHITE, align=TA_CENTER),
            para("REMARK", 7, bold=True, color=WHITE, align=TA_CENTER),
        ]
        if show_subject_position:
            subj_header.insert(3, para("POS.", 7, bold=True, color=WHITE, align=TA_CENTER))
        col_widths = (
            [58 * mm, 20 * mm, 20 * mm, 16 * mm, 22 * mm, 16 * mm, 34 * mm]
            if show_subject_position else
            [66 * mm, 22 * mm, 22 * mm, 24 * mm, 18 * mm, 34 * mm]
        )

    subj_rows = [subj_header]
    for sub in subjects:
        score_color = GREEN if sub["score"] >= 60 else (GOLD if sub["score"] >= 45 else RED)
        if exam_only:
            row = [
                para(f" {sub['name']}", 8),
                para(_whole(sub.get("exam")), 8, align=TA_CENTER),
                para(f'<b>{sub["score"]}</b>', 8, color=score_color, align=TA_CENTER),
                para(f'<b>{sub["grade"]}</b>', 8, color=BLUE2, align=TA_CENTER),
                para(sub["remark"], 7, align=TA_CENTER),
            ]
            if show_subject_position:
                row.insert(2, para(sub["position"] or "-", 8, align=TA_CENTER))
        else:
            row = [
                para(f" {sub['name']}", 8),
                para(_whole(sub.get("sba")), 8, align=TA_CENTER),
                para(_whole(sub.get("exam_score")), 8, align=TA_CENTER),
                para(f'<b>{sub["score"]}</b>', 8, color=score_color, align=TA_CENTER),
                para(f'<b>{sub["grade"]}</b>', 8, color=BLUE2, align=TA_CENTER),
                para(sub["remark"], 7, align=TA_CENTER),
            ]
            if show_subject_position:
                row.insert(3, para(sub["position"] or "-", 8, align=TA_CENTER))
        subj_rows.append(row)

    subj_table = Table(subj_rows, colWidths=col_widths, repeatRows=1)
    total_col = (3 if show_subject_position else 2) if exam_only else (4 if show_subject_position else 3)
    subj_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, DIVIDER),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, GRAY]),
        ("BACKGROUND", (total_col, 1), (total_col, -1), LBLUE),
    ]))
    elements.append(subj_table)

    # ── Attendance + Remarks ───────────────────────────────────────
    att_label = section_label_row(para, "ATTENDANCE & CONDUCT", 90 * mm)
    rem_label = section_label_row(para, "REMARKS", 90 * mm)

    att_rows = []
    if total_days > 0:
        att_rows.append([
            para("Days Present:", 8, bold=True, color=BLUE2),
            para(f"{present_days} / {total_days} ({att_percent}%)", 8),
        ])
        absent = total_days - present_days
        att_rows.append([
            para("Days Absent:", 8, bold=True, color=BLUE2),
            para(str(absent), 8, color=RED if absent > 3 else DGRAY),
        ])
    else:
        att_rows.append([
            para("Attendance:", 8, bold=True, color=BLUE2),
            para("No data recorded.", 8, color=LGRAY),
        ])

    if report:
        if report.conduct:
            att_rows.append([
                para("Conduct:", 8, bold=True, color=BLUE2),
                para(report.conduct, 8),
            ])
        if report.interest:
            att_rows.append([
                para("Interest:", 8, bold=True, color=BLUE2),
                para(report.interest, 8),
            ])
        if vacation_date:
            att_rows.append([
                para("Vacation Date:", 8, bold=True, color=GREEN),
                para(fmt_date(vacation_date), 8, color=GREEN),
            ])
        if resumption_date:
            att_rows.append([
                para("Resumption Date:", 8, bold=True, color=GREEN),
                para(fmt_date(resumption_date), 8, color=GREEN),
            ])

    att_inner = Table(att_rows, colWidths=[28 * mm, 58 * mm])
    att_inner.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, DIVIDER),
    ]))

    teacher_remark = report.teacher_remark if report and report.teacher_remark else None
    head_teacher_remark = report.head_teacher_remark if report and report.head_teacher_remark else None
    attitude = report.attitude if report and report.attitude else None
    rem_rows = [
        [para("<b>Attitude:</b>", 8, color=BLUE2)],
        [para(escape(attitude), 9, color=DGRAY) if attitude else para("Not recorded.", 9, color=LGRAY)],
        [para("<b>Class Teacher:</b>", 8, color=BLUE2)],
        [para(f'"{escape(teacher_remark)}"', 9, color=DGRAY) if teacher_remark else para("No remarks recorded.", 9, color=LGRAY)],
        [para("<b>Head Teacher:</b>", 8, color=BLUE2)],
        [para(f'"{escape(head_teacher_remark)}"', 9, color=DGRAY) if head_teacher_remark else para("No remarks recorded.", 9, color=LGRAY)],
    ]
    rem_inner = Table(rem_rows, colWidths=[86 * mm])
    rem_inner.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, DIVIDER),
    ]))

    att_block = Table([[att_label], [att_inner]], colWidths=[90 * mm])
    att_block.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
    ]))
    rem_block = Table([[rem_label], [rem_inner]], colWidths=[90 * mm])
    rem_block.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
    ]))

    bottom_table = Table([[att_block, rem_block]], colWidths=[93 * mm, 93 * mm])
    bottom_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(bottom_table)
    elements.append(Spacer(1, 4 * mm))

    # ── Result interpretation ─────────────────────────────────────
    elements.append(section_label_row(para, "RESULT INTERPRETATION KEY", FULL_W))
    elements.append(Spacer(1, 1 * mm))

    interp_data = [
        [
            para(f" {row[0]}", 7, color=DGRAY),
            para(row[1], 7, color=DGRAY, align=TA_CENTER),
            para(row[2], 7, color=DGRAY, align=TA_RIGHT),
        ]
        for row in interp_rows
    ]
    interp_table = Table(interp_data, colWidths=[62 * mm, 62 * mm, 62 * mm])
    interp_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, DIVIDER),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [WHITE, GRAY]),
    ]))
    elements.append(interp_table)

    # ── Footer ──────────────────────────────────────────────────────
    elements.append(Spacer(1, 4 * mm))
    elements.append(HRFlowable(width="100%", thickness=0.6, color=DIVIDER))
    elements.append(Spacer(1, 2 * mm))
    elements.append(para(
        "This report was generated automatically by the School Management System. "
        "Please contact the school for any queries.",
        7, color=LGRAY, align=TA_CENTER,
    ))

    # ── Build and stream ──────────────────────────────────────────
    pdf.build(elements)
    pdf_size = buffer.tell()
    buffer.seek(0)
    return buffer, pdf_size