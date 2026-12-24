from django.urls import path

from . import views

urlpatterns = [
    path("", views.ContactListCreateView.as_view(), name="contact-list"),
    path("overview/", views.OverviewView.as_view(), name="contact-overview"),
    path("identities/review/", views.IdentityReviewView.as_view(), name="contact-identity-review"),
    path("export/", views.ExportView.as_view(), name="contact-export"),
    path("import/", views.ImportView.as_view(), name="contact-import"),
    path("actions/<str:action>/", views.ActionView.as_view(), name="contact-action"),
    path("<uuid:record_id>/", views.ContactDetailView.as_view(), name="contact-detail"),
]
