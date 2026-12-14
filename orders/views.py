from django.shortcuts import render


from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from products.models import Product
from cart.models import Cart, CartItem

from .models import Order, OrderItem
from .serializers import (
    OrderSerializer,
    CreateOrderSerializer,
)


class CreateOrderView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():

            # Lock the customer's cart
            cart = get_object_or_404(
                Cart.objects.select_for_update(),
                user=request.user
            )

            # Get cart items
            cart_items = list(
                CartItem.objects
                .filter(cart=cart)
                .select_related('product')
            )

            if not cart_items:
                return Response(
                    {'error': 'Your cart is empty.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Lock all relevant products
            product_ids = [item.product_id for item in cart_items]

            locked_products = {
                product.id: product
                for product in Product.objects.select_for_update().filter(
                    id__in=product_ids
                )
            }

            subtotal = Decimal('0.00')
            order_items_data = []

            # Validate stock and calculate subtotal
            for cart_item in cart_items:

                product = locked_products.get(cart_item.product_id)

                if product is None:
                    return Response(
                        {'error': 'A product in your cart no longer exists.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if not product.is_available:
                    return Response(
                        {
                            'error': f'{product.name} is currently unavailable.'
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if cart_item.quantity > product.stock:
                    return Response(
                        {
                            'error': (
                                f'Only {product.stock} units of '
                                f'{product.name} are available.'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                item_subtotal = (
                    product.price * cart_item.quantity
                )

                subtotal += item_subtotal

                order_items_data.append({
                    'product': product,
                    'product_name': product.name,
                    'product_price': product.price,
                    'quantity': cart_item.quantity,
                    'subtotal': item_subtotal,
                })

            # Existing ROSIQUE cart pricing rule:
            # Free shipping at ₹25,000 or above.
            # Otherwise shipping is ₹1,200.
            shipping_charge = (
                Decimal('0.00')
                if subtotal >= Decimal('25000.00')
                else Decimal('1200.00')
            )

            total_amount = subtotal + shipping_charge

            # Create the order
            order = Order.objects.create(
                user=request.user,
                **serializer.validated_data,
                subtotal=subtotal,
                shipping_charge=shipping_charge,
                total_amount=total_amount,
            )

            # Create snapshot items; deduct stock & clear cart immediately ONLY for COD.
            # For Razorpay, stock deduction and cart clearing happen idempotently
            # after server-side payment verification/webhook capture.
            is_cod = order.payment_method == 'cod'

            for item_data in order_items_data:

                product = item_data['product']

                OrderItem.objects.create(
                    order=order,
                    **item_data
                )

                if is_cod:
                    product.stock -= item_data['quantity']
                    product.save(update_fields=['stock'])

            if is_cod:
                cart.items.all().delete()

            response_data = OrderSerializer(order).data

        return Response(
            {
                'message': 'Order created successfully.',
                'order': response_data,
            },
            status=status.HTTP_201_CREATED
        )


class OrderHistoryView(generics.ListAPIView):

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Order.objects
            .filter(user=self.request.user)
            .prefetch_related('items')
        )


class OrderDetailView(generics.RetrieveAPIView):

    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    lookup_field = 'id'

    def get_queryset(self):
        return (
            Order.objects
            .filter(user=self.request.user)
            .prefetch_related('items')
        )


class AdminOrderStatusView(APIView):

    permission_classes = [IsAdminUser]

    def patch(self, request, pk):

        order = get_object_or_404(Order, pk=pk)

        new_status = request.data.get('status')

        valid_statuses = dict(Order.STATUS_CHOICES)

        if new_status not in valid_statuses:
            return Response(
                {
                    'error': 'Invalid order status.',
                    'valid_statuses': list(valid_statuses.keys()),
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        order.status = new_status
        order.save(update_fields=['status', 'updated_at'])

        return Response({
            'message': 'Order status updated successfully.',
            'order': OrderSerializer(order).data,
        })
