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

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:  # Older installs
    from PyPDF2 import PdfReader, PdfWriter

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
    HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.students.models import Student
from apps.results.models import Result, Report
from apps.results.scoring import is_exam_only, result_scores, effective_level, is_preschool_level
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

# Report-card palette: deep navy + star gold
NAVY = colors.HexColor("#0f2747")
STAR = colors.HexColor("#e0a526")
STAR_LT = colors.HexColor("#fdf3d6")
PAPER = colors.HexColor("#f5f7fb")
INK = colors.HexColor("#1f2937")
MUTED = colors.HexColor("#64748b")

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
    """Section heading: a short gold bar followed by a serif title."""
    title = Paragraph(escape(text), ParagraphStyle(
        "sec", fontName="Times-Bold", fontSize=10.5, leading=13, textColor=NAVY,
    ))
    tbl = Table([["", title]], colWidths=[1.4 * mm, col_width - 1.4 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), STAR),
        ("LINEBELOW", (1, 0), (1, 0), 0.5, MBLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (1, 0), 6),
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

    # Class type for scoring/grading: the class NAME separates KG1/KG2 (SBA +
    # Exam) from Creche/Nursery (Exam only) — see apps/results/scoring.py.
    level = effective_level(getattr(student.school_class, "level", None), class_name)
    thresholds = get_thresholds(level)
    show_position = not is_preschool_level(level)
    school_name = SCHOOL_NAMES.get(level, "BETHEL STAR ACADEMY")
    school_motto = SCHOOL_MOTTOS.get(level, "POWER KNOWLEDGE WISDOM")
    interp_rows = get_interp_rows(level)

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
                .select_related("subject", "school_class", "student", "student__school_class")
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
        best_six_subjects=best_six["best_six_subjects"],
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

def _fpara(text, font="Helvetica", size=9, color=INK, align=TA_LEFT, leading=None):
    """Paragraph with an explicit font (used for the serif/display type)."""
    return Paragraph(str(text), ParagraphStyle(
        "f", fontName=font, fontSize=size, textColor=color,
        alignment=align, leading=leading or size + 3,
    ))


def _grade_tint(grade):
    """(background, text colour) for a grade chip: green -> amber -> red."""
    g = str(grade).strip().upper()
    n = None
    if g.isdigit():
        n = int(g)
    else:
        n = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "E2": 6, "E3": 7, "E4": 8, "E5": 9}.get(g)
    if n is None:
        return PAPER, INK
    if n <= 2:
        return colors.HexColor("#dcfce7"), colors.HexColor("#166534")
    if n <= 4:
        return colors.HexColor("#dbeafe"), colors.HexColor("#1e40af")
    if n <= 6:
        return colors.HexColor("#fef3c7"), colors.HexColor("#92400e")
    return colors.HexColor("#fee2e2"), colors.HexColor("#991b1b")


