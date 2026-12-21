#!/bin/sh
# Installe et configure auditd sur l'hôte via nsenter (conteneur privilégié).
# Usage :
#   docker run --rm --privileged --pid=host -v /:/host alpine:3 \
#     sh /host/var/www/Portfolio/collector/install_auditd.sh
set -e

RULES='-a always,exit -F arch=b64 -S execve -F auid>=1000 -k user_cmds
-a always,exit -F arch=b32 -S execve -F auid>=1000 -k user_cmds'

nsenter -t 1 -m -u -i -n -p sh -c '
set -e
if ! command -v auditd >/dev/null 2>&1; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq auditd
fi
mkdir -p /etc/audit/rules.d
cat > /etc/audit/rules.d/user-commands.rules <<EOF
'"$RULES"'
EOF
augenrules --load
systemctl enable --now auditd
auditctl -l
'
echo "[install_auditd] OK — règles execve actives (auid>=1000, clé user_cmds)"
