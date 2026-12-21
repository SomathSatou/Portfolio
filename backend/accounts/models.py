"""Modèles pour l'app accounts — gestion de la vérification d'email."""
import secrets

from django.contrib.auth.models import User
from django.db import models


class AccountProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='account_profile',
    )
    avatar = models.ImageField(upload_to='accounts/avatars/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class EmailVerification(models.Model):
    """Stocke le token de vérification d'email pour un utilisateur nouvellement créé."""

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='email_verification',
    )
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(48)[:64]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"EmailVerification({self.user.username}, verified={self.verified_at is not None})"


class Application(models.Model):
    """Une solution web hébergée sur le VPS (authz + portail d'accès).

    La jointure `users` fait office de table d'autorisation : un utilisateur
    n'accède à une application `protected` que s'il y figure (les comptes
    `is_staff`/`is_superuser` contournent le contrôle — administrateurs).
    """

    slug = models.SlugField(max_length=48, unique=True)
    name = models.CharField(max_length=96)
    domain = models.CharField(max_length=128)
    url = models.URLField(max_length=256)
    description = models.CharField(max_length=255, blank=True)
    protected = models.BooleanField(
        default=True,
        help_text="Soumise au gate nginx auth_request",
    )
    active = models.BooleanField(default=True)
    users = models.ManyToManyField(
        User,
        related_name='authorized_applications',
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.domain})"
