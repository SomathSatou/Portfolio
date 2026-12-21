from django.urls import path

from .views import (
    AuditLoginView,
    AuditSummaryView,
    AuditUsersView,
    AuthEventListView,
    BanCreateView,
    BanListView,
    BanRemoveView,
    CommandListView,
    KnockView,
    SessionListView,
    WhitelistAddView,
    WhitelistListView,
    WhitelistModeView,
    WhitelistRemoveView,
)

urlpatterns = [
    path('login/', AuditLoginView.as_view(), name='audit-login'),
    path('knock/<str:token>/', KnockView.as_view(), name='audit-knock'),
    path('bans/', BanListView.as_view(), name='audit-bans'),
    path('bans/ban/', BanCreateView.as_view(), name='audit-ban'),
    path('bans/unban/', BanRemoveView.as_view(), name='audit-unban'),
    path('whitelist/', WhitelistListView.as_view(), name='audit-whitelist'),
    path('whitelist/add/', WhitelistAddView.as_view(), name='audit-whitelist-add'),
    path('whitelist/remove/', WhitelistRemoveView.as_view(), name='audit-whitelist-remove'),
    path('whitelist/mode/', WhitelistModeView.as_view(), name='audit-whitelist-mode'),
    path('summary/', AuditSummaryView.as_view(), name='audit-summary'),
    path('users/', AuditUsersView.as_view(), name='audit-users'),
    path('sessions/', SessionListView.as_view(), name='audit-sessions'),
    path('commands/', CommandListView.as_view(), name='audit-commands'),
    path('auth-events/', AuthEventListView.as_view(), name='audit-auth-events'),
]
