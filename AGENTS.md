# AGENTS.md

## Project overview

Portfolio personnel (vitrine) composé d'un **frontend React** et d'un **backend Django REST**.
Le frontend affiche CV, projets, enseignement/recherche et un formulaire de contact.
Le backend expose une API REST (projets + contact email).

### Architecture

```
Portfolio/
├── frontend/          # React 19 + TypeScript + Vite 7 + Tailwind CSS 4
│   ├── src/
│   │   ├── App.tsx              # Hybrid router: hash (#/) + clean URLs (/) for SEO
│   │   ├── main.tsx             # Entry point (dark mode init, React root)
│   │   ├── index.css            # Tailwind layers, theme tokens, component classes
│   │   ├── components/          # Layout, Header, Footer, CookieConsent, ClarityLoader
│   │   └── data/                # Static project data (projects.ts, teachingResearch.ts, projectIndex.ts, seo.json)
│   ├── public/                  # Static assets (avatar, CV PDF, robots.txt, sitemap.xml, site.webmanifest)
│   ├── scripts/                 # Build helpers (generate-seo.js)
│   ├── vite.config.ts           # Vite config with /api proxy to Django
│   ├── tailwind.config.js       # Custom colors (primary, accent1-3), fonts (Souvenir, Inter)
│   ├── eslint.config.js         # ESLint flat config (TS + React hooks + React Refresh)
│   └── tsconfig.app.json        # TypeScript strict mode, ES2022
├── backend/           # Django 5 + DRF + django-cors-headers
│   ├── core/                    # Django project (settings, urls, wsgi/asgi)
│   ├── api/                     # App: models, views, serializers, urls
│   │   ├── models.py            # Project model (7 categories, tags, links)
│   │   ├── views.py             # ProjectViewSet (read-only), ContactAPIView (email + honeypot)
│   │   ├── serializers.py       # ProjectSerializer, ContactSerializer
│   │   └── urls.py              # /api/projects/, /api/contact/
│   ├── jdr/                     # Module JDR (API, modèles, services, migrations)
│   │   ├── services/            # Services métier transactionnels
│   │   └── management/commands/ # Commandes d’administration, dont audit_jdr_data
│   ├── audit/                   # Audit VPS : sessions SSH + commandes (BDD sqlite 'audit' alimentée par le collecteur, modèles managed=False, accès is_staff uniquement)
│   └── db.sqlite3               # SQLite dev database
├── audit-frontend/    # SPA statique (vanilla JS, thème Matrix) servie sur audit.automia.org — aucun build
├── collector/         # Collecteur d'audit (stdlib) tournant dans un conteneur Docker root : parse auth.log, wtmp, auditd, .bash_history → sqlite audit.db + GeoIP ip-api.com
├── nginx/             # Nginx configuration (portfolio.conf, audit.conf)
├── systemd/           # Systemd service units (portfolio.service, daphne.service)
├── scripts/           # Server provisioning scripts (setup-services.sh)
├── start.ps1          # PowerShell: lance backend + frontend en parallèle
├── deploy.sh          # Déploiement Linux (git pull, migrate, build, systemctl)
└── package.json       # Root: Tailwind, i18next, script start
```

## Setup commands

### Frontend

```bash
cd frontend
npm install
npm run seo          # Generate robots.txt + sitemap.xml from src/data/seo.json
npm run dev          # Dev server → http://localhost:5173
npm run build        # Production build (seo + tsc + vite build) → frontend/dist/
npm run preview      # Preview production build
npm run lint         # ESLint
npm run test         # Vitest (run once)
npm run test:watch   # Vitest (watch mode)
npm run coverage     # Vitest + rapport coverage V8 (seuils : 90%)
```

### Backend

```bash
cd backend
python -m venv .venv
./.venv/Scripts/activate          # Windows PowerShell
# source .venv/bin/activate       # macOS/Linux
pip install django djangorestframework django-cors-headers
python manage.py migrate
python manage.py runserver 8000   # → http://localhost:8000
```

### Tests backend (depuis la racine du projet)

