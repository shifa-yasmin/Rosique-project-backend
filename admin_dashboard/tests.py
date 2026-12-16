from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from orders.models import Order, OrderItem, Payment
from products.models import Category, Product

User = get_user_model()


class AdminDashboardTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username='admin_test',
            email='admintest@rosique.com',
            password='AdminPassword@2026',
        )
        self.customer = User.objects.create_user(
            username='cust_test',
            email='custtest@rosique.com',
            password='CustPassword@2026',
        )
        self.category = Category.objects.create(name='Rings')
        self.product = Product.objects.create(
            category=self.category,
            name='Lumière Test Ring',
            price=Decimal('45000.00'),
            stock=3,
            is_available=True,
        )
        self.paid_order = Order.objects.create(
            user=self.customer,
            full_name='Cust Test',
            email='custtest@rosique.com',
            phone='9876543210',
            address='10 Marine Drive',
            city='Mumbai',
            state='Maharashtra',
            pincode='400020',
            subtotal=Decimal('45000.00'),
            total_amount=Decimal('45000.00'),
            payment_method='razorpay',
            payment_status='paid',
            status='confirmed',
        )
        OrderItem.objects.create(
            order=self.paid_order,
            product=self.product,
            product_name=self.product.name,
            product_price=self.product.price,
            quantity=1,
            subtotal=Decimal('45000.00'),
        )
        Payment.objects.create(
            order=self.paid_order,
            razorpay_order_id='order_test_001',
            razorpay_payment_id='pay_test_001',
            amount=Decimal('45000.00'),
            status='captured',
        )

    def test_admin_auth_and_permissions(self):
        # 1. Invalid admin login -> 400
        bad = self.client.post('/api/admin/login/', {
            'email': 'admintest@rosique.com',
            'password': 'WrongPassword',
        }, format='json')
        self.assertEqual(bad.status_code, 400)

        # 2. Customer cannot use admin login -> 400
        cust_login = self.client.post('/api/admin/login/', {
            'email': 'custtest@rosique.com',
            'password': 'CustPassword@2026',
        }, format='json')
        self.assertEqual(cust_login.status_code, 400)

        # 3. Dashboard without token -> 401
        unauth = self.client.get('/api/admin/dashboard/')
        self.assertEqual(unauth.status_code, 401)

        # 4. Dashboard with normal customer token -> 403
        self.client.force_authenticate(user=self.customer)
        forbidden = self.client.get('/api/admin/dashboard/')
        self.assertEqual(forbidden.status_code, 403)

        # 5. Valid admin login -> 200
        self.client.force_authenticate(user=None)
        ok = self.client.post('/api/admin/login/', {
            'email': 'admintest@rosique.com',
            'password': 'AdminPassword@2026',
        }, format='json')
        self.assertEqual(ok.status_code, 200)
        access = ok.data['tokens']['access']
        refresh = ok.data['tokens']['refresh']

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

        # 6. Admin profile & dashboard analytics
        prof = self.client.get('/api/admin/profile/')
        self.assertEqual(prof.status_code, 200)
        self.assertEqual(prof.data['data']['role'], 'admin')

        dash = self.client.get('/api/admin/dashboard/')
        self.assertEqual(dash.status_code, 200)
        self.assertEqual(dash.data['statistics']['total_revenue'], 45000.0)
        self.assertEqual(dash.data['statistics']['total_orders'], 1)
        self.assertEqual(dash.data['product_analytics']['low_stock_products'], 1)

        # 7. Admin logout blacklists refresh token
        logout_res = self.client.post('/api/admin/logout/', {'refresh': refresh}, format='json')
        self.assertEqual(logout_res.status_code, 200)

    def test_admin_crud_endpoints_and_swagger(self):
        self.client.force_authenticate(user=self.admin)

        # Products CRUD + stock update
        p_create = self.client.post('/api/admin/products/', {
            'category': self.category.id,
            'name': 'New Band',
            'description': '18k gold',
            'price': '25000.00',
            'stock': 8,
            'is_available': True,
        }, format='json')
        self.assertEqual(p_create.status_code, 201)
        new_pid = p_create.data['id']

        stock_up = self.client.patch(f'/api/admin/products/{new_pid}/stock/', {'stock': 12}, format='json')
        self.assertEqual(stock_up.status_code, 200)
        self.assertEqual(stock_up.data['product']['stock'], 12)

        # Categories CRUD
        c_create = self.client.post('/api/admin/categories/', {'name': 'Necklaces'}, format='json')
        self.assertEqual(c_create.status_code, 201)

        # Orders list & status update
        o_list = self.client.get('/api/admin/orders/')
        self.assertEqual(o_list.status_code, 200)
        o_upd = self.client.patch(
            f'/api/admin/orders/{self.paid_order.id}/status/',
            {'status': 'shipped'},
            format='json',
        )
        self.assertEqual(o_upd.status_code, 200)
        self.assertEqual(o_upd.data['order']['status'], 'shipped')

        # Customers & Inventory
        custs = self.client.get('/api/admin/customers/')
        self.assertEqual(custs.status_code, 200)
        cust_det = self.client.get(f'/api/admin/customers/{self.customer.id}/')
        self.assertEqual(cust_det.status_code, 200)
        self.assertEqual(len(cust_det.data['orders']), 1)

        inv = self.client.get('/api/admin/inventory/')
        self.assertEqual(inv.status_code, 200)
        self.assertEqual(inv.data['counts']['low_stock'], 1)

        # Swagger & OpenAPI schema
        schema = self.client.get('/api/schema/')
        self.assertEqual(schema.status_code, 200)
        docs = self.client.get('/api/docs/')
        self.assertEqual(docs.status_code, 200)

    def test_admin_payments_and_reports_apis(self):
        # Create a failed payment record that must NOT count toward successful revenue
        failed_order = Order.objects.create(
            user=self.customer,
            full_name='Cust Test',
            email='custtest@rosique.com',
            phone='9876543210',
            address='10 Marine Drive',
            city='Mumbai',
            state='Maharashtra',
            pincode='400020',
            subtotal=Decimal('25000.00'),
            total_amount=Decimal('25000.00'),
            payment_method='razorpay',
            payment_status='failed',
            status='pending',
        )
        Payment.objects.create(
            order=failed_order,
            razorpay_order_id='order_fail_001',
            amount=Decimal('25000.00'),
            status='failed',
            failure_code='BAD_REQUEST_ERROR',
            failure_description='Declined',
        )

        # Customer must get 403
        self.client.force_authenticate(user=self.customer)
        self.assertEqual(self.client.get('/api/admin/payments/').status_code, 403)
        self.assertEqual(self.client.get('/api/admin/reports/').status_code, 403)

        # Admin gets real PostgreSQL payments & analytics
        self.client.force_authenticate(user=self.admin)
        p_list = self.client.get('/api/admin/payments/')
        self.assertEqual(p_list.status_code, 200)
        self.assertEqual(p_list.data['count'], 2)

        p_filtered = self.client.get('/api/admin/payments/?status=captured')
        self.assertEqual(p_filtered.status_code, 200)
        self.assertEqual(p_filtered.data['count'], 1)

        p_analytics = self.client.get('/api/admin/payments/analytics/')
        self.assertEqual(p_analytics.status_code, 200)
        self.assertEqual(p_analytics.data['analytics']['successful_payments'], 1)
        self.assertEqual(p_analytics.data['analytics']['failed_payments'], 1)
        self.assertEqual(p_analytics.data['analytics']['total_successful_revenue'], 45000.0)

        p_id = p_filtered.data['results'][0]['id']
        p_detail = self.client.get(f'/api/admin/payments/{p_id}/')
        self.assertEqual(p_detail.status_code, 200)
        self.assertEqual(p_detail.data['payment']['razorpay_order_id'], 'order_test_001')

        # Reports API
        rep = self.client.get('/api/admin/reports/')
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.data['sales_report']['total_revenue'], 45000.0)
        self.assertEqual(rep.data['sales_report']['paid_orders'], 1)
        self.assertEqual(rep.data['customer_report']['total_customers'], 1)
