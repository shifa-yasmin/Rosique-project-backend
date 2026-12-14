from django.contrib import admin

# Register your models here.

from django.contrib import admin
from .models import Order, OrderItem, Payment


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = (
        'product',
        'product_name',
        'product_price',
        'quantity',
        'subtotal',
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    list_display = (
        'order_id',
        'user',
        'full_name',
        'total_amount',
        'status',
        'created_at',
    )

    list_filter = ('status', 'created_at')
    search_fields = (
        'order_id',
        'full_name',
        'email',
        'phone',
    )

    readonly_fields = (
        'order_id',
        'subtotal',
        'shipping_charge',
        'total_amount',
        'created_at',
        'updated_at',
    )

    inlines = [OrderItemInline]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'order',
        'razorpay_order_id',
        'razorpay_payment_id',
        'amount',
        'currency',
        'status',
        'created_at',
    )
    list_filter = ('status', 'currency', 'created_at')
    search_fields = (
        'order__order_id',
        'razorpay_order_id',
        'razorpay_payment_id',
    )
    readonly_fields = (
        'order',
        'razorpay_order_id',
        'razorpay_payment_id',
        'amount',
        'currency',
        'created_at',
        'updated_at',
    )
