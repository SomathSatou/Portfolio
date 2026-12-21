"""Gate d'autorisation inter-applications (nginx auth_request).

Endpoints :
- POST   /api/auth/session/login/   — ouvre une session Django (cookie sessionid)
- POST   /api/auth/session/logout/  — ferme la session
- GET    /api/auth/csrf/            — dépose le cookie csrftoken
- GET    /api/auth/check/           — vérification interne pour nginx auth_request
- GET    /interdit/                 — page « vous n'êtes pas autorisé »

Le cookie `sessionid` doit avoir `SESSION_COOKIE_DOMAIN=.automia.org` en prod
pour être transmis par le navigateur à tous les sous-domaines protégés.
nginx relaie alors l'en-tête Cookie au backend dans sa sous-requête auth_request.
"""
import logging

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Application
from .serializers import MeSerializer

logger = logging.getLogger(__name__)


class CsrfExemptSessionAuthentication(SessionAuthentication):
    """Session sans contrôle CSRF — réservée au logout/check internes."""

    def enforce_csrf(self, request):
        return


def _user_from_email(email):
    return User.objects.filter(email__iexact=email).order_by('id').first()


def _is_allowed(user, app):
    if user.is_staff or user.is_superuser:
        return True
    return app.users.filter(pk=user.pk).exists()


class SessionLoginView(APIView):
    """Login par email + mot de passe → session Django (cookie `sessionid`).

    POST /api/auth/session/login/  { email, password }
    Réponse : même payload que MeView + la liste des applications autorisées.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        email = request.data.get('email', '').strip()
        password = request.data.get('password', '')
        ip = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() \
            or request.META.get('REMOTE_ADDR', '')

        user_obj = _user_from_email(email)
        if user_obj is None:
            logger.warning('Session login refusé (email inconnu) email=%s ip=%s', email, ip)
            return Response({'detail': 'Identifiants invalides.'}, status=status.HTTP_401_UNAUTHORIZED)
        if not user_obj.is_active:
            return Response(
                {'detail': 'Veuillez confirmer votre email avant de vous connecter.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        user = authenticate(request, username=user_obj.username, password=password)
        if user is None:
            logger.warning('Session login refusé (mot de passe) user=%s ip=%s', user_obj.username, ip)
            return Response({'detail': 'Identifiants invalides.'}, status=status.HTTP_401_UNAUTHORIZED)

        login(request, user)
        return Response(MeSerializer(user, context={'request': request}).data)


class SessionLogoutView(APIView):
    """POST /api/auth/session/logout/ — termine la session Django."""

    authentication_classes = [CsrfExemptSessionAuthentication]
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CsrfTokenView(APIView):
    """GET /api/auth/csrf/ — force le dépôt du cookie `csrftoken`."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({'detail': 'ok'})


class AuthzCheckView(APIView):
    """GET /api/auth/check/ — endpoint interne pour nginx `auth_request`.

    nginx appelle cette vue avec l'en-tête `X-App: <slug>` (défini par vhost)
    et relaie le Cookie de la requête originale. Codes de retour :
      204 — autorisé (app non protégée, ou utilisateur autorisé)
      401 — non authentifié
      403 — authentifié mais non autorisé
      404 — application inconnue (mauvaise config du vhost)
    """

    authentication_classes = [CsrfExemptSessionAuthentication]
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        slug = request.headers.get('X-App', '')
        app = Application.objects.filter(slug=slug, active=True).first()
        if app is None:
            logger.error('authz check : application inconnue slug=%r', slug)
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not app.protected:
            return Response(status=status.HTTP_204_NO_CONTENT)
        user = request.user
        if not user.is_authenticated:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        if _is_allowed(user, app):
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(status=status.HTTP_403_FORBIDDEN)


_DENIED_PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>Accès refusé — AutomIA</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font-family:Inter,system-ui,sans-serif;background:#14141c;color:#e6e6f0}
.c{max-width:30rem;padding:2rem;text-align:center}
h1{color:#a976c3;font-size:1.5rem;margin:.4rem 0}
p{color:#9a9ab0;line-height:1.6}
a{color:#a0de59}
.logo{font-size:3rem}
</style></head><body><div class="c">
<div class="logo">&#128046;</div>
<h1>Vous n'&ecirc;tes pas autoris&eacute; &agrave; acc&eacute;der &agrave; cette page</h1>
<p>Cette solution demande une autorisation explicite.<br>
Si vous pensez qu'il s'agit d'une erreur, contactez l'administrateur.</p>
<p><a href="https://automia.org">&larr; automia.org</a></p>
</div></body></html>"""


def authz_denied(request):
    """Page d'interdiction servie par nginx en `error_page 403`."""
    return HttpResponse(_DENIED_PAGE, status=403, content_type='text/html; charset=utf-8')
