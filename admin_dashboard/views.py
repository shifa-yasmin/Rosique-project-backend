from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import generics, status
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from orders.models import Order, OrderItem, Payment
from products.models import Category, Product

from .permissions import IsAdminOrStaff
from .serializers import (
    AdminCategorySerializer,
    AdminCustomerSerializer,
    AdminLoginSerializer,
    AdminLogoutSerializer,
    AdminOrderSerializer,
    AdminOrderStatusUpdateSerializer,
    AdminProductSerializer,
    AdminProfileSerializer,
    AdminStockUpdateSerializer,
)

User = get_user_model()
LOW_STOCK_THRESHOLD = 5


class AdminPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


def get_paid_orders_queryset():
    """
    Revenue is calculated strictly from successful/captured payments or
    paid non-cancelled orders. Failed or cancelled orders are never counted.
    """
    captured_order_ids = Payment.objects.filter(status='captured').values_list(
        'order_id', flat=True
    )
    return Order.objects.filter(
        Q(payment_status='paid') | Q(id__in=captured_order_ids)
    ).exclude(status='cancelled')


# ==========================================
# 1. ADMIN AUTHENTICATION
# ==========================================

class AdminLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = AdminLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        return Response(
            {
                'success': True,
                'message': 'Admin login successful.',
                'user': AdminProfileSerializer(data['user']).data,
                'tokens': {
                    'access': data['access'],
                    'refresh': data['refresh'],
                },
            },
            status=status.HTTP_200_OK,
        )


