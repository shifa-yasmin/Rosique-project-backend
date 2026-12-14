
import hashlib
import hmac
import json
from decimal import Decimal

import razorpay

from django.conf import settings
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from cart.models import Cart
from products.models import Product

from .models import Order, OrderItem, Payment
from .serializers import OrderSerializer


def get_razorpay_client():
    """Create Razorpay client using backend credentials."""

    return razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )


def amount_to_paise(amount):
    """Convert rupees into paise."""

    return int(Decimal(amount) * Decimal('100'))


def fulfill_paid_order(order, payment, razorpay_payment_id=None):
    """
    Confirm a captured payment and fulfill the order.

    Stock is deducted only once.
    All database changes happen in one transaction.
    """

    with transaction.atomic():

        order = Order.objects.select_for_update().get(
            pk=order.pk
        )

        payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )

        if order.payment_status == 'paid' and order.stock_deducted:
            return True

        if order.status == 'cancelled':
            raise ValueError(
                'This order is cancelled. Manual refund may be required.'
            )

        if not order.stock_deducted:

            items = list(
                OrderItem.objects.filter(order=order)
            )

            product_ids = [
                item.product_id
                for item in items
                if item.product_id
            ]

            locked_products = {
                product.pk: product
                for product in Product.objects.select_for_update().filter(
                    pk__in=product_ids
                )
            }

            # Check all stock before deducting anything.
            for item in items:

                if item.product_id is None:
                    raise ValueError(
                        f'{item.product_name} is no longer available. '
                        'Manual refund may be required.'
                    )

                product = locked_products.get(item.product_id)

                if product is None or product.stock < item.quantity:
                    raise ValueError(
                        f'Insufficient stock for {item.product_name}. '
                        'Payment was captured; manual refund may be required.'
                    )

            # Deduct stock.
            for item in items:

                product = locked_products[item.product_id]

                product.stock -= item.quantity

                product.save(
                    update_fields=['stock']
                )

            # Clear cart after successful fulfillment.
            cart = Cart.objects.filter(
                user=order.user
            ).first()

            if cart:
                cart.items.all().delete()

            order.stock_deducted = True

        payment.status = 'captured'

        if razorpay_payment_id:
            payment.razorpay_payment_id = razorpay_payment_id

        payment.save(
            update_fields=[
                'status',
                'razorpay_payment_id',
                'updated_at',
            ]
        )

        order.payment_status = 'paid'
        order.status = 'confirmed'

        order.save(
            update_fields=[
                'stock_deducted',
                'payment_status',
                'status',
                'updated_at',
            ]
        )

        return True


