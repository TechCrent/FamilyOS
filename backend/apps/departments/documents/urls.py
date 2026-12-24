from django.urls import path

from . import views

urlpatterns = [
    path("", views.DocumentListCreateView.as_view(), name="documents"),
    path("categories/", views.CategoryListView.as_view(), name="document-categories"),
    path("retention-rules/", views.RetentionRuleView.as_view(), name="document-retention-rules"),
    # Documents on records in other areas.
    path("record-types/", views.RecordTypesView.as_view(), name="document-record-types"),
    path("records/<str:record_type>/missing/", views.RecordsMissingView.as_view(), name="document-records-missing"),
    path("records/<str:record_type>/<str:record_id>/", views.RecordDocumentsView.as_view(), name="document-record"),
    path("records/<str:record_type>/<str:record_id>/attach/", views.RecordAttachView.as_view(), name="document-record-attach"),
    path("links/<uuid:link_id>/", views.DocumentLinkView.as_view(), name="document-link"),
    path("<uuid:document_id>/versions/", views.VersionListView.as_view(), name="document-versions"),
    path("<uuid:document_id>/versions/<int:number>/download/", views.VersionDownloadView.as_view(), name="document-version-download"),
    path("<uuid:document_id>/versions/<int:number>/restore/", views.VersionRestoreView.as_view(), name="document-version-restore"),
    path("<uuid:document_id>/integrity/", views.IntegrityView.as_view(), name="document-integrity"),
    path("<uuid:document_id>/preview/", views.PreviewView.as_view(), name="document-preview"),
    path("<uuid:document_id>/supersede/", views.SupersedeView.as_view(), name="document-supersede"),
    path("<uuid:document_id>/events/", views.EventListView.as_view(), name="document-events"),
    path("<uuid:document_id>/retention/", views.RetentionView.as_view(), name="document-retention"),
    path("<uuid:document_id>/ask/", views.AskToSeeView.as_view(), name="document-ask"),
    path("<uuid:document_id>/", views.DocumentDetailView.as_view(), name="document-detail"),
    path(
        "<uuid:document_id>/download/",
        views.DocumentDownloadView.as_view(),
        name="document-download",
    ),
    path(
        "<uuid:document_id>/archive/",
        views.DocumentArchiveView.as_view(),
        name="document-archive",
    ),
    path(
        "<uuid:document_id>/restore/",
        views.DocumentRestoreView.as_view(),
        name="document-restore",
    ),
    path(
        "<uuid:document_id>/shares/",
        views.DocumentShareListCreateView.as_view(),
        name="document-shares",
    ),
    path(
        "<uuid:document_id>/shares/<uuid:share_id>/",
        views.DocumentShareDeleteView.as_view(),
        name="document-share-delete",
    ),
]
