"""Paths for operating (views_operating.py)."""

from django.urls import path

from . import views_operating as v

P = "<uuid:property_id>/operators/"

urlpatterns = [
    path("operated/", v.OperatedView.as_view(), name="property-operated"),
    path(P, v.OperatorsView.as_view(), name="property-operators"),
    path(P + "<uuid:operator_id>/rent/", v.RentView.as_view(), name="property-operator-rent"),
    path(P + "<uuid:operator_id>/rent/<uuid:payment_id>/undo/", v.RentUndoView.as_view(), name="property-operator-rent-undo"),
    path(P + "<uuid:operator_id>/<str:action>/", v.OperatorActionView.as_view(), name="property-operator-action"),
]
