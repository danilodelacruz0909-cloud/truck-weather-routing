from django.urls import path

from . import views

urlpatterns = [
    path("geocode", views.geocode_view),
    path("plan", views.plan_view),
    path("heatmap", views.heatmap_view),
    path("weather", views.weather_relay_view),
    path("health", views.health_view),
]