```powershell
# Lancer les tests Django
.venv\Scripts\python.exe -m pytest backend/ --tb=short   # si pytest installé
# ou avec django test runner + coverage
.venv\Scripts\python.exe -m coverage run --source=backend/api backend/manage.py test api
.venv\Scripts\python.exe -m coverage report --omit="backend/api/migrations/*,*/tests.py"
```

### Full stack (Windows)

```powershell
npm start
# Exécute start.ps1 : ouvre deux fenêtres PowerShell (backend + frontend)
```

## API endpoints

- `GET  /api/projects/`      — Liste des projets (ReadOnlyModelViewSet)
- `GET  /api/projects/{id}/`  — Détail projet
- `POST /api/contact/`        — Envoi de message (`{ name, email, message, honeypot? }`)
- `POST /api/audit/login/`    — Login audit (admin uniquement) → `{ access, refresh }`
- `GET  /api/audit/summary/`  — Vue d'ensemble (stats par user, IPs récentes, totaux) — is_staff
- `GET  /api/audit/sessions/` — Sessions SSH/su paginées (?user=&ip=&from=&to=) — is_staff
- `GET  /api/audit/commands/` — Commandes paginées (?user=&q=&source=auditd|bash_history|sudo) — is_staff
- `GET  /api/audit/auth-events/` — Échecs de login (?type=&user=&ip=) — is_staff
- `GET  /api/audit/accounts/` — Inventaire comptes unix (collecteur) — is_staff
- `POST /api/audit/accounts/action/` — lock/unlock/reset_password → `user_requests` — is_staff
- `GET  /api/audit/accounts/requests/` — Statut des demandes comptes — is_staff
- `GET  /api/infra/health/` — Santé VPS publique minimale (JSON)
- `POST /api/infra/mcp/` — Endpoint MCP JSON-RPC (Bearer par client, `mcp-clients.yaml`)
- `POST /api/auth/session/login/` — Login session (cookie `sessionid`, gate nginx)
- `POST /api/auth/session/logout/` — Logout session
- `GET  /api/auth/csrf/` — Dépose le cookie `csrftoken`
- `GET  /api/auth/check/` — Endpoint interne nginx `auth_request` (`X-App: <slug>`)
- `GET  /interdit/` — Page « vous n'êtes pas autorisé » (error_page 403)
- `GET  /api/auth/me/` — Inclut `applications` : toutes les apps actives + flag `authorized`

### Authz inter-applications

- Modèle `Application` (slug, domain, url, `protected`, `active`) + M2M `users` = table d'autorisation. Admin : `is_staff`/`is_superuser` bypass.
- Seed idempotent : `python manage.py seed_applications` (aligné sur `services.yaml`).
- Snippet nginx `nginx/authz.inc` : `set $authz_app "<slug>"; include .../authz.inc;` + `auth_request /_authz;` dans le `location /` du vhost.
- En prod : `SESSION_COOKIE_DOMAIN=.automia.org` + `SESSION_COOKIE_SECURE=true` dans `/etc/portfolio.env` pour que le `sessionid` traverse les sous-domaines.

Le frontend proxy `/api` vers `http://127.0.0.1:8000` via Vite (`vite.config.ts`).

## Code style

### TypeScript / React (frontend)

- **TypeScript strict mode** activé (`strict: true`, `noUnusedLocals`, `noUnusedParameters`)
- **ES modules** (`"type": "module"`)
- Target **ES2022**, JSX **react-jsx**
- ESLint flat config avec `typescript-eslint`, `react-hooks`, `react-refresh`
- Fichiers composants en `.tsx`, données en `.ts`
- Utiliser les **classes utilitaires Tailwind** (pas de CSS-in-JS)
- Classes custom définies dans `index.css` via `@layer components` : `.section`, `.card`, `.btn`, `.btn-primary`, `.btn-outline`, `.btn-accent`, `.badge`
- Dark mode via la classe `dark` sur `<html>` (stocké dans `localStorage`)
- Routing hybride : hash par défaut (`#/`, `#/project/:slug`) + clean URLs SEO (`/project/:slug`) supportées côté serveur via le fallback `index.html`

### Python / Django (backend)

