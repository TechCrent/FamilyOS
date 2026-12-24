from django.urls import path

from . import views

urlpatterns = [
    path("queue/", views.ApprovalQueueView.as_view(), name="approval-queue"),
    path("inbox/", views.ApprovalInboxView.as_view(), name="approval-inbox"),
    path("delegations/", views.DelegationListView.as_view(), name="approval-delegations"),
    path("delegations/<uuid:delegation_id>/", views.DelegationView.as_view(), name="approval-delegation"),
    path("chain/", views.ChainStatusView.as_view(), name="approval-chain"),
    path("export/", views.ApprovalExportView.as_view(), name="approval-export"),
    path("requests/<uuid:request_id>/watchers/", views.WatcherView.as_view(), name="approval-watchers"),
    path("requests/<uuid:request_id>/change/", views.ReviseView.as_view(), name="approval-change"),
    path("requests/<uuid:request_id>/conditions/<uuid:condition_id>/met/", views.ConditionMetView.as_view(),
         name="approval-condition-met"),
    path("requests/<uuid:request_id>/emergency-review/", views.EmergencyReviewView.as_view(),
         name="approval-emergency-review"),
    path("family/", views.FamilyApprovalsView.as_view(), name="approval-family"),
    path("requests/", views.ApprovalRequestListCreateView.as_view(), name="approval-requests"),
    path(
        "requests/<uuid:request_id>/",
        views.ApprovalRequestDetailView.as_view(),
        name="approval-request-detail",
    ),
    path(
        "requests/<uuid:request_id>/submit/",
        views.ApprovalSubmitView.as_view(),
        name="approval-submit",
    ),
    path(
        "requests/<uuid:request_id>/decide/",
        views.ApprovalDecideView.as_view(),
        name="approval-decide",
    ),
    path(
        "requests/<uuid:request_id>/withdraw/",
        views.ApprovalWithdrawView.as_view(),
        name="approval-withdraw",
    ),
    path(
        "requests/<uuid:request_id>/discussions/",
        views.ApprovalDiscussionListCreateView.as_view(),
        name="approval-discussions",
    ),
]
