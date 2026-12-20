from django.urls import path

from . import views

app_name = "testworld"

# Mounted under the admin's secret path at staging/world/ (unicorn/urls.py), before the admin itself.
urlpatterns = [
    path("", views.world_page, name="world"),
    path("step/<int:number>/", views.step_page, name="step"),
    path("people/", views.people_page, name="people"),
]
