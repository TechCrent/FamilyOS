from django.urls import path

from . import views

urlpatterns = [
    path("undo/", views.UndoView.as_view(), name="undo"),
    path("health/", views.HealthView.as_view(), name="health"),
    path("departments/", views.DepartmentListView.as_view(), name="departments"),
]
