from django.urls import path

from . import home_views, views
from .operations_views import OperationsView

urlpatterns = [
    path("home-asks/", home_views.MyHomeAsksView.as_view(), name="home-asks"),
    path("home-asks/<uuid:ask_id>/", home_views.HomeAskView.as_view(), name="home-ask"),
    path("home-asks/<uuid:ask_id>/<str:action>/", home_views.HomeAskActionView.as_view(), name="home-ask-action"),
    path("<uuid:household_id>/home-asks/", home_views.HouseholdHomeAsksView.as_view(), name="household-home-asks"),
    path("", views.HouseholdListCreateView.as_view(), name="households"),
    path("<uuid:household_id>/", views.HouseholdDetailView.as_view(), name="household"),
    path("<uuid:household_id>/properties/", views.PropertyLinkView.as_view(), name="household-properties"),
    path("<uuid:household_id>/properties/<uuid:link_id>/moved-out/", views.PropertyMovedOutView.as_view(), name="household-property-moved-out"),
    path("<uuid:household_id>/members/", views.MemberView.as_view(), name="household-members"),
    path("<uuid:household_id>/members/<uuid:member_id>/status/", views.MemberStatusView.as_view(), name="household-member-status"),
    path("<uuid:household_id>/roles/", views.RoleView.as_view(), name="household-roles"),
    path("<uuid:household_id>/roles/<uuid:role_id>/revoke/", views.RoleRevokeView.as_view(), name="household-role-revoke"),
    path("<uuid:household_id>/rules/", views.RuleView.as_view(), name="household-rules"),
    path("<uuid:household_id>/rules/<uuid:rule_id>/", views.RuleActionView.as_view(), name="household-rule-action"),
    path("<uuid:household_id>/history/", views.HistoryView.as_view(), name="household-history"),
    path("<uuid:household_id>/operations/", OperationsView.as_view(), name="household-operations"),
    path("<uuid:household_id>/operations/<str:action>/", OperationsView.as_view(), name="household-operation"),
]