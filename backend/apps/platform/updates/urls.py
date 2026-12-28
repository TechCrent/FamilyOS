from django.urls import path

from . import views

urlpatterns = [
    path("update/", views.UpdateView.as_view(), name="app-update"),
    path("update/file/", views.UpdateFileView.as_view(), name="app-update-file"),
    path("familyai-link/", views.FamilyAiLinkView.as_view(), name="familyai-link"),
    path("get/<str:token>/", views.GetAppsView.as_view(), name="get-apps"),
    path("get/<str:token>/<str:app>/", views.GetAppFileView.as_view(), name="get-app-file"),
    path("builds/link/", views.LinkView.as_view(), name="app-link"),
    path("builds/room/", views.RoomView.as_view(), name="app-build-room"),
    path("builds/", views.BuildsView.as_view(), name="app-builds"),
    path("builds/upload/", views.UploadStartView.as_view(), name="app-build-upload"),
    path("builds/upload/<str:upload_id>/", views.UploadPieceView.as_view(), name="app-build-piece"),
    path("builds/upload/<str:upload_id>/publish/", views.PublishView.as_view(), name="app-build-publish"),
]
