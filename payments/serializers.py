from rest_framework import serializers
from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_id', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id',
            'order',
            'order_number',
            'razorpay_order_id',
            'razorpay_payment_id',
            'amount',
            'amount_paise',
            'currency',
            'status',
            'failure_code',
            'failure_description',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class CreateRazorpayOrderSerializer(serializers.Serializer):
    order_id = serializers.CharField(max_length=50)


class VerifyRazorpayPaymentSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100)
    razorpay_signature = serializers.CharField(max_length=255)


class FailedPaymentSerializer(serializers.Serializer):
    razorpay_order_id = serializers.CharField(max_length=100)
    razorpay_payment_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    code = serializers.CharField(max_length=100, required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)
