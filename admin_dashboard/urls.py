from django.urls import path
from .views import (
    AdminLoginView,
    AdminLogoutView,
    AdminProfileView,
    AdminDashboardView,
    AdminDashboardSalesView,
    AdminRecentOrdersView,
    AdminProductListCreateView,
    AdminProductDetailView,
    AdminProductStockUpdateView,
    AdminCategoryListCreateView,
    AdminCategoryDetailView,
    AdminOrderListView,
    AdminOrderDetailView,
    AdminOrderStatusUpdateView,
    AdminCustomerListView,
    AdminCustomerDetailView,
    AdminInventoryListView,
    AdminPaymentListView,
    AdminPaymentDetailView,
    AdminPaymentAnalyticsView,
    AdminReportsView,
)

urlpatterns = [
    # Admin Authentication
    path('login/', AdminLoginView.as_view(), name='admin-login'),
    path('logout/', AdminLogoutView.as_view(), name='admin-logout'),
    path('profile/', AdminProfileView.as_view(), name='admin-profile'),

    # Dashboard Analytics
    path('dashboard/', AdminDashboardView.as_view(), name='admin-dashboard'),
    path('dashboard/sales/', AdminDashboardSalesView.as_view(), name='admin-dashboard-sales'),
    path('dashboard/recent-orders/', AdminRecentOrdersView.as_view(), name='admin-recent-orders'),

    # Product Management
    path('products/', AdminProductListCreateView.as_view(), name='admin-product-list'),
    path('products/<int:pk>/', AdminProductDetailView.as_view(), name='admin-product-detail'),
    path('products/<int:pk>/stock/', AdminProductStockUpdateView.as_view(), name='admin-product-stock'),

    # Category Management
    path('categories/', AdminCategoryListCreateView.as_view(), name='admin-category-list'),
    path('categories/<int:pk>/', AdminCategoryDetailView.as_view(), name='admin-category-detail'),

    # Order Management
    path('orders/', AdminOrderListView.as_view(), name='admin-order-list'),
    path('orders/<int:pk>/', AdminOrderDetailView.as_view(), name='admin-order-detail'),
    path('orders/<int:pk>/status/', AdminOrderStatusUpdateView.as_view(), name='admin-order-status'),

    # Customer Management
    path('customers/', AdminCustomerListView.as_view(), name='admin-customer-list'),
    path('customers/<int:pk>/', AdminCustomerDetailView.as_view(), name='admin-customer-detail'),

    # Inventory Management
    path('inventory/', AdminInventoryListView.as_view(), name='admin-inventory'),
    path('inventory/<int:pk>/', AdminProductStockUpdateView.as_view(), name='admin-inventory-update'),

    # Payment Management
    path('payments/', AdminPaymentListView.as_view(), name='admin-payment-list'),
    path('payments/analytics/', AdminPaymentAnalyticsView.as_view(), name='admin-payment-analytics'),
    path('payments/<int:pk>/', AdminPaymentDetailView.as_view(), name='admin-payment-detail'),

    # Reports
    path('reports/', AdminReportsView.as_view(), name='admin-reports'),
]
