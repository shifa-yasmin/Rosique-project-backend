import os
import re

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

from .models import UserProfile, Address

INDIAN_PHONE_REGEX = re.compile(r'^(?:\+91|0)?[6-9]\d{9}$')
INDIAN_PINCODE_REGEX = re.compile(r'^\d{6}$')
ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def normalize_phone(value):
    cleaned = re.sub(r'[\s\-()]', '', (value or '').strip())
    return cleaned


class RegisterSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=True)
    password = serializers.CharField(write_only=True, required=True)
    confirm_password = serializers.CharField(write_only=True, required=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password', 'confirm_password']
        read_only_fields = ['id']

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already registered.')
        return value

    def validate(self, attrs):
        if attrs['password'] != attrs['confirm_password']:
            raise serializers.ValidationError({
                'confirm_password': 'Passwords do not match.'
            })

        temporary_user = User(
            username=attrs['username'],
            email=attrs['email'],
        )
        try:
            validate_password(attrs['password'], user=temporary_user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'password': error.messages})

        return attrs

    def create(self, validated_data):
        validated_data.pop('confirm_password')
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
        )
        UserProfile.objects.get_or_create(user=user)
        return user


class EmailLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs['email'].strip()
        password = attrs['password']

        user = User.objects.filter(email__iexact=email).first()

        if user is None or not user.check_password(password):
            raise AuthenticationFailed('Invalid email or password.')

        if not user.is_active:
            raise AuthenticationFailed('This account is inactive.')

        refresh = RefreshToken.for_user(user)

        return {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }


class UserProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    profile_image = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(source='date_joined', read_only=True)

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'role',
            'phone',
            'profile_image',
            'created_at',
        ]

    def get_role(self, obj):
        if obj.is_superuser:
            return 'superadmin'
        if obj.is_staff:
            return 'admin'
        return 'customer'

    def get_phone(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.phone if profile else ''

    def get_profile_image(self, obj):
        profile = getattr(obj, 'profile', None)
        if not profile or not profile.profile_image:
            return None
        request = self.context.get('request')
        url = profile.profile_image.url
        return request.build_absolute_uri(url) if request else url


class ProfileUpdateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, required=False)
    email = serializers.EmailField(required=False)
    phone = serializers.CharField(max_length=15, required=False, allow_blank=True)
    profile_image = serializers.ImageField(required=False, allow_null=True)
    remove_image = serializers.BooleanField(required=False, default=False)

    def validate_username(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Username cannot be empty.')
        user = self.context['request'].user
        if User.objects.filter(username__iexact=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError('This username is already taken.')
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        user = self.context['request'].user
        if User.objects.filter(email__iexact=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError('This email is already registered.')
        return value

    def validate_phone(self, value):
        cleaned = normalize_phone(value)
        if cleaned and not INDIAN_PHONE_REGEX.match(cleaned):
            raise serializers.ValidationError(
                'Enter a valid 10-digit Indian mobile number.'
            )
        return cleaned

    def validate_profile_image(self, value):
        if value is None:
            return value
        ext = os.path.splitext(value.name)[1].lower()
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            raise serializers.ValidationError(
                'Unsupported image format. Please upload JPG, JPEG, PNG, or WEBP.'
            )
        if value.size > MAX_IMAGE_SIZE_BYTES:
            raise serializers.ValidationError(
                'Image file size must not exceed 5 MB.'
            )
        return value

    def update(self, instance, validated_data):
        profile, _ = UserProfile.objects.get_or_create(user=instance)

        user_fields_changed = []
        if 'username' in validated_data:
            instance.username = validated_data['username']
            user_fields_changed.append('username')
        if 'email' in validated_data:
            instance.email = validated_data['email']
            user_fields_changed.append('email')
        if user_fields_changed:
            instance.save(update_fields=user_fields_changed)

        if 'phone' in validated_data:
            profile.phone = validated_data['phone']

        if validated_data.get('remove_image'):
            if profile.profile_image:
                profile.profile_image.delete(save=False)
            profile.profile_image = None
        elif 'profile_image' in validated_data and validated_data['profile_image'] is not None:
            if profile.profile_image:
                profile.profile_image.delete(save=False)
            profile.profile_image = validated_data['profile_image']

        profile.save()
        return instance


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = [
            'id',
            'full_name',
            'phone',
            'address_line',
            'city',
            'state',
            'pincode',
            'is_default',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']

    def validate_full_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Full name is required.')
        return value

    def validate_phone(self, value):
        cleaned = normalize_phone(value)
        if not cleaned or not INDIAN_PHONE_REGEX.match(cleaned):
            raise serializers.ValidationError(
                'Enter a valid 10-digit Indian mobile number.'
            )
        return cleaned

    def validate_address_line(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Address line is required.')
        return value

    def validate_city(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('City is required.')
        return value

    def validate_state(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('State is required.')
        return value

    def validate_pincode(self, value):
        cleaned = (value or '').strip()
        if not INDIAN_PINCODE_REGEX.match(cleaned):
            raise serializers.ValidationError(
                'Enter a valid 6-digit Indian pincode.'
            )
        return cleaned


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, required=True)
    new_password = serializers.CharField(write_only=True, required=True)
    confirm_password = serializers.CharField(write_only=True, required=True)

    def validate_current_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value

    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({
                'confirm_password': 'New password and confirmation do not match.'
            })

        user = self.context['request'].user
        try:
            validate_password(attrs['new_password'], user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'new_password': error.messages})

        return attrs
