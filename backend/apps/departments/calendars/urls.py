from django.urls import path

from . import views

urlpatterns = [
    path("calendars/", views.CalendarListCreateView.as_view(), name="calendars"),
    path("calendars/<uuid:calendar_id>/", views.CalendarDetailView.as_view(), name="calendar-detail"),
    path("calendars/<uuid:calendar_id>/archive/", views.CalendarArchiveView.as_view(), name="calendar-archive"),
    path("calendars/<uuid:calendar_id>/restore/", views.CalendarRestoreView.as_view(), name="calendar-restore"),
    path("calendars/<uuid:calendar_id>/access/", views.CalendarAccessView.as_view(), name="calendar-access"),
    path(
        "calendars/<uuid:calendar_id>/access/<uuid:grant_id>/",
        views.CalendarAccessDeleteView.as_view(),
        name="calendar-access-delete",
    ),
    path("events/", views.EventListCreateView.as_view(), name="events"),
    path("events/<uuid:event_id>/repeat/", views.EventRepeatView.as_view(), name="event-repeat"),
    path("events/<uuid:event_id>/occurrences/", views.EventOccurrenceView.as_view(), name="event-occurrences"),
    path("events/<uuid:event_id>/invitations/", views.EventInvitationView.as_view(), name="event-invitations"),
    path("events/<uuid:event_id>/rsvp/", views.RsvpView.as_view(), name="event-rsvp"),
    path("events/<uuid:event_id>/reminders/", views.EventRemindersView.as_view(), name="event-reminders"),
    path("events/<uuid:event_id>/capacity/", views.EventCapacityView.as_view(), name="event-capacity"),
    path("invitations/<uuid:invitation_id>/", views.InvitationDetailView.as_view(), name="invitation-detail"),
    path("conflicts/", views.ConflictView.as_view(), name="calendar-conflicts"),
    path("availability/", views.AvailabilityView.as_view(), name="calendar-availability"),
    path("suggest/", views.SuggestView.as_view(), name="calendar-suggest"),
    path("tasks-due/", views.TasksDueView.as_view(), name="calendar-tasks-due"),
    path("export.ics", views.ExportView.as_view(), name="calendar-export"),
    path("rsvp/", views.GuestRsvpView.as_view(), name="calendar-guest-rsvp"),
    path("invitations/mine/", views.MyInvitationsView.as_view(), name="calendar-my-invitations"),
    path("events/<uuid:event_id>/", views.EventDetailView.as_view(), name="event-detail"),
    path("events/<uuid:event_id>/status/", views.EventStatusView.as_view(), name="event-status"),
    path("events/<uuid:event_id>/archive/", views.EventArchiveView.as_view(), name="event-archive"),
    path("events/<uuid:event_id>/restore/", views.EventRestoreView.as_view(), name="event-restore"),
    path("events/<uuid:event_id>/history/", views.EventHistoryView.as_view(), name="event-history"),
    path("events/<uuid:event_id>/organisers/", views.EventOrganiserView.as_view(), name="event-organisers"),
    path(
        "events/<uuid:event_id>/organisers/<uuid:organiser_id>/",
        views.EventOrganiserDeleteView.as_view(),
        name="event-organiser-delete",
    ),
]
