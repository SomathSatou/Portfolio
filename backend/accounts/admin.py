from django.contrib import admin

from .models import Application


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'domain', 'protected', 'active')
    list_filter = ('protected', 'active')
    search_fields = ('name', 'slug', 'domain')
    filter_horizontal = ('users',)
