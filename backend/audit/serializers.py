from rest_framework import serializers

from .models import AuditBan, AuditCommand, AuditSession, AuthEvent, UnixAccount, UserRequest, WhitelistEntry


class AuditSessionSerializer(serializers.ModelSerializer):
    duration_seconds = serializers.SerializerMethodField()

    class Meta:
        model = AuditSession
        fields = [
            'id', 'username', 'uid', 'pid', 'source', 'tty', 'ip',
            'login_at', 'logout_at', 'duration_seconds', 'detail',
            'geo_country', 'geo_region', 'geo_city',
            'geo_lat', 'geo_lon', 'geo_isp', 'label',
        ]

    def get_duration_seconds(self, obj):
        if obj.login_at and obj.logout_at:
            return max(0, int((obj.logout_at - obj.login_at).total_seconds()))
        return None


class AuditCommandSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditCommand
        fields = [
            'id', 'username', 'uid', 'run_as', 'executed_at',
            'command', 'cwd', 'tty', 'source',
        ]


class AuthEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthEvent
        fields = [
            'id', 'event_type', 'username', 'ip', 'occurred_at',
            'detail', 'geo_country', 'geo_city', 'label',
        ]


class AuditBanSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditBan
        fields = [
            'id', 'ip', 'active', 'source', 'reason',
            'requested_by', 'created_at', 'removed_at',
        ]


class WhitelistSerializer(serializers.ModelSerializer):
    class Meta:
        model = WhitelistEntry
        fields = ['id', 'cidr', 'note', 'added_by', 'active', 'created_at',
                  'kind', 'token', 'last_knock_at']


class UnixAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnixAccount
        fields = ['username', 'uid', 'shell', 'locked', 'has_keys',
                  'last_login', 'failed_logins', 'updated_at']


class UserRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserRequest
        fields = ['id', 'username', 'action', 'status', 'requested_by',
                  'result', 'created_at', 'done_at', 'error']
