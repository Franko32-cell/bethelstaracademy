from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.classes.models import SchoolClass
from apps.students.models import Student
from apps.subjects.models import Subject
from apps.results.models import Result
from apps.attendance.models import Attendance
from apps.results.whatsapp import normalize_gh_phone, send_whatsapp_report
from api.views.grades import (
    SCHOOL_MOTTOS,
    get_grade_and_remark,
    get_interp_rows,
    get_mock_grade_and_remark,
    get_thresholds,
)
from api.views.mock_scoring import mock_interp_bands
from unittest.mock import patch
from io import BytesIO
from pypdf import PdfReader
from reportlab.pdfgen import canvas


class ResultsApiTests(TestCase):

    def test_basic_grade_thresholds_cover_all_score_boundaries(self):
        expected_grades = [
            (100, "1"), (90, "1"), (89, "2"), (80, "2"),
            (79, "3"), (70, "3"), (69, "4"), (60, "4"),
            (59, "5"), (55, "5"), (54, "6"), (50, "6"),
            (49, "7"), (40, "7"), (39, "8"), (35, "8"),
            (34, "9"), (0, "9"),
        ]

        for level in ("basic_1_6", "basic_7_9"):
            thresholds = get_thresholds(level)
            for score, expected_grade in expected_grades:
                with self.subTest(level=level, score=score):
                    self.assertEqual(
                        get_grade_and_remark(score, thresholds)[0],
                        expected_grade,
                    )

        interpretation_rows = get_interp_rows("basic_7_9")
        for score_range in ("90-100", "80-89", "70-79", "60-69", "55-59", "50-54", "40-49", "35-39", "0-34"):
            with self.subTest(score_range=score_range):
                self.assertTrue(any(score_range in cell for row in interpretation_rows for cell in row))

    def test_mock_grades_match_basic_scale_and_interpretation(self):
        expected_grades = [
            (100, "1"), (90, "1"), (89, "2"), (80, "2"),
            (79, "3"), (70, "3"), (69, "4"), (60, "4"),
            (59, "5"), (55, "5"), (54, "6"), (50, "6"),
            (49, "7"), (40, "7"), (39, "8"), (35, "8"),
            (34, "9"), (0, "9"),
        ]
        for score, expected_grade in expected_grades:
            with self.subTest(score=score):
                self.assertEqual(get_mock_grade_and_remark(score)[0], expected_grade)

        self.assertEqual(
            [grade for grade, _range, _remark in mock_interp_bands()],
            [str(grade) for grade in range(1, 10)],
        )

    def test_current_term_attendance_is_included_in_report(self):
        self.assertEqual(settings.CURRENT_TERM, "term1")
        for day in ("2026-10-15", "2026-10-16"):
            Attendance.objects.create(
                student=self.student,
                school_class=self.school_class,
                term=settings.CURRENT_TERM,
                year=settings.CURRENT_YEAR,
                date=day,
                status="present",
            )

        response = self.client.get(
            f"/api/report/student/{self.student.id}/",
            {"term": settings.CURRENT_TERM, "year": settings.CURRENT_YEAR},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["attendance"], 2)
        self.assertEqual(response.data["attendance_total"], 2)
        self.assertEqual(response.data["attendance_percent"], 100)

    def test_school_motto_on_reports(self):
        self.assertEqual(
            set(SCHOOL_MOTTOS.values()),
            {"POWER KNOWLEDGE WISDOM"},
        )

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="tester", password="pass")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.school_class = SchoolClass.objects.create(name="JSS 1", level="basic_7_9")
        self.subject = Subject.objects.create(name="Mathematics", school_class=self.school_class)
        self.student = Student.objects.create(
            user=self.user,
            admission_number="AD001",
            first_name="Jane",
            last_name="Doe",
            school_class=self.school_class,
        )

    def test_normalize_gh_phone(self):
        self.assertEqual(normalize_gh_phone("0241234567"), "233241234567")
        self.assertEqual(normalize_gh_phone("+233241234567"), "233241234567")
        self.assertEqual(normalize_gh_phone("233241234567"), "233241234567")
        self.assertIsNone(normalize_gh_phone("024123"))

    def test_send_whatsapp_report_skips_missing_or_invalid_phone(self):
        self.assertEqual(send_whatsapp_report(self.student, BytesIO(b"pdf"), "Report")["reason"], "no_phone")
        self.student.parent_phone = "not-a-phone"
        self.student.save(update_fields=["parent_phone"])
        self.assertEqual(send_whatsapp_report(self.student, BytesIO(b"pdf"), "Report")["reason"], "invalid_phone")

    @patch("apps.results.whatsapp._upload_pdf", return_value="https://res.cloudinary.com/test/report.pdf")
    @patch("apps.results.whatsapp.requests.post")
    def test_send_whatsapp_report_success_and_termii_error(self, post, _upload):
        self.student.parent_phone = "0241234567"
        self.student.save(update_fields=["parent_phone"])
        response = post.return_value
        response.status_code = 200
        response.text = "{}"
        response.json.return_value = {"message_id": "msg-1"}
        self.assertEqual(send_whatsapp_report(self.student, BytesIO(b"pdf"), "Report")["message_id"], "msg-1")
        response.status_code = 500
        self.assertEqual(send_whatsapp_report(self.student, BytesIO(b"pdf"), "Report")["reason"], "termii_error")

    def test_bulk_save_preserves_school_class_and_year(self):
        result = Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            test1=5,
            group_work=10,
            test2=15,
            exam=40,
        )

        payload = [{
            "student": self.student.id,
            "subject": self.subject.id,
            "term": "term3",
            "test1": 7,
        }]

        response = self.client.post("/api/results/bulk/", payload, format="json")
        self.assertEqual(response.status_code, 200)

        result.refresh_from_db()
        self.assertEqual(result.school_class_id, self.school_class.id)
        self.assertEqual(result.test1, 7.0)
        self.assertEqual(result.group_work, 10.0)
        self.assertEqual(result.test2, 15.0)
        self.assertEqual(result.exam, 40.0)
        self.assertEqual(result.year, settings.CURRENT_YEAR)

    def test_report_endpoint_filters_by_year(self):
        Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR - 1,
            test1=1,
            group_work=1,
            test2=1,
            exam=10,
        )
        Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            test1=7,
            group_work=8,
            test2=9,
            exam=20,
        )
        Attendance.objects.create(
            student=self.student,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            date="2026-05-20",
            status="present",
        )

        response = self.client.get(
            f"/api/report/student/{self.student.id}/",
            {"term": "term3", "year": settings.CURRENT_YEAR},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["year"], settings.CURRENT_YEAR)
        self.assertEqual(response.data["attendance_total"], 1)
        self.assertEqual(response.data["attendance"], 1)
        self.assertEqual(response.data["total_score"], 30.0)

    def test_report_attitude_and_head_teacher_remark_round_trip(self):
        url = f"/api/report/student/{self.student.id}/"
        report_fields = {
            "term": "term3",
            "year": settings.CURRENT_YEAR,
            "attitude": "Respectful <and attentive>",
            "head_teacher_remark": "A successful & productive term.",
        }

        save_response = self.client.patch(url, report_fields, format="json")
        self.assertEqual(save_response.status_code, 200)
        self.assertEqual(save_response.data["attitude"], "Respectful <and attentive>")
        self.assertEqual(save_response.data["head_teacher_remark"], "A successful & productive term.")

        read_response = self.client.get(
            url, {"term": "term3", "year": settings.CURRENT_YEAR},
        )
        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(read_response.data["attitude"], "Respectful <and attentive>")
        self.assertEqual(read_response.data["head_teacher_remark"], "A successful & productive term.")

        pdf_response = self.client.get(
            f"{url}pdf/", {"term": "term3", "year": settings.CURRENT_YEAR},
        )
        self.assertEqual(pdf_response.status_code, 200)
        self.assertEqual(pdf_response["Content-Type"], "application/pdf")

    def test_exam_only_report_pdf_generates(self):
        nursery_class = SchoolClass.objects.create(name="Nursery 1", level="nursery_kg")
        nursery_student = Student.objects.create(
            user=get_user_model().objects.create_user(username="nursery-pupil"),
            admission_number="NUR001",
            first_name="Sam",
            last_name="Learner",
            school_class=nursery_class,
        )
        Result.objects.create(
            student=nursery_student,
            subject=self.subject,
            school_class=nursery_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            exam=72,
        )

        response = self.client.get(
            f"/api/report/student/{nursery_student.id}/pdf/",
            {"term": "term3", "year": settings.CURRENT_YEAR},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")

    @patch("api.views.report_pdf_view.generate_student_report_pdf")
    def test_class_report_pdf_merges_only_class_students_with_results(self, generate_pdf):
        second_student = Student.objects.create(
            user=get_user_model().objects.create_user(username="class-report-second"),
            admission_number="AD002",
            first_name="Alice",
            last_name="Learner",
            school_class=self.school_class,
        )
        no_results_student = Student.objects.create(
            user=get_user_model().objects.create_user(username="class-report-empty"),
            admission_number="AD003",
            first_name="No",
            last_name="Results",
            school_class=self.school_class,
        )
        other_class = SchoolClass.objects.create(name="JSS 2", level="basic_7_9")
        other_subject = Subject.objects.create(name="English", school_class=other_class)
        other_class_student = Student.objects.create(
            user=get_user_model().objects.create_user(username="class-report-other"),
            admission_number="AD004",
            first_name="Other",
            last_name="Class",
            school_class=other_class,
        )
        for student in (self.student, second_student, other_class_student):
            Result.objects.create(
                student=student,
                subject=other_subject if student is other_class_student else self.subject,
                school_class=student.school_class,
                term="term3",
                year=settings.CURRENT_YEAR,
                exam=50,
            )

        def make_single_page_pdf(student_id, _term, _year):
            buffer = BytesIO()
            document = canvas.Canvas(buffer)
            document.drawString(20, 20, str(student_id))
            document.showPage()
            document.save()
            buffer.seek(0)
            return buffer, len(buffer.getvalue()), f"report_{student_id}.pdf"

        generate_pdf.side_effect = make_single_page_pdf
        response = self.client.get(
            f"/api/report/class/{self.school_class.id}/pdf/",
            {"term": "term3", "year": settings.CURRENT_YEAR},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("reports_JSS_1_term3", response["Content-Disposition"])
        pdf = PdfReader(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(len(pdf.pages), 2)
        generated_student_ids = {
            call.args[0] for call in generate_pdf.call_args_list
        }
        self.assertEqual(generated_student_ids, {self.student.id, second_student.id})
        self.assertNotIn(no_results_student.id, generated_student_ids)
        self.assertNotIn(other_class_student.id, generated_student_ids)

    def test_class_report_pdf_requires_results_for_selected_term(self):
        response = self.client.get(
            f"/api/report/class/{self.school_class.id}/pdf/",
            {"term": "term3", "year": settings.CURRENT_YEAR},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"],
            "No results have been entered for this class and term.",
        )

    def test_student_transcript_pdf_includes_all_recorded_terms(self):
        Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term1",
            year=settings.CURRENT_YEAR - 1,
            test1=5,
            group_work=10,
            test2=15,
            exam=40,
        )
        Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            test1=10,
            group_work=10,
            test2=10,
            exam=60,
        )

        response = self.client.get(
            f"/api/report/student/{self.student.id}/transcript/",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("transcript_AD001.pdf", response["Content-Disposition"])
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))

    def test_report_endpoint_returns_position_and_summary(self):
        student2 = Student.objects.create(
            user=get_user_model().objects.create_user(username="tester2", password="pass"),
            admission_number="AD002",
            first_name="John",
            last_name="Smith",
            school_class=self.school_class,
        )
        Result.objects.create(
            student=self.student,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            test1=10,
            group_work=10,
            test2=10,
            exam=10,
        )
        Result.objects.create(
            student=student2,
            subject=self.subject,
            school_class=self.school_class,
            term="term3",
            year=settings.CURRENT_YEAR,
            test1=10,
            group_work=10,
            test2=10,
            exam=10,
        )

        response = self.client.get(
            f"/api/report/student/{self.student.id}/",
            {"term": "term3", "year": settings.CURRENT_YEAR},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["show_position"])
        self.assertIsNone(response.data["position"])
        self.assertEqual(response.data["position_formatted"], "N/A")
        self.assertEqual(response.data["subjects"][0]["subject_position"], "1st")
        self.assertEqual(response.data["out_of"], 2)
        self.assertEqual(response.data["average_score"], 30)
        self.assertEqual(response.data["overall_grade"], "9")
