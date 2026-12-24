from django.urls import path

from . import views

urlpatterns = [
    path("discover/", views.CommandDiscoverView.as_view(), name="command-discover"),
    path("assist/", views.CommandAssistView.as_view(), name="command-assist"),
    path("history/", views.CommandHistoryView.as_view(), name="command-history"),
    path("<str:code>/preview/", views.CommandPreviewView.as_view(), name="command-preview"),
]
