"""
URL configuration for config project.
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
urlpatterns = [
    path('admin/', admin.site.urls),

    # Authentication APIs
    path('api/', include('accounts.urls')),

    # JWT Token Refresh
    path(
        'api/token/refresh/',
        TokenRefreshView.as_view(),
        name='token_refresh'
    ),

    # Product APIs
    path('api/', include('products.urls')),

    # Cart APIs
    path('api/', include('cart.urls')),

    # Wishlist APIs
    path('api/', include('wishlist.urls')),

    # Order and Razorpay Payment APIs
    path('api/orders/', include('orders.urls')),
    path('api/admin/', include('admin_dashboard.urls')),

    # API Schema & Swagger Docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]


if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )