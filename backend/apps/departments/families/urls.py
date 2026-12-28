from django.urls import path, re_path

from . import relationship_views, stage2_views, views, views_life_status

urlpatterns = [
    path("mine/", views.MyFamiliesView.as_view(), name="my-families"),
    path("<uuid:family_id>/", views.FamilyGroupDetailView.as_view(), name="family-detail"),
    path("members/", views.FamilyMembersView.as_view(), name="family-members"),
    path("members/add/", views.FamilyMembershipCreateView.as_view(), name="family-members-add"),
    path("members/<uuid:membership_id>/status/", views.FamilyMembershipStatusView.as_view(), name="family-members-status"),
    path("life-status/", views_life_status.LifeStatusListView.as_view(), name="family-life-status"),
    path("life-status/<uuid:report_id>/confirm/", views_life_status.LifeStatusConfirmView.as_view(), name="family-life-status-confirm"),
    path("life-status/<uuid:report_id>/vote/", views_life_status.LifeStatusVoteView.as_view(), name="family-life-status-vote"),
    path("life-status/<uuid:report_id>/withdraw/", views_life_status.LifeStatusWithdrawView.as_view(), name="family-life-status-withdraw"),
    path("genealogy/<uuid:person_id>/", views.GenealogyNavigationView.as_view(), name="family-genealogy"),
    path("branches/", views.FamilyBranchesView.as_view(), name="family-branches"),
    path("relationships/", relationship_views.RelationshipListCreateView.as_view(), name="family-relationships"),
    path("life-events/", relationship_views.LifeEventListCreateView.as_view(), name="family-life-events"),
    # Stage 2
    path("overview/", stage2_views.OverviewView.as_view(), name="family-overview"),
    path("people/<uuid:person_id>/", stage2_views.PersonProfileView.as_view(), name="family-person"),
    path("people/<uuid:person_id>/photo/", views.PersonPhotoView.as_view(), name="family-person-photo"),
    re_path(r"^people/(?P<public_id>[Pp]-[0-9A-Fa-f]+)/$", stage2_views.PersonByPublicIdView.as_view(), name="family-person-public"),
    path("me/birthday/", views.MyBirthdayView.as_view(), name="family-my-birthday"),
    path("me/photo/", views.MyPhotoView.as_view(), name="family-my-photo"),
    path("lineage/<uuid:person_id>/", stage2_views.LineageView.as_view(), name="family-lineage"),
    path("tree/", stage2_views.TreeView.as_view(), name="family-tree"),
    path("path/", stage2_views.PathView.as_view(), name="family-path"),
    path("timeline/", stage2_views.TimelineView.as_view(), name="family-timeline"),
    path("archive/", stage2_views.ArchiveView.as_view(), name="family-archive"),
    path("archive/<uuid:item_id>/", stage2_views.ArchiveView.as_view(), name="family-archive-item"),
    path("accounts/", stage2_views.AccountsView.as_view(), name="family-accounts"),
    path("verification/<str:kind>/<uuid:oid>/", stage2_views.VerificationHistoryView.as_view(), name="family-verification"),
    path("export/gedcom/", stage2_views.GedcomExportView.as_view(), name="family-gedcom-export"),
    path("export/members.csv", stage2_views.MembersCsvView.as_view(), name="family-members-csv"),
    path("import/gedcom/", stage2_views.GedcomImportView.as_view(), name="family-gedcom-import"),
    path("import/gedcom/<uuid:import_id>/", stage2_views.GedcomImportView.as_view(), name="family-gedcom-import-detail"),
    path("actions/<str:action>/", stage2_views.ActionView.as_view(), name="family-action"),
]
