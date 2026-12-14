import hashlib
import hmac
import razorpay
from django.conf import settings
from django.db import transaction

from cart.models import Cart
from orders.models import Order
from products.models import Product


def get_razorpay_client():
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def verify_razorpay_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
    if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        return False
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode('utf-8')
    secret = settings.RAZORPAY_KEY_SECRET.encode('utf-8')
    expected_signature = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_signature, razorpay_signature)


def verify_webhook_signature(raw_body, signature_header):
    webhook_secret = getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '')
    if not webhook_secret or not signature_header:
        return False
    expected = hmac.new(
        webhook_secret.encode('utf-8'),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def fulfill_paid_order(order_id):
    """
    Idempotently fulfills a paid Razorpay order:
    - Locks the order row.
    - If already marked paid, returns immediately without re-deducting stock.
    - Locks product rows, deducts stock once, marks order paid + confirmed, clears cart.
    """
    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order_id)

        if locked_order.payment_status == 'paid':
            return locked_order

        order_items = list(locked_order.items.select_related('product'))
        product_ids = [item.product_id for item in order_items if item.product_id]

        locked_products = {
            p.id: p
            for p in Product.objects.select_for_update().filter(id__in=product_ids)
        }

        for item in order_items:
            product = locked_products.get(item.product_id)
            if product is None:
                continue
            if product.stock < item.quantity:
                raise ValueError(
                    f"Insufficient stock for {product.name}. Available: {product.stock}"
                )
            product.stock -= item.quantity
            product.save(update_fields=['stock'])

        locked_order.payment_status = 'paid'
        if locked_order.status == 'pending':
            locked_order.status = 'confirmed'
        locked_order.save(update_fields=['payment_status', 'status', 'updated_at'])

        cart = Cart.objects.filter(user=locked_order.user).first()
        if cart:
            cart.items.all().delete()

        return locked_order
