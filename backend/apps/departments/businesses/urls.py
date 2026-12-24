from django.urls import path

from . import views

urlpatterns = [
    path("", views.BusinessListCreateView.as_view(), name="business-list"),
    path("<uuid:business_id>/", views.BusinessDetailView.as_view(), name="business-detail"),
    path("<uuid:business_id>/interests/", views.BusinessInterestCreateView.as_view(), name="business-interest-create"),
    path("<uuid:business_id>/actions/<str:action>/", views.BusinessActionView.as_view(), name="business-action"),
    path("<uuid:business_id>/parties/", views.PartyListCreateView.as_view(), name="business-parties"),
    path("<uuid:business_id>/parties/<uuid:party_id>/", views.PartyDetailView.as_view(), name="business-party"),
    path("<uuid:business_id>/contracts/", views.ContractListCreateView.as_view(), name="business-contracts"),
    path("<uuid:business_id>/contracts/<uuid:contract_id>/", views.ContractDetailView.as_view(), name="business-contract"),
    path("<uuid:business_id>/projects/", views.ProjectListCreateView.as_view(), name="business-projects"),
    path("<uuid:business_id>/projects/<uuid:project_id>/", views.ProjectDetailView.as_view(), name="business-project"),
    path("<uuid:business_id>/projects/<uuid:project_id>/milestones/", views.MilestoneListCreateView.as_view(), name="business-milestones"),
    path("<uuid:business_id>/projects/<uuid:project_id>/milestones/<uuid:milestone_id>/", views.MilestoneDetailView.as_view(), name="business-milestone"),
]
