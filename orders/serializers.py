
from rest_framework import serializers

from .models import Order, OrderItem


class OrderItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = OrderItem

        fields = [
            'id',
            'product',
            'product_name',
            'product_price',
            'quantity',
            'subtotal',
        ]

        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):

    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order

        fields = [
            'id',
            'order_id',

            # Customer
            'full_name',
            'email',
            'phone',

            # Shipping
            'address',
            'city',
            'state',
            'pincode',
            'country',

            # Items
            'items',

            # Amounts
            'subtotal',
            'shipping_charge',
            'discount',
            'total_amount',

            # Payment
            'payment_method',
            'payment_status',

            # Status
            'status',

            # Dates
            'created_at',
            'updated_at',
        ]

        read_only_fields = fields


class CreateOrderSerializer(serializers.Serializer):

    full_name = serializers.CharField(max_length=150)

    email = serializers.EmailField()

    phone = serializers.CharField(max_length=20)

    address = serializers.CharField()

    city = serializers.CharField(max_length=100)

    state = serializers.CharField(max_length=100)

    pincode = serializers.RegexField(
        regex=r'^\d{6}$',
        max_length=6
    )

    country = serializers.CharField(
        max_length=100,
        default='India'
    )

    payment_method = serializers.ChoiceField(
        choices=[
            'cod',
            'razorpay',
        ],
        default='cod'
    )
