from django.urls import path

from . import views

urlpatterns = [
    path("me/", views.MyPermissionsView.as_view(), name="authz-me"),
    path("roles/", views.RoleListView.as_view(), name="roles"),
    path("roles/<uuid:role_id>/", views.RoleDetailView.as_view(), name="role-detail"),
    path("roles/<uuid:role_id>/grant/", views.RoleGrantView.as_view(), name="role-grant"),
    path("roles/<uuid:role_id>/holders/<uuid:assignment_id>/revoke/", views.RoleRevokeView.as_view(), name="role-revoke"),
    path("audience/<str:object_type>/<uuid:object_id>/", views.AudienceView.as_view(), name="authz-audience"),
    path("delegations/", views.DelegationListCreateView.as_view(), name="delegations"),
    path(
        "delegations/<uuid:delegation_id>/approve/",
        views.DelegationApproveView.as_view(),
        name="delegation-approve",
    ),
    path(
        "delegations/<uuid:delegation_id>/reject/",
        views.DelegationRejectView.as_view(),
        name="delegation-reject",
    ),
    path(
        "delegations/<uuid:delegation_id>/revoke/",
        views.DelegationRevokeView.as_view(),
        name="delegation-revoke",
    ),
    path(
        "emergency-access/",
        views.EmergencyAccessListCreateView.as_view(),
        name="emergency-access",
    ),
    path(
        "emergency-access/<uuid:grant_id>/review/",
        views.EmergencyAccessReviewView.as_view(),
        name="emergency-access-review",
    ),
    path(
        "emergency-access/<uuid:grant_id>/revoke/",
        views.EmergencyAccessRevokeView.as_view(),
        name="emergency-access-revoke",
    ),
    path("private-access/", views.PrivateAccessView.as_view(), name="private-access"),
    path(
        "private-access/<uuid:request_id>/",
        views.PrivateAccessDetailView.as_view(),
        name="private-access-detail",
    ),
    path(
        "private-access/<uuid:request_id>/decide/",
        views.PrivateAccessDecideView.as_view(),
        name="private-access-decide",
    ),
    path(
        "private-access/<uuid:request_id>/vote/",
        views.PrivateAccessVoteView.as_view(),
        name="private-access-vote",
    ),
    path(
        "private-access/<uuid:request_id>/objection/",
        views.PrivateAccessObjectionView.as_view(),
        name="private-access-objection",
    ),
    path(
        "private-access/<uuid:request_id>/revoke/",
        views.PrivateAccessRevokeView.as_view(),
        name="private-access-revoke",
    ),
    path(
        "private-access/<uuid:request_id>/open-vote/",
        views.PrivateAccessOpenVoteView.as_view(),
        name="private-access-open-vote",
    ),
    path(
        "private-access/<uuid:request_id>/activity/",
        views.PrivateAccessActivityView.as_view(),
        name="private-access-activity",
    ),
    path("private-access/<uuid:request_id>/records/", views.PrivateAccessRecordsView.as_view(), name="private-access-records"),
]
