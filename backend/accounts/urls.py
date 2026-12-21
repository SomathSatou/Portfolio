"""URLs de l'app accounts — authentification unifiée."""
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .authz import (
    AuthzCheckView,
    CsrfTokenView,
    SessionLoginView,
    SessionLogoutView,
)
from .views import (
    AccountAvatarView,
    LoginView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
    ResendVerificationEmailView,
    VerifyEmailView,
)

urlpatterns = [
    path('register/', RegisterView.as_view(), name='auth-register'),
    path('verify-email/', VerifyEmailView.as_view(), name='auth-verify-email'),
    path('resend-verification/', ResendVerificationEmailView.as_view(), name='auth-resend-verification'),
    path('login/', LoginView.as_view(), name='auth-login'),
    path('refresh/', TokenRefreshView.as_view(), name='auth-refresh'),
    path('me/', MeView.as_view(), name='auth-me'),
    path('me/avatar/', AccountAvatarView.as_view(), name='auth-me-avatar'),
    path('password-reset/', PasswordResetRequestView.as_view(), name='auth-password-reset'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='auth-password-reset-confirm'),
    path('session/login/', SessionLoginView.as_view(), name='auth-session-login'),
    path('session/logout/', SessionLogoutView.as_view(), name='auth-session-logout'),
    path('csrf/', CsrfTokenView.as_view(), name='auth-csrf'),
    path('check/', AuthzCheckView.as_view(), name='auth-check'),
]
