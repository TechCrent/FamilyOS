from django.urls import path

from . import ai_views, views

urlpatterns = [
    path("conversations/", views.ConversationListCreateView.as_view(), name="conversations"),
    path("conversations/direct/", views.DirectConversationView.as_view(), name="conversation-direct"),
    path("conversations/<uuid:conversation_id>/", views.ConversationDetailView.as_view(), name="conversation-detail"),
    path("conversations/<uuid:conversation_id>/status/", views.ConversationStatusView.as_view(), name="conversation-status"),
    path("conversations/<uuid:conversation_id>/attachments/<uuid:attachment_id>/ask/", views.AskForAttachmentView.as_view(), name="conversation-attachment-ask"),
    path("conversations/<uuid:conversation_id>/members/", views.MemberListView.as_view(), name="conversation-members"),
    path(
        "conversations/<uuid:conversation_id>/members/<str:username>/",
        views.MemberDetailView.as_view(),
        name="conversation-member",
    ),
    path("conversations/<uuid:conversation_id>/messages/", views.MessageListView.as_view(), name="conversation-messages"),
    path("conversations/<uuid:conversation_id>/messages/<uuid:message_id>/", views.MessageActionView.as_view(), name="message-action"),
    path("conversations/<uuid:conversation_id>/messages/<uuid:message_id>/thread/", views.ThreadView.as_view(), name="message-thread"),
    path("conversations/<uuid:conversation_id>/pinned/", views.PinnedView.as_view(), name="conversation-pinned"),
    path("conversations/<uuid:conversation_id>/search/", views.SearchView.as_view(), name="conversation-search"),
    path("conversations/<uuid:conversation_id>/policy/", views.PolicyView.as_view(), name="conversation-policy"),
    path("conversations/<uuid:conversation_id>/scheduled/", views.ScheduledView.as_view(), name="conversation-scheduled"),
    path("bookmarks/", views.BookmarksView.as_view(), name="message-bookmarks"),
    # Everyday chat features.
    path("search/", views.SearchEverywhereView.as_view(), name="message-search-everywhere"),
    path("conversations/<uuid:conversation_id>/pin/", views.ChatPinView.as_view(), name="conversation-pin"),
    path("conversations/<uuid:conversation_id>/archive/", views.ChatArchiveView.as_view(), name="conversation-archive"),
    path("conversations/<uuid:conversation_id>/typing/", views.TypingView.as_view(), name="conversation-typing"),
    path("conversations/<uuid:conversation_id>/live/", views.LiveView.as_view(), name="conversation-live"),
    path("conversations/<uuid:conversation_id>/files/<uuid:document_id>/", views.ChatFileView.as_view(), name="conversation-file"),
    path("reports/", views.ReportListView.as_view(), name="message-reports"),
    path("reports/<uuid:report_id>/", views.ReportDecisionView.as_view(), name="message-report-decide"),
    path("conversations/<uuid:conversation_id>/read/", views.MarkReadView.as_view(), name="conversation-read"),
    path("conversations/<uuid:conversation_id>/mute/", views.MuteView.as_view(), name="conversation-mute"),
    path("conversations/<uuid:conversation_id>/ai/record/", ai_views.RecordEventView.as_view(), name="conversation-ai-record"),
    path("conversations/<uuid:conversation_id>/drafts/<uuid:draft_id>/<slug:action>/", ai_views.DraftView.as_view(), name="conversation-draft"),
    path("conversations/<uuid:conversation_id>/history/", views.MembershipHistoryView.as_view(), name="conversation-history"),
]
