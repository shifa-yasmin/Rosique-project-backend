
from rest_framework import serializers
from .models import WishlistItem


class WishlistItemSerializer(serializers.ModelSerializer):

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
        model = WishlistItem

        fields = [
            "id",
            "product",
            "product_name",
            "product_price",
            "product_image",
            "category",
            "stock",
            "is_available",
            "created_at",
        ]

        read_only_fields = fields

    def get_product_image(self, obj):
        request = self.context.get("request")

        if obj.product.image:
            image_url = obj.product.image.url

            if request:
                return request.build_absolute_uri(image_url)

            return image_url

        return None
