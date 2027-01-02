"""Paths for building (views_building.py)."""

from django.urls import path

from . import views_building as v

P = "<uuid:property_id>/building/"

urlpatterns = [
    path(P, v.BuildingView.as_view(), name="property-building"),
    path(P + "stages/<uuid:stage_id>/", v.StageView.as_view(), name="property-building-stage"),
    path(P + "stages/<uuid:stage_id>/costs/", v.CostsView.as_view(), name="property-building-costs"),
    path(P + "costs/<uuid:cost_id>/<str:action>/", v.CostView.as_view(), name="property-building-cost"),
    path(P + "payments/<uuid:payment_id>/<str:action>/", v.PaymentView.as_view(), name="property-building-payment"),
    path(P + "<uuid:project_id>/", v.ProjectView.as_view(), name="property-building-project"),
    path(P + "<uuid:project_id>/stages/", v.StagesView.as_view(), name="property-building-stages"),
]
