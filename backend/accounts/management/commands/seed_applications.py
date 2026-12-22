"""Peuple la table Application depuis le manifeste des solutions du VPS.

Idempotent — met à jour les entrées existantes par slug. Les autorisations
par utilisateur (M2M) se gèrent ensuite dans l'admin Django ou le futur
onglet d'administration.
"""
from django.core.management.base import BaseCommand

from accounts.models import Application

APPLICATIONS = [
    {
        'slug': 'portfolio',
        'name': 'Portfolio',
        'domain': 'automia.org',
        'url': 'https://automia.org',
        'description': 'Vitrine + API Django (JDR, IRL RPG, contact)',
        'protected': False,
    },
    {
        'slug': 'audit',
        'name': 'Audit VPS',
        'domain': 'audit.automia.org',
        'url': 'https://audit.automia.org',
        'description': 'Supervision : sessions SSH, commandes, bans',
        'protected': True,
    },
    {
        'slug': 'nextcloud',
        'name': 'Nextcloud',
        'domain': 'nextcloud.automia.org',
        'url': 'https://nextcloud.automia.org',
        'description': 'Fichiers, Deck, Collectifs (auth propre — hors gate)',
        'protected': False,
    },
    {
        'slug': 'mail',
        'name': 'Webmail',
        'domain': 'mail.automia.org',
        'url': 'https://mail.automia.org',
        'description': 'Roundcube (auth IMAP)',
        'protected': True,
    },
    {
        'slug': 'postfixadmin',
        'name': 'PostfixAdmin',
        'domain': 'postfixadmin.automia.org',
        'url': 'https://postfixadmin.automia.org',
        'description': 'Gestion des boîtes mail',
        'protected': True,
    },
    {
        'slug': 'matomo',
        'name': 'Matomo',
        'domain': 'matomo.automia.org',
        'url': 'https://matomo.automia.org',
        'description': 'Analytics self-hosted',
        'protected': True,
    },
    {
        'slug': '6495prod',
        'name': '6495prod',
        'domain': '6495prod.com',
        'url': 'https://6495prod.com',
        'description': 'Site vitrine (conteneur Docker)',
        'protected': False,
    },
    {
        'slug': 'mcp',
        'name': 'MCP AutomIA',
        'domain': 'mcp.automia.org',
        'url': 'https://mcp.automia.org',
        'description': 'Contexte VPS pour agents (Bearer par client, hors gate cookie)',
        'protected': False,
    },
    {
        'slug': 'jarvis',
        'name': 'Jarvis',
        'domain': 'jarvis.automia.org',
        'url': 'https://jarvis.automia.org',
        'description': 'Assistant vocal/standardiste (Open WebUI + relais -> pcbridge Furiosa)',
        'protected': True,
    },
]


class Command(BaseCommand):
    help = 'Crée/met à jour les entrées Application du manifeste VPS (idempotent)'

    def handle(self, *args, **options):
        for spec in APPLICATIONS:
            app, created = Application.objects.update_or_create(
                slug=spec['slug'],
                defaults={k: v for k, v in spec.items() if k != 'slug'},
            )
            self.stdout.write(('+ ' if created else '= ') + str(app))
        self.stdout.write(self.style.SUCCESS(f'{len(APPLICATIONS)} applications synchronisées'))
