from django.urls import path

from . import successor_views as successors
from . import views

urlpatterns = [
    path("info/", views.InfoView.as_view(), name="places-info"),
    path("requests/options/", views.OptionsView.as_view(), name="places-request-options"),
    path("requests/", views.RequestsView.as_view(), name="places-requests"),
    path("requests/<uuid:request_id>/withdraw/", views.WithdrawView.as_view(), name="places-request-withdraw"),
    path("requests/<uuid:request_id>/resubmit/", views.ResubmitView.as_view(), name="places-request-resubmit"),
    path("deleted/", views.DeletedView.as_view(), name="places-deleted"),
    path("deleted/<uuid:request_id>/restore/", views.RestoreView.as_view(), name="places-restore"),
    path("successors/", successors.SuccessorsView.as_view(), name="places-successors"),
    path("successors/asked/", successors.SuccessorsAskedView.as_view(), name="places-successors-asked"),
    path("successors/<uuid:row_id>/answer/", successors.SuccessorAnswerView.as_view(), name="places-successor-answer"),
    path("handovers/", successors.HandoversView.as_view(), name="places-handovers"),
    path("handovers/<uuid:handover_id>/<slug:action>/", successors.HandoverActionView.as_view(), name="places-handover-action"),
]
