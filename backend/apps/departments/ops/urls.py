from django.urls import path

from . import views, views_pause, views_records

urlpatterns = [
    path("paused/", views_pause.PausedView.as_view(), name="ops-paused"),
    path("shutdown/", views_pause.ShutdownView.as_view(), name="ops-shutdown"),
    path("shutdown/lift/", views_pause.LiftView.as_view(), name="ops-shutdown-lift"),
    path("status/", views.OpsStatusView.as_view(), name="ops-status"),
    path("overview/", views.OverviewView.as_view(), name="ops-overview"),
    path("checks/run/", views.RunChecksView.as_view(), name="ops-run-checks"),
    path("health-history/", views.HealthHistoryView.as_view(), name="ops-health-history"),
    path("inventory/", views.InventoryView.as_view(), name="ops-inventory"),
    path("inventory/<uuid:component_id>/", views.InventoryDetailView.as_view(), name="ops-inventory-detail"),
    path("releases/", views_records.ReleaseListView.as_view(), name="ops-releases"),
    path("releases/<uuid:release_id>/", views_records.ReleaseActionView.as_view(), name="ops-release-action"),
    path("migrations/", views_records.MigrationListView.as_view(), name="ops-migrations"),
    path("integrity-check/", views_records.IntegrityCheckView.as_view(), name="ops-integrity-check"),
    path("records-summary/", views_records.RecordsSummaryView.as_view(), name="ops-records-summary"),
    path("jobs/", views_records.JobListView.as_view(), name="ops-jobs"),
    path("backups/", views_records.BackupListView.as_view(), name="ops-backups"),
    path("backups/<uuid:backup_id>/verify/", views_records.BackupVerifyView.as_view(), name="ops-backup-verify"),
    path("backups/<uuid:backup_id>/restore-test/", views_records.BackupRestoreTestView.as_view(), name="ops-backup-restore-test"),
    path("incidents/", views_records.IncidentListView.as_view(), name="ops-incidents"),
    path("incidents/<uuid:incident_id>/", views_records.IncidentActionView.as_view(), name="ops-incident-action"),
    path("changes/", views_records.ChangeListView.as_view(), name="ops-changes"),
    path("changes/<uuid:change_id>/", views_records.ChangeActionView.as_view(), name="ops-change-action"),
    path("privileged-access/", views_records.PrivilegedAccessListView.as_view(), name="ops-privileged-access"),
    path("privileged-access/<uuid:request_id>/", views_records.PrivilegedAccessActionView.as_view(), name="ops-privileged-access-action"),
]
