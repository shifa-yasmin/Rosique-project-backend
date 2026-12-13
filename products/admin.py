from django.contrib import admin

# Register your models here.

from django.contrib import admin
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'created_at')
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'name',
        'category',
        'price',
        'stock',
        'is_available',
    )

    list_filter = (
        'category',
        'is_available',
    )

    search_fields = ('name', 'description')

    ordering = ('-created_at',)
