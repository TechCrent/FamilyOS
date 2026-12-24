from django.urls import path

from . import views

urlpatterns = [
    path("sources/", views.SourceListView.as_view(), name="analytics-sources"),
    path("sources/<str:code>/", views.SourceSettingView.as_view(), name="analytics-source"),
    path("datasets/<str:code>/", views.DatasetView.as_view(), name="analytics-dataset"),
    path("runs/", views.RunHistoryView.as_view(), name="analytics-runs"),
    path("templates/", views.TemplateListView.as_view(), name="analytics-templates"),
    path("reports/", views.ReportListView.as_view(), name="analytics-reports"),
    path("reports/<uuid:report_id>/", views.ReportDetailView.as_view(), name="analytics-report"),
    path("reports/<uuid:report_id>/run/", views.ReportRunView.as_view(), name="analytics-report-run"),
    path("reports/<uuid:report_id>/runs/", views.ReportRunListView.as_view(), name="analytics-report-runs"),
    path("runs/<uuid:run_id>/", views.SavedRunView.as_view(), name="analytics-run"),
    path("runs/<uuid:run_id>/export/", views.SavedRunExportView.as_view(), name="analytics-run-export"),
    path("kpis/", views.KpiListView.as_view(), name="analytics-kpis"),
    path("reports/<uuid:report_id>/monthly/", views.ReportMonthlyView.as_view(), name="analytics-report-monthly"),
    path("reports/<uuid:report_id>/share/", views.ReportShareView.as_view(), name="analytics-report-share"),
    path("scenarios/", views.ScenarioListView.as_view(), name="analytics-scenarios"),
    path("scenarios/<uuid:scenario_id>/", views.ScenarioDetailView.as_view(), name="analytics-scenario"),
    path("quality/", views.DataQualityView.as_view(), name="analytics-quality"),
    path("kpis/<uuid:kpi_id>/evaluate/", views.KpiEvaluateView.as_view(), name="analytics-kpi-evaluate"),
]