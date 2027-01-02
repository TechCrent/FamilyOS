from django.urls import path

from . import views

urlpatterns = [
    path("", views.DealListCreateView.as_view(), name="deal-list"),
    path("waiting/", views.WaitingView.as_view(), name="deal-money-waiting"),
    path("<uuid:deal_id>/", views.DealDetailView.as_view(), name="deal-detail"),
    path("<uuid:deal_id>/partners/", views.PartnersView.as_view(), name="deal-partners"),
    path("<uuid:deal_id>/partners/<uuid:partner_id>/", views.PartnerView.as_view(), name="deal-partner"),
    path("<uuid:deal_id>/agree/", views.NamingView.as_view(), name="deal-agree"),
    path("<uuid:deal_id>/leave/", views.LeaveView.as_view(), name="deal-leave"),
    path("<uuid:deal_id>/moves/", views.MovesView.as_view(), name="deal-moves"),
    path("<uuid:deal_id>/moves/<uuid:move_id>/confirm/", views.MoveConfirmView.as_view(), name="deal-move-confirm"),
    path("<uuid:deal_id>/moves/<uuid:move_id>/decline/", views.MoveDeclineView.as_view(), name="deal-move-decline"),
    path("<uuid:deal_id>/moves/<uuid:move_id>/withdraw/", views.MoveWithdrawView.as_view(), name="deal-move-withdraw"),
    path("<uuid:deal_id>/undo/", views.UndoView.as_view(), name="deal-undo"),
    path("<uuid:deal_id>/propose-close/", views.ProposeCloseView.as_view(), name="deal-propose-close"),
    path("<uuid:deal_id>/confirm/", views.ConfirmView.as_view(), name="deal-confirm"),
    path("<uuid:deal_id>/dispute/", views.DisputeView.as_view(), name="deal-dispute"),
    path("<uuid:deal_id>/cancel/", views.CancelView.as_view(), name="deal-cancel"),
    path("<uuid:deal_id>/copy/", views.CopyView.as_view(), name="deal-copy"),
    path("<uuid:deal_id>/to-business/", views.ToBusinessView.as_view(), name="deal-to-business"),
]
