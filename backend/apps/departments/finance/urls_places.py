from django.urls import path

from . import views_places as v

urlpatterns = [
    path("places/<str:kind>/<uuid:place_id>/set-up/", v.PlaceSetUpView.as_view(), name="place-set-up"),
    path("entities/<uuid:entity_id>/places-to-mark/", v.PlacesToMarkView.as_view(), name="places-to-mark"),
    path("entities/<uuid:entity_id>/transactions/<uuid:tx_id>/marks/", v.TransactionMarksView.as_view(), name="transaction-marks"),
]
