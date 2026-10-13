from django.urls import path

from . import views

app_name = "mapas"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("plano/", views.plano, name="plano"),
]
