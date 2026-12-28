from django.urls import path

from . import views_area_money as v

urlpatterns = [
    path("area-money/books-to-use/", v.BooksToUseView.as_view(), name="area-money-books"),
    path("area-money/book/<uuid:entity_id>/", v.BookAreaView.as_view(), name="area-money-of-book"),
    path("area-money/<str:kind>/<uuid:area_id>/", v.AreaMoneyView.as_view(), name="area-money"),
    path("area-money/<str:kind>/<uuid:area_id>/book/", v.AreaBookView.as_view(), name="area-money-book"),
    path("area-money/property/<uuid:property_id>/payments/<uuid:payment_id>/record/", v.PropertyPaymentRecordView.as_view(),
         name="area-money-payment"),
    path("area-money/property/<uuid:property_id>/repairs/<uuid:request_id>/record/", v.PropertyRepairRecordView.as_view(),
         name="area-money-repair"),
    path("area-money/property/<uuid:property_id>/tenancies/<uuid:tenancy_id>/deposit-return/", v.PropertyDepositReturnView.as_view(),
         name="area-money-deposit-return"),
    path("area-money/property/<uuid:property_id>/deposit-kept/<uuid:return_id>/undo/", v.PropertyDepositKeptUndoView.as_view(),
         name="area-money-deposit-kept-undo"),
]
