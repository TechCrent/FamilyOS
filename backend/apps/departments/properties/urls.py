from django.urls import include, path

from . import views, views_parts

P = "<uuid:property_id>/"

urlpatterns = [
    path("", views.PropertyListCreateView.as_view(), name="property-list"),
    path("contractors/", views.ContractorListCreateView.as_view(), name="property-contractors"),
    path("contractors/<uuid:contractor_id>/<str:action>/", views.ContractorStatusView.as_view(), name="property-contractor-status"),
    path("jobs/", views.JobListView.as_view(), name="property-jobs"),
    path("jobs/<uuid:request_id>/", views.JobDetailView.as_view(), name="property-job"),
    path("jobs/<uuid:request_id>/<str:action>/", views.JobDetailView.as_view(), name="property-job-action"),
    path(P, views.PropertyDetailView.as_view(), name="property-detail"),
    path(P + "interests/", views.PropertyInterestCreateView.as_view(), name="property-interests"),
    path(P + "tenancies/", views.TenancyCreateView.as_view(), name="property-tenancies"),
    path(P + "maintenance/", views.MaintenanceCreateView.as_view(), name="property-maintenance"),
    path(P + "inspections/", views.InspectionCreateView.as_view(), name="property-inspections"),
    path(P + "engagements/", views.EngagementCreateView.as_view(), name="property-engagements"),
    path(P + "valuations/", views.ValuationCreateView.as_view(), name="property-valuations"),
    path(P + "insurance/", views.InsuranceCreateView.as_view(), name="property-insurance"),
    path(P + "utilities/", views.UtilityCreateView.as_view(), name="property-utilities"),
    path(P + "farms/", views.FarmCreateView.as_view(), name="property-farms"),
    path(P + "livestock/", views.LivestockCreateView.as_view(), name="property-livestock"),
    path(P + "parts/", views_parts.PartsView.as_view(), name="property-parts"),
    path(P + "parts/<uuid:part_id>/", views_parts.PartView.as_view(), name="property-part"),
    path(P + "parts/<uuid:part_id>/<str:action>/", views_parts.PartView.as_view(), name="property-part-action"),
    # Before the general <kind>/<id>/<action>/ path below, which would take theirs.
    path("", include("apps.departments.properties.urls_building")),
    path("", include("apps.departments.properties.urls_operating")),
    path("", include("apps.departments.properties.urls_items")),
    path(P + "actions/<str:action>/", views.PropertyActionView.as_view(), name="property-action"),
    path(P + "<str:kind>/<uuid:item_id>/<str:action>/", views.ItemActionView.as_view(), name="property-item-action"),
]
