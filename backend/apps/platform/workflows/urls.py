from django.urls import path

from . import views

urlpatterns = [
    path("templates/", views.TemplateListView.as_view(), name="workflow-templates"),
    path("runs/", views.RunListView.as_view(), name="workflow-runs"),
    path("runs/<uuid:workflow_id>/", views.RunView.as_view(), name="workflow-run"),
    path("runs/<uuid:workflow_id>/cancel/", views.CancelView.as_view(), name="workflow-cancel"),
    path("runs/<uuid:workflow_id>/steps/<slug:key>/<slug:action>/", views.StepActionView.as_view(), name="workflow-step"),
    path(
        "definitions/",
        views.WorkflowDefinitionListView.as_view(),
        name="workflow-definitions",
    ),
    path(
        "instances/",
        views.WorkflowInstanceListCreateView.as_view(),
        name="workflow-instances",
    ),
]
