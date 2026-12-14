import json
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.models import Order
from orders.serializers import OrderSerializer

from .models import Payment
from .serializers import (
    CreateRazorpayOrderSerializer,
    VerifyRazorpayPaymentSerializer,
    FailedPaymentSerializer,
    PaymentSerializer,
)
from .services import (
    get_razorpay_client,
    verify_razorpay_signature,
    verify_webhook_signature,
    fulfill_paid_order,
)


class CreateRazorpayOrderView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CreateRazorpayOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw_order_id = serializer.validated_data['order_id'].strip()

        if raw_order_id.isdigit():
            order = get_object_or_404(Order, id=int(raw_order_id), user=request.user)
        else:
            order = get_object_or_404(Order, order_id=raw_order_id, user=request.user)

        if order.payment_method != 'razorpay':
            return Response(
                {'error': 'This order is not configured for Razorpay payment.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if order.payment_status == 'paid':
            return Response(
                {'error': 'This order has already been paid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            # Prevent duplicate active Razorpay orders for the same ROSIQUE order
            existing_active = (
                Payment.objects.select_for_update()
                .filter(order=order, user=request.user, status='created')
                .first()
            )
            if existing_active:
                return Response(
                    {
                        'key_id': settings.RAZORPAY_KEY_ID,
                        'razorpay_order_id': existing_active.razorpay_order_id,
                        'amount': existing_active.amount_paise,
                        'currency': existing_active.currency,
                        'order_id': order.order_id,
                    },
                    status=status.HTTP_200_OK,
                )

            # Calculate amount strictly from database Order total
            amount_paise = int((order.total_amount * Decimal('100')).quantize(Decimal('1')))
            if amount_paise <= 0:
                return Response(
                    {'error': 'Order total must be greater than zero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                client = get_razorpay_client()
                rzp_order = client.order.create({
                    'amount': amount_paise,
                    'currency': 'INR',
                    'receipt': order.order_id,
                    'notes': {
                        'rosique_order_id': order.order_id,
                        'user_id': str(request.user.id),
                    },
                })
            except Exception as exc:
                return Response(
                    {'error': f'Unable to initiate Razorpay order: {str(exc)}'},
                    status=status.HTTP_502_BAD_GATEWAY,
                )

            payment = Payment.objects.create(
                order=order,
                user=request.user,
                razorpay_order_id=rzp_order['id'],
                amount=order.total_amount,
                amount_paise=amount_paise,
                currency=rzp_order.get('currency', 'INR'),
                status='created',
            )

        return Response(
            {
                'key_id': settings.RAZORPAY_KEY_ID,
                'razorpay_order_id': payment.razorpay_order_id,
                'amount': payment.amount_paise,
                'currency': payment.currency,
                'order_id': order.order_id,
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyRazorpayPaymentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = VerifyRazorpayPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        rzp_order_id = serializer.validated_data['razorpay_order_id']
        rzp_payment_id = serializer.validated_data['razorpay_payment_id']
        rzp_signature = serializer.validated_data['razorpay_signature']

        with transaction.atomic():
            payment = get_object_or_404(
                Payment.objects.select_for_update().select_related('order'),
                razorpay_order_id=rzp_order_id,
                user=request.user,
            )

            # Idempotent guard: already verified & fulfilled
            if payment.status == 'captured' and payment.order.payment_status == 'paid':
                return Response(
                    {
                        'message': 'Payment already verified.',
                        'payment': PaymentSerializer(payment).data,
                        'order': OrderSerializer(payment.order).data,
                    },
                    status=status.HTTP_200_OK,
                )

            # 1. Verify HMAC-SHA256 signature
            if not verify_razorpay_signature(rzp_order_id, rzp_payment_id, rzp_signature):
                payment.status = 'failed'
                payment.razorpay_payment_id = rzp_payment_id
                payment.failure_code = 'SIGNATURE_MISMATCH'
                payment.failure_description = 'Razorpay payment signature verification failed.'
                payment.save(
                    update_fields=[
                        'status',
                        'razorpay_payment_id',
                        'failure_code',
                        'failure_description',
                        'updated_at',
                    ]
                )
                payment.order.payment_status = 'failed'
                payment.order.save(update_fields=['payment_status', 'updated_at'])
                return Response(
                    {'error': 'Payment signature verification failed.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 2. Fetch payment details from Razorpay server
            try:
                client = get_razorpay_client()
                rzp_payment = client.payment.fetch(rzp_payment_id)
            except Exception as exc:
                return Response(
                    {'error': f'Unable to verify payment with Razorpay: {str(exc)}'},
                    status=status.HTTP_502_BAD_GATEWAY,
                )

            if rzp_payment.get('order_id') != payment.razorpay_order_id:
                return Response(
                    {'error': 'Payment does not belong to this Razorpay order.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if int(rzp_payment.get('amount', 0)) != payment.amount_paise:
                return Response(
                    {'error': 'Payment amount mismatch.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if rzp_payment.get('currency') != payment.currency:
                return Response(
                    {'error': 'Payment currency mismatch.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Capture if authorized, or verify captured
            if rzp_payment.get('status') == 'authorized':
                rzp_payment = client.payment.capture(rzp_payment_id, payment.amount_paise)

            if rzp_payment.get('status') != 'captured':
                payment.status = 'failed'
                payment.razorpay_payment_id = rzp_payment_id
                payment.failure_code = rzp_payment.get('error_code') or 'NOT_CAPTURED'
                payment.failure_description = (
                    rzp_payment.get('error_description')
                    or f"Payment status is {rzp_payment.get('status')}."
                )
                payment.save(
                    update_fields=[
                        'status',
                        'razorpay_payment_id',
                        'failure_code',
                        'failure_description',
                        'updated_at',
                    ]
                )
                payment.order.payment_status = 'failed'
                payment.order.save(update_fields=['payment_status', 'updated_at'])
                return Response(
                    {'error': 'Payment was not captured.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # 3. Fulfill order idempotently (deduct stock + clear cart)
            try:
                fulfilled_order = fulfill_paid_order(payment.order_id)
            except ValueError as stock_err:
                return Response(
                    {'error': str(stock_err)},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            payment.status = 'captured'
            payment.razorpay_payment_id = rzp_payment_id
            payment.razorpay_signature = rzp_signature
            payment.failure_code = None
            payment.failure_description = None
            payment.save(
                update_fields=[
                    'status',
                    'razorpay_payment_id',
                    'razorpay_signature',
                    'failure_code',
                    'failure_description',
                    'updated_at',
                ]
            )

        return Response(
            {
                'message': 'Payment verified successfully.',
                'payment': PaymentSerializer(payment).data,
                'order': OrderSerializer(fulfilled_order).data,
            },
            status=status.HTTP_200_OK,
        )


class RecordFailedPaymentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = FailedPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        rzp_order_id = serializer.validated_data['razorpay_order_id']
        rzp_payment_id = serializer.validated_data.get('razorpay_payment_id') or None
        code = serializer.validated_data.get('code') or 'PAYMENT_FAILED'
        description = serializer.validated_data.get('description') or 'Payment failed or cancelled.'

        with transaction.atomic():
            payment = get_object_or_404(
                Payment.objects.select_for_update().select_related('order'),
                razorpay_order_id=rzp_order_id,
                user=request.user,
            )

            # Never downgrade an already captured payment
            if payment.status == 'captured' or payment.order.payment_status == 'paid':
                return Response(
                    {'message': 'Payment already captured.'},
                    status=status.HTTP_200_OK,
                )

            payment.status = 'failed'
            if rzp_payment_id:
                payment.razorpay_payment_id = rzp_payment_id
            payment.failure_code = code
            payment.failure_description = description
            payment.save(
                update_fields=[
                    'status',
                    'razorpay_payment_id',
                    'failure_code',
                    'failure_description',
                    'updated_at',
                ]
            )
            payment.order.payment_status = 'failed'
            payment.order.save(update_fields=['payment_status', 'updated_at'])

        return Response(
            {'message': 'Failed payment recorded. You may retry payment.'},
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name='dispatch')
class RazorpayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_body = request.body
        signature = request.headers.get('X-Razorpay-Signature', '')

        if not verify_webhook_signature(raw_body, signature):
            return Response(
                {'error': 'Invalid webhook signature.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return Response(
                {'error': 'Invalid JSON payload.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        event = payload.get('event')
        payment_entity = payload.get('payload', {}).get('payment', {}).get('entity', {})
        rzp_order_id = payment_entity.get('order_id')
        rzp_payment_id = payment_entity.get('id')

        if not rzp_order_id:
            return Response({'status': 'ignored'}, status=status.HTTP_200_OK)

        with transaction.atomic():
            payment = (
                Payment.objects.select_for_update()
                .select_related('order')
                .filter(razorpay_order_id=rzp_order_id)
                .first()
            )
            if not payment:
                return Response({'status': 'payment_not_found'}, status=status.HTTP_200_OK)

            if event == 'payment.captured':
                if payment.status == 'captured' and payment.order.payment_status == 'paid':
                    return Response({'status': 'already_captured'}, status=status.HTTP_200_OK)

                fulfill_paid_order(payment.order_id)
                payment.status = 'captured'
                payment.razorpay_payment_id = rzp_payment_id
                payment.failure_code = None
                payment.failure_description = None
                payment.save(
                    update_fields=[
                        'status',
                        'razorpay_payment_id',
                        'failure_code',
                        'failure_description',
                        'updated_at',
                    ]
                )
                return Response({'status': 'captured'}, status=status.HTTP_200_OK)

            if event == 'payment.failed':
                # Never downgrade a captured payment to failed
                if payment.status == 'captured' or payment.order.payment_status == 'paid':
                    return Response({'status': 'already_captured'}, status=status.HTTP_200_OK)

                payment.status = 'failed'
                payment.razorpay_payment_id = rzp_payment_id
                payment.failure_code = payment_entity.get('error_code') or 'WEBHOOK_FAILED'
                payment.failure_description = (
                    payment_entity.get('error_description') or 'Payment failed via webhook.'
                )
                payment.save(
                    update_fields=[
                        'status',
                        'razorpay_payment_id',
                        'failure_code',
                        'failure_description',
                        'updated_at',
                    ]
                )
                payment.order.payment_status = 'failed'
                payment.order.save(update_fields=['payment_status', 'updated_at'])
                return Response({'status': 'failed_recorded'}, status=status.HTTP_200_OK)

        return Response({'status': 'ok'}, status=status.HTTP_200_OK)
