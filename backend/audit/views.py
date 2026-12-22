import ipaddress
import re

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

from .models import AuditBan, AuditCommand, AuditSession, AuthEvent, UnixAccount, UserRequest, WhitelistEntry
from .serializers import (
    AuditBanSerializer,
    AuditCommandSerializer,
    AuditSessionSerializer,
    AuthEventSerializer,
    UnixAccountSerializer,
    UserRequestSerializer,
    WhitelistSerializer,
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


class WhitelistListView(AuditUnavailableMixin, generics.ListAPIView):
    """Liste les entrées de whitelist actives + état du mode whitelist SSH."""

    permission_classes = [IsAdminOnly]
    serializer_class = WhitelistSerializer
    pagination_class = AuditPagination

    def get_queryset(self):
        return WhitelistEntry.objects.using('audit').filter(
            active=True).order_by('-created_at')


class WhitelistAddView(APIView):
    """Ajoute une IP/CIDR à la whitelist SSH, ou crée un lien knock."""

    permission_classes = [IsAdminOnly]

    def post(self, request):
        note = str(request.data.get('note', '')).strip()[:200]
        kind = request.data.get('kind', 'static')
        from django.db import connections
        if kind == 'knock':
            import secrets
            token = secrets.token_urlsafe(24)
            with connections['audit'].cursor() as cur:
                cur.execute(
                    "INSERT INTO whitelist (cidr, note, added_by, created_at, "
                    "kind, token) VALUES ('0.0.0.0/32', ?,?,?, 'knock', ?)",
                    (note, request.user.email, timezone.now().isoformat(),
                     token))
            return Response({
                'detail': f'Lien knock créé pour {note or "sans nom"}.',
                'token': token,
                'knock_url': f'https://audit.automia.org/api/audit/knock/{token}/',
            }, status=status.HTTP_201_CREATED)
        cidr = str(request.data.get('cidr', '')).strip()
        try:
            net = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            return Response({'detail': 'IP ou CIDR invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        with connections['audit'].cursor() as cur:
            cur.execute(
                'INSERT INTO whitelist (cidr, note, added_by, created_at) '
                'VALUES (?,?,?,?)',
                (str(net), note, request.user.email,
                 timezone.now().isoformat()))
        return Response({'detail': f'{net} ajouté à la whitelist.'},
                        status=status.HTTP_201_CREATED)


def _client_ip(request):
    """IP réelle du visiteur (derrière le reverse-proxy nginx)."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR', '')
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


class KnockView(APIView):
    """Knock self-whitelist : visite de l'URL → l'IP du visiteur suit l'entrée.

    Endpoint PUBLIC (pas de JWT) : le token dans l'URL fait office de secret.
    Permet à quelqu'un dont l'IP a changé de se re-whitelister lui-même
    depuis n'importe quel appareil — même sans accès SSH.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request, token):
        if not re.fullmatch(r'[A-Za-z0-9_\-]{20,64}', token or ''):
            return Response({'detail': 'knock invalide.'},
                            status=status.HTTP_404_NOT_FOUND)
        ip = _client_ip(request)
        if not ip:
            return Response({'detail': 'IP du visiteur indéterminée.'},
                            status=status.HTTP_400_BAD_REQUEST)
        # Le collecteur peut garder le lock SQLite pendant un gros cycle :
        # on retente plusieurs fois — le knock est le chemin de secours.
        from django.db import connections
        updated = 0
        for attempt in range(6):
            try:
                with connections['audit'].cursor() as cur:
                    updated = cur.execute(
                        "UPDATE whitelist SET cidr=?, last_knock_at=? "
                        "WHERE token=? AND active=1 AND kind='knock'",
                        (f'{ip}/32' if '.' in ip else f'{ip}/128',
                         timezone.now().isoformat(), token)).rowcount
                break
            except OperationalError:
                if attempt == 5:
                    raise
                import time as _t
                _t.sleep(3)
        if not updated:
            return Response({'detail': 'knock inconnu ou désactivé.'},
                            status=status.HTTP_404_NOT_FOUND)
        if ':' in ip:
            return Response({
                'detail': f'{ip} enregistrée. NB : le filtre SSH ne couvre que '
                          'IPv4 — en IPv6 le port 22 reste déjà accessible.',
                'ip': ip,
            })
        return Response({
            'detail': f'{ip} autorisée — SSH débloqué sous ~1 min.',
            'ip': ip,
        })


class WhitelistRemoveView(APIView):
    """Désactive une entrée de whitelist."""

    permission_classes = [IsAdminOnly]

    def post(self, request):
        try:
            entry_id = int(request.data.get('id'))
        except (TypeError, ValueError):
            return Response({'detail': 'id invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        updated = WhitelistEntry.objects.using('audit').filter(
            id=entry_id).update(active=False)
        if not updated:
            return Response({'detail': 'entrée introuvable.'},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({'detail': 'entrée retirée — effective sous ~1 min.'})


class WhitelistModeView(APIView):
    """Active/désactive le mode whitelist SSH (port 22 réservé aux IPs de confiance)."""

    permission_classes = [IsAdminOnly]

    def get(self, request):
        from django.db import connections
        with connections['audit'].cursor() as cur:
            row = cur.execute(
                "SELECT value FROM settings WHERE key='ssh_whitelist'"
            ).fetchone()
            allow_count = cur.execute(
                'SELECT count(*) FROM whitelist WHERE active=1').fetchone()[0]
        return Response({
            'mode': row[0] if row else 'off',
            'manual_entries': allow_count,
        })

    def post(self, request):
        mode = 'on' if request.data.get('mode') in ('on', True, '1') else 'off'
        if mode == 'on':
            manual = WhitelistEntry.objects.using('audit').filter(
                active=True).count()
            legit = AuditSession.objects.using('audit').values(
                'ip').distinct().count()
            if manual == 0 and legit == 0:
                return Response(
                    {'detail': 'Aucune IP de confiance connue — activation refusée.'},
                    status=status.HTTP_400_BAD_REQUEST)
        from django.db import connections
        with connections['audit'].cursor() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES "
                "('ssh_whitelist', ?)", (mode,))
        return Response({
            'detail': f'Mode whitelist SSH {"ACTIVÉ" if mode == "on" else "désactivé"} '
                      f'— appliqué sous ~1 min.',
            'mode': mode,
        })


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


class AccountListView(APIView):
    """Liste les comptes unix de l'hôte (inventaire du collecteur)."""

    permission_classes = [IsAdminOnly]

    def get(self, request):
        try:
            accounts = UnixAccount.objects.using('audit').all()
            return Response({
                'accounts': UnixAccountSerializer(accounts, many=True).data,
            })
        except OperationalError:
            return Response({'accounts': []})


PROTECTED_ACCOUNTS = {'root', 'www-data', 'wwwrun', 'daemon', 'bin', 'sys',
                      'sync', 'games', 'man', 'lp', 'mail', 'news', 'uucp',
                      'proxy', 'backup', 'list', 'irc', 'nobody', 'systemd-network',
                      'systemd-resolve', 'systemd-timesync', 'messagebus', 'syslog',
                      'postfix', 'dovecot', 'dovenull', 'mysql', 'redis',
                      'portfolio-deploy', 'deploy'}


class AccountActionView(APIView):
    """Demande une action sur un compte unix : lock | unlock | reset_password.

    Insère une user_request traitée par le collecteur (~60 s).
    Garde-fous : pas d'action sur les comptes système/services critiques.
    """

    permission_classes = [IsAdminOnly]

    def post(self, request):
        username = str(request.data.get('username', '')).strip()
        action = str(request.data.get('action', '')).strip()
        if action not in ('lock', 'unlock', 'reset_password'):
            return Response({'detail': 'Action invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', username):
            return Response({'detail': 'Nom de compte invalide.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if username in PROTECTED_ACCOUNTS:
            return Response(
                {'detail': f'{username} est un compte protégé — action refusée.'},
                status=status.HTTP_409_CONFLICT)
        try:
            exists = UnixAccount.objects.using('audit').filter(
                username=username).exists()
        except OperationalError:
            exists = False
        if not exists:
            return Response({'detail': f'Compte {username} inconnu.'},
                            status=status.HTTP_404_NOT_FOUND)
        pending = UserRequest.objects.using('audit').filter(
            username=username, status='pending').exists()
        if pending:
            return Response(
                {'detail': 'Une demande est déjà en cours pour ce compte.'},
                status=status.HTTP_409_CONFLICT)
        from django.db import connections
        with connections['audit'].cursor() as cur:
            cur.execute(
                'INSERT INTO user_requests (username, action, requested_by, '
                "created_at) VALUES (?,?,?,?)",
                (username, action, request.user.email,
                 timezone.now().isoformat()))
        return Response(
            {'detail': f'{action} sur {username} demandé — appliqué sous ~1 min.'},
            status=status.HTTP_202_ACCEPTED)


class AccountRequestsView(APIView):
    """Dernières demandes d'actions sur les comptes (statuts + résultats)."""

    permission_classes = [IsAdminOnly]

    def get(self, request):
        try:
            reqs = UserRequest.objects.using('audit').all()[:30]
            return Response({
                'requests': UserRequestSerializer(reqs, many=True).data,
            })
        except OperationalError:
            return Response({'requests': []})
