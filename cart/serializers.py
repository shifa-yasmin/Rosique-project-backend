
from rest_framework import serializers
from .models import Cart, CartItem


class AddToCartSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(
        min_value=1,
        default=1
    )


class UpdateCartItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)


class CartItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(
        source="product.name",
        read_only=True
    )

    product_price = serializers.DecimalField(
        source="product.price",
        max_digits=10,
        decimal_places=2,
        read_only=True
    )

    product_image = serializers.SerializerMethodField()
    subtotal = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True
    )

    stock = serializers.IntegerField(
        source="product.stock",
        read_only=True
    )

    category = serializers.CharField(
        source="product.category.name",
        read_only=True
    )

    is_available = serializers.BooleanField(
        source="product.is_available",
        read_only=True
    )

    class Meta:
        model = CartItem
        fields = [
            "id",
            "product",
            "product_name",
            "product_price",
            "product_image",
            "category",
            "stock",
            "is_available",
            "quantity",
            "subtotal",
        ]
        read_only_fields = [
            "id",
            "product",
            "product_name",
            "product_price",
            "product_image",
            "category",
            "stock",
            "is_available",
            "subtotal",
        ]

    def get_product_image(self, obj):
        if obj.product.image:
            request = self.context.get("request")
            image_url = obj.product.image.url

            if request:
                return request.build_absolute_uri(image_url)

            return image_url

        return None


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)

    total_items = serializers.IntegerField(read_only=True)
    total_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True
    )

    class Meta:
        model = Cart
        fields = [
            "id",
            "items",
            "total_items",
            "total_price",
            "created_at",
            "updated_at",
        ]
