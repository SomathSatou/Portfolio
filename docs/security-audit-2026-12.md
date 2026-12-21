# Audit de sécurité des comptes — VPS automia (2026-12-21)

Données : `/etc/passwd` + `/etc/shadow` + `/etc/sudoers*` + `sshd -T` + `audit.db` (sessions/échecs) + `ss -tlnp`.
État après les actions du lot 3 (verrouillages). Read-only.

## Actions déjà appliquées (lot 3)

| Compte | Action | Justification |
|---|---|---|
| `ubuntu` (1000) | `usermod -L` + shell nologin | Seul compte sudo **NOPASSWD:ALL** + 7 544 échecs de login (cible n°3 des scanners). Aucune session réussie enregistrée. |
| `deploy` (5001) | `usermod -L` + shell nologin | 1 968 échecs ; aucune session réussie. **C'est le compte de service du runner GHA** — le verrouillage bloque le login sans casser `runsvc.sh` (vérifié : service `active`). |
| `thomassaout` (1003) | `usermod -L` + shell nologin | Doublon de somath, 0 activité |

## Constats

### 1. `PasswordAuthentication yes` global — le vrai front
sshd accepte le mot de passe pour **tous**. Les comptes avec mot de passe : `somath`, `akoia`, `prozengan`, `portfolio-deploy`, root.
Échecs observés : **root 120 513**, admin 12 062, ubuntu 7 544, user 6 294, test 3 196, automia 2 294, debian 2 167, deploy 1 968…
→ **Recommandation** : `PasswordAuthentication no` global (la whitelist/knock existante reste le filet). **Blocage connu : `akoia` n'a PAS de clé** (`authorized_keys` absent) — il faut d'abord lui en déposer une, sinon elle est dehors. Option : `Match User akoia` + `PasswordAuthentication yes` en transition.

### 2. `ubuntu NOPASSWD:ALL` toujours dans `/etc/sudoers.d/90-cloud-init-users`
Compte verrouillé, mais si jamais il était réactivé → root sans mot de passe.
→ **Recommandation** : supprimer l'entrée `ubuntu ALL=(ALL) NOPASSWD:ALL`.

### 3. Groupe `docker` = root effectif (`somath`, `WGorag`)
Le socket docker = root complet sur l'hôte. Les deux sont des admins de fait (WGorag a déployé Nextcloud) — risque accepté **si** documenté, sinon :
- rootless docker (migration réelle), ou
- sortir WGorag du groupe + `sudo` scopé sur `docker compose` de `/home/somath/nextcloud` uniquement.
→ **Recommandation** : documenter (services.yaml ✓) + décider. Pour l'instant : risque accepté, tous les deux sont de confiance.

### 4. Runner GitHub Actions self-hosted (`deploy`, `/home/deploy/actions-runner`)
N'importe quel workflow de `SomathSatou-IdleOne.mail` (et fork si `pull_request_target`) **exécute du code sur ce VPS** — à côté de ta messagerie et de tes données. Limiter le runner aux dépôts strictement nécessaires (`--runnergroup`/labels), jamais `pull_request_target` sur des repos publics.

### 5. `permitrootlogin without-password` + `maxauthtries 6`
Root clé-only : correct. Les 120k échecs sur `root` sont du bruit sans prise — mais la whitelist SSH existante les réduit déjà.

### 6. Surface réseau exposée
`0.0.0.0` : 22, 25, 80, 110, 143, 443, 587, 993, 995, **9000 (webhook)**. Tout attendu pour un serveur mail+web.
→ Vérifier que le listener `:9000` exige son secret (à confirmer dans sa config).

### 7. Comptes sans clé SSH
`akoia` (mot de passe seul), `minecraft`/`vmail`/`thomassaout` (verrouillés/nologin — OK). `deploy` : clé **privée** `id_ed25519` présente dans `~deploy/.ssh` — elle sert à sortir (deploy key) ; laisser le compte verrouillé n'y touche pas.

## Récapitulatif des priorités

1. **Haute** : retirer `ubuntu NOPASSWD:ALL` (lot 3 bis — 1 commande)
2. **Haute** : clé pour `akoia`, puis `PasswordAuthentication no`
3. **Moyenne** : scoper le runner GHA (repos/labels), vérifier secret webhook :9000
4. **Documentée** : docker = root (somath + WGorag)
