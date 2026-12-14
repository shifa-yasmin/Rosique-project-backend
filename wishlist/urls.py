from django.urls import path

from .views import (
    WishlistView,
    AddToWishlistView,
    RemoveFromWishlistView,
    ClearWishlistView,
)

urlpatterns = [
    path("wishlist/", WishlistView.as_view(), name="wishlist"),
    path("wishlist/add/", AddToWishlistView.as_view(), name="wishlist-add"),
    path(
        "wishlist/remove/<int:pk>/",
        RemoveFromWishlistView.as_view(),
        name="wishlist-remove"
    ),
    path(
        "wishlist/clear/",
        ClearWishlistView.as_view(),
        name="wishlist-clear"
    ),
]