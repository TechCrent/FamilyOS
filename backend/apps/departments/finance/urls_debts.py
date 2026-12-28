"""Debts between people. Names start with "people-debt" so the audit and console-alert rules can recognise them."""

from django.urls import path

from . import views_debts as v

urlpatterns = [
    path("people-debts/", v.DebtListView.as_view(), name="people-debt-list"),
    path("people-debts/people/", v.DebtPeopleView.as_view(), name="people-debt-people"),
    path("people-debts/split/", v.DebtSplitView.as_view(), name="people-debt-split"),
    path("people-debts/<uuid:debt_id>/", v.DebtView.as_view(), name="people-debt"),
]
