"""Paths for furniture and equipment (views_items.py)."""

from django.urls import path

from . import views_items as v

P = "<uuid:property_id>/"

urlpatterns = [
    path(P + "items/", v.ItemsView.as_view(), name="property-items"),
    path(P + "items/appliances/", v.AppliancesView.as_view(), name="property-item-appliances"),
    path(P + "items/bring/", v.BringView.as_view(), name="property-item-bring"),
    path(P + "items/<uuid:item_id>/", v.ItemView.as_view(), name="property-item"),
    path(P + "items/<uuid:item_id>/<str:action>/", v.ItemView.as_view(), name="property-item-do"),
    path(P + "room-templates/", v.TemplatesView.as_view(), name="property-room-templates"),
    path(P + "room-templates/<uuid:template_id>/", v.TemplateView.as_view(), name="property-room-template"),
    path(P + "room-templates/<uuid:template_id>/use/", v.TemplateUseView.as_view(), name="property-room-template-use"),
    path(P + "room-checks/", v.ChecksView.as_view(), name="property-room-checks"),
    path(P + "room-checks/start/", v.CheckStartView.as_view(), name="property-room-check-start"),
]
