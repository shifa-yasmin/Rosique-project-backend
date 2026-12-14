
from django.urls import path

from .views import (
    CreateOrderView,
    OrderHistoryView,
    OrderDetailView,
    AdminOrderStatusView,
)

from .payment_views import (
    CreateRazorpayOrderView,
    VerifyRazorpayPaymentView,
    RazorpayWebhookView,
    FailedRazorpayPaymentView,
)

urlpatterns = [

    # Order APIs
    path('create/', CreateOrderView.as_view(), name='order-create'),
    path('', OrderHistoryView.as_view(), name='order-history'),
    path('<int:id>/', OrderDetailView.as_view(), name='order-detail'),

    path(
        'admin/<int:pk>/status/',
        AdminOrderStatusView.as_view(),
        name='admin-order-status'
    ),

    # Razorpay APIs
    path(
        'payment/create/',
        CreateRazorpayOrderView.as_view(),
        name='razorpay-create'
    ),

    path(
        'payment/verify/',
        VerifyRazorpayPaymentView.as_view(),
        name='razorpay-verify'
    ),

    path(
        'payment/failed/',
        FailedRazorpayPaymentView.as_view(),
        name='razorpay-failed'
    ),

    path(
        'payment/webhook/',
        RazorpayWebhookView.as_view(),
        name='razorpay-webhook'
    ),
    path('', OrderHistoryView.as_view(), name='order-history'),
]
