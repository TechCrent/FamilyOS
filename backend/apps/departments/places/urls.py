from django.urls import path

from . import views

urlpatterns = [
    path("info/", views.InfoView.as_view(), name="places-info"),
    path("requests/options/", views.OptionsView.as_view(), name="places-request-options"),
    path("requests/", views.RequestsView.as_view(), name="places-requests"),
    path("requests/<uuid:request_id>/withdraw/", views.WithdrawView.as_view(), name="places-request-withdraw"),
    path("requests/<uuid:request_id>/resubmit/", views.ResubmitView.as_view(), name="places-request-resubmit"),
    path("deleted/", views.DeletedView.as_view(), name="places-deleted"),
    path("deleted/<uuid:request_id>/restore/", views.RestoreView.as_view(), name="places-restore"),
]