- Django 5 avec DRF
- Langue par défaut : `fr`, timezone `Europe/Paris`
- Config email via variables d'environnement (fallback console en dev)
- CORS ouvert en dev (`CORS_ALLOW_ALL_ORIGINS = True`), à restreindre en prod
- DB SQLite en dev, **MariaDB en prod** (config via env vars `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`)
- `python-dotenv` charge `backend/.env` en dev ; en prod les vars viennent de `/etc/portfolio.env` (systemd `EnvironmentFile`)

## Theme & design tokens

Couleurs (définies dans `index.css` et `tailwind.config.js`) :

| Token          | Valeur    | Usage                     |
|----------------|-----------|---------------------------|
| `primary`      | `#5f2a62` | Titres, boutons, liens    |
| `primaryLight` | `#a976c3` | Hover, dark mode accents  |
| `accent1`      | `#a0de59` | Vert vif                  |
| `accent2`      | `#466b5a` | Vert foncé                |
| `accent3`      | `#f5c024` | Jaune, CTA boutons        |

Polices : **Souvenir** (display), **Inter** (sans, base).

## Data model (frontend)

Les projets sont définis statiquement dans `frontend/src/data/` :

- `projects.ts` — Projets principaux (Traitement documentaire, Jeux, Web, Automatisation, Sécurité)
- `teachingResearch.ts` — Recherche, Formation, Enseignement
- `projectIndex.ts` — Index fusionné (`allProjects`, `projectBySlug`)
- `seo.json` — Données SEO : siteUrl, pages canoniques et slugs des projets pour le sitemap

Chaque projet : `{ slug, title, description (ReactNode), category, tags?, github?, link?, status?: 'en-cours' | 'en-pause', image?, sessions? }`

- `github` : URL du repo dédié du projet. Pas de fallback vers le profil — si absent, le bouton « Voir sur GitHub » est masqué.
- `link` : URL vers l'app en ligne (ex. `#/jdr`) — affiche un bouton « Ouvrir l'app ».
- `status` : badge d'état affiché sur la page projet (« En cours » / « En pause »).

Les descriptions riches sont des composants React dans `components/Project/Desc*.tsx`.

## Internationalization

- `i18next` + `react-i18next` installés à la racine
- Langues : français (défaut), anglais
- Backend Django : `LANGUAGE_CODE = 'fr'`, `LANGUAGES = [('fr', ...), ('en', ...)]`

## Security considerations

- **Ne jamais commiter** `SECRET_KEY` Django en prod — utiliser une variable d'environnement
- En prod : `DEBUG=False`, `ALLOWED_HOSTS` restreint, CORS restreint
- Honeypot anti-spam sur le formulaire de contact
- Fichiers `.env` ignorés par `.gitignore`
- MariaDB en prod derrière Nginx reverse-proxy

## Cookies & analytics

- **Microsoft Clarity** et **Matomo self-hosted** (`https://matomo.automia.org`, site id = 2) sont utilisés pour l'analyse d'audience.
- Les scripts ne sont chargés que si la catégorie **Analytics** est acceptée via le centre de préférences cookies (`CookieConsent` + `ClarityLoader` + `MatomoLoader`).
- Le consentement est stocké dans `localStorage` sous la clé `cookieConsent`.
- Catégories : Nécessaires, Fonctionnels, Analytics.
- Le signal `navigator.doNotTrack` désactive Analytics par défaut.
- Matomo tourne en mode **sans cookies** (`disableCookies`) ; les routes hash (`#/…`) sont trackées via `discardHashTag(false)` + `hashchange`.
- Config : définir `VITE_CLARITY_PROJECT_ID`, `VITE_MATOMO_URL` et `VITE_MATOMO_SITE_ID` dans `frontend/.env` (voir `frontend/.env.example`).

## Deployment

- **Script** : `cd ?? ` (Linux) — git pull, pip install, migrate, collectstatic, npm ci + build, restart systemd + nginx
- **Domaine** : `automia.org`
- Frontend servi comme fichiers statiques depuis `frontend/dist/`
- Backend servi via Gunicorn derrière Nginx

### Audit VPS (audit.automia.org)

