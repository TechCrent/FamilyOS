from django.urls import path

from . import brand, views

urlpatterns = [
    path("brand/<str:name>.png", brand.BrandImageView.as_view(), name="brand-image"),
    # The console's address adds a "/" to everything it passes on, which left every email without its logo.
    path("brand/<str:name>.png/", brand.BrandImageView.as_view()),
    path("push-status/", views.PushStatusView.as_view(), name="push-status"),
    path("deliveries/", views.DeliveryHistoryView.as_view(), name="notification-deliveries"),
    path("", views.NotificationListView.as_view(), name="notification-list"),
    path(
        "preferences/",
        views.NotificationPreferencesView.as_view(),
        name="notification-preferences",
    ),
    path("read-all/", views.NotificationReadAllView.as_view(), name="notification-read-all"),
    path("contacts/", views.ContactMethodListView.as_view(), name="notification-contacts"),
    path("contacts/<uuid:contact_id>/", views.ContactMethodDetailView.as_view(), name="notification-contact-detail"),
    path(
        "<uuid:notification_id>/",
        views.NotificationDetailView.as_view(),
        name="notification-detail",
    ),
    path(
        "<uuid:notification_id>/acknowledge/",
        views.NotificationAcknowledgeView.as_view(),
        name="notification-acknowledge",
    ),
    path("<uuid:notification_id>/dismiss/", views.NotificationDismissView.as_view(), name="notification-dismiss"),
    path("<uuid:notification_id>/restore/", views.NotificationRestoreView.as_view(), name="notification-restore"),
    path("<uuid:notification_id>/snooze/", views.NotificationSnoozeView.as_view(), name="notification-snooze"),
    path("rings/", views.RingsView.as_view(), name="notification-rings"),
    path("mutes/", views.NotificationMuteListView.as_view(), name="notification-mutes"),
    path("mutes/<uuid:mute_id>/", views.NotificationMuteDetailView.as_view(), name="notification-mute"),
]
