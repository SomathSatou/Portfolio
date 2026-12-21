import io
import os
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AccountProfile


User = get_user_model()


def _create_image():
    image = Image.new('RGB', (100, 100), color='red')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    buffer.seek(0)
    return InMemoryUploadedFile(buffer, 'avatar', 'test.png', 'image/png', buffer.getbuffer().nbytes, None)


class AccountProfileSignalTests(TestCase):
    def test_profile_created_on_user_creation(self):
        user = User.objects.create_user(username='signaluser', email='signal@example.com', password='testpass123')
        self.assertTrue(AccountProfile.objects.filter(user=user).exists())


class MeAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='meuser', email='me@example.com', password='testpass123'
        )
        self.url = reverse('auth-me')

    def _authenticate(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')

    def test_get_me_returns_avatar_none(self):
        self._authenticate()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['username'], 'meuser')
        self.assertIsNone(response.data['avatar'])

    def test_patch_username(self):
        self._authenticate()
        response = self.client.patch(self.url, {'username': 'newname'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'newname')


class LoginAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='loginuser', email='Login@Example.com', password='testpass123')
        self.url = reverse('auth-login')

    def test_login_is_case_insensitive_on_email(self):
        response = self.client.post(self.url, {'email': 'login@example.com', 'password': 'testpass123'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)

    def test_wrong_password_returns_401(self):
        response = self.client.post(self.url, {'email': 'login@example.com', 'password': 'nope'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_unknown_email_returns_401(self):
        response = self.client.post(self.url, {'email': 'ghost@example.com', 'password': 'testpass123'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_duplicate_email_returns_409_instead_of_500(self):
        User.objects.create_user(username='twin', email='login@example.com', password='other')
        response = self.client.post(self.url, {'email': 'login@example.com', 'password': 'testpass123'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class AvatarAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='avataruser', email='avatar@example.com', password='testpass123'
        )
        self.url = reverse('auth-me-avatar')

    def tearDown(self):
        for profile in AccountProfile.objects.all():
            if profile.avatar:
                profile.avatar.delete(save=False)

    def _authenticate(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {refresh.access_token}')

    def test_upload_avatar_requires_auth(self):
        image = _create_image()
        response = self.client.post(self.url, {'avatar': image}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_upload_and_delete_avatar(self):
        self._authenticate()
        image = _create_image()
        response = self.client.post(self.url, {'avatar': image}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data['avatar'])

        delete_response = self.client.delete(self.url)
        self.assertEqual(delete_response.status_code, status.HTTP_200_OK)
        self.assertIsNone(delete_response.data['avatar'])

    def test_upload_invalid_format_rejected(self):
        self._authenticate()
        buffer = io.BytesIO(b'not an image')
        response = self.client.post(self.url, {'avatar': buffer}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
@patch.dict('sys.modules', {'crypt': None})
class MailboxIsolationTests(APITestCase):
    """Les comptes du site ne doivent jamais créer ni modifier de boîte mail."""

    def test_register_sends_verification_without_mailbox_sync(self):
        from django.core import mail
        response = self.client.post(reverse('auth-register'), {
            'username': 'newuser',
            'email': 'contact@automia.org',
            'password': 'verysecurepassword123',
            'password_confirm': 'verysecurepassword123',
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['contact@automia.org'])

    def test_password_reset_confirm_without_mailbox_sync(self):
        from django.contrib.auth.tokens import PasswordResetTokenGenerator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        user = User.objects.create_user(username='resetuser', email='admin@automia.org', password='oldpassword123')
        response = self.client.post(reverse('auth-password-reset-confirm'), {
            'uid': urlsafe_base64_encode(force_bytes(user.pk)),
            'token': PasswordResetTokenGenerator().make_token(user),
            'new_password': 'brandnewpassword123',
            'new_password_confirm': 'brandnewpassword123',
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password('brandnewpassword123'))

    def test_no_postfixadmin_database_connection(self):
        from django.conf import settings
        self.assertNotIn('postfixadmin', settings.DATABASES)


class EnsureAdminCommandTests(TestCase):
    def test_noop_when_config_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            out = io.StringIO()
            call_command('ensure_admin', stdout=out)
            self.assertIn('Bootstrap admin ignoré', out.getvalue())
        self.assertFalse(User.objects.filter(username='bootstrap_admin').exists())

    def test_creates_admin_when_config_present(self):
        env = {
            'BOOTSTRAP_ADMIN_USERNAME': 'bootstrap_admin',
            'BOOTSTRAP_ADMIN_EMAIL': 'bootstrap@example.com',
            'BOOTSTRAP_ADMIN_PASSWORD': 'verysecurepassword123',
        }
        with patch.dict(os.environ, env):
            call_command('ensure_admin')
        user = User.objects.get(username='bootstrap_admin')
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_active)

    def test_second_run_does_not_reset_password(self):
        env = {
            'BOOTSTRAP_ADMIN_USERNAME': 'bootstrap_admin2',
            'BOOTSTRAP_ADMIN_EMAIL': 'bootstrap2@example.com',
            'BOOTSTRAP_ADMIN_PASSWORD': 'firstpassword123',
        }
        with patch.dict(os.environ, env):
            call_command('ensure_admin')
        user = User.objects.get(username='bootstrap_admin2')
        user.set_password('changedpassword123')
        user.save(update_fields=['password'])

        env['BOOTSTRAP_ADMIN_PASSWORD'] = 'newpassword123'
        with patch.dict(os.environ, env):
            call_command('ensure_admin')
        user.refresh_from_db()
        self.assertTrue(user.check_password('changedpassword123'))

    def test_repairs_flags_without_resetting_password(self):
        user = User.objects.create_user(
            username='repairme', email='repair@example.com', password='originalpass123'
        )
        user.is_staff = False
        user.is_superuser = False
        user.save(update_fields=['is_staff', 'is_superuser'])

        env = {
            'BOOTSTRAP_ADMIN_USERNAME': 'repairme',
            'BOOTSTRAP_ADMIN_EMAIL': 'repair@example.com',
            'BOOTSTRAP_ADMIN_PASSWORD': 'doesnotmatter123',
        }
        with patch.dict(os.environ, env):
            call_command('ensure_admin')
        user.refresh_from_db()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password('originalpass123'))


class AuditAuthStateCommandTests(TestCase):
    def test_audit_runs(self):
        out = io.StringIO()
        call_command('audit_auth_state', '--json', stdout=out)
        output = out.getvalue()
        self.assertIn('database', output)
        self.assertIn('users', output)
        self.assertIn('migrations', output)


class AuthzCheckTests(APITestCase):
    """Gate nginx auth_request : /api/auth/check/?X-App=<slug>."""

    def setUp(self):
        from accounts.models import Application
        self.app_public = Application.objects.create(
            slug='public-app', name='Public', domain='a.example.org',
            url='https://a.example.org', protected=False,
        )
        self.app_protected = Application.objects.create(
            slug='pro-app', name='Pro', domain='b.example.org',
            url='https://b.example.org', protected=True,
        )
        self.user = User.objects.create_user(username='alice', email='a@x.org', password='pw')
        self.staff = User.objects.create_user(username='boss', email='b@x.org', password='pw', is_staff=True)

    def test_unknown_app_returns_404(self):
        response = self.client.get('/api/auth/check/', HTTP_X_APP='nope')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unprotected_app_allows_anonymous(self):
        response = self.client.get('/api/auth/check/', HTTP_X_APP='public-app')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_protected_app_denies_anonymous(self):
        response = self.client.get('/api/auth/check/', HTTP_X_APP='pro-app')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_protected_app_denies_unauthorized_user(self):
        self.client.force_login(self.user)
        response = self.client.get('/api/auth/check/', HTTP_X_APP='pro-app')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_protected_app_allows_listed_user(self):
        self.app_protected.users.add(self.user)
        self.client.force_login(self.user)
        response = self.client.get('/api/auth/check/', HTTP_X_APP='pro-app')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_staff_bypasses_list(self):
        self.client.force_login(self.staff)
        response = self.client.get('/api/auth/check/', HTTP_X_APP='pro-app')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)


class SessionAuthTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='alice', email='alice@x.org', password='secret', is_active=True,
        )

    def test_session_login_sets_cookie_and_returns_me(self):
        response = self.client.post('/api/auth/session/login/', {
            'email': 'alice@x.org', 'password': 'secret',
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('sessionid', response.cookies)
        self.assertEqual(response.data['username'], 'alice')
        self.assertIn('applications', response.data)

    def test_session_login_rejects_bad_password(self):
        response = self.client.post('/api/auth/session/login/', {
            'email': 'alice@x.org', 'password': 'wrong',
        })
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_denied_page_returns_403_html(self):
        response = self.client.get('/interdit/')
        self.assertEqual(response.status_code, 403)
        self.assertIn('pas autoris', response.content.decode())