- SPA statique `audit-frontend/` servie par le vhost `nginx/audit.conf` (géré certbot) → `/var/www/Portfolio/audit-frontend`
- API `api/audit/*` via le même Gunicorn — réservée `is_staff` (login : `POST /api/audit/login/`)
- Base `backend/audit_data/audit.db` (sqlite, dir `root:www-data` 2775) alimentée par le conteneur `audit-collector` :
  ```bash
  docker run -d --name audit-collector --restart unless-stopped \
    --privileged --pid=host \
    -v /:/host:ro \
    -v /var/www/Portfolio/backend/audit_data:/data \
    -v /usr/share/zoneinfo:/usr/share/zoneinfo:ro \
    -e HOST_ROOT=/host -e HOST_TZ=Europe/Paris \
    -e DB_PATH=/data/audit.db -e DB_UID=0 -e DB_GID=33 -e COLLECT_INTERVAL=60 \
    python:3.12-alpine python /host/var/www/Portfolio/collector/collector.py
  ```
- Le collecteur gère aussi le firewall : ipset `vps_audit_block` (hash:net) + règle `iptables -I INPUT -m set --match-set ... -j DROP` sur l'hôte via nsenter. Bans manuels (API `POST /api/audit/bans/{ban,unban}/` → `ban_requests`) + blocklists publiques (blocklist.de ssh, CINS Army, Spamhaus DROP/EDROP) resynchronisées toutes les 6h. Après reboot, l'ipset est vide → resync forcée.
- `auditd` installé sur l'hôte via `collector/install_auditd.sh` (nsenter, règles execve `auid>=1000` clé `user_cmds`)
- Le collecteur lit `/host/var/log/auth.log*`, `wtmp`, `audit.log*`, `home/*/.bash_history`, `root/.bash_history` → enrichit GeoIP via ip-api.com (batch)

## Conventions pour les agents

- **Activation du venv backend** : Le `.venv` est dans le `.gitignore` et n'est pas visible via les outils de recherche de fichiers. Pour exécuter des commandes Django (migrations, runserver, etc.), activer d'abord le venv depuis la **racine du projet** :
  ```powershell
  # Windows PowerShell — depuis la racine du projet
  .venv\Scripts\Activate.ps1
  # Puis exécuter les commandes Django depuis backend/
  cd backend
  python manage.py makemigrations
  python manage.py migrate
  ```
  Alternativement, utiliser le chemin complet vers le Python du venv :
  ```powershell
  .venv\Scripts\python.exe backend\manage.py makemigrations
  ```
- Toujours lancer `npm run lint` dans `frontend/` avant de proposer un commit
- Vérifier `tsc -b` (via `npm run build`) pour les erreurs TypeScript
- Ne pas modifier `db.sqlite3` directement — utiliser les migrations Django
- Avant une migration de données JDR, exécuter `.venv\Scripts\python.exe backend\manage.py audit_jdr_data --json` depuis la racine ; les livraisons marchandes alimentent uniquement `MerchantInventory`
- Messagerie (Postfix/Dovecot/Roundcube/PostfixAdmin) : voir `PIPELINE.md` §6.5. Les comptes Django et les boîtes mail sont indépendants — ne jamais réintroduire de création de boîte ou de synchronisation de mot de passe depuis l'inscription du site
- `Monster` est un modèle de créature autonome : ne pas le lier à `Character` ni lui attribuer de joueur, inventaire, portefeuille ou ressources de personnage
- DNS `automia.org` : la CLI OVH `ovhcloud` est installée sur le poste de l'utilisateur (`C:\Users\tomsa\bin\ovhcloud.exe`, déjà authentifiée). Les agents doivent créer eux-mêmes les enregistrements : `ovhcloud domain-zone record create automia.org --sub-domain <sous-domaine> --field-type A --target 51.75.26.7 --ttl 3600` puis `ovhcloud domain-zone refresh automia.org`. Ne pas demander à l'utilisateur de le faire à la main
- Ajouter un nouveau projet : créer l'entrée dans `data/projects.ts` ou `data/teachingResearch.ts`, ajouter son slug dans `data/seo.json`, et si besoin un composant `Desc*.tsx`
- Lancer `npm run seo` après toute modification de `data/seo.json` pour régénérer `public/robots.txt` et `public/sitemap.xml`
- Respecter le thème de couleurs existant (tokens ci-dessus)
- Garder le README.md et `AGENTS.md` à jour si la structure du projet change
