from django.urls import path

from . import views

urlpatterns = [
    path("", views.FileAssetListCreateView.as_view(), name="file-list"),
    path("<uuid:file_id>/", views.FileAssetDetailView.as_view(), name="file-detail"),
    path(
        "<uuid:file_id>/download/",
        views.FileAssetDownloadView.as_view(),
        name="file-download",
    ),
]
