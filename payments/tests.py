import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import patch, MagicMock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from cart.models import Cart, CartItem
from orders.models import Order
from products.models import Category, Product
from payments.models import Payment
from payments.services import verify_razorpay_signature, fulfill_paid_order


@override_settings(
    RAZORPAY_KEY_ID='rzp_test_mock_key',
    RAZORPAY_KEY_SECRET='mock_secret_123',
    RAZORPAY_WEBHOOK_SECRET='mock_webhook_secret_456',
)
class RazorpayPaymentIntegrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='testbuyer',
            email='testbuyer@rosique.com',
            password='StrongPassword@2026',
        )
        self.category = Category.objects.create(name='Rings')
        self.product = Product.objects.create(
            category=self.category,
            name='Test Solitaire Ring',
            price=Decimal('50000.00'),
            stock=5,
            is_available=True,
        )
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)
        self.client.force_authenticate(user=self.user)

    def test_cod_deducts_stock_and_clears_cart_immediately(self):
        res = self.client.post('/api/orders/create/', {
            'full_name': 'Test Buyer',
            'email': 'testbuyer@rosique.com',
            'phone': '9876543210',
            'address': '12 Heritage Lane',
            'city': 'Mumbai',
            'state': 'Maharashtra',
            'pincode': '400001',
            'payment_method': 'cod',
        }, format='json')
        self.assertEqual(res.status_code, 201)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(self.cart.items.count(), 0)

    @patch('payments.views.get_razorpay_client')
    def test_razorpay_create_verify_and_idempotent_fulfillment(self, mock_client_fn):
        mock_rzp = MagicMock()
        mock_rzp.order.create.return_value = {
            'id': 'order_MockRzp001',
            'currency': 'INR',
            'amount': 10000000,
        }
        mock_rzp.payment.fetch.return_value = {
            'id': 'pay_MockRzp001',
            'order_id': 'order_MockRzp001',
            'amount': 10000000,
            'currency': 'INR',
            'status': 'captured',
        }
        mock_client_fn.return_value = mock_rzp

        # 1. Create Razorpay Order in ROSIQUE
        order_res = self.client.post('/api/orders/create/', {
            'full_name': 'Test Buyer',
            'email': 'testbuyer@rosique.com',
            'phone': '9876543210',
            'address': '12 Heritage Lane',
            'city': 'Mumbai',
            'state': 'Maharashtra',
            'pincode': '400001',
            'payment_method': 'razorpay',
        }, format='json')
        self.assertEqual(order_res.status_code, 201)
        ros_order_id = order_res.data['order']['order_id']

        # Stock & cart must NOT be touched yet
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(self.cart.items.count(), 1)

        # 2. Create Razorpay gateway order
        pay_res = self.client.post('/api/payment/create/', {'order_id': ros_order_id}, format='json')
        self.assertEqual(pay_res.status_code, 201)
        self.assertEqual(pay_res.data['razorpay_order_id'], 'order_MockRzp001')
        self.assertEqual(pay_res.data['amount'], 10000000)

        # 3. Duplicate create reuses existing active payment
        pay_res2 = self.client.post('/api/payment/create/', {'order_id': ros_order_id}, format='json')
        self.assertEqual(pay_res2.status_code, 200)
        self.assertEqual(Payment.objects.count(), 1)

        # 4. Invalid signature rejected
        bad_sig = self.client.post('/api/payment/verify/', {
            'razorpay_order_id': 'order_MockRzp001',
            'razorpay_payment_id': 'pay_MockRzp001',
            'razorpay_signature': 'bad_sig',
        }, format='json')
        self.assertEqual(bad_sig.status_code, 400)

        # 5. Valid HMAC signature verifies & fulfills once
        sig = hmac.new(
            b'mock_secret_123',
            b'order_MockRzp001|pay_MockRzp001',
            hashlib.sha256,
        ).hexdigest()
        self.assertTrue(verify_razorpay_signature('order_MockRzp001', 'pay_MockRzp001', sig))

        verify_res = self.client.post('/api/payment/verify/', {
            'razorpay_order_id': 'order_MockRzp001',
            'razorpay_payment_id': 'pay_MockRzp001',
            'razorpay_signature': sig,
        }, format='json')
        self.assertEqual(verify_res.status_code, 200)
        self.assertEqual(verify_res.data['order']['payment_status'], 'paid')

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(self.cart.items.count(), 0)

        # 6. Duplicate verify & webhook do NOT deduct stock again or downgrade captured payment
        verify_res2 = self.client.post('/api/payment/verify/', {
            'razorpay_order_id': 'order_MockRzp001',
            'razorpay_payment_id': 'pay_MockRzp001',
            'razorpay_signature': sig,
        }, format='json')
        self.assertEqual(verify_res2.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)

        # Webhook payment.failed must NOT downgrade captured payment
        wh_body = json.dumps({
            'event': 'payment.failed',
            'payload': {'payment': {'entity': {'order_id': 'order_MockRzp001', 'id': 'pay_MockRzp001'}}},
        }).encode('utf-8')
        wh_sig = hmac.new(b'mock_webhook_secret_456', wh_body, hashlib.sha256).hexdigest()
        wh_res = self.client.post(
            '/api/payment/webhook/',
            data=wh_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=wh_sig,
        )
        self.assertEqual(wh_res.status_code, 200)
        order = Order.objects.get(order_id=ros_order_id)
        self.assertEqual(order.payment_status, 'paid')
