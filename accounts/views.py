from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from .models import Address, UserProfile
from .serializers import (
    RegisterSerializer,
    EmailLoginSerializer,
    UserProfileSerializer,
    ProfileUpdateSerializer,
    AddressSerializer,
    ChangePasswordSerializer,
)


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        return Response({
            'message': 'Registration successful.',
            'user': UserProfileSerializer(user, context={'request': request}).data,
        }, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = EmailLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        return Response({
            'message': 'Login successful.',
            'tokens': serializer.validated_data,
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get('refresh')

        if not refresh_token:
            return Response({
                'error': 'Refresh token is required.'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            token = RefreshToken(refresh_token)
            token_user_id = token.get('user_id')

            if str(token_user_id) != str(request.user.id):
                return Response({
                    'error': 'Token does not belong to this user.'
                }, status=status.HTTP_403_FORBIDDEN)

            token.blacklist()

            return Response({
                'message': 'Logout successful.'
            }, status=status.HTTP_200_OK)

        except TokenError:
            return Response({
                'error': 'Invalid or expired refresh token.'
            }, status=status.HTTP_400_BAD_REQUEST)


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        UserProfile.objects.get_or_create(user=request.user)
        serializer = UserProfileSerializer(request.user, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        serializer = ProfileUpdateSerializer(
            instance=request.user,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({
            'message': 'Profile updated successfully.',
            'user': UserProfileSerializer(user, context={'request': request}).data,
        }, status=status.HTTP_200_OK)

    def put(self, request):
        serializer = ProfileUpdateSerializer(
            instance=request.user,
            data=request.data,
            partial=False,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({
            'message': 'Profile updated successfully.',
            'user': UserProfileSerializer(user, context={'request': request}).data,
        }, status=status.HTTP_200_OK)


class AddressListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        addresses = Address.objects.filter(user=request.user).order_by('-is_default', '-created_at')
        serializer = AddressSerializer(addresses, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = AddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            has_existing = Address.objects.filter(user=request.user).exists()
            is_default = serializer.validated_data.get('is_default', False) or not has_existing

            if is_default:
                Address.objects.filter(user=request.user, is_default=True).update(is_default=False)

            address = serializer.save(user=request.user, is_default=is_default)

        return Response(AddressSerializer(address).data, status=status.HTTP_201_CREATED)


class AddressDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, pk):
        return get_object_or_404(Address, pk=pk, user=request.user)

    def get(self, request, pk):
        address = self.get_object(request, pk)
        return Response(AddressSerializer(address).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        address = self.get_object(request, pk)
        serializer = AddressSerializer(address, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            is_default = serializer.validated_data.get('is_default')
            if is_default is True:
                Address.objects.filter(user=request.user, is_default=True).exclude(pk=address.pk).update(
                    is_default=False
                )
            updated = serializer.save()

        return Response(AddressSerializer(updated).data, status=status.HTTP_200_OK)

    def put(self, request, pk):
        address = self.get_object(request, pk)
        serializer = AddressSerializer(address, data=request.data, partial=False)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            is_default = serializer.validated_data.get('is_default', False)
            if is_default:
                Address.objects.filter(user=request.user, is_default=True).exclude(pk=address.pk).update(
                    is_default=False
                )
            updated = serializer.save()

        return Response(AddressSerializer(updated).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        address = self.get_object(request, pk)
        was_default = address.is_default
        with transaction.atomic():
            address.delete()
            if was_default:
                next_addr = Address.objects.filter(user=request.user).order_by('-created_at').first()
                if next_addr:
                    next_addr.is_default = True
                    next_addr.save(update_fields=['is_default'])

        return Response({'message': 'Address deleted successfully.'}, status=status.HTTP_200_OK)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)

        request.user.set_password(serializer.validated_data['new_password'])
        request.user.save(update_fields=['password'])

        return Response({'message': 'Password updated successfully.'}, status=status.HTTP_200_OK)