class CreateRazorpayOrderView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        internal_order_id = request.data.get('order_id')

        if not internal_order_id:
            return Response(
                {'error': 'order_id is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:

            with transaction.atomic():

                order = Order.objects.select_for_update().get(
                    order_id=str(internal_order_id),
                    user=request.user
                )

                if order.payment_method != 'razorpay':
                    return Response(
                        {'error': 'This is not a Razorpay order.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if order.payment_status == 'paid':
                    return Response(
                        {'error': 'Order is already paid.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if order.status == 'cancelled':
                    return Response(
                        {'error': 'This order is cancelled.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                if order.total_amount <= Decimal('0.00'):
                    return Response(
                        {'error': 'Invalid order amount.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Reuse an existing active payment attempt.
                existing_payment = Payment.objects.filter(
                    order=order,
                    status__in=['created', 'authorized']
                ).first()

                if existing_payment:

                    return Response({
                        'key_id': settings.RAZORPAY_KEY_ID,
                        'razorpay_order_id':
                            existing_payment.razorpay_order_id,
                        'amount': amount_to_paise(
                            existing_payment.amount
                        ),
                        'currency': existing_payment.currency,
                        'order_id': order.order_id,
                    })

                amount_paise = amount_to_paise(
                    order.total_amount
                )

                client = get_razorpay_client()

                razorpay_order = client.order.create({
                    'amount': amount_paise,
                    'currency': 'INR',
                    'receipt': order.order_id,
                })

                payment = Payment.objects.create(
                    order=order,
                    razorpay_order_id=razorpay_order['id'],
                    amount=order.total_amount,
                    currency='INR',
                    status='created'
                )

                return Response({
                    'key_id': settings.RAZORPAY_KEY_ID,
                    'razorpay_order_id':
                        payment.razorpay_order_id,
                    'amount': amount_paise,
                    'currency': 'INR',
                    'order_id': order.order_id,
                }, status=status.HTTP_201_CREATED)

        except Order.DoesNotExist:

            return Response(
                {'error': 'Order not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        except Exception as exc:

            print('Razorpay create-order error:', str(exc))

            return Response(
                {'error': 'Unable to initiate Razorpay order.'},
                status=status.HTTP_502_BAD_GATEWAY
            )


class VerifyRazorpayPaymentView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        razorpay_order_id = request.data.get(
            'razorpay_order_id'
        )

        razorpay_payment_id = request.data.get(
            'razorpay_payment_id'
        )

        razorpay_signature = request.data.get(
            'razorpay_signature'
        )

        if not all([
            razorpay_order_id,
            razorpay_payment_id,
            razorpay_signature
        ]):

            return Response(
                {'error': 'Payment verification details are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:

            payment = Payment.objects.select_related(
                'order'
            ).get(
                razorpay_order_id=razorpay_order_id,
                order__user=request.user
            )

            # Idempotent guard: already verified & fulfilled
            if payment.status == 'captured' and payment.order.payment_status == 'paid':
                return Response({
                    'message': 'Payment already verified.',
                    'payment_status': 'paid',
                    'order_id': payment.order.order_id,
                    'order': OrderSerializer(payment.order).data,
                })

            # Verify signature.
            message = (
                f'{payment.razorpay_order_id}|{razorpay_payment_id}'
            )

            expected_signature = hmac.new(
                settings.RAZORPAY_KEY_SECRET.encode(),
                message.encode(),
                hashlib.sha256
            ).hexdigest()

            if not hmac.compare_digest(
                expected_signature,
                razorpay_signature
            ):

                return Response(
                    {'error': 'Invalid payment signature.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Fetch payment directly from Razorpay.
            client = get_razorpay_client()

            gateway_payment = client.payment.fetch(
                razorpay_payment_id
            )

            if gateway_payment.get('order_id') != payment.razorpay_order_id:

                return Response(
                    {'error': 'Payment does not belong to this order.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            expected_amount = amount_to_paise(
                payment.amount
            )

            if (
                gateway_payment.get('amount') != expected_amount
                or gateway_payment.get('currency') != payment.currency
            ):

                return Response(
                    {'error': 'Payment amount or currency mismatch.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if gateway_payment.get('status') != 'captured':

                if gateway_payment.get('status') == 'authorized':

                    with transaction.atomic():

                        locked_payment = Payment.objects.select_for_update().get(
                            pk=payment.pk
                        )

                        if locked_payment.status != 'captured':

                            locked_payment.status = 'authorized'
                            locked_payment.razorpay_payment_id = (
                                razorpay_payment_id
                            )

                            locked_payment.save(
                                update_fields=[
                                    'status',
                                    'razorpay_payment_id',
                                    'updated_at',
                                ]
                            )

                return Response(
                    {
                        'error': 'Payment is not captured yet.',
                        'gateway_status': gateway_payment.get('status')
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Complete order fulfillment.
            fulfill_paid_order(
                payment.order,
                payment,
                razorpay_payment_id=razorpay_payment_id
            )
            payment.order.refresh_from_db()

            return Response({
                'message': 'Payment verified successfully.',
                'payment_status': 'paid',
                'order_id': payment.order.order_id,
                'order': OrderSerializer(payment.order).data,
            })

        except Payment.DoesNotExist:

            return Response(
                {'error': 'Payment record not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        except ValueError as exc:

            return Response(
                {'error': str(exc)},
                status=status.HTTP_409_CONFLICT
            )

        except Exception as exc:

            print('Razorpay verification error:', str(exc))

            return Response(
                {'error': 'Unable to verify payment.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class FailedRazorpayPaymentView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        razorpay_order_id = request.data.get(
            'razorpay_order_id'
        )

        if not razorpay_order_id:

            return Response(
                {'error': 'razorpay_order_id is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        payment = Payment.objects.filter(
            razorpay_order_id=razorpay_order_id,
            order__user=request.user
        ).first()

        if not payment:

            return Response(
                {'error': 'Payment record not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        with transaction.atomic():

            payment = Payment.objects.select_for_update().get(
                pk=payment.pk
            )

            if payment.status == 'captured':

                return Response(
                    {'error': 'Captured payment cannot be marked failed.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            payment.status = 'failed'

            payment.failure_code = (
                request.data.get('code') or ''
            )

            payment.failure_description = (
                request.data.get('description') or ''
            )

            payment.save(
                update_fields=[
                    'status',
                    'failure_code',
                    'failure_description',
                    'updated_at',
                ]
            )
            if payment.order.payment_status != 'paid':
                payment.order.payment_status = 'failed'
                payment.order.save(update_fields=['payment_status', 'updated_at'])

        return Response({
            'message': 'Failed payment recorded.',
            'payment_status': payment.status,
        })


@method_decorator(csrf_exempt, name='dispatch')
class RazorpayWebhookView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):

        raw_body = request.body

        received_signature = request.headers.get(
            'X-Razorpay-Signature',
            ''
        )

        webhook_secret = getattr(
            settings,
            'RAZORPAY_WEBHOOK_SECRET',
            ''
        )

        if not webhook_secret or not received_signature:

            return Response(
                {'error': 'Webhook configuration or signature missing.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        expected_signature = hmac.new(
            webhook_secret.encode(),
            raw_body,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(
            expected_signature,
            received_signature
        ):

            return Response(
                {'error': 'Invalid webhook signature.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:

            payload = json.loads(
                raw_body.decode('utf-8')
            )

            event = payload.get('event')

            entity = (
                payload.get('payload', {})
                .get('payment', {})
                .get('entity', {})
            )

            if not entity:
                return Response({'message': 'Event ignored.'})

            razorpay_order_id = entity.get('order_id')

            payment = Payment.objects.select_related(
                'order'
            ).filter(
                razorpay_order_id=razorpay_order_id
            ).first()

            if not payment:
                return Response({'message': 'Payment not found.'})

            if event == 'payment.captured':

                expected_amount = amount_to_paise(
                    payment.amount
                )

                if (
                    entity.get('amount') != expected_amount
                    or entity.get('currency') != payment.currency
                ):

                    return Response(
                        {'error': 'Webhook amount mismatch.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                fulfill_paid_order(
                    payment.order,
                    payment,
                    razorpay_payment_id=entity.get('id')
                )

            elif event == 'payment.failed':

                with transaction.atomic():

                    locked_payment = Payment.objects.select_for_update().get(
                        pk=payment.pk
                    )

                    if locked_payment.status != 'captured':

                        locked_payment.status = 'failed'

                        locked_payment.failure_code = (
                            entity.get('error_code') or ''
                        )

                        locked_payment.failure_description = (
                            entity.get('error_description') or ''
                        )

                        locked_payment.save(
                            update_fields=[
                                'status',
                                'failure_code',
                                'failure_description',
                                'updated_at',
                            ]
                        )

            return Response({
                'message': 'Webhook processed.'
            })

        except ValueError as exc:

            print('Razorpay webhook fulfillment error:', str(exc))

            return Response(
                {'error': str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

        except Exception as exc:

            print('Razorpay webhook error:', str(exc))

            return Response(
                {'error': 'Webhook processing failed.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
