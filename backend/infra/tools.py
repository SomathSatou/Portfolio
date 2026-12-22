"""Outils MCP read-only exposés aux agents (contexte VPS automia)."""
import json
import os
from pathlib import Path

import yaml
from django.conf import settings

REPO_ROOT = Path(settings.BASE_DIR).parent

DOCS_WHITELIST = (
    'AGENTS.md', 'PIPELINE.md', 'README.md', 'services.yaml',
    'SKILLS.md', 'deploy.sh',
)


def _services():
    path = REPO_ROOT / 'services.yaml'
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding='utf-8')) or {}


def tool_list_services(_args):
    data = _services()
    out = []
    for section in ('applications', 'containers', 'host_services'):
        for item in data.get(section) or []:
            out.append({
                'type': section,
                'name': item.get('name'),
                'domain': item.get('domain'),
                'stack': item.get('stack'),
                'status': item.get('status'),
                'port': item.get('port'),
            })
    return {'services': out}


def tool_get_service(args):
    name = str(args.get('name', '')).strip().lower()
    data = _services()
    for section in ('applications', 'containers', 'host_services'):
        for item in data.get(section) or []:
            if (name in str(item.get('name', '')).lower()
                    or name in str(item.get('domain', '')).lower()):
                return item
    return {'error': f'service {name!r} inconnu'}


def tool_health(_args):
    try:
        from django.db import connections
        with connections['audit'].cursor() as cur:
            row = cur.execute(
                'SELECT payload FROM host_health ORDER BY id DESC LIMIT 1'
            ).fetchone()
        if row:
            return json.loads(row[0])
    except Exception as exc:
        return {'error': f'health indisponible: {exc!r}'}
    return {'error': 'aucun snapshot collecté'}


def tool_list_applications(_args):
    from accounts.models import Application
    return {'applications': [
        {
            'slug': a.slug, 'name': a.name, 'domain': a.domain,
            'url': a.url, 'description': a.description,
            'protected': a.protected, 'active': a.active,
        }
        for a in Application.objects.filter(active=True)
    ]}


def tool_get_doc(args):
    name = str(args.get('name', '')).strip().lstrip('/')
    if name.startswith('docs/'):
        path = (REPO_ROOT / name).resolve()
        if not str(path).startswith(str(REPO_ROOT.resolve())) \
                or path.suffix != '.md':
            return {'error': 'doc non autorisé'}
    elif name in DOCS_WHITELIST:
        path = REPO_ROOT / name
    else:
        return {'error': f'doc {name!r} non autorisé — whitelist: '
                f'{DOCS_WHITELIST} + docs/*.md'}
    if not path.exists():
        return {'error': f'{name} absent du repo'}
    text = path.read_text(encoding='utf-8', errors='replace')
    return {'name': name, 'content': text[:60000],
            'truncated': len(text) > 60000}


def tool_list_docs(_args):
    docs = sorted(DOCS_WHITELIST)
    docs_dir = REPO_ROOT / 'docs'
    if docs_dir.is_dir():
        docs += sorted(f'docs/{p.name}' for p in docs_dir.glob('*.md'))
    return {'docs': docs}


def tool_get_infra_context(_args):
    """Bundle one-shot pour amorcer un agent (Jarvis, Devin…)."""
    return {
        'manifest': 'services.yaml',
        'services': tool_list_services({}),
        'applications': tool_list_applications({})['applications'],
        'health': tool_health({}),
        'docs': tool_list_docs({})['docs'],
        'mcp': 'https://mcp.automia.org/api/infra/mcp/ — Bearer token, read-only',
    }


TOOLS = {
    'list_services': {
        'fn': tool_list_services,
        'description': 'Liste les solutions déployées sur le VPS '
                       '(nom, domaine, stack, statut) depuis services.yaml',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    'get_service': {
        'fn': tool_get_service,
        'description': "Détail d'une solution (par nom ou domaine)",
        'inputSchema': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string',
                         'description': 'nom ou domaine du service'},
            },
            'required': ['name'],
        },
    },
    'health': {
        'fn': tool_health,
        'description': 'Santé du VPS : docker, disque, RAM, charge, '
                       'statut systemd des services clés',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    'list_applications': {
        'fn': tool_list_applications,
        'description': 'Applications web enregistrées (gate authz) '
                       'avec leur statut protected/active',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    'list_docs': {
        'fn': tool_list_docs,
        'description': 'Docs lisibles via get_doc (AGENTS.md, services.yaml…)',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    'get_doc': {
        'fn': tool_get_doc,
        'description': 'Lit un document du repo (whitelist) — '
                       'AGENTS.md, services.yaml, docs/*.md…',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
            },
            'required': ['name'],
        },
    },
    'get_infra_context': {
        'fn': tool_get_infra_context,
        'description': 'Bundle complet de contexte VPS pour amorcer un agent '
                       'en un appel (services + apps + santé + docs)',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
}
