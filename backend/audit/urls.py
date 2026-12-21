from django.urls import path

from .views import (
    AuditLoginView,
    AuditSummaryView,
    AuditUsersView,
    AuthEventListView,
    CommandListView,
    SessionListView,
)

urlpatterns = [
    path('login/', AuditLoginView.as_view(), name='audit-login'),
    path('summary/', AuditSummaryView.as_view(), name='audit-summary'),
    path('users/', AuditUsersView.as_view(), name='audit-users'),
    path('sessions/', SessionListView.as_view(), name='audit-sessions'),
    path('commands/', CommandListView.as_view(), name='audit-commands'),
    path('auth-events/', AuthEventListView.as_view(), name='audit-auth-events'),
]
