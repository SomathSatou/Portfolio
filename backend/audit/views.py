import ipaddress

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Count, Max
from django.db.utils import OperationalError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import generics, permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import AuditBan, AuditCommand, AuditSession, AuthEvent
from .serializers import (
    AuditBanSerializer,
    AuditCommandSerializer,
    AuditSessionSerializer,
    AuthEventSerializer,
)


class IsAdminOnly(permissions.BasePermission):
    """Accès réservé aux comptes staff/superuser."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_staff)


def _parse_dt(value):
    if not value:
        return None
    return parse_datetime(value)


class AuditLoginView(APIView):
    """Login réservé aux administrateurs : email + mot de passe → tokens JWT."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email', '').strip()
        password = request.data.get('password', '')

        user_obj = User.objects.filter(email__iexact=email).order_by('id').first()
        user = None
        if user_obj is not None:
            user = authenticate(request, username=user_obj.username, password=password)

        if user is None or not user.is_staff:
            return Response(
                {'detail': 'Accès refusé.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        refresh = RefreshToken.for_user(user)
        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': {'email': user.email, 'username': user.username},
        })


class AuditPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


class AuditUnavailableMixin:
    """Renvoie une liste vide si la base d'audit n'est pas encore prête."""

    def list(self, request, *args, **kwargs):
        try:
            return super().list(request, *args, **kwargs)
        except OperationalError:
            return Response({'count': 0, 'next': None, 'previous': None, 'results': [], 'detail': 'collecteur non démarré'})


class SessionListView(AuditUnavailableMixin, generics.ListAPIView):
    permission_classes = [IsAdminOnly]
    serializer_class = AuditSessionSerializer
    pagination_class = AuditPagination

    def get_queryset(self):
        qs = AuditSession.objects.using('audit').all()
        user = self.request.query_params.get('user')
        ip = self.request.query_params.get('ip')
        since = _parse_dt(self.request.query_params.get('from'))
        until = _parse_dt(self.request.query_params.get('to'))
        if user:
            qs = qs.filter(username=user)
        if ip:
            qs = qs.filter(ip__icontains=ip)
        if since:
            qs = qs.filter(login_at__gte=since)
        if until:
            qs = qs.filter(login_at__lte=until)
        return qs.order_by('-login_at')


class CommandListView(AuditUnavailableMixin, generics.ListAPIView):
    permission_classes = [IsAdminOnly]
    serializer_class = AuditCommandSerializer
    pagination_class = AuditPagination

    def get_queryset(self):
        qs = AuditCommand.objects.using('audit').all()
        user = self.request.query_params.get('user')
        q = self.request.query_params.get('q')
        source = self.request.query_params.get('source')
        since = _parse_dt(self.request.query_params.get('from'))
        until = _parse_dt(self.request.query_params.get('to'))
        if user:
            qs = qs.filter(username=user)
        if q:
            qs = qs.filter(command__icontains=q)
        if source:
            qs = qs.filter(source=source)
        if since:
            qs = qs.filter(executed_at__gte=since)
        if until:
            qs = qs.filter(executed_at__lte=until)
        return qs.order_by('-executed_at', '-id')


class AuthEventListView(AuditUnavailableMixin, generics.ListAPIView):
    permission_classes = [IsAdminOnly]
    serializer_class = AuthEventSerializer
    pagination_class = AuditPagination

    def get_queryset(self):
        qs = AuthEvent.objects.using('audit').all()
        event_type = self.request.query_params.get('type')
        user = self.request.query_params.get('user')
        ip = self.request.query_params.get('ip')
        if event_type:
            qs = qs.filter(event_type=event_type)
        if user:
            qs = qs.filter(username__icontains=user)
        if ip:
            qs = qs.filter(ip__icontains=ip)
        if self.request.query_params.get('exclude_banned') == '1':
            qs = qs.exclude(ip__in=AuditBan.objects.using('audit').filter(
                active=True).values('ip'))
        return qs.order_by('-occurred_at')


