from django.urls import path

from .views import (
    CreateRazorpayOrderView,
    VerifyRazorpayPaymentView,
    RecordFailedPaymentView,
    RazorpayWebhookView,
)

urlpatterns = [
    path('create/', CreateRazorpayOrderView.as_view(), name='payment-create'),
    path('verify/', VerifyRazorpayPaymentView.as_view(), name='payment-verify'),
    path('failed/', RecordFailedPaymentView.as_view(), name='payment-failed'),
    path('webhook/', RazorpayWebhookView.as_view(), name='payment-webhook'),
]
