"""Registre des clients MCP : Bearer token (sha256) + whitelist d'outils.

Fichier : <repo>/mcp-clients.yaml (env MCP_CLIENTS_FILE)
Format :
  clients:
    - id: jarvis
      token_sha256: "abcd..."
      tools: [list_services, health]    # ou ["*"]
"""
import hashlib
import os
from functools import lru_cache
from pathlib import Path

import yaml
from django.conf import settings


def _clients_file():
    return Path(os.getenv(
        'MCP_CLIENTS_FILE',
        str(Path(settings.BASE_DIR).parent / 'mcp-clients.yaml')))


@lru_cache(maxsize=1)
def _load():
    path = _clients_file()
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    return {c['id']: c for c in data.get('clients', []) if 'id' in c}


def reload_clients():
    _load.cache_clear()


def authenticate(token):
    """Résout le Bearer token -> dict client {id, tools} ou None."""
    if not token:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    for client in _load().values():
        if client.get('token_sha256') == digest:
            return client
    return None


def tool_allowed(client, tool_name):
    tools = client.get('tools') or []
    return '*' in tools or tool_name in tools
