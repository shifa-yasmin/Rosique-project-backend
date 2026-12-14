from django.shortcuts import render

# Create your views here.
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from products.models import Product
from .models import WishlistItem
from .serializers import WishlistItemSerializer


class WishlistView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wishlist = WishlistItem.objects.filter(
            user=request.user
        ).select_related("product")

        serializer = WishlistItemSerializer(
            wishlist,
            many=True,
            context={"request": request}
        )

        return Response(serializer.data)


class AddToWishlistView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        product_id = request.data.get("product_id")

        if product_id is None or product_id == "":
            return Response(
                {"error": "product_id is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            product_id = int(product_id)
            if product_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response(
                {"error": "product_id must be a valid positive integer."},
                status=status.HTTP_400_BAD_REQUEST
            )

        product = get_object_or_404(Product, id=product_id)

        wishlist_item, created = WishlistItem.objects.get_or_create(
            user=request.user,
            product=product
        )

        serializer = WishlistItemSerializer(
            wishlist_item,
            context={"request": request}
        )

        return Response(
            {
                "message": (
                    "Product added to wishlist"
                    if created
                    else "Product already in wishlist"
                ),
                "item": serializer.data
            },
            status=status.HTTP_201_CREATED if created
            else status.HTTP_200_OK
        )


class RemoveFromWishlistView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        wishlist_item = get_object_or_404(
            WishlistItem,
            id=pk,
            user=request.user
        )

        wishlist_item.delete()

        return Response(
            {"message": "Product removed from wishlist"},
            status=status.HTTP_200_OK
        )


class ClearWishlistView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        WishlistItem.objects.filter(user=request.user).delete()

        return Response(
            {"message": "Wishlist cleared"},
            status=status.HTTP_200_OK
        )