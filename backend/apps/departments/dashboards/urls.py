from django.urls import path

from . import views

urlpatterns = [
    path("", views.DashboardListCreateView.as_view(), name="dashboard-list"),
    path("widgets/catalog/", views.WidgetCatalogView.as_view(), name="widget-catalog"),
    path("templates/", views.DashboardTemplateListView.as_view(), name="dashboard-templates"),
    path("family-overview/", views.FamilyOverviewView.as_view(), name="family-overview"),
    path("family-overview/export/", views.FamilyOverviewExportView.as_view(), name="family-overview-export"),
    path("home/widgets/", views.HomeWidgetsView.as_view(), name="home-widgets"),
    path("home/widgets/<uuid:placement_id>/", views.HomeWidgetDetailView.as_view(), name="home-widget"),
    path("home/suggestions/", views.HomeSuggestionsView.as_view(), name="home-suggestions"),
    path("home/suggestions/dismiss/", views.HomeSuggestionDismissView.as_view(), name="home-suggestion-dismiss"),
    path("<uuid:dashboard_id>/", views.DashboardDetailView.as_view(), name="dashboard-detail"),
    path("<uuid:dashboard_id>/shares/", views.DashboardShareView.as_view(), name="dashboard-shares"),
    path(
        "<uuid:dashboard_id>/sections/",
        views.DashboardSectionCollectionView.as_view(),
        name="dashboard-sections",
    ),
    path(
        "<uuid:dashboard_id>/widgets/",
        views.DashboardWidgetCollectionView.as_view(),
        name="dashboard-widgets",
    ),
    path(
        "<uuid:dashboard_id>/widgets/<uuid:widget_id>/",
        views.DashboardWidgetDetailView.as_view(),
        name="dashboard-widget-detail",
    ),
    path(
        "<uuid:dashboard_id>/widgets/<uuid:widget_id>/data/",
        views.WidgetDataView.as_view(),
        name="dashboard-widget-data",
    ),
]
