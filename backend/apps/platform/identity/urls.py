from django.urls import path

from . import views

urlpatterns = [
    path("me/", views.MeView.as_view(), name="identity-me"),
    path("people/", views.PersonListCreateView.as_view(), name="person-list"),
    path(
        "people/duplicate-candidates/",
        views.DuplicateCandidateView.as_view(),
        name="person-duplicate-candidates",
    ),
    path("people/<uuid:person_id>/", views.PersonDetailView.as_view(), name="person-detail"),
    path(
        "people/<uuid:person_id>/name-variations/",
        views.PersonNameVariationCreateView.as_view(),
        name="person-name-variations",
    ),
]