class AdminLogoutView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def post(self, request):
        serializer = AdminLogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            token = RefreshToken(serializer.validated_data['refresh'])
            if str(token.get('user_id')) != str(request.user.pk):
                return Response(
                    {
                        'success': False,
                        'message': 'This refresh token does not belong to you.',
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            token.blacklist()
            return Response(
                {'success': True, 'message': 'Admin logout successful.'},
                status=status.HTTP_200_OK,
            )
        except TokenError:
            return Response(
                {'success': False, 'message': 'Invalid or expired refresh token.'},
                status=status.HTTP_400_BAD_REQUEST,
            )


class AdminProfileView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request):
        serializer = AdminProfileSerializer(request.user)
        return Response(
            {
                'success': True,
                'message': 'Admin profile fetched successfully.',
                'data': serializer.data,
            },
            status=status.HTTP_200_OK,
        )


# ==========================================
# 2. ADMIN DASHBOARD ANALYTICS
# ==========================================

class AdminDashboardView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request):
        now = timezone.now()
        today = now.date()
        week_start = today - timedelta(days=7)
        month_start = today.replace(day=1)
        year_start = today.replace(month=1, day=1)
        thirty_days_ago = now - timedelta(days=30)

        orders_qs = (
            Order.objects.select_related('user')
            .prefetch_related('items__product')
            .order_by('-created_at')
        )
        products_qs = Product.objects.select_related('category').order_by('id')
        categories_qs = Category.objects.annotate(
            product_count=Count('products')
        ).order_by('name')
        customers_qs = (
            User.objects.filter(is_staff=False, is_superuser=False)
            .select_related('profile')
            .annotate(
                order_count=Count('orders', distinct=True),
                total_spent=Coalesce(
                    Sum(
                        'orders__total_amount',
                        filter=Q(orders__payment_status='paid')
                        & ~Q(orders__status='cancelled'),
                    ),
                    Value(Decimal('0.00')),
                ),
            )
            .order_by('-date_joined')
        )

        # Revenue Analytics (captured/paid orders only)
        paid_orders = get_paid_orders_queryset()
        total_revenue = paid_orders.aggregate(
            total=Coalesce(Sum('total_amount'), Value(Decimal('0.00')))
        )['total']
        daily_revenue = paid_orders.filter(created_at__date=today).aggregate(
            total=Coalesce(Sum('total_amount'), Value(Decimal('0.00')))
        )['total']
        weekly_revenue = paid_orders.filter(created_at__date__gte=week_start).aggregate(
            total=Coalesce(Sum('total_amount'), Value(Decimal('0.00')))
        )['total']
        monthly_revenue = paid_orders.filter(created_at__date__gte=month_start).aggregate(
            total=Coalesce(Sum('total_amount'), Value(Decimal('0.00')))
        )['total']
        yearly_revenue = paid_orders.filter(created_at__date__gte=year_start).aggregate(
            total=Coalesce(Sum('total_amount'), Value(Decimal('0.00')))
        )['total']

        revenue_by_month = [
            {
                'month': row['month'].strftime('%Y-%m') if row['month'] else '',
                'revenue': float(row['revenue']),
                'order_count': row['order_count'],
            }
            for row in paid_orders.annotate(month=TruncMonth('created_at'))
            .values('month')
            .annotate(
                revenue=Coalesce(Sum('total_amount'), Value(Decimal('0.00'))),
                order_count=Count('id'),
            )
            .order_by('month')
        ]

        revenue_by_date = [
            {
                'date': row['date'].isoformat() if row['date'] else '',
                'revenue': float(row['revenue']),
                'order_count': row['order_count'],
            }
            for row in paid_orders.annotate(date=TruncDate('created_at'))
            .values('date')
            .annotate(
                revenue=Coalesce(Sum('total_amount'), Value(Decimal('0.00'))),
                order_count=Count('id'),
            )
            .order_by('date')
        ]

        # Order status counts
        status_counts = {
            row['status']: row['count']
            for row in Order.objects.values('status').annotate(count=Count('id'))
        }

        statistics = {
            'total_revenue': float(total_revenue),
            'total_orders': orders_qs.count(),
            'total_customers': customers_qs.count(),
            'total_products': products_qs.count(),
            'pending_orders': status_counts.get('pending', 0),
            'confirmed_orders': status_counts.get('confirmed', 0),
            'processing_orders': status_counts.get('processing', 0),
            'shipped_orders': status_counts.get('shipped', 0),
            'out_for_delivery_orders': status_counts.get('out_for_delivery', 0),
            'delivered_orders': status_counts.get('delivered', 0),
            'cancelled_orders': status_counts.get('cancelled', 0),
        }

        # Product Analytics
        best_selling_rows = (
            OrderItem.objects.filter(order__in=paid_orders)
            .values('product_id', 'product_name')
            .annotate(
                quantity_sold=Coalesce(Sum('quantity'), 0),
                revenue=Coalesce(Sum('subtotal'), Value(Decimal('0.00'))),
            )
            .order_by('-quantity_sold')[:10]
        )
        best_selling_products = [
            {
                'product_id': row['product_id'],
                'name': row['product_name'],
                'quantity_sold': row['quantity_sold'],
                'revenue': float(row['revenue']),
            }
            for row in best_selling_rows
        ]

        # Category Analytics
        sales_by_category_rows = (
            OrderItem.objects.filter(
                order__in=paid_orders, product__category__isnull=False
            )
            .values('product__category_id', 'product__category__name')
            .annotate(
                quantity_sold=Coalesce(Sum('quantity'), 0),
                revenue=Coalesce(Sum('subtotal'), Value(Decimal('0.00'))),
            )
        )
        cat_sales_map = {
            row['product__category_id']: {
                'quantity_sold': row['quantity_sold'],
                'revenue': float(row['revenue']),
            }
            for row in sales_by_category_rows
        }

        category_data = []
        for cat in categories_qs:
            sales = cat_sales_map.get(cat.id, {'quantity_sold': 0, 'revenue': 0.0})
            category_data.append(
                {
                    'id': cat.id,
                    'name': cat.name,
                    'product_count': cat.product_count,
                    'quantity_sold': sales['quantity_sold'],
                    'revenue': sales['revenue'],
                }
            )

        # Legacy-compatible serialized arrays for existing React AdminDashboardPage
        order_data = []
        for order in orders_qs:
            items = [
                {
                    'name': item.product_name,
                    'quantity': item.quantity,
                    'price': float(item.product_price),
                    'subtotal': float(item.subtotal),
                    'productId': item.product_id,
                }
                for item in order.items.all()
            ]
            order_data.append(
                {
                    'id': order.id,
                    'order_id': order.order_id,
                    'customer_name': order.full_name,
                    'customer_email': order.email,
                    'status': order.status,
                    'payment_method': order.payment_method,
                    'payment_status': order.payment_status,
                    'total_amount': float(order.total_amount),
                    'created_at': order.created_at.isoformat(),
                    'items': items,
                }
            )

        product_data = [
            {
                'id': p.id,
                'name': p.name,
                'price': float(p.price),
                'stock': p.stock,
                'is_available': p.is_available,
                'category': p.category.name if p.category else None,
            }
            for p in products_qs
        ]

        user_data = [
            {
                'id': u.id,
                'username': u.username,
                'email': u.email,
                'is_staff': u.is_staff,
                'is_superuser': u.is_superuser,
                'role': 'admin' if u.is_superuser else 'staff' if u.is_staff else 'customer',
                'order_count': u.order_count,
                'total_spent': float(u.total_spent),
                'date_joined': u.date_joined.isoformat(),
            }
            for u in customers_qs
        ]

        return Response(
            {
                'success': True,
                'message': 'Admin dashboard data fetched successfully.',
                'statistics': statistics,
                'revenue_analytics': {
                    'daily_revenue': float(daily_revenue),
                    'weekly_revenue': float(weekly_revenue),
                    'monthly_revenue': float(monthly_revenue),
                    'yearly_revenue': float(yearly_revenue),
                    'revenue_by_month': revenue_by_month,
                    'revenue_by_date': revenue_by_date,
                },
                'order_analytics': {
                    'status_breakdown': status_counts,
                    'recent_orders': order_data[:10],
                },
                'product_analytics': {
                    'total_products': products_qs.count(),
                    'available_products': products_qs.filter(is_available=True, stock__gt=0).count(),
                    'out_of_stock_products': products_qs.filter(stock=0).count(),
                    'low_stock_products': products_qs.filter(
                        stock__gt=0, stock__lte=LOW_STOCK_THRESHOLD
                    ).count(),
                    'best_selling_products': best_selling_products,
                },
                'customer_analytics': {
                    'total_customers': customers_qs.count(),
                    'new_customers': customers_qs.filter(date_joined__gte=thirty_days_ago).count(),
                    'recent_customers': user_data[:10],
                },
                'category_analytics': {
                    'total_categories': categories_qs.count(),
                    'categories': category_data,
                },
                'orders': order_data,
                'products': product_data,
                'categories': category_data,
                'users': user_data,
            },
            status=status.HTTP_200_OK,
        )


