from django.urls import path

from .views import InfraHealthView, McpView

urlpatterns = [
    path('health/', InfraHealthView.as_view(), name='infra-health'),
    path('mcp/', McpView.as_view(), name='infra-mcp'),
]
