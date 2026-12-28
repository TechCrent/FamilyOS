from django.urls import path

from . import views

urlpatterns = [
    path("start/", views.StartView.as_view()),
    path("recover/", views.RecoverView.as_view()),
    path("waiting/", views.LinkStatusView.as_view()),
    path("first-passkey/options/", views.FirstPasskeyOptionsView.as_view()),
    path("first-passkey/", views.FirstPasskeyView.as_view()),
    path("sign-in/options/", views.SignInOptionsView.as_view()),
    path("sign-in/", views.SignInView.as_view()),
    path("confirm/options/", views.ConfirmOptionsView.as_view()),
    path("confirm/", views.ConfirmView.as_view()),
    path("passkeys/", views.PasskeysView.as_view()),
    path("passkeys/options/", views.AddPasskeyOptionsView.as_view()),
    path("recovery-codes/", views.RecoveryCodesView.as_view()),
    path("push/", views.PushView.as_view()),
    path("console/", views.ConsoleView.as_view()),
    path("console/people/<uuid:account_id>/", views.ConsolePersonView.as_view()),
    path("console/people/<uuid:account_id>/code/", views.ConsoleCodeView.as_view()),
    path("console/waiting/", views.ConsoleWaitingView.as_view()),
    path("console/waiting/<uuid:link_id>/", views.ConsoleDecideView.as_view()),
]
