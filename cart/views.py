from django.shortcuts import render

# Create your views here.

from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from products.models import Product
from .models import Cart, CartItem
from .serializers import (
    CartSerializer,
    AddToCartSerializer,
    UpdateCartItemSerializer,
)


class CartView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cart, created = Cart.objects.get_or_create(
            user=request.user
        )

        serializer = CartSerializer(
            cart,
            context={"request": request}
        )

        return Response(serializer.data, status=status.HTTP_200_OK)


class AddToCartView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = AddToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product_id = serializer.validated_data["product_id"]
        quantity = serializer.validated_data["quantity"]

        with transaction.atomic():

            product = get_object_or_404(
                Product.objects.select_for_update(),
                id=product_id
            )

            if not product.is_available:
                return Response(
                    {"error": "This product is not available."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if product.stock < 1:
                return Response(
                    {"error": "This product is out of stock."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            cart, created = Cart.objects.get_or_create(
                user=request.user
            )

            cart_item = CartItem.objects.select_for_update().filter(
                cart=cart,
                product=product
            ).first()

            current_quantity = (
                cart_item.quantity if cart_item else 0
            )

            new_quantity = current_quantity + quantity

            if new_quantity > product.stock:
                return Response(
                    {
                        "error": "Insufficient stock.",
                        "available_stock": product.stock,
                        "requested_quantity": new_quantity,
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if cart_item:
                cart_item.quantity = new_quantity
                cart_item.save(update_fields=["quantity", "updated_at"])
            else:
                CartItem.objects.create(
                    cart=cart,
                    product=product,
                    quantity=quantity
                )

        cart.refresh_from_db()

        return Response(
            {
                "message": "Product added to cart successfully.",
                "cart": CartSerializer(
                    cart,
                    context={"request": request}
                ).data
            },
            status=status.HTTP_200_OK
        )


class UpdateCartItemView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        serializer = UpdateCartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        quantity = serializer.validated_data["quantity"]

        with transaction.atomic():

            cart_item = get_object_or_404(
                CartItem.objects.select_for_update(),
                pk=pk,
                cart__user=request.user
            )

            product = get_object_or_404(
                Product.objects.select_for_update(),
                pk=cart_item.product_id
            )

            if not product.is_available:
                return Response(
                    {"error": "This product is not available."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if quantity > product.stock:
                return Response(
                    {
                        "error": "Insufficient stock.",
                        "available_stock": product.stock,
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            cart_item.quantity = quantity
            cart_item.save(
                update_fields=["quantity", "updated_at"]
            )

            cart = cart_item.cart

        cart.refresh_from_db()

        return Response(
            {
                "message": "Cart quantity updated successfully.",
                "cart": CartSerializer(
                    cart,
                    context={"request": request}
                ).data
            },
            status=status.HTTP_200_OK
        )


class RemoveCartItemView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        cart_item = get_object_or_404(
            CartItem,
            pk=pk,
            cart__user=request.user
        )

        cart = cart_item.cart
        cart_item.delete()

        return Response(
            {
                "message": "Cart item removed successfully.",
                "cart": CartSerializer(
                    cart,
                    context={"request": request}
                ).data
            },
            status=status.HTTP_200_OK
        )


class ClearCartView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request):
        cart, created = Cart.objects.get_or_create(
            user=request.user
        )

        cart.items.all().delete()

        return Response(
            {
                "message": "Cart cleared successfully.",
                "cart": CartSerializer(
                    cart,
                    context={"request": request}
                ).data
            },
            status=status.HTTP_200_OK
        )
