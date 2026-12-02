from django.urls import path

from apps.billing.api import (
    AvailableCourseGroupsView,
    CompetitionInvoiceCreateView,
    CourseInvoiceCreateView,
    InvoiceDetailView,
    PaymentCreateView,
    click_complete_webhook,
    click_prepare_webhook,
    payme_webhook,
)

app_name = "billing_api"

urlpatterns = [
    path("course-groups/", AvailableCourseGroupsView.as_view(), name="course-groups"),
    path("course-invoices/", CourseInvoiceCreateView.as_view(), name="course-invoices"),
    path(
        "competitions/<int:competition_id>/invoices/",
        CompetitionInvoiceCreateView.as_view(),
        name="competition-invoices",
    ),
    path("invoices/<int:invoice_id>/", InvoiceDetailView.as_view(), name="invoice-detail"),
    path(
        "invoices/<int:invoice_id>/payments/",
        PaymentCreateView.as_view(),
        name="create-payment",
    ),
    path("payme/", payme_webhook, name="payme-webhook"),
    path("click/prepare/", click_prepare_webhook, name="click-prepare"),
    path("click/complete/", click_complete_webhook, name="click-complete"),
]
