from django.urls import path

from . import views

urlpatterns = [
    path("", views.SearchView.as_view(), name="search"),
    path("history/", views.SearchHistoryView.as_view(), name="search-history"),
    path("saved/", views.SavedSearchListCreateView.as_view(), name="saved-searches"),
]
