from decimal import Decimal
from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from products.models import Category, Product
from orders.models import Order, OrderItem, Payment

User = get_user_model()
class AdminLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs):
        email = attrs.get('email')
        password = attrs.get('password')

        users = User.objects.filter(
            email__iexact=email,
            is_active=True,
        )

        if users.count() != 1:
            raise serializers.ValidationError('Invalid admin email or password.')

        user = users.first()

        if not user.check_password(password):
            raise serializers.ValidationError('Invalid admin email or password.')

        if not (user.is_superuser or user.is_staff):
            raise serializers.ValidationError('Only admin or staff can login here.')

        refresh = RefreshToken.for_user(user)

        return {
            'user': user,
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }

class AdminLogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

class AdminProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'is_staff',
            'is_superuser',
            'is_active',
            'role',
        ]

    def get_role(self, obj):
        if obj.is_superuser:
            return 'admin'
        if obj.is_staff:
            return 'staff'
        return 'customer'


class AdminCategorySerializer(serializers.ModelSerializer):
    image = serializers.ImageField(required=False, allow_null=True)
    product_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = ['id', 'name', 'image', 'product_count', 'created_at']
        read_only_fields = ['id', 'product_count', 'created_at']

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Category name is required.')
        return cleaned

class AdminProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = Product
        fields = [
            'id',
            'category',
            'category_name',
            'name',
            'description',
            'price',
            'image',
            'stock',
            'is_available',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'category_name', 'created_at', 'updated_at']

    def validate_price(self, value):
        if value < Decimal('0.00'):
            raise serializers.ValidationError('Price cannot be negative.')
        return value

    def validate_stock(self, value):
        if value < 0:
            raise serializers.ValidationError('Stock cannot be negative.')
        return value


class AdminStockUpdateSerializer(serializers.Serializer):
    stock = serializers.IntegerField(min_value=0)
    is_available = serializers.BooleanField(required=False)


class AdminOrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            'id',
            'product',
            'product_name',
            'product_price',
            'quantity',
            'subtotal',
        ]
        read_only_fields = fields


class AdminPaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_id', read_only=True)
    customer_name = serializers.CharField(source='order.full_name', read_only=True)
    customer_email = serializers.EmailField(source='order.email', read_only=True)
    payment_method = serializers.CharField(source='order.payment_method', read_only=True)
    order_payment_status = serializers.CharField(source='order.payment_status', read_only=True)
    order_status = serializers.CharField(source='order.status', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id',
            'order',
            'order_number',
            'customer_name',
            'customer_email',
            'payment_method',
            'order_payment_status',
            'order_status',
            'razorpay_order_id',
            'razorpay_payment_id',
            'amount',
            'currency',
            'status',
            'failure_code',
            'failure_description',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AdminOrderSerializer(serializers.ModelSerializer):
    items = AdminOrderItemSerializer(many=True, read_only=True)
    customer_username = serializers.CharField(source='user.username', read_only=True)
    customer_email = serializers.EmailField(source='user.email', read_only=True)

    class Meta:
        model = Order
        fields = [
            'id',
            'order_id',
            'user',
            'customer_username',
            'customer_email',
            'full_name',
            'email',
            'phone',
            'address',
            'city',
            'state',
            'pincode',
            'country',
            'items',
            'subtotal',
            'shipping_charge',
            'discount',
            'total_amount',
            'payment_method',
            'payment_status',
            'status',
            'stock_deducted',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AdminPaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source='order.order_id', read_only=True)
    customer_name = serializers.CharField(source='order.full_name', read_only=True)
    customer_email = serializers.EmailField(source='order.email', read_only=True)
    payment_method = serializers.CharField(source='order.payment_method', read_only=True)
    order_payment_status = serializers.CharField(source='order.payment_status', read_only=True)
    order_status = serializers.CharField(source='order.status', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id',
            'order',
            'order_number',
            'customer_name',
            'customer_email',
            'payment_method',
            'order_payment_status',
            'order_status',
            'razorpay_order_id',
            'razorpay_payment_id',
            'amount',
            'currency',
            'status',
            'failure_code',
            'failure_description',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class AdminOrderStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Order.STATUS_CHOICES)
    payment_status = serializers.ChoiceField(
        choices=Order.PAYMENT_STATUS_CHOICES,
        required=False,
    )


class AdminCustomerSerializer(serializers.ModelSerializer):
    phone = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()
    order_count = serializers.IntegerField(read_only=True, default=0)
    total_spent = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
        default=Decimal('0.00'),
    )

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'phone',
            'is_active',
            'is_staff',
            'is_superuser',
            'role',
            'order_count',
            'total_spent',
            'date_joined',
        ]
        read_only_fields = fields

    def get_phone(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.phone if profile else ''

    def get_role(self, obj):
        if obj.is_superuser:
            return 'admin'
        if obj.is_staff:
            return 'staff'
        return 'customer'
