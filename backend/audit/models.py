from django.db import models


class AuditSession(models.Model):
    """Session de connexion (SSH, su, wtmp) collectée par le collecteur."""

    username = models.CharField(max_length=64, db_index=True)
    uid = models.IntegerField(null=True, blank=True)
    pid = models.IntegerField(null=True, blank=True)
    source = models.CharField(max_length=16)
    tty = models.CharField(max_length=32, null=True, blank=True)
    ip = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    login_at = models.DateTimeField(db_index=True)
    logout_at = models.DateTimeField(null=True, blank=True)
    detail = models.TextField(null=True, blank=True)
    geo_country = models.CharField(max_length=64, null=True, blank=True)
    geo_region = models.CharField(max_length=64, null=True, blank=True)
    geo_city = models.CharField(max_length=128, null=True, blank=True)
    geo_lat = models.FloatField(null=True, blank=True)
    geo_lon = models.FloatField(null=True, blank=True)
    geo_isp = models.CharField(max_length=128, null=True, blank=True)
    label = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'sessions'
        ordering = ['-login_at']


class AuditCommand(models.Model):
    """Commande exécutée (auditd execve, .bash_history ou ligne sudo)."""

    username = models.CharField(max_length=64, db_index=True)
    uid = models.IntegerField(null=True, blank=True)
    run_as = models.CharField(max_length=64, null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    command = models.TextField()
    cwd = models.CharField(max_length=512, null=True, blank=True)
    tty = models.CharField(max_length=32, null=True, blank=True)
    source = models.CharField(max_length=16)

    class Meta:
        managed = False
        db_table = 'commands'
        ordering = ['-executed_at']


class AuthEvent(models.Model):
    """Événement d'authentification (échec de login, utilisateur invalide)."""

    event_type = models.CharField(max_length=32, db_index=True)
    username = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    ip = models.CharField(max_length=64, null=True, blank=True)
    occurred_at = models.DateTimeField(db_index=True)
    detail = models.TextField(null=True, blank=True)
    geo_country = models.CharField(max_length=64, null=True, blank=True)
    geo_city = models.CharField(max_length=128, null=True, blank=True)
    label = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'auth_events'
        ordering = ['-occurred_at']


class AuditBan(models.Model):
    """IP bannie via l'ipset vps_audit_block sur l'hôte."""

    ip = models.CharField(max_length=64, db_index=True)
    active = models.BooleanField(default=True)
    source = models.CharField(max_length=64)
    reason = models.TextField(null=True, blank=True)
    requested_by = models.CharField(max_length=128, null=True, blank=True)
    created_at = models.DateTimeField()
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'bans'
        ordering = ['-created_at']


class WhitelistEntry(models.Model):
    """Entrée de whitelist SSH (IP ou CIDR de confiance)."""

    cidr = models.CharField(max_length=64)
    note = models.CharField(max_length=255, null=True, blank=True)
    added_by = models.CharField(max_length=128, null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField()
    kind = models.CharField(max_length=16, default='static')
    token = models.CharField(max_length=64, null=True, blank=True)
    last_knock_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'whitelist'
        ordering = ['-created_at']


class UnixAccount(models.Model):
    """Compte unix de l'hôte (inventaire collecté périodiquement)."""

    username = models.CharField(max_length=64, primary_key=True)
    uid = models.IntegerField(null=True, blank=True)
    shell = models.CharField(max_length=128, null=True, blank=True)
    locked = models.BooleanField(default=False)
    has_keys = models.BooleanField(default=False)
    last_login = models.DateTimeField(null=True, blank=True)
    failed_logins = models.IntegerField(default=0)
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'unix_users'
        ordering = ['username']


class UserRequest(models.Model):
    """Demande d'action admin sur un compte (traitée par le collecteur)."""

    username = models.CharField(max_length=64, db_index=True)
    action = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default='pending')
    requested_by = models.CharField(max_length=128, null=True, blank=True)
    result = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    done_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'user_requests'
        ordering = ['-created_at']
