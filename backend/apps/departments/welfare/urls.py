from django.urls import path

from . import response_views as rv
from . import stage3_views as s3
from . import views

urlpatterns = [
    path("categories/", views.CategoryListCreateView.as_view(), name="welfare-categories"),
    path("cases/", views.CaseListCreateView.as_view(), name="welfare-cases"),
    path("cases/<uuid:case_id>/", views.CaseDetailView.as_view(), name="welfare-case"),
    path("cases/<uuid:case_id>/status/", views.CaseStatusView.as_view(), name="welfare-case-status"),
    path("cases/<uuid:case_id>/archive/", views.CaseArchiveView.as_view(), name="welfare-case-archive"),
    path("cases/<uuid:case_id>/restore/", views.CaseRestoreView.as_view(), name="welfare-case-restore"),
    path("cases/<uuid:case_id>/owner/", views.CaseOwnerView.as_view(), name="welfare-case-owner"),
    path("cases/<uuid:case_id>/consent/", views.CaseConsentView.as_view(), name="welfare-case-consent"),
    path("cases/<uuid:case_id>/participants/", views.CaseParticipantView.as_view(), name="welfare-case-participants"),
    path(
        "cases/<uuid:case_id>/participants/<uuid:participant_id>/",
        views.CaseParticipantRemoveView.as_view(),
        name="welfare-case-participant",
    ),
    path("cases/<uuid:case_id>/notes/", views.CaseNoteView.as_view(), name="welfare-case-notes"),
    path("cases/<uuid:case_id>/history/", views.CaseHistoryView.as_view(), name="welfare-case-history"),
    path("cases/<uuid:case_id>/assistance/", rv.CaseAssistanceView.as_view(), name="welfare-case-assistance"),
    path("assistance/<uuid:assistance_id>/<str:action>/", rv.AssistanceActionView.as_view(), name="welfare-assistance-action"),
    path("incidents/", rv.IncidentListView.as_view(), name="welfare-incidents"),
    path("incidents/<uuid:incident_id>/", rv.IncidentDetailView.as_view(), name="welfare-incident"),
    path("incidents/<uuid:incident_id>/contacts/<uuid:person_id>/", rv.IncidentContactsView.as_view(), name="welfare-incident-contacts"),
    path("incidents/<uuid:incident_id>/<str:action>/", rv.IncidentActionView.as_view(), name="welfare-incident-action"),
    path("emergency-contacts/", rv.MyContactsView.as_view(), name="welfare-contacts"),
    path("emergency-contacts/<uuid:contact_id>/", rv.MyContactView.as_view(), name="welfare-contact"),
    path("my-permissions/", s3.MyPermissionsView.as_view(), name="welfare-my-permissions"),
    path("assessment-templates/", s3.TemplateListCreateView.as_view(), name="welfare-templates"),
    path("assessment-templates/<uuid:template_id>/", s3.TemplateDetailView.as_view(), name="welfare-template"),
    path("cases/<uuid:case_id>/assessments/", s3.AssessmentListCreateView.as_view(), name="welfare-assessments"),
    path("cases/<uuid:case_id>/assessments/<uuid:assessment_id>/", s3.AssessmentDetailView.as_view(), name="welfare-assessment"),
    path("cases/<uuid:case_id>/assessments/<uuid:assessment_id>/submit/", s3.AssessmentSubmitView.as_view(), name="welfare-assessment-submit"),
    path("cases/<uuid:case_id>/assessments/<uuid:assessment_id>/corrections/", s3.AssessmentCorrectionView.as_view(), name="welfare-assessment-correction"),
    path("eligibility-rules/", s3.RuleListCreateView.as_view(), name="welfare-rules"),
    path("cases/<uuid:case_id>/eligibility/", s3.EligibilityListCreateView.as_view(), name="welfare-eligibility"),
    path("cases/<uuid:case_id>/care/", s3.CareListCreateView.as_view(), name="welfare-care"),
    path("cases/<uuid:case_id>/care/<uuid:arrangement_id>/end/", s3.CareEndView.as_view(), name="welfare-care-end"),
    path("care-arrangements/", s3.MyCareView.as_view(), name="welfare-my-care"),
    path("safeguarding/", s3.SafeguardingListCreateView.as_view(), name="welfare-safeguarding"),
    path("safeguarding/<uuid:concern_id>/", s3.SafeguardingDetailView.as_view(), name="welfare-safeguarding-detail"),
    path("safeguarding/<uuid:concern_id>/close/", s3.SafeguardingCloseView.as_view(), name="welfare-safeguarding-close"),
    path("cases/<uuid:case_id>/bereavement/", s3.BereavementListCreateView.as_view(), name="welfare-bereavement"),
    path("volunteers/", s3.VolunteerListCreateView.as_view(), name="welfare-volunteers"),
    path("volunteers/<uuid:volunteer_id>/", s3.VolunteerDetailView.as_view(), name="welfare-volunteer"),
    path("volunteer-assignments/", s3.AssignmentListView.as_view(), name="welfare-assignments"),
    path("cases/<uuid:case_id>/volunteers/", s3.CaseVolunteerView.as_view(), name="welfare-case-volunteers"),
]


# Rule 3: the console reads support cases in
# outline, or in full under a read-only grant, but never changes them. Whatever access
# level a grant gives, the case, assistance and safeguarding views refuse every
# non-read request from the console account. The check runs in DRF's initial(), after
# authentication, so it sees who is calling.
def _console_read_only(callback):
    from apps.platform.common.exceptions import PermissionDeniedError

    view_class = callback.view_class

    def initial(self, request, *args, **kwargs):
        view_class.initial(self, request, *args, **kwargs)
        if request.method not in ("GET", "HEAD", "OPTIONS") and getattr(request.user, "is_console_holder", False):
            raise PermissionDeniedError("The console reads support cases but can't change them.")

    guarded = type(view_class.__name__, (view_class,), {"initial": initial})
    return guarded.as_view(**(callback.view_initkwargs or {}))


# What the console may change here. Anything else, and any page added later, it can only read.
_CONSOLE_CHANGES = ("categories/", "incidents/", "emergency-contacts/", "assessment-templates/", "eligibility-rules/", "volunteers/", "volunteer-assignments/")
for _pattern in urlpatterns:
    if not str(_pattern.pattern).startswith(_CONSOLE_CHANGES) and str(_pattern.pattern) != "cases/":
        _pattern.callback = _console_read_only(_pattern.callback)
