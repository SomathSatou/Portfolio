#!/bin/bash
# Exporte user -> applications autorisées vers /etc/automia/apps.json (cron).
# Tourne en root sur l'hôte ; lit la base Django via manage.py.
set -e
BACKEND=/var/www/Portfolio/backend
OUT=/etc/automia/apps.json
mkdir -p /etc/automia
cd "$BACKEND"
set -a
. /etc/portfolio.env
set +a
sudo -u www-data "$BACKEND/.venv/bin/python" manage.py shell -c "
import json
from django.contrib.auth.models import User
from accounts.models import Application

apps = list(Application.objects.filter(active=True))
out = {'users': {}}
for u in User.objects.filter(is_active=True):
    allowed = set(u.authorized_applications.values_list('id', flat=True))
    admin = u.is_staff or u.is_superuser
    out['users'][u.username.lower()] = {
        'role': 'administrateur' if admin else 'utilisateur',
        'apps': [
            {'slug': a.slug, 'name': a.name, 'url': a.url,
             'authorized': admin or a.id in allowed}
            for a in apps
        ],
    }
import sys; sys.stdout.write(json.dumps(out))
" | sed -n '/^{/,$p' > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
chmod 644 "$OUT"
