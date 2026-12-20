from django.urls import path

from . import views

app_name = "operators"

# Mounted under the admin's secret path (unicorn/urls.py), before the admin itself.
urlpatterns = [
    path("staging/", views.staging_home, name="staging"),
    path("staging/settings/", views.staging_settings, name="settings"),
    path("balances/", views.balances_page, name="balances"),
]
