from django.urls import path

from . import views_places as v

urlpatterns = [
    path("places/<str:kind>/<uuid:place_id>/set-up/", v.PlaceSetUpView.as_view(), name="place-set-up"),
    path("submissions/", v.SubmissionListView.as_view(), name="submissions"),
    path("submissions/waiting/", v.SubmissionWaitingView.as_view(), name="submissions-waiting"),
    path("submissions/places/", v.SubmissionPlacesView.as_view(), name="submissions-places"),
    path("submissions/<uuid:sub_id>/", v.SubmissionView.as_view(), name="submission"),
    path("submissions/<uuid:sub_id>/<slug:action>/", v.SubmissionActionView.as_view(), name="submission-action"),
    path("entities/<uuid:entity_id>/places-to-mark/", v.PlacesToMarkView.as_view(), name="places-to-mark"),
    path("entities/<uuid:entity_id>/transactions/<uuid:tx_id>/marks/", v.TransactionMarksView.as_view(), name="transaction-marks"),
]
