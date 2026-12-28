"""Family debt routes. Included from urls.py: `*urls_family_debt.urlpatterns`."""

from django.urls import path

from . import views_family_debt as v

urlpatterns = [
    path("family-debt/", v.FamilyDebtListView.as_view()),
    path("family-debt/<uuid:loan_id>/", v.FamilyDebtView.as_view()),
    path("family-debt/<uuid:loan_id>/repay/", v.FamilyDebtRepayView.as_view()),
    path("family-debt/<uuid:loan_id>/edit/", v.FamilyDebtEditView.as_view()),
]
