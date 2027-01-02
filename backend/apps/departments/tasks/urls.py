from django.urls import path

from . import views

urlpatterns = [
    path("households/", views.TaskHouseholdsView.as_view()),
    path("", views.TaskListCreateView.as_view(), name="tasks"),
    path("categories/", views.CategoryListView.as_view(), name="task-categories"),
    path("projects/", views.ProjectListView.as_view(), name="task-projects"),
    path("projects/<uuid:project_id>/", views.ProjectDetailView.as_view(), name="task-project"),
    path("workload/", views.WorkloadView.as_view(), name="task-workload"),
    path("checklist/<uuid:item_id>/", views.ChecklistItemView.as_view(), name="task-checklist-item"),
    path("dependencies/<uuid:dependency_id>/", views.DependencyDetailView.as_view(), name="task-dependency"),
    path("series/<uuid:series_id>/", views.SeriesView.as_view(), name="task-series"),
    path("<uuid:task_id>/participants/", views.ParticipantView.as_view(), name="task-participants"),
    path("<uuid:task_id>/participants/<uuid:participant_id>/", views.ParticipantDetailView.as_view(), name="task-participant"),
    path("<uuid:task_id>/handover/", views.HandoverView.as_view(), name="task-handover"),
    path("<uuid:task_id>/subtasks/", views.SubtaskView.as_view(), name="task-subtasks"),
    path("<uuid:task_id>/checklist/", views.ChecklistView.as_view(), name="task-checklist"),
    path("<uuid:task_id>/dependencies/", views.DependencyView.as_view(), name="task-dependencies"),
    path("<uuid:task_id>/comments/", views.CommentView.as_view(), name="task-comments"),
    path("<uuid:task_id>/repeat/", views.RepeatView.as_view(), name="task-repeat"),
    path("<uuid:task_id>/snooze/", views.SnoozeView.as_view(), name="task-snooze"),
    path("<uuid:task_id>/project/", views.TaskProjectView.as_view(), name="task-project-link"),
    path("<uuid:task_id>/", views.TaskDetailView.as_view(), name="task-detail"),
    path("<uuid:task_id>/assign/", views.TaskAssignView.as_view(), name="task-assign"),
    path("<uuid:task_id>/actions/", views.TaskActionView.as_view(), name="task-action"),
    path("<uuid:task_id>/history/", views.TaskHistoryView.as_view(), name="task-history"),
]
