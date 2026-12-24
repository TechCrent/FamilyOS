from django.urls import path

from . import views

urlpatterns = [
    path("relationships/", views.SocialRelationshipListCreateView.as_view(), name="social-relationships"),
    path("relationships/<uuid:relationship_id>/", views.RelationshipDetailView.as_view(), name="social-relationship"),
    path("relationships/<uuid:relationship_id>/interactions/", views.SocialInteractionCreateView.as_view(), name="social-interactions"),
    path("overview/", views.OverviewView.as_view(), name="social-overview"),
    path("timeline/", views.TimelineView.as_view(), name="social-timeline"),
    path("map/", views.MapView.as_view(), name="social-map"),
    path("responsibilities/", views.ResponsibilitiesView.as_view(), name="social-responsibilities"),
    path("sensitive/", views.SensitiveView.as_view(), name="social-sensitive"),
    path("sensitive/<uuid:record_id>/", views.SensitiveView.as_view(), name="social-sensitive-detail"),
    path("sensitive/<uuid:record_id>/export/", views.SensitiveExportView.as_view(), name="social-sensitive-export"),
    path("handover/", views.HandoverView.as_view(), name="social-handover"),
    path("export/", views.ExportView.as_view(), name="social-export"),
    path("actions/<str:action>/", views.ActionView.as_view(), name="social-action"),
]