def load_round_logo_flowable(size):
    """School logo cut into a circle with a gold ring (renders crisply on navy)."""
    raw = _get_logo_bytes()
    if raw is None:
        return None
    try:
        from PIL import ImageDraw
        px = max(64, int(size / mm * 12))  # ~300 dpi
        pil = ImageOps.exif_transpose(PilImage.open(BytesIO(raw))).convert("RGB")
        inner = int(px * 0.86)
        pil.thumbnail((inner, inner), PilImage.LANCZOS)
        tile = PilImage.new("RGBA", (px, px), (255, 255, 255, 255))
        tile.paste(pil, ((px - pil.width) // 2, (px - pil.height) // 2))
        ImageDraw.Draw(tile).ellipse(
            (0, 0, px - 1, px - 1), outline=(224, 165, 38, 255), width=max(2, int(px * 0.035)),
        )
        mask = PilImage.new("L", (px, px), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, px - 1, px - 1), fill=255)
        tile.putalpha(mask)
        out = BytesIO()
        tile.save(out, format="PNG", optimize=True)
        out.seek(0)
        return Image(out, width=size, height=size)
    except Exception:
        return None


def _page_decor(canvas, doc):
    """Navy edge strip at the top and a quiet footer on every page."""
    canvas.saveState()
    w, h = A4
    canvas.setFillColor(NAVY)
    canvas.rect(0, h - 5 * mm, w, 5 * mm, stroke=0, fill=1)
    canvas.setFillColor(STAR)
    canvas.rect(0, h - 6.2 * mm, w, 1.2 * mm, stroke=0, fill=1)
    canvas.setStrokeColor(DIVIDER)
    canvas.setLineWidth(0.6)
    canvas.line(10 * mm, 12 * mm, w - 10 * mm, 12 * mm)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(LGRAY)
    canvas.drawCentredString(
        w / 2, 8 * mm,
        "Generated by the School Management System. Please contact the school for any queries.",
    )
    canvas.restoreState()


SCHOOL_MOTTO_DISPLAY = "Power, Knowledge and Wisdom"
SCHOOL_ADDRESS = "P.O. Box 105, Darkuman"
SCHOOL_EMAIL = "bethelstaracademy@gmail.com"


def build_pdf(
    student, class_name, subjects, average, overall_grade, total_score, out_of,
    present_days, total_days, att_percent, report, term, year, level,
    show_position, position_formatted, school_name, school_motto, interp_rows,
    vacation_date, resumption_date, promotion_status, next_class_name,
    raw_score_best_six=None, aggregate=None, show_aggregate=False,
    best_six_subjects=None,
):
    """Build the complete PDF and return (BytesIO buffer, size)"""
    buffer = BytesIO()
    M = 10 * mm
    pdf = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=M, rightMargin=M,
        topMargin=10 * mm, bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    elements = []
    para = make_para(styles)
    FULL_W = A4[0] - 2 * M
    best_six_set = set(best_six_subjects or [])
    STAR_GLYPH = '<font name="Helvetica-Bold" color="#d4900a" size="11">*</font>'

    # ── Header: navy banner, round logo, serif school name ────────────
    logo_cell = load_round_logo_flowable(28 * mm) or para("", 9)

    photo_cell = para("", 9)
    if student.photo:
        photo_url = student.photo.url
        photo_path = (
            os.path.join(settings.MEDIA_ROOT, str(student.photo))
            if not photo_url.startswith("http") else None
        )
        photo_img = load_image_flowable(photo_path or photo_url, width=24 * mm, height=28 * mm)
        if photo_img:
            frame = Table([[photo_img]], colWidths=[24 * mm], rowHeights=[28 * mm])
            frame.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 1.6, WHITE),
                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]))
            photo_cell = frame

    term_label = TERM_LABELS.get(term, term)
    school_center = [
        _fpara(escape(school_name), "Times-Bold", 22, WHITE, TA_CENTER, leading=25),
        Spacer(1, 1 * mm),
        _fpara(f"Motto: {escape(SCHOOL_MOTTO_DISPLAY)}", "Helvetica-Oblique", 9, STAR, TA_CENTER),
        Spacer(1, 1 * mm),
        _fpara(f"{escape(SCHOOL_ADDRESS)} &nbsp;|&nbsp; Email: {escape(SCHOOL_EMAIL)}", "Helvetica", 8, WHITE, TA_CENTER),
        Spacer(1, 1.2 * mm),
        _fpara("Terminal Report Card", "Helvetica-Bold", 10.5, STAR, TA_CENTER),
        _fpara(f"{term_label}, {year}", "Helvetica", 8.5, colors.HexColor("#bfdbfe"), TA_CENTER),
    ]
    header_table = Table(
        [[logo_cell, school_center, photo_cell]],
        colWidths=[40 * mm, FULL_W - 80 * mm, 40 * mm],
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("ALIGN", (2, 0), (2, 0), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(header_table)

    gold_rule = Table([[""]], colWidths=[FULL_W], rowHeights=[1.6 * mm])
    gold_rule.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), STAR)]))
    elements.append(gold_rule)
    elements.append(Spacer(1, 4 * mm))

    # ── Student block ────────────────────────────────────────────────
    # class_name is passed in by the caller: the class the student was in for
    # THIS term/year, not their current (possibly promoted) class.
    promotion_label = escape(promotion_status) if promotion_status else "N/A"
    next_class_label = escape(next_class_name) if next_class_name else "N/A"

    student_left = [
        _fpara(escape(student.full_name), "Times-Bold", 17, NAVY, leading=20),
        Spacer(1, 1.5 * mm),
        _fpara(f"Admission no. <b>{escape(str(student.admission_number))}</b>", "Helvetica", 9, INK),
        _fpara(
            f"Class <b>{escape(str(class_name))}</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Pupils on roll <b>{out_of or '-'}</b>",
            "Helvetica", 9, INK, leading=14,
        ),
    ]
    student_right = [
        _fpara(f"Promotion status: <b>{promotion_label}</b>", "Helvetica", 9,
               GREEN if promotion_status else INK, leading=14),
        _fpara(f"Next class: <b>{next_class_label}</b>", "Helvetica", 9, INK, leading=14),
    ]
    student_table = Table([[student_left, student_right]], colWidths=[FULL_W - 68 * mm, 68 * mm])
    student_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PAPER),
        ("LINEBEFORE", (0, 0), (0, 0), 3, STAR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]))
    elements.append(student_table)
    elements.append(Spacer(1, 3 * mm))

    # ── Result summary tiles (aggregate is the hero) ─────────────────
    avg_color = GREEN if average >= 60 else (GOLD if average >= 45 else RED)
    _, grade_fg = _grade_tint(overall_grade)
    tiles = [
        (str(int(round(total_score))), "Total marks", INK, False),
        (str(average), "Average", avg_color, False),
        (str(overall_grade), "Overall grade", grade_fg, False),
    ]
    if show_aggregate:
        tiles += [
            (str(raw_score_best_six) if raw_score_best_six is not None else "-", "Best 6 raw score", INK, False),
            (str(aggregate) if aggregate is not None else "-", "Aggregate", STAR, True),
        ]
    tile_cells = [[
        [
            _fpara(val, "Times-Bold", 20, col, TA_CENTER, leading=23),
            _fpara(label, "Helvetica", 7.5, colors.HexColor("#bfdbfe") if hero else MUTED, TA_CENTER),
        ]
        for val, label, col, hero in tiles
    ]]
    tile_table = Table(tile_cells, colWidths=[FULL_W / len(tiles)] * len(tiles))
    tile_style = [
        ("BACKGROUND", (0, 0), (-1, -1), PAPER),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    for ci in range(len(tiles) - 1):
        tile_style.append(("LINEAFTER", (ci, 0), (ci, 0), 4, WHITE))
    if show_aggregate:
        tile_style.append(("BACKGROUND", (len(tiles) - 1, 0), (len(tiles) - 1, 0), NAVY))
    tile_table.setStyle(TableStyle(tile_style))
    elements.append(tile_table)
    elements.append(Spacer(1, 3 * mm))

    # ── Subject table ───────────────────────────────────────────────
    elements.append(section_label_row(para, "Academic performance", FULL_W))
    elements.append(Spacer(1, 1.5 * mm))

    show_subject_position = show_position or any(sub.get("position") is not None for sub in subjects)
    exam_only = is_exam_only(level)
    # SBA and Exam columns are out of 100 for Nursery/KG, out of 50 for other classes.
    sba_max = 100 if level == "kg" else 50

    def head(text):
        return _fpara(text, "Helvetica-Bold", 7.5, WHITE, TA_CENTER, leading=9)

    if exam_only:
        subj_header = [head("Subject"), head("Exam<br/>/100"), head("Total<br/>/100"), head("Grade"), head("Remark")]
        if show_subject_position:
            subj_header.insert(3, head("Pos."))
        col_widths = (
            [58 * mm, 24 * mm, 24 * mm, 20 * mm, 24 * mm, 40 * mm]
            if show_subject_position else
            [70 * mm, 28 * mm, 28 * mm, 24 * mm, 40 * mm]
        )
        total_col, grade_col = 2, (4 if show_subject_position else 3)
    else:
        subj_header = [head("Subject"), head(f"SBA<br/>/{sba_max}"), head(f"Exam<br/>/{sba_max}"), head("Total<br/>/100"), head("Grade"), head("Remark")]
        if show_subject_position:
            subj_header.insert(4, head("Pos."))
        col_widths = (
            [62 * mm, 20 * mm, 20 * mm, 22 * mm, 18 * mm, 18 * mm, 30 * mm]
            if show_subject_position else
            [72 * mm, 22 * mm, 22 * mm, 24 * mm, 20 * mm, 30 * mm]
        )
        total_col, grade_col = 3, (5 if show_subject_position else 4)
    col_widths = [w * FULL_W / sum(col_widths) for w in col_widths]
    subj_header[0] = _fpara("&nbsp;Subject", "Helvetica-Bold", 7.5, WHITE, TA_LEFT, leading=9)

    def cell(text, size=8.5, bold=False, color=INK, align=TA_CENTER, font=None):
        return _fpara(text, font or ("Helvetica-Bold" if bold else "Helvetica"), size, color, align)

    subj_rows = [subj_header]
    grade_styles = []
    for idx, sub in enumerate(subjects, start=1):
        score_color = GREEN if sub["score"] >= 60 else (GOLD if sub["score"] >= 45 else RED)
        g_bg, g_fg = _grade_tint(sub["grade"])
        grade_styles.append(("BACKGROUND", (grade_col, idx), (grade_col, idx), g_bg))
        name_html = f"&nbsp;{escape(str(sub['name']))}"
        if sub["name"] in best_six_set:
            name_html += f" {STAR_GLYPH}"
        if exam_only:
            row = [
                cell(name_html, 9, False, INK, TA_LEFT),
                cell(_whole(sub.get("exam")), 8.5),
                cell(f'{sub["score"]}', 9, True, score_color),
                cell(f'{sub["grade"]}', 9.5, True, g_fg),
                cell(escape(str(sub["remark"])), 7.5, False, MUTED),
            ]
            if show_subject_position:
                row.insert(3, cell(sub["position"] or "-", 8.5, False, MUTED))
        else:
            row = [
                cell(name_html, 9, False, INK, TA_LEFT),
                cell(_whole(sub.get("sba")), 8.5),
                cell(_whole(sub.get("exam_score")), 8.5),
                cell(f'{sub["score"]}', 9.5, True, score_color),
                cell(f'{sub["grade"]}', 9.5, True, g_fg),
                cell(escape(str(sub["remark"])), 7.5, False, MUTED),
            ]
            if show_subject_position:
                row.insert(4, cell(sub["position"] or "-", 8.5, False, MUTED))
        subj_rows.append(row)

    subj_table = Table(subj_rows, colWidths=col_widths, repeatRows=1)
    subj_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("LINEBELOW", (0, 0), (-1, 0), 1.6, STAR),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, PAPER]),
        ("BACKGROUND", (total_col, 1), (total_col, -1), STAR_LT),
        *grade_styles,
        ("LINEBELOW", (0, 1), (-1, -2), 0.35, DIVIDER),
        ("BOX", (0, 0), (-1, -1), 0.6, MBLUE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(subj_table)
    if best_six_set:
        elements.append(Spacer(1, 1.2 * mm))
        elements.append(_fpara(f"{STAR_GLYPH} Subjects counted in the best six", "Helvetica", 7, MUTED))
    elements.append(Spacer(1, 3 * mm))

    # ── Attendance + Remarks ───────────────────────────────────────
    BLOCK_W = (FULL_W - 4 * mm) / 2
    att_label = section_label_row(para, "Attendance & conduct", BLOCK_W)
    rem_label = section_label_row(para, "Remarks", BLOCK_W)

    def kv(label, value, color=INK, label_color=NAVY):
        return [
            _fpara(label, "Helvetica-Bold", 8, label_color),
            _fpara(value, "Helvetica", 8.5, color),
        ]

    att_rows = []
    if total_days > 0:
        absent = total_days - present_days
        att_rows.append(kv("Days present", f"{present_days} / {total_days} ({att_percent}%)"))
        att_rows.append(kv("Days absent", str(absent), RED if absent > 3 else INK))
    else:
        att_rows.append(kv("Attendance", "No data recorded.", LGRAY))

    if report:
        if report.conduct:
            att_rows.append(kv("Conduct", escape(report.conduct)))
        if report.interest:
            att_rows.append(kv("Interest", escape(report.interest)))
        if vacation_date:
            att_rows.append(kv("Vacation date", fmt_date(vacation_date), GREEN, GREEN))
        if resumption_date:
            att_rows.append(kv("Resumption date", fmt_date(resumption_date), GREEN, GREEN))

    att_inner = Table(att_rows, colWidths=[28 * mm, BLOCK_W - 28 * mm])
    att_inner.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, DIVIDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    att_parts = [[att_label], [att_inner]]
    if total_days > 0:
        pct = max(0.0, min(1.0, present_days / total_days))
        bar_w = BLOCK_W - 16 * mm
        bar_color = GREEN if pct >= 0.8 else (colors.HexColor("#f59e0b") if pct >= 0.6 else RED)
        bar = Table([["", ""]], colWidths=[max(bar_w * pct, 0.1), max(bar_w * (1 - pct), 0.1)], rowHeights=[2.2 * mm])
        bar.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), bar_color),
            ("BACKGROUND", (1, 0), (1, 0), DIVIDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        bar_wrap = Table([[bar]], colWidths=[BLOCK_W])
        bar_wrap.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        att_parts.append([bar_wrap])

    teacher_remark = report.teacher_remark if report and report.teacher_remark else None
    head_teacher_remark = report.head_teacher_remark if report and report.head_teacher_remark else None
    attitude = report.attitude if report and report.attitude else None

    def remark(text, empty):
        if text:
            return _fpara(escape(text), "Times-Italic", 9, INK, leading=11.5)
        return _fpara(empty, "Helvetica", 8.5, LGRAY)

    rem_rows = [
        [_fpara("Attitude", "Helvetica-Bold", 8, NAVY)],
        [remark(attitude, "Not recorded.")],
        [_fpara("Class teacher", "Helvetica-Bold", 8, NAVY)],
        [remark(teacher_remark, "No remarks recorded.")],
        [_fpara("Head teacher", "Helvetica-Bold", 8, NAVY)],
        [remark(head_teacher_remark, "No remarks recorded.")],
    ]
    rem_inner = Table(rem_rows, colWidths=[BLOCK_W])
    rem_inner.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 1), (-1, 1), 0.35, DIVIDER),
        ("LINEBELOW", (0, 3), (-1, 3), 0.35, DIVIDER),
    ]))

    def block(parts):
        t = Table(parts, colWidths=[BLOCK_W])
        t.setStyle(TableStyle([
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("BACKGROUND", (0, 1), (-1, -1), PAPER),
        ]))
        return t

    bottom_table = Table(
        [[block(att_parts), "", block([[rem_label], [rem_inner]])]],
        colWidths=[BLOCK_W, 4 * mm, BLOCK_W],
    )
    bottom_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    elements.append(bottom_table)
    elements.append(Spacer(1, 3 * mm))

    # ── Grading key: tinted by grade ──────────────────────────────
    key_heading = [section_label_row(para, "Grading key", FULL_W), Spacer(1, 1.5 * mm)]

    def key_cell(text):
        text = (text or "").strip()
        return _fpara(escape(text), "Helvetica", 7.5, INK, TA_CENTER)

    interp_data = [[key_cell(c) for c in row] for row in interp_rows]
    key_style = [
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEAFTER", (0, 0), (-2, -1), 3, WHITE),
        ("LINEBELOW", (0, 0), (-1, -2), 3, WHITE),
    ]
    for ri, row in enumerate(interp_rows):
        for ci, text in enumerate(row):
            if ":" in (text or ""):
                g = text.split(":", 1)[1].strip().split()[0]
                key_style.append(("BACKGROUND", (ci, ri), (ci, ri), _grade_tint(g)[0]))
    interp_table = Table(interp_data, colWidths=[FULL_W / 3] * 3)
    interp_table.setStyle(TableStyle(key_style))
    elements.append(KeepTogether(key_heading + [interp_table]))

    # ── Build ────────────────────────────────────────────────────────
    pdf.build(elements, onFirstPage=_page_decor, onLaterPages=_page_decor)
    pdf_size = buffer.tell()
    buffer.seek(0)
    return buffer, pdf_size


