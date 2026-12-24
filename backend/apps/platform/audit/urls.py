from django.urls import path

from . import views

urlpatterns = [
    path("", views.AuditListView.as_view(), name="audit-list"),
    path("export/", views.AuditExportView.as_view(), name="audit-export"),
    path("<uuid:entry_id>/dispute/", views.DisputeRaiseView.as_view(), name="audit-dispute-raise"),
    path("disputes/", views.DisputeListView.as_view(), name="audit-disputes"),
    path("disputes/<uuid:dispute_id>/answer/", views.DisputeAnswerView.as_view(), name="audit-dispute-answer"),
    path("disputes/<uuid:dispute_id>/vote/", views.DisputeVoteView.as_view(), name="audit-dispute-vote"),
    path("full-log/", views.FullLogStatusView.as_view(), name="audit-full-log"),
    path("full-log/requests/", views.FullLogRequestListView.as_view(), name="audit-full-log-requests"),
    path("full-log/requests/<uuid:request_id>/decide/", views.FullLogDecideView.as_view(), name="audit-full-log-decide"),
    path("full-log/requests/<uuid:request_id>/vote/", views.FullLogVoteView.as_view(), name="audit-full-log-vote"),
]
