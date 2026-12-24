from django.urls import path

from . import views

urlpatterns = [
    path("pins/", views.PinListView.as_view(), name="pins"),
    path("pins/<uuid:pin_id>/", views.PinView.as_view(), name="pin"),
    path("recent/", views.RecentView.as_view(), name="recent"),
]