class AuditSummaryView(APIView):
    """Vue d'ensemble : stats par utilisateur, totaux, IPs récentes."""

    permission_classes = [IsAdminOnly]

    def get(self, request):
        try:
            sessions_by_user = (
                AuditSession.objects.using('audit')
                .values('username')
                .annotate(sessions=Count('id'), last_login=Max('login_at'))
                .order_by('-last_login')
            )
            commands_by_user = {
                row['username']: row['commands']
                for row in (
                    AuditCommand.objects.using('audit')
                    .values('username')
                    .annotate(commands=Count('id'))
                )
            }
            users = [
                {
                    'username': row['username'],
                    'sessions': row['sessions'],
                    'last_login': row['last_login'],
                    'commands': commands_by_user.get(row['username'], 0),
                }
                for row in sessions_by_user
            ]
            recent_ips = list(
                AuditSession.objects.using('audit')
                .exclude(ip__isnull=True)
                .exclude(ip='')
                .values('ip', 'geo_country', 'geo_city', 'label')
                .annotate(last_seen=Max('login_at'), count=Count('id'))
                .order_by('-last_seen')[:20]
            )
            failed_logins = AuthEvent.objects.using('audit').filter(
                event_type='failed_login'
            ).count()
            return Response({
                'users': users,
                'recent_ips': recent_ips,
                'total_sessions': AuditSession.objects.using('audit').count(),
                'total_commands': AuditCommand.objects.using('audit').count(),
                'failed_logins': failed_logins,
            })
        except OperationalError:
            return Response(
                {'detail': 'Base d\'audit indisponible — le collecteur n\'a pas encore tourné.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )


class BanListView(AuditUnavailableMixin, generics.ListAPIView):
    """Liste des bans (actifs par défaut, ?active=0 pour l'historique)."""

    permission_classes = [IsAdminOnly]
    serializer_class = AuditBanSerializer
    pagination_class = AuditPagination

    def get_queryset(self):
        qs = AuditBan.objects.using('audit').all()
        active = self.request.query_params.get('active', '1')
        qs = qs.filter(active=(active != '0'))
        source = self.request.query_params.get('source')
        ip = self.request.query_params.get('ip')
        if source:
            qs = qs.filter(source__icontains=source)
        if ip:
            qs = qs.filter(ip__icontains=ip)
        return qs.order_by('-created_at')


class BanCreateView(APIView):
    """Demande un ban : insère une ban_request traitée par le collecteur (~60 s)."""

    permission_classes = [IsAdminOnly]

    def post(self, request):
        ip = str(request.data.get('ip', '')).strip()
        reason = str(request.data.get('reason', '')).strip()[:300]
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return Response({'detail': 'IP invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not addr.is_global:
            return Response({'detail': 'IP privée/non routable — refusée.'},
                            status=status.HTTP_400_BAD_REQUEST)
        open_sessions = AuditSession.objects.using('audit').filter(
            ip=ip, logout_at__isnull=True).count()
        if open_sessions:
            return Response(
                {'detail': 'Session active depuis cette IP — ban refusé '
                           '(protection anti auto-blocage).'},
                status=status.HTTP_409_CONFLICT)
        from django.db import connections
        with connections['audit'].cursor() as cur:
            cur.execute(
                'INSERT INTO ban_requests (ip, action, requested_by, reason, '
                "created_at) VALUES (?,?,?,?,?)",
                (ip, 'ban', request.user.email, reason,
                 timezone.now().isoformat()))
        return Response({'detail': f'Ban de {ip} demandé — appliqué sous ~1 min.'},
                        status=status.HTTP_202_ACCEPTED)


class BanRemoveView(APIView):
    """Demande un déblocage d'IP."""

    permission_classes = [IsAdminOnly]

    def post(self, request):
        ip = str(request.data.get('ip', '')).strip()
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            return Response({'detail': 'IP invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        from django.db import connections
        with connections['audit'].cursor() as cur:
            cur.execute(
                'INSERT INTO ban_requests (ip, action, requested_by, created_at) '
                "VALUES (?,?,?,?)",
                (ip, 'unban', request.user.email, timezone.now().isoformat()))
        return Response({'detail': f'Déblocage de {ip} demandé — appliqué sous ~1 min.'},
                        status=status.HTTP_202_ACCEPTED)


class AuditUsersView(APIView):
    """Liste des utilisateurs observés (sessions + commandes)."""

    permission_classes = [IsAdminOnly]

    def get(self, request):
        try:
            users = set(
                AuditSession.objects.using('audit')
                .values_list('username', flat=True)
                .distinct()
            )
            users.update(
                AuditCommand.objects.using('audit')
                .values_list('username', flat=True)
                .distinct()
            )
            return Response({'users': sorted(users)})
        except OperationalError:
            return Response({'users': []})