class AdminDashboardSalesView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request):
        period = request.query_params.get('period', 'monthly')
        paid_orders = get_paid_orders_queryset()

        if period == 'daily':
            rows = (
                paid_orders.annotate(label=TruncDate('created_at'))
                .values('label')
                .annotate(
                    revenue=Coalesce(Sum('total_amount'), Value(Decimal('0.00'))),
                    orders=Count('id'),
                )
                .order_by('label')
            )
            data = [
                {
                    'period': r['label'].isoformat(),
                    'revenue': float(r['revenue']),
                    'orders': r['orders'],
                }
                for r in rows
            ]
        else:
            rows = (
                paid_orders.annotate(label=TruncMonth('created_at'))
                .values('label')
                .annotate(
                    revenue=Coalesce(Sum('total_amount'), Value(Decimal('0.00'))),
                    orders=Count('id'),
                )
                .order_by('label')
            )
            data = [
                {
                    'period': r['label'].strftime('%Y-%m'),
                    'revenue': float(r['revenue']),
                    'orders': r['orders'],
                }
                for r in rows
            ]

        return Response({'success': True, 'period': period, 'sales': data})


class AdminRecentOrdersView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request):
        orders = (
            Order.objects.select_related('user')
            .prefetch_related('items')
            .order_by('-created_at')[:10]
        )
        return Response(
            {
                'success': True,
                'orders': AdminOrderSerializer(orders, many=True).data,
            }
        )


# ==========================================
# 3. ADMIN PRODUCT MANAGEMENT
# ==========================================

class AdminProductListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminProductSerializer
    pagination_class = AdminPagination
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['name', 'description', 'category__name']
    ordering_fields = ['id', 'price', 'stock', 'created_at', 'name']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = Product.objects.select_related('category').all()
        category = self.request.query_params.get('category')
        if category:
            if category.isdigit():
                qs = qs.filter(category_id=int(category))
            else:
                qs = qs.filter(category__name__iexact=category)
        stock_filter = self.request.query_params.get('stock')
        if stock_filter == 'low':
            qs = qs.filter(stock__gt=0, stock__lte=LOW_STOCK_THRESHOLD)
        elif stock_filter == 'out':
            qs = qs.filter(stock=0)
        return qs


class AdminProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminProductSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Product.objects.select_related('category').all()


class AdminProductStockUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def patch(self, request, pk):
        serializer = AdminStockUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            product = get_object_or_404(Product.objects.select_for_update(), pk=pk)
            product.stock = serializer.validated_data['stock']
            if 'is_available' in serializer.validated_data:
                product.is_available = serializer.validated_data['is_available']
            else:
                product.is_available = product.stock > 0
            product.save(update_fields=['stock', 'is_available', 'updated_at'])

        return Response(
            {
                'success': True,
                'message': 'Stock updated successfully.',
                'product': AdminProductSerializer(
                    product, context={'request': request}
                ).data,
            }
        )


# ==========================================
# 4. ADMIN CATEGORY MANAGEMENT
# ==========================================

class AdminCategoryListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminCategorySerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Category.objects.annotate(product_count=Count('products')).order_by('name')


class AdminCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminCategorySerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Category.objects.annotate(product_count=Count('products')).all()


# ==========================================
# 5. ADMIN ORDER MANAGEMENT
# ==========================================

class AdminOrderListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminOrderSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['order_id', 'full_name', 'email', 'phone', 'user__username']
    ordering_fields = ['created_at', 'total_amount', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        qs = Order.objects.select_related('user').prefetch_related('items').all()
        order_status = self.request.query_params.get('status')
        if order_status:
            qs = qs.filter(status__iexact=order_status)
        payment_status = self.request.query_params.get('payment_status')
        if payment_status:
            qs = qs.filter(payment_status__iexact=payment_status)
        return qs


class AdminOrderDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminOrderSerializer
    queryset = Order.objects.select_related('user').prefetch_related('items').all()


class AdminOrderStatusUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def patch(self, request, pk):
        serializer = AdminOrderStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            order = get_object_or_404(Order.objects.select_for_update(), pk=pk)
            order.status = serializer.validated_data['status']
            update_fields = ['status', 'updated_at']
            if 'payment_status' in serializer.validated_data:
                order.payment_status = serializer.validated_data['payment_status']
                update_fields.append('payment_status')
            order.save(update_fields=update_fields)

        return Response(
            {
                'success': True,
                'message': 'Order status updated successfully.',
                'order': AdminOrderSerializer(order).data,
            }
        )


# ==========================================
# 6. ADMIN CUSTOMER MANAGEMENT
# ==========================================

class AdminCustomerListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]
    serializer_class = AdminCustomerSerializer
    pagination_class = AdminPagination
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['username', 'email']
    ordering_fields = ['date_joined', 'username', 'order_count', 'total_spent']
    ordering = ['-date_joined']

    def get_queryset(self):
        return (
            User.objects.filter(is_staff=False, is_superuser=False)
            .select_related('profile')
            .annotate(
                order_count=Count('orders', distinct=True),
                total_spent=Coalesce(
                    Sum(
                        'orders__total_amount',
                        filter=Q(orders__payment_status='paid')
                        & ~Q(orders__status='cancelled'),
                    ),
                    Value(Decimal('0.00')),
                ),
            )
        )


class AdminCustomerDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request, pk):
        customer = get_object_or_404(
            User.objects.filter(is_staff=False, is_superuser=False)
            .select_related('profile')
            .annotate(
                order_count=Count('orders', distinct=True),
                total_spent=Coalesce(
                    Sum(
                        'orders__total_amount',
                        filter=Q(orders__payment_status='paid')
                        & ~Q(orders__status='cancelled'),
                    ),
                    Value(Decimal('0.00')),
                ),
            ),
            pk=pk,
        )
        orders = (
            Order.objects.filter(user=customer)
            .prefetch_related('items')
            .order_by('-created_at')
        )
        return Response(
            {
                'success': True,
                'customer': AdminCustomerSerializer(customer).data,
                'orders': AdminOrderSerializer(orders, many=True).data,
            }
        )

    def patch(self, request, pk):
        customer = get_object_or_404(
            User.objects.filter(is_staff=False, is_superuser=False),
            pk=pk,
        )
        is_active = request.data.get('is_active')
        if is_active is not None:
            customer.is_active = bool(is_active)
            customer.save(update_fields=['is_active'])
        return Response(
            {
                'success': True,
                'customer': AdminCustomerSerializer(customer).data,
            }
        )


# ==========================================
# 7. ADMIN INVENTORY MANAGEMENT
# ==========================================

class AdminInventoryListView(APIView):
    permission_classes = [IsAuthenticated, IsAdminOrStaff]

    def get(self, request):
        products = Product.objects.select_related('category').order_by('stock', 'name')
        low_stock = products.filter(stock__gt=0, stock__lte=LOW_STOCK_THRESHOLD)
        out_of_stock = products.filter(stock=0)

        return Response(
            {
                'success': True,
                'low_stock_threshold': LOW_STOCK_THRESHOLD,
                'counts': {
                    'total': products.count(),
                    'low_stock': low_stock.count(),
                    'out_of_stock': out_of_stock.count(),
                },
                'products': AdminProductSerializer(
                    products, many=True, context={'request': request}
                ).data,
                'low_stock_alerts': AdminProductSerializer(
                    low_stock, many=True, context={'request': request}
                ).data,
                'out_of_stock_alerts': AdminProductSerializer(
                    out_of_stock, many=True, context={'request': request}
                ).data,
            }
        )
