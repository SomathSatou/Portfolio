"""Endpoints infra : santé publique + MCP (JSON-RPC, Bearer par client)."""
import json
import logging

from django.db import connections
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .clients import authenticate, tool_allowed
from .tools import TOOLS

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = '2025-06-18'
SERVER_INFO = {'name': 'automia-infra', 'version': '1.0.0'}


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR', '')


def _log_call(client_id, method, tool, arguments, result_status, ip):
    try:
        with connections['audit'].cursor() as cur:
            cur.execute(
                'INSERT INTO mcp_calls (client_id, method, tool, arguments, '
                'result_status, called_at, ip) VALUES (?,?,?,?,?,?,?)',
                (client_id, method, tool,
                 json.dumps(arguments)[:2000] if arguments else None,
                 result_status, timezone.now().isoformat(), ip))
    except Exception as exc:
        logger.warning('mcp audit log KO: %r', exc)


def _rpc_error(rid, code, message):
    return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': code, 'message': message}}


def _rpc_result(rid, result):
    return {'jsonrpc': '2.0', 'id': rid, 'result': result}


class McpView(APIView):
    """Endpoint MCP streamable-HTTP (JSON-RPC 2.0 sur POST).

    Auth : `Authorization: Bearer <token>` — tokens par client dans
    mcp-clients.yaml (sha256), whitelist d'outils par client.
    Chaque appel est loggé dans audit.db (table mcp_calls).
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        auth = request.headers.get('Authorization', '')
        token = auth[7:] if auth.startswith('Bearer ') else ''
        client = authenticate(token)
        if client is None:
            return Response({'detail': 'Bearer token invalide.'},
                            status=status.HTTP_401_UNAUTHORIZED)
        client_id = client['id']
        ip = _client_ip(request)

        payload = request.data
        if not isinstance(payload, dict):
            _log_call(client_id, None, None, None, 'parse_error', ip)
            return Response(_rpc_error(None, -32700, 'Parse error'),
                            status=status.HTTP_400_BAD_REQUEST)

        method = payload.get('method', '')
        rid = payload.get('id')
        params = payload.get('params') or {}

        if method == 'ping':
            _log_call(client_id, method, None, None, 'ok', ip)
            return Response(_rpc_result(rid, {}))
        if method == 'initialize':
            _log_call(client_id, method, None, None, 'ok', ip)
            return Response(_rpc_result(rid, {
                'protocolVersion': PROTOCOL_VERSION,
                'capabilities': {'tools': {}},
                'serverInfo': SERVER_INFO,
            }))
        if method.startswith('notifications/'):
            _log_call(client_id, method, None, None, 'ok', ip)
            return Response(status=status.HTTP_202_ACCEPTED)
        if method == 'tools/list':
            allowed = [
                {'name': name,
                 'description': spec['description'],
                 'inputSchema': spec['inputSchema']}
                for name, spec in TOOLS.items()
                if tool_allowed(client, name)
            ]
            _log_call(client_id, method, None, None, 'ok', ip)
            return Response(_rpc_result(rid, {'tools': allowed}))
        if method == 'tools/call':
            name = str(params.get('name', ''))
            arguments = params.get('arguments') or {}
            spec = TOOLS.get(name)
            if spec is None:
                _log_call(client_id, method, name, arguments, 'unknown_tool', ip)
                return Response(
                    _rpc_error(rid, -32602, f'outil inconnu: {name}'))
            if not tool_allowed(client, name):
                _log_call(client_id, method, name, arguments, 'forbidden', ip)
                return Response(
                    _rpc_error(rid, -32600, f'outil non autorisé pour ce token: {name}'))
            try:
                result = spec['fn'](arguments)
                _log_call(client_id, method, name, arguments, 'ok', ip)
            except Exception as exc:
                logger.exception('mcp tool %s KO', name)
                _log_call(client_id, method, name, arguments, 'error', ip)
                return Response(_rpc_result(rid, {
                    'content': [{'type': 'text', 'text': f'erreur: {exc!r}'}],
                    'isError': True,
                }))
            return Response(_rpc_result(rid, {
                'content': [{'type': 'text',
                             'text': json.dumps(result, ensure_ascii=False,
                                                default=str)}],
            }))
        _log_call(client_id, method, None, None, 'unknown_method', ip)
        return Response(_rpc_error(rid, -32601, f'Method not found: {method}'))


class InfraHealthView(APIView):
    """GET /api/infra/health/ — santé publique minimale (JSON)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        payload = {}
        try:
            with connections['audit'].cursor() as cur:
                row = cur.execute(
                    'SELECT payload FROM host_health ORDER BY id DESC LIMIT 1'
                ).fetchone()
            if row:
                payload = json.loads(row[0])
        except Exception:
            pass
        services = payload.get('services') or {}
        down = [k for k, v in services.items() if v != 'active']
        disk_use = None
        disk = payload.get('disk') or ''
        for line in disk.splitlines():
            if '/' in line:
                parts = line.split()
                if len(parts) >= 5 and parts[4].endswith('%'):
                    disk_use = parts[4]
        return Response({
            'status': 'degraded' if down else 'ok',
            'collected_at': payload.get('collected_at'),
            'services': services,
            'services_down': down,
            'disk_use': disk_use,
            'load': (payload.get('load') or '').split()[:3],
            'uptime': payload.get('uptime'),
            'mcp': '/api/infra/mcp/ — Bearer token requis',
        })
