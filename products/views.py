from django.shortcuts import render

# Create your views here.

from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.filters import SearchFilter, OrderingFilter

from django_filters.rest_framework import DjangoFilterBackend

from .models import Product, Category
from .serializers import ProductSerializer, CategorySerializer
from .filters import ProductFilter


class ProductListView(generics.ListAPIView):

    serializer_class = ProductSerializer
    permission_classes = [AllowAny]

    queryset = Product.objects.select_related(
        'category'
    ).filter(is_available=True)

    filter_backends = [
        DjangoFilterBackend,
        SearchFilter,
        OrderingFilter,
    ]

    filterset_class = ProductFilter

    search_fields = [
        'name',
        'description',
        'category__name',
    ]

    ordering_fields = [
        'price',
        'name',
        'created_at',
        'stock',
    ]

    ordering = ['-created_at']


class ProductDetailView(generics.RetrieveAPIView):

    queryset = Product.objects.select_related(
        'category'
    ).filter(is_available=True)

    serializer_class = ProductSerializer

    permission_classes = [AllowAny]


class CategoryListView(generics.ListAPIView):

    queryset = Category.objects.all().order_by('name')

    serializer_class = CategorySerializer

    permission_classes = [AllowAny]
