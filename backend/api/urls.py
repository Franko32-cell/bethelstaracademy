from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

# View Imports
from api.views.student_view import StudentViewSet
from api.views.teacher_view import TeacherViewSet
from api.views.class_view import ClassViewSet
from api.views.subject_view import SubjectViewSet
from api.views.attendance_view import AttendanceViewSet
from api.views.school_calendar_view import SchoolCalendarViewSet
from api.views.result_view import ResultViewSet
from api.views.fee_view import FeeViewSet, paystack_webhook
from api.views.character_assessment_view import CharacterAssessmentViewSet
from api.views.announcement_view import AnnouncementViewSet
from api.views.admission_view import AdmissionViewSet
from api.views.dashboard_view import DashboardView
from api.views.auth_view import (
    RegisterView,
    MeView,
    LoginView,
    AdminApprovalViewSet,
    ChangePasswordView,
)
from api.views.report_view import StudentReportView
from api.views.report_pdf_view import StudentReportPDFView, ClassReportPDFView
from api.views.transcript_pdf_view import StudentTranscriptPDFView
from api.views.bill_pdf_view import StudentFeeBillPDFView, ClassFeeBillPDFView
from api.views.receipt_pdf_view import PaymentReceiptPDFView
from api.views.admission_form_pdf_view import AdmissionFormPDFView
from api.views.defaulters_pdf_view import DefaultersPDFView
from api.views.accounts_view import (
    AccountsDashboardView,
    IncomeLedgerView,
    FeeCollectionReportView,
    DefaultersListView,
)
from api.views.active_users_view import ActiveUsersView
from api.views.audit_view import AuditLogListView, AuditLogExportCSVView
from api.views.analytics_view import AnalyticsDashboardView, AttendanceDetailView
from api.views.mock_view import MockResultViewSet, MockReportView
from api.views.mock_report_pdf_view import MockStudentPDFView, MockClassPDFView
from api.views.preschool_view import PreschoolAssessmentView
from api.views.whatsapp_view import (
    SendWhatsAppReportView, SendWhatsAppStudentReportView, BulkSendWhatsAppReportsView,
)
from api.views.fee_whatsapp_view import (
    SendWhatsAppBillView, SendWhatsAppReceiptView, BulkSendWhatsAppBillsView,
)

# --- Router Setup ---
router = DefaultRouter()
router.register("students", StudentViewSet)
router.register("teachers", TeacherViewSet, basename="teacher")
router.register("classes", ClassViewSet)
router.register("subjects", SubjectViewSet)
router.register("attendance", AttendanceViewSet, basename="attendance")
router.register("school-calendar", SchoolCalendarViewSet, basename="school-calendar")
router.register("results", ResultViewSet)
router.register("character-assessment", CharacterAssessmentViewSet, basename="character-assessment")
router.register(r"fees", FeeViewSet, basename="fees")
router.register("announcements", AnnouncementViewSet)
router.register("admissions", AdmissionViewSet)
router.register("admin-approvals", AdminApprovalViewSet, basename="admin-approvals")
router.register(r"mock-results", MockResultViewSet, basename="mock-results")

# --- URL Patterns ---
urlpatterns = [
    # 1. Custom ViewSet Actions (Must be defined BEFORE router.urls)
    path("results/bulk/", ResultViewSet.as_view({"post": "bulk_save"}), name="results-bulk"),

    # 2. PDF & Document Views
    path("admissions/<int:admission_id>/form/", AdmissionFormPDFView.as_view(), name="admission-form-pdf"),
    path("fees/bill/student/<int:student_id>/", StudentFeeBillPDFView.as_view(), name="student-bill-pdf"),
    path("fees/bill/class/", ClassFeeBillPDFView.as_view(), name="class-bill-pdf"),
    path("fees/receipt/<int:transaction_id>/", PaymentReceiptPDFView.as_view(), name="payment-receipt-pdf"),
    path("accounts/defaulters/pdf/", DefaultersPDFView.as_view(), name="defaulters-pdf"),
    path("report/student/<int:student_id>/", StudentReportView.as_view(), name="student-report"),
    path("report/student/<int:student_id>/pdf/", StudentReportPDFView.as_view(), name="student-report-pdf"),
    path("report/class/<int:class_id>/pdf/", ClassReportPDFView.as_view(), name="class-report-pdf"),
    path("report/student/<int:student_id>/transcript/", StudentTranscriptPDFView.as_view(), name="student-transcript-pdf"),
    path("reports/<int:report_id>/send-whatsapp/", SendWhatsAppReportView.as_view(), name="send-whatsapp-report"),
    path("report/student/<int:student_id>/send-whatsapp/", SendWhatsAppStudentReportView.as_view(), name="send-whatsapp-student-report"),
    path("reports/send-whatsapp/bulk/", BulkSendWhatsAppReportsView.as_view(), name="bulk-send-whatsapp-reports"),
    path("fees/<int:fee_id>/send-whatsapp/", SendWhatsAppBillView.as_view(), name="send-whatsapp-bill"),
    path("fees/receipts/<int:transaction_id>/send-whatsapp/", SendWhatsAppReceiptView.as_view(), name="send-whatsapp-receipt"),
    path("fees/send-whatsapp/bulk/", BulkSendWhatsAppBillsView.as_view(), name="bulk-send-whatsapp-bills"),
    path("mock-report/student/<int:student_id>/", MockReportView.as_view(), name="mock-report"),
    path("mock-report/student/<int:student_id>/pdf/", MockStudentPDFView.as_view(), name="mock-report-student-pdf"),
    path("mock-report/class/<int:class_id>/pdf/", MockClassPDFView.as_view(), name="mock-report-class-pdf"),
    path("preschool-assessment/student/<int:student_id>/", PreschoolAssessmentView.as_view(), name="preschool-assessment"),

    # 3. Webhooks
    path("api/webhooks/paystack/", paystack_webhook, name="paystack-webhook"),

    # 4. Authentication
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/me/", MeView.as_view(), name="user-me"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="change-password"),

    # 5. Dashboards & Reports
    path("dashboard/", DashboardView.as_view(), name="main-dashboard"),
    path("analytics/dashboard/", AnalyticsDashboardView.as_view(), name="analytics-dashboard"),
    path("analytics/attendance-detail/", AttendanceDetailView.as_view(), name="analytics-attendance-detail"),
    path("accounts/dashboard/", AccountsDashboardView.as_view(), name="accounts-dashboard"),
    path("accounts/ledger/", IncomeLedgerView.as_view(), name="income-ledger"),
    path("accounts/collection/", FeeCollectionReportView.as_view(), name="fee-collection"),
    path("accounts/defaulters/", DefaultersListView.as_view(), name="fee-defaulters"),
    path("accounts/active-users/", ActiveUsersView.as_view(), name="active-users"),
    path("audit-logs/", AuditLogListView.as_view(), name="audit-logs"),
    path("audit-logs/export/", AuditLogExportCSVView.as_view(), name="audit-logs-export"),

    # 6. General Ledger (Phase 1 of the accounting expansion)
    # Note this lives at /accounting/... to avoid colliding with the existing
    # /accounts/... reporting endpoints above, which read off Fee/PaymentTransaction
    # rather than the new double-entry ledger.
    path("accounting/", include("apps.accounting.urls")),

    # 7. Router-generated URLs
    path("", include(router.urls)),
]