# ---------------------------------------------------------------------------
# Whole-class PDF: one report per student, merged into a single file
# ---------------------------------------------------------------------------

class ClassReportPDFView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, class_id):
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

        students = list(
            Student.objects.filter(school_class_id=class_id).select_related("school_class")
        )
        if not students:
            return Response({"error": "No students found in this class."}, status=404)

        with_results = set(
            Result.objects
            .filter(student__in=students, term=term, year=year)
            .values_list("student_id", flat=True)
        )
        students = sorted(
            (student for student in students if student.id in with_results),
            key=lambda student: student.full_name.lower(),
        )
        if not students:
            return Response(
                {"error": "No results have been entered for this class and term."},
                status=404,
            )

        writer = PdfWriter()
        for student in students:
            buffer, _size, _name = generate_student_report_pdf(student.id, term, year)
            writer.append(PdfReader(buffer))

        out = BytesIO()
        writer.write(out)
        data = out.getvalue()

        class_name = (
            students[0].school_class.name
            if students[0].school_class
            else f"class_{class_id}"
        )
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", class_name.strip()).strip("_") or f"class_{class_id}"
        filename = f"reports_{slug}_{term}_{year}.pdf"

        response = StreamingHttpResponse(iter([data]), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{quote(filename)}'
        )
        response["Content-Length"] = len(data)
        return response