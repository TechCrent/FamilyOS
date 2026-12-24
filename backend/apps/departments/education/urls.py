from django.urls import path

from . import stage2_views, views

urlpatterns = [
    path("institutions/", views.InstitutionListCreateView.as_view(), name="education-institutions"),
    path("institutions/<uuid:institution_id>/", views.InstitutionDetailView.as_view(), name="education-institution"),
    path("institutions/<uuid:institution_id>/programmes/", views.ProgrammeListCreateView.as_view(), name="education-programmes"),
    path("people/", views.PeopleView.as_view(), name="education-people"),
    path("profiles/<str:person_id>/", views.ProfileView.as_view(), name="education-profile"),
    path("profiles/<str:person_id>/shares/", views.ShareView.as_view(), name="education-shares"),
    path("profiles/<str:person_id>/shares/<uuid:share_id>/", views.ShareDeleteView.as_view(), name="education-share"),
    path("profiles/<str:person_id>/enrolments/", views.EnrolmentCreateView.as_view(), name="education-enrolments"),
    path("enrolments/<uuid:enrolment_id>/", views.EnrolmentDetailView.as_view(), name="education-enrolment"),
    path("enrolments/<uuid:enrolment_id>/status/", views.EnrolmentStatusView.as_view(), name="education-enrolment-status"),
    path("enrolments/<uuid:enrolment_id>/archive/", views.EnrolmentArchiveView.as_view(), name="education-enrolment-archive"),
    path("enrolments/<uuid:enrolment_id>/restore/", views.EnrolmentRestoreView.as_view(), name="education-enrolment-restore"),
    path("enrolments/<uuid:enrolment_id>/document/", views.EnrolmentDocumentView.as_view(), name="education-enrolment-document"),
    path("enrolments/<uuid:enrolment_id>/verify/", views.EnrolmentVerifyView.as_view(), name="education-enrolment-verify"),
    path("enrolments/<uuid:enrolment_id>/history/", views.EnrolmentHistoryView.as_view(), name="education-enrolment-history"),
    path("records/<str:person_id>/", stage2_views.RecordsView.as_view(), name="education-records"),
    path("family/", stage2_views.FamilyView.as_view(), name="education-family"),
    path("actions/<str:action>/", stage2_views.ActionView.as_view(), name="education-action"),
]
