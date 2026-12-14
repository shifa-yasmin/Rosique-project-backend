
from django.urls import path

from .views import (
    CartView,
    AddToCartView,
    UpdateCartItemView,
    RemoveCartItemView,
    ClearCartView,
)

urlpatterns = [
    path("cart/", CartView.as_view(), name="cart"),

    path("cart/add/", AddToCartView.as_view(), name="cart-add"),

    path(
        "cart/update/<int:pk>/",
        UpdateCartItemView.as_view(),
        name="cart-update"
    ),

    path(
        "cart/remove/<int:pk>/",
        RemoveCartItemView.as_view(),
        name="cart-remove"
    ),

    path(
        "cart/clear/",
        ClearCartView.as_view(),
        name="cart-clear"
    ),
]
