# Gate d'autorisation inter-applications — à inclure dans chaque vhost protégé.
#
# Prérequis côté Django :
#   SESSION_COOKIE_DOMAIN=.automia.org  (dans /etc/portfolio.env)
#   SESSION_COOKIE_SECURE=true
#
# Usage dans un vhost (ex. matomo.automia.org) :
#   set $authz_app "matomo";
#   include /etc/nginx/snippets/authz.inc;
#   location / {
#       auth_request /_authz;
#       error_page 401 = @authz_login;
#       error_page 403 = https://automia.org/interdit/;
#       proxy_pass http://127.0.0.1:...;
#   }
#   location @authz_login { return 302 https://automia.org/#/login?next=$scheme://$http_host$request_uri; }

# Sous-requête interne : transmet le Cookie + le slug de l'app au backend.
# L'URL pointe sur le Gunicorn principal (le même que portfolio.conf).
location = /_authz {
    internal;
    proxy_pass http://127.0.0.1:8000/api/auth/check/;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    proxy_set_header X-App $authz_app;
    proxy_set_header Cookie $http_cookie;
    proxy_set_header X-Forwarded-For $remote_addr;
}
